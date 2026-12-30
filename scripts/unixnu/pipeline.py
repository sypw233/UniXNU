"""Capture the inputs and producer results of one device release."""
from argparse import Namespace
from contextlib import contextmanager
import json
import tempfile
from pathlib import Path

from . import patches, payload
from .config import load_build_options
from .util import Error, expand, git, log, sha256_file

MAX_COMMAND_LINE = payload.MAX_COMMAND_LINE


def revoke(ctx):
    target = ctx.work / 'package.manifest.json'
    if target.exists():
        target.replace(ctx.work / 'package.previous.json')


def describe(path):
    if not path.is_file() or not path.stat().st_size:
        raise Error(f'missing or empty release file: {path}')
    return dict(path=str(path.resolve()), bytes=path.stat().st_size, sha256=sha256_file(path))


def read_report(path):
    try:
        record = json.loads(path.read_text())
        if isinstance(record, dict):
            return record
    except (OSError, ValueError) as exc:
        raise Error(f'cannot read {path}: {exc}') from exc
    raise Error(f'invalid report: {path}')


def sources(ctx, modules):
    selected = modules.copy()
    if ctx.soc:
        selected['soc', ctx.soc.name] = ctx.soc
    result = {}
    for (kind, name), module in sorted(selected.items()):
        revision = None
        if module.path:
            try:
                revision = git(module.path, 'rev-parse', 'HEAD').strip()
            except Error:
                if module.commit:
                    raise
            if module.commit and module.commit != revision:
                raise Error(f'{kind}:{name} checkout differs from its prepared revision')
        result[f'{kind}:{name}'] = dict(commit=revision, origin=module.origin,
                                       path=str(module.path.resolve()) if module.path else None)
    return result


def kernel_identity(path):
    # A rename or hard link preserves the old object's identity across candidate paths.
    stat = path.stat()
    return stat.st_dev, stat.st_ino, sha256_file(path)


def overlaps(path, other):
    return path.resolve() == other.resolve() or (path.is_file() and other.is_file() and path.samefile(other))


def generation(path):
    if path.is_file():
        stat = path.stat()
        return stat.st_ino, stat.st_mtime_ns, stat.st_size


