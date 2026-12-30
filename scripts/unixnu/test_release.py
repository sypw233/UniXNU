"""Offline release tests. Only temporary bytes cross the simulated producer boundaries."""
import json
import os
import time
import shutil
import sys
import unittest
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from unixnu import cli, config, devicetree, kernel, payload, pipeline
from unixnu.util import Error, sha256_file


class Release(unittest.TestCase):
    def stub(self, owner, name, **kwargs):
        return self.enterContext(patch.object(owner, name, **kwargs))

    def setUp(self):
        self.root = root = Path(self.enterContext(TemporaryDirectory())).resolve() / 'board'
        root.mkdir()
        self.args = cli.parser().parse_args(['release', '--no-deps'])
        self.ctx = SimpleNamespace(work=root, tree=root, logs=root, args=self.args, name='board',
                                   board={'payload': {'runtime': {'enabled': True}}},
                                   config_path=Path(__file__), config={}, config_name='test', schema_version=2, soc=None,
                                   refuse_example=lambda: None, need_config=lambda: None,
                                   option=lambda *args: None)
        self.fixed = root / 'kernel/kernel.macho'
        self.fixed.parent.mkdir()
        self.emit(self.fixed, b'old')
        self.result = root / 'new.macho'
        self.disk = payload.paths(self.ctx)[1]
        self.boot = root / 'boot/boot.img'
        self.manifest = root / 'package.manifest.json'
        self.module = SimpleNamespace(path=root, commit='used', origin='git')
        self.modules = {('refer', 'xnu'): self.module}
        self.series = [root / 'second.patch', root / 'first.patch']
        for path in self.series:
            path.write_text(path.name)
        self.stub(pipeline, 'git', return_value='used')
        self.stub(cli, 'cmd_defconfig')
        self.stub(cli, 'need_uefi', return_value=root)
        self.stub(cli.feeds, 'resolve', return_value={})
        self.stub(cli, 'prepare', return_value=self.modules)
        self.stub(cli.patches, 'plan', side_effect=lambda ctx, modules: self.series if modules else [])
        self.stub(cli.toolchain, 'environment', side_effect=lambda ctx: nullcontext())
        self.stub(cli.runtime, 'prepare')
        self.stub(cli.package, 'build')
        self.stub(cli.package, 'edk2_dir')
        self.stub(cli.firmware, 'preflight_toolchain')
        self.stub(cli.firmware, 'build')
        self.stub(cli.firmware, 'fd_path')
        self.stub(kernel, 'preflight')
        self.stub(kernel, 'adreno_abi_sha256', return_value='abi')
        self.abi = self.stub(kernel, 'require_adreno_abi', wraps=kernel.require_adreno_abi)
        self.stub(kernel, 'build', side_effect=self.compile_stub)
        self.link = self.stub(kernel, 'prelink', side_effect=lambda ctx, abi: self.emit(self.result, b'new'))
        self.stub(payload, 'check_native_root')
        self.stub(devicetree, 'compile_hardware')
        self.stub(devicetree, 'generate', return_value=b'adt')
        self.copy = self.stub(shutil, 'copyfile', wraps=shutil.copyfile)
        self.volume = self.stub(payload, 'write_volume', side_effect=lambda stage, image, *_:
                                image.write_bytes((stage / 'EFI/UniXNU/Payloads/kernel.macho').read_bytes()))
        self.pack = self.stub(cli.bootimg, 'build', side_effect=self.boot_stub)

    def compile_stub(self, ctx, modules):
        self.assertIs(modules, self.modules)
        record = dict(source=str(self.root), commit=self.module.commit,
                      patches=[dict(path=str(p), sha256=sha256_file(p)) for p in self.series])
        (self.root / 'xnu-inputs.json').write_text(json.dumps(record))
        (self.root / 'xnu-patches.list').write_text(''.join(f'{p}\n' for p in self.series))
        return 'abi'

    def emit(self, path, data):
        path.write_bytes(data)
        path.with_suffix('.json').write_text(json.dumps(dict(candidate_sha256=sha256_file(path),
                                                           adreno_abi_sha256='abi', output=str(path))))
        return path

    def boot_stub(self, ctx, uefi, fd, dtb, ramdisk, output):
        self.assertEqual(ramdisk, self.disk)
        self.boot.parent.mkdir(exist_ok=True)
        self.boot.write_bytes(b'boot' + ramdisk.read_bytes())
        record = dict(image_sha256=sha256_file(self.boot), image_bytes=self.boot.stat().st_size,
                      ramdisk_bytes=ramdisk.stat().st_size)
        (self.boot.parent / 'boot.json').write_text(json.dumps(record))
        return self.boot

    def success(self):
        cli.cmd_release(self.ctx)
        record = json.loads(self.manifest.read_text())
        self.assertEqual(record['revisions'], {'refer:xnu': 'used'})
        self.assertEqual(record['patches'], [str(p) for p in self.series])
        self.abi.assert_called_once_with(self.result, 'abi')
        self.assertEqual(self.copy.call_args.args[0], self.result)
        for name, path in [('kernel.macho', self.result), ('payload.img', self.disk), ('boot.img', self.boot)]:
            self.assertEqual(record['outputs'][name], pipeline.describe(path))
        self.assertEqual(self.boot.read_bytes(), b'boot' + self.disk.read_bytes())
        self.assertEqual(record['payload_kernel_sha256'], sha256_file(self.disk))
        payload.require_complete(self.ctx)

    def rejected(self, error=Error, copies=0):
        with self.assertRaises(error):
            cli.cmd_release(self.ctx)
        self.assertFalse(self.manifest.exists())
        self.assertEqual(self.copy.call_count, copies)
        with self.assertRaises(Error):
            payload.require_complete(self.ctx)

    def first_cli_release(self):
        dev = self.root / 'dev'
        dev.mkdir()
        (dev / 'board.toml').write_text(
            '[board]\nname="board"\n[payload]\ndram_size=1024\n[payload.adt]\ntool="adt"\n')
        local = dev / 'local.toml'
        local.write_text('[build]\n')
        (self.root / '.config').write_text('CONFIG_TEST=y\n')
        self.stub(payload, 'run', side_effect=lambda cmd, **kw: cmd[3].write_bytes(b'adt'))
        argv = ['release', '--no-deps', '--config', str(local), '-D', str(dev), '--out', str(self.root.parent)]
        cli.main(argv)
        self.assertTrue(self.manifest.is_file())
        self.assertEqual(self.disk.read_bytes(), b'new')
        self.assertEqual(self.copy.call_count, 1)
        (self.root / '.config').write_text('CONFIG_SECOND=y\n')
        self.series[0].write_text('second round')
        return argv

    def reject_second(self, argv, copies=1):
        with self.assertRaises(SystemExit):
            cli.main(argv)
        self.assertEqual(self.link.call_count, 2)
        self.assertEqual(self.copy.call_count, copies)
        self.assertFalse(self.manifest.exists())
        with self.assertRaises(Error):
            payload.require_complete(self.ctx)

    def replay_cli_kernel(self, hardlink):
        argv = self.first_cli_release()
        saved = self.root / 'saved.macho'
        self.result.replace(saved)
        self.result.with_suffix('.json').replace(saved.with_suffix('.json'))

        def restore(*args):
            for suffix in ('.macho', '.json'):
                src, dst = saved.with_suffix(suffix), self.result.with_suffix(suffix)
                if hardlink:
                    os.link(src, dst)
                else:
                    src.replace(dst)
                dst.touch()
            return self.result

        self.link.side_effect = restore
        self.reject_second(argv)

    def test_cli_rename(self):
        self.replay_cli_kernel(False)

    def test_cli_hardlink(self):
        self.replay_cli_kernel(True)

    def test_cli_report_collisions(self):
        argv = self.first_cli_release()
        for name in ('package.manifest', 'package.previous', 'payload/payload', 'boot/boot', 'xnu-inputs'):
            with self.subTest(name=name):
                self.result = self.root / (name + '.macho')
                with self.assertRaises(SystemExit):
                    cli.main(argv)
                self.assertFalse(self.manifest.exists())
                self.assertEqual(self.copy.call_count, 1)
                with self.assertRaises(Error):
                    payload.require_complete(self.ctx)

    def test_cli_touch_volume(self):
        argv = self.first_cli_release()
        self.link.side_effect = lambda *_: self.emit(self.result, b'ALT')
        seen = []

        def touch(stage, image, *_):
            seen.append((stage / 'EFI/UniXNU/Payloads/kernel.macho').read_bytes())
            image.touch()

        self.volume.side_effect = touch
        self.reject_second(argv, copies=2)
        self.assertEqual(seen, [b'ALT'])
        self.assertEqual(self.disk.read_bytes(), b'new')
        self.pack.assert_called_once()

    def test_cli_atomic_retry(self):
        argv = self.first_cli_release()

        def atomic(*args):
            temp = self.root / 'candidate'
            temp.write_bytes(b'new')
            temp.replace(self.result)
            self.result.with_suffix('.json').touch()
            return self.result

        self.link.side_effect = atomic
        cli.main(argv)
        self.assertEqual(self.copy.call_count, 2)
        record = json.loads(self.manifest.read_text())
        self.assertEqual(len(record['reports']), 3)
        pipeline.check_bytes({name: Path(info['path']) for name, info in record['outputs'].items()}, record)

    def test_default(self):
        self.result = self.fixed
        self.success()

    def test_moved_kernel_and_boot(self):
        self.boot = self.root / 'alternate/actual.img'
        self.success()
        self.assertEqual(self.disk.read_bytes(), b'new')
        self.assertEqual(self.fixed.read_bytes(), b'old')

    def test_explicit_same(self):
        self.args.kernel = str(self.result)
        self.success()

    def test_transformed(self):
        self.ctx.board['payload']['panic_screen'] = True
        self.stub(payload, 'run', side_effect=lambda cmd, **kw: cmd[2].write_bytes(b'edited'))
        self.success()
        self.assertEqual(self.disk.read_bytes(), b'edited')

    def test_other_same_abi(self):
        self.args.kernel = str(self.fixed)
        self.rejected()
        self.link.assert_called_once()
        self.volume.assert_not_called()

    def configure(self, path):
        cfg = self.root / 'local.toml'
        cfg.write_text(f'[build]\nkernel = "{path}"\n')
        self.args.config = str(cfg)
        config.load_build_options(self.args)

    def test_config_conflict(self):
        self.configure('kernel/kernel.macho')
        self.rejected()

    def test_config_conflict_masked_by_flag(self):
        self.args.kernel = str(self.result)
        self.configure('kernel/kernel.macho')
        self.rejected()

    def test_config_same(self):
        self.configure('new.macho')
        self.success()

    def test_report_replaced_before_capture(self):
        build = payload.build

        def change(ctx, kernel):
            image = build(ctx, kernel=kernel)
            report = payload.paths(ctx)[2]
            report.write_text(json.dumps(dict(json.loads(report.read_text()), payload_kernel_bytes=123)))
            return image

        self.stub(payload, 'build', side_effect=change)
        self.rejected(copies=1)

    def test_bad_abi(self):
        self.stub(kernel, 'adreno_abi_sha256', return_value='different')
        self.rejected()
        self.abi.assert_called_once_with(self.result, 'different')

    def test_deleted_result(self):
        self.link.side_effect = lambda *_: self.result
        self.rejected()

    def test_kernel_changed_before_copy(self):
        def replace(*args):
            self.emit(self.result, b'bad')
        self.stub(cli.package, 'build', side_effect=replace)
        self.rejected()
        self.abi.assert_called_once()

    def test_missing_return(self):
        self.link.side_effect = None
        self.link.return_value = None
        self.rejected()

    def test_old_return(self):
        self.link.side_effect = lambda *_: self.fixed
        self.rejected()

    def test_native_only(self):
        self.args.skip_prelink = True
        self.rejected()
        self.link.assert_not_called()

    def test_native_record(self):
        def native(*_):
            self.emit(self.result, b'new')
            path = self.result.with_suffix('.json')
            path.write_text(json.dumps(dict(json.loads(path.read_text()), mode='native-only')))
            return self.result
        self.link.side_effect = native
        self.rejected()

    def test_copy_corruption(self):
        self.copy.side_effect = lambda src, dst: dst.write_bytes(b'bad')
        self.rejected(copies=1)
        self.volume.assert_not_called()

    def test_swaps(self):
        for path in (self.result, self.disk, self.boot, self.series[0], payload.paths(self.ctx)[2],
                     self.boot.parent / 'boot.json', self.result.with_suffix('.json')):
            with self.subTest(path=path):
                def swap(*args):
                    boot = self.boot_stub(*args)
                    path.write_bytes(b'bad')
                    return boot
                self.pack.side_effect = swap
                self.copy.reset_mock()
                self.rejected(copies=1)
                self.series[0].write_text(self.series[0].name)

    def test_module_drift(self):
        def drift(*args):
            self.module.commit = 'another'
            return self.boot_stub(*args)
        self.pack.side_effect = drift
        self.rejected(copies=1)

    def test_wrong_patch_order(self):
        def reorder(*args):
            self.compile_stub(*args)
            (self.root / 'xnu-patches.list').write_text(''.join(f'{p}\n' for p in reversed(self.series)))
        self.stub(kernel, 'build', side_effect=reorder)
        self.rejected()

    def test_partition_limit(self):
        self.ctx.board['package'] = {'boot_partition_bytes': 1}
        self.rejected(copies=1)

    def test_interrupted_retry(self):
        self.success()
        self.copy.reset_mock()
        self.stub(cli, 'cmd_defconfig', side_effect=KeyboardInterrupt)
        self.rejected(KeyboardInterrupt)
        self.assertTrue((self.root / 'package.previous.json').is_file())
        self.assertTrue(self.disk.is_file())

    def test_interrupted_verification(self):
        def stop(ctx, files, candidate):
            self.assertTrue(candidate.is_file())
            self.assertFalse(self.manifest.exists())
            raise KeyboardInterrupt
        self.stub(pipeline, 'verify', side_effect=stop)
        self.rejected(KeyboardInterrupt, copies=1)

    def test_command_line_limit(self):
        self.ctx.board['payload']['kernel_args'] = ['a' * 1001]
        self.rejected()

    def test_clean(self):
        self.success()
        cli.cmd_clean(self.ctx)
        self.assertTrue(self.disk.is_file())
        self.assertFalse(self.manifest.exists())
        for self.args.ramdisk in (None, str(self.disk)):
            with self.assertRaises(Error):
                cli.cmd_bootimg(self.ctx)
        self.pack.assert_called_once()

    def test_standalone_external(self):
        self.success()
        self.args.steps = ['payload']
        self.configure('kernel/kernel.macho')
        cli.cmd_build(self.ctx)
        self.assertFalse(self.manifest.exists())
        self.assertEqual(self.disk.read_bytes(), b'old')
        self.abi.assert_called_with(self.fixed, 'abi')
        self.args.ramdisk = str(self.fixed)
        self.pack.side_effect = None
        cli.cmd_bootimg(self.ctx)
        self.assertEqual(self.pack.call_args.args[4], self.fixed)

    def test_interrupted_publication(self):
        replace = Path.replace

        def interrupt(path, target):
            replace(path, target)
            if target == self.manifest:
                raise KeyboardInterrupt

        with patch.object(Path, 'replace', interrupt):
            self.rejected(KeyboardInterrupt, copies=1)

    def test_stale_boot(self):
        self.success()
        self.copy.reset_mock()
        self.pack.side_effect = None
        self.pack.return_value = self.boot
        self.rejected(copies=1)

    def test_swap_after_verify(self):
        verify = pipeline.verify

        def swap(*args):
            verify(*args)
            self.disk.write_bytes(b'replaced')

        self.stub(pipeline, 'verify', side_effect=swap)
        self.rejected(copies=1)

    def test_boot_report_bad_size(self):
        def wrong_size(*args):
            boot = self.boot_stub(*args)
            report = boot.parent / 'boot.json'
            report.write_text(json.dumps(dict(json.loads(report.read_text()), image_bytes=1)))
            return boot

        self.pack.side_effect = wrong_size
        self.rejected(copies=1)

    def test_legacy_without_prelink_report(self):
        self.ctx.schema_version = 1
        self.ctx.board['payload'] = dict(adt={'tool': 'adt'}, dram_size=1024)
        self.stub(payload, 'run', side_effect=lambda cmd, **kw: cmd[3].write_bytes(b'adt'))

        def legacy(*args):
            self.result.write_bytes(b'legacy')
            return self.result

        self.link.side_effect = legacy
        cli.cmd_release(self.ctx)
        self.assertTrue(self.manifest.is_file())
        self.assertEqual(self.disk.read_bytes(), b'legacy')

    def test_empty_probe_never_reaches_nonempty_volume(self):
        self.ctx.board['payload']['panic_screen'] = True
        self.stub(payload, 'run', side_effect=lambda cmd, **kw: cmd[2].write_bytes(b''))
        self.volume.side_effect = lambda stage, image, *_: image.write_bytes(b'container')
        self.rejected(copies=1)
        self.volume.assert_not_called()

    def test_invalid_saved_config_revokes_only_selected_work(self):
        dev = self.root / 'device'
        dev.mkdir()
        (dev / 'board.toml').write_text('[board]\nname="selected"\n')
        local = self.root / 'local.toml'
        local.write_text('[build]\n')
        out = self.root / 'out'
        other = out / 'other/package.manifest.json'
        other.parent.mkdir(parents=True)
        other.write_text('keep')
        selected = out / 'selected'
        (selected / 'payload').mkdir(parents=True)
        (selected / 'payload/payload.img').write_bytes(b'previous')
        (selected / '.config').write_text('invalid')
        target = selected / self.manifest.name
        for action in ('release', 'clean'):
            with self.subTest(action=action):
                target.write_text(action)
                with self.assertRaisesRegex(SystemExit, 'defconfig line 1'):
                    cli.main([action, '-D', str(dev), '--out', str(out), '--config', str(local)])
                self.assertFalse(target.exists())
                self.assertEqual((selected / 'package.previous.json').read_text(), action)
                self.assertTrue((selected / 'payload/.build-pending').exists())
                self.assertEqual(other.read_text(), 'keep')

    def test_context_failure_before_work_selection(self):
        self.manifest.write_text('unrelated')
        with self.assertRaises(SystemExit):
            cli.main(['clean', '--config', str(self.root / 'missing'), '--out', str(self.root)])
        self.assertEqual(self.manifest.read_text(), 'unrelated')

    def test_future_old_alternate(self):
        self.emit(self.result, b'old')
        for path in (self.result, self.result.with_suffix('.json')):
            os.utime(path, (time.time() + 60,) * 2)
        self.link.side_effect = lambda *_: self.result
        self.rejected()

    def test_touch_is_not_prelink(self):
        self.emit(self.result, b'old')

        def touch(*args):
            self.result.touch()
            self.result.with_suffix('.json').touch()
            return self.result

        self.link.side_effect = touch
        self.rejected()

    def test_atomic_identical_rebuild(self):
        self.emit(self.result, b'new')

        def replace(*args):
            fresh = self.root / 'candidate'
            fresh.write_bytes(b'new')
            fresh.replace(self.result)
            self.result.with_suffix('.json').touch()
            return self.result

        self.link.side_effect = replace
        self.success()

    def test_identical_retry_in_place(self):
        self.success()
        self.copy.reset_mock()
        self.abi.reset_mock()
        self.success()

    def test_preserved_timestamp_after_verify(self):
        verify = pipeline.verify

        def swap(*args):
            verify(*args)
            stat = self.boot.stat()
            self.boot.write_bytes(self.boot.read_bytes()[:-1] + b'X')
            os.utime(self.boot, ns=(stat.st_atime_ns, stat.st_mtime_ns))

        self.stub(pipeline, 'verify', side_effect=swap)
        self.rejected(copies=1)

    def test_swap_at_finish(self):
        finish = payload.finish_build

        def swap(ctx):
            finish(ctx)
            self.boot.write_bytes(b'changed')

        self.stub(payload, 'finish_build', side_effect=swap)
        self.rejected(copies=1)

    def test_stale_patch_list(self):
        self.compile_stub(self.ctx, self.modules)
        self.stub(kernel, 'build', return_value='abi')
        self.rejected()
        self.link.assert_not_called()

    def test_hot_stamp_current_list(self):
        self.compile_stub(self.ctx, self.modules)
        stamp = self.root / 'xnu-inputs.json'
        original = stamp.stat().st_mtime_ns

        def hot(*args):
            (self.root / 'xnu-patches.list').write_text(''.join(f'{p}\n' for p in self.series))
            return 'abi'

        self.stub(kernel, 'build', side_effect=hot)
        self.success()
        self.assertEqual(stamp.stat().st_mtime_ns, original)

    def test_build_source_conflict(self):
        def build(*args):
            self.compile_stub(*args)
            return 'different'

        self.stub(kernel, 'build', side_effect=build)
        self.rejected()
        self.abi.assert_called_once_with(self.result, 'abi')

    def test_no_gpu_runtime_wrong_abi(self):
        self.ctx.board['payload']['runtime']['enabled'] = False

        def build(*args):
            self.compile_stub(*args)
            return 'different'

        self.stub(kernel, 'build', side_effect=build)
        self.rejected()
        self.abi.assert_called_once_with(self.result, 'different')

    def test_disabled_runtime_omits_history(self):
        self.ctx.board['payload']['runtime']['enabled'] = False
        history = self.root / 'runtime/inputs.json'
        history.parent.mkdir()
        history.write_text(json.dumps(dict(data_volume_uuid='stale', inputs={})))
        cli.cmd_release(self.ctx)
        self.assertNotIn('runtime', json.loads(self.manifest.read_text()))

    def test_runtime_bound_to_payload(self):
        trust = self.root / 'trust'
        trust.write_bytes(b'cache')
        self.args.trust_cache = str(trust)
        report = self.root / 'runtime/inputs.json'
        report.parent.mkdir()
        inputs = {'trust_cache': {'path': str(trust), 'sha256': sha256_file(trust)}}

        def prepare(ctx, **kwargs):
            ctx._runtime_prepared = True
            report.write_text(json.dumps(dict(data_volume_uuid='current', inputs=inputs)))

        self.stub(cli.runtime, 'prepare', side_effect=prepare)
        cli.cmd_release(self.ctx)
        record = json.loads(self.manifest.read_text())
        self.assertEqual(record['runtime']['data_volume_uuid'], 'current')
        self.assertEqual(record['runtime']['inputs']['trust_cache'], sha256_file(trust))

    def test_rebound_modules(self):
        self.ctx.modules = self.modules
        self.stub(cli.firmware, 'build', side_effect=lambda *_: setattr(self.ctx, 'modules', {}))
        self.rejected(copies=1)

    def test_legacy(self):
        self.ctx.schema_version = 1
        self.series = []
        self.ctx.board['payload'].update(adt={'tool': 'adt'}, dram_size=1024)
        self.stub(payload, 'run', side_effect=lambda cmd, **kw: cmd[3].write_bytes(b'adt'))
        self.success()


if __name__ == '__main__':
    unittest.main()