class Release:
    def __init__(self, ctx, modules):
        self.ctx = ctx
        self.modules = modules
        self.sources = sources(ctx, modules)
        self.order = self.plan()
        for number, item in enumerate(self.order, 1):
            log(f"patch {number:02} {item['path']}")
        self.files = {}
        self.outputs = {}
        self.reports = {}
        self.abi = None
        ctx.payload_result = None
        if ctx.schema_version == 2:
            # patches.prepare may reuse the source stamp, but always emits a new ordered list.
            old = ctx.work / 'xnu-patches.list'
            if old.exists():
                old.replace(ctx.work / 'xnu-patches.previous.list')

    def plan(self):
        if self.ctx.schema_version == 1:
            return []
        return [dict(path=str(p), sha256=sha256_file(p)) for p in patches.plan(self.ctx, self.modules)]

    def check_inputs(self):
        if (getattr(self.ctx, 'modules', self.modules) is not self.modules or
                self.sources != sources(self.ctx, self.modules) or self.order != self.plan()):
            raise Error('release modules or patches changed during the build')
        if self.ctx.schema_version == 2:
            # patches.prepare records both the source signature and the list actually passed to XNU.
            stamp = read_report(self.ctx.work / 'xnu-inputs.json')
            patch_list = self.ctx.work / 'xnu-patches.list'
            xnu = self.modules.get(('refer', 'xnu'))
            if not xnu or not patch_list.is_file():
                raise Error('missing prepared XNU source or patch list')
            paths = patch_list.read_text().splitlines()
            if (stamp.get('source') != str(xnu.path) or stamp.get('commit') != self.sources['refer:xnu']['commit']
                    or stamp.get('patches') != self.order or paths != [p['path'] for p in self.order]):
                raise Error('XNU build inputs differ from the prepared release plan')

    @contextmanager
    def producing_kernel(self):
        # An in-process retry may rewrite the same alternate path in place. Isolate only
        # our own last result, never an arbitrary configured input or the fixed kernel
        # (kernel.prelink already replaces the latter atomically).
        root = self.ctx.work.resolve()
        prior = getattr(self.ctx, '_release_kernel', None)
        with tempfile.TemporaryDirectory(dir=root, prefix='.prior-') as directory:
            saved = Path(directory) / 'previous'
            if prior:
                path, identity, digest = prior
                if (path.is_relative_to(root) and path != root / 'kernel/kernel.macho'
                        and path.resolve() == path and generation(path) == identity and sha256_file(path) == digest):
                    path.replace(saved)
            produced = None
            try:
                self.begin_outputs()
                yield
                produced = self.files['kernel.macho']
            finally:
                if saved.exists() and produced != path:
                    saved.replace(path)

    def begin_outputs(self):
        # Use the work filesystem's clock. Also catch unchanged outputs within one timestamp tick.
        root = self.ctx.work.resolve()
        paths = (root / 'kernel/kernel.macho', payload.paths(self.ctx)[1], root / 'boot/boot.img')
        self.previous = {p.resolve(): generation(p) for p in paths}
        # Inventory only the supported output locations, never recurse through the assembled tree.
        # In-place producers must change bytes. Atomic replacement also proves an identical rebuild.
        self.candidates = set()
        for directory in [root, *(p for p in root.iterdir() if p.is_dir() and p.resolve() == p)]:
            for path in directory.glob('*.macho'):
                if path.is_file() and not path.is_symlink():
                    self.candidates.add(kernel_identity(path))
        with tempfile.NamedTemporaryFile(dir=root) as marker:
            self.started = Path(marker.name).stat().st_mtime_ns

    def require_new(self, path):
        if (not path.is_file() or path.stat().st_mtime_ns < self.started or
                generation(path) == self.previous.get(path.resolve())):
            raise Error(f'producer returned a missing or old output: {path}')

    def capture(self, name, path, report, prefix):
        if any(overlaps(report, Path(other)) for other in self.reports):
            raise Error(f'release producers share a report: {report}')
        info = describe(path)
        report_info = describe(report)
        record = read_report(report)
        length = record.get(prefix + '_bytes', info['bytes'] if prefix == 'candidate' else None)
        if record.get(prefix + '_sha256') != info['sha256'] or length != info['bytes']:
            raise Error(f'{name} differs from {report}')
        self.files[name] = path
        self.outputs[name] = info
        if report.stat().st_mtime_ns < self.started or report_info != describe(report):
            raise Error(f'{report} changed while reading')
        self.reports[str(report)] = report_info
        return record

    def prelinked(self, path):
        if not path or not Path(path).is_file():
            raise Error('prelink did not return a kernel')
        path = Path(path).resolve()
        root = self.ctx.work.resolve()
        if (path.suffix != '.macho' or not path.is_relative_to(root) or
                len(path.relative_to(root).parts) not in (1, 2)):
            raise Error('prelink result outside monitored release output locations')
        self.require_new(path)
        if kernel_identity(path) in self.candidates:
            raise Error('prelink returned an unchanged old kernel')
        args = self.ctx.args
        requested = [args.kernel]
        if getattr(args, 'build_config', None):
            # Also check a configured input masked by an explicit CLI flag, using the normal resolver.
            options = Namespace(config=args.build_config, target=None)
            load_build_options(options)
            requested.append(getattr(options, 'kernel', None))
        if any(item and expand(item) != path for item in requested):
            raise Error('release --kernel or build.kernel differs from the prelink result')
        report = path.with_suffix('.json')
        reserved = (root / 'package.manifest.json', root / 'package.previous.json',
                    root / 'xnu-inputs.json', root / 'runtime/inputs.json',
                    payload.paths(self.ctx)[2], root / 'boot/boot.json')
        if any(overlaps(report, other) for other in reserved):
            raise Error(f'prelink report conflicts with a reserved release path: {report}')
        if report.is_file():
            record = self.capture('kernel.macho', path, report, 'candidate')
            if (record.get('mode') == 'native-only' or record.get('prelink_skipped') or
                    (record.get('output') and expand(record['output']) != path)):
                raise Error('prelink report does not identify a complete release kernel')
        else:
            # Legacy prelink tools can emit just the image.
            self.files['kernel.macho'] = path
            self.outputs['kernel.macho'] = describe(path)
        self.ctx._release_kernel = path, generation(path), self.outputs['kernel.macho']['sha256']
        return path

    def payload(self, path):
        _, image, report = payload.paths(self.ctx)
        if path != image:
            raise Error('payload did not return the managed image')
        self.require_new(path)
        record = self.capture('payload.img', path, report, 'payload')
        if record != self.ctx.payload_result:
            raise Error('payload report differs from the producer result')
        if record.get('kernel_sha256') != self.outputs['kernel.macho']['sha256']:
            raise Error('payload source differs from the prelinked kernel')
        self.line = record.get('kernel_args')
        if not isinstance(self.line, str):
            raise Error('missing payload kernel command line')
        self.transformed_bytes = record.get('payload_kernel_bytes')
        if type(self.transformed_bytes) is not int or self.transformed_bytes <= 0:
            raise Error('invalid transformed kernel size')
        self.transformed = record.get('payload_kernel_sha256')
        self.runtime = None
        spec = self.ctx.board['payload'].get('runtime')
        if spec and spec.get('enabled', True) and getattr(self.ctx, '_runtime_prepared', False):
            runtime = self.ctx.work / 'runtime/inputs.json'
            self.reports[str(runtime)] = describe(runtime)
            inputs = read_report(runtime)
            digests = {key: value['sha256'] for key, value in inputs['inputs'].items()}
            for key, digest in digests.items():
                field = 'seed' if key == 'data_ramdisk' and record.get('skip_setup') else key
                if record.get(field + '_sha256') != digest:
                    raise Error('runtime inputs differ from the payload')
            self.runtime = dict(data_volume_uuid=inputs['data_volume_uuid'], inputs=digests)
        if (not isinstance(self.transformed, str) or len(self.transformed) != 64 or
                any(c not in '0123456789abcdef' for c in self.transformed)):
            raise Error('missing transformed kernel digest')
        spec = self.ctx.board['payload']
        if not (spec.get('panic_screen') or spec.get('entry_probe_reset_delay')) and self.transformed != record['kernel_sha256']:
            raise Error('unmodified payload kernel differs from the source')

    def boot(self, path):
        if not path:
            raise Error('bootimg did not return an image')
        self.require_new(path)
        record = self.capture('boot.img', path, path.parent / 'boot.json', 'image')
        # Compressed and embedded ramdisks can have a different on-disk size.
        if record.get('ramdisk_decoded_bytes', record.get('ramdisk_bytes')) != self.outputs['payload.img']['bytes']:
            raise Error('boot ramdisk size differs from payload')

    def publish(self):
        ctx = self.ctx
        manifest = dict(device=ctx.name, os_profile=ctx.work.parent.name, configuration=ctx.config_name,
                        modules=self.sources, revisions={k: v['commit'] for k, v in self.sources.items()},
                        patches=[p['path'] for p in self.order], patch_inputs=self.order,
                        kernel_command_line=self.line, kernel_command_line_bytes=len(self.line.encode()),
                        payload_kernel_sha256=self.transformed, adreno_abi_sha256=self.abi,
                        outputs=self.outputs, reports=self.reports)
        manifest['payload_kernel_bytes'] = self.transformed_bytes
        if self.runtime is not None:
            manifest['runtime'] = self.runtime
        target = ctx.work / 'package.manifest.json'
        if target.exists() or any(overlaps(target, p) for p in (*self.files.values(), *map(Path, self.reports))):
            raise Error('release manifest path already occupied')
        with tempfile.TemporaryDirectory(dir=ctx.work, prefix='.release-') as scratch:
            candidate = Path(scratch) / target.name
            candidate.write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n')
            watched = [*self.files.values(), *(Path(p) for p in self.reports)]
            before = [generation(p) for p in watched]
            verify(ctx, self.files, candidate)
            payload.finish_build(ctx)
            self.check_inputs()
            if read_report(candidate) != manifest or before != [generation(p) for p in watched]:
                raise Error('release manifest changed during verification')
            # Metadata cannot detect a same-size edit with the timestamp restored.
            check_bytes(self.files, manifest)
            candidate.replace(target)
        return target


def check_bytes(files, recorded):
    for report, expected in recorded['reports'].items():
        if describe(Path(report)) != expected:
            raise Error(f'{report} changed during release')
    for name, path in files.items():
        if describe(path) != recorded['outputs'][name]:
            raise Error(f'{name} differs from the manifest')


def verify(ctx, files, manifest):
    recorded = read_report(manifest)
    check_bytes(files, recorded)
    length = len(recorded['kernel_command_line'].encode())
    if length != recorded['kernel_command_line_bytes'] or length > MAX_COMMAND_LINE:
        raise Error(f'kernel command line is {length} bytes; the limit is {MAX_COMMAND_LINE}')
    partition = ctx.board.get('package', {}).get('boot_partition_bytes')
    size = files['boot.img'].stat().st_size
    if partition and size > partition:
        raise Error(f'boot.img is {size} bytes; the boot partition holds {partition}')
    for name, info in recorded['outputs'].items():
        log(f"{name}: {info['bytes']} bytes sha256 {info['sha256']}")
