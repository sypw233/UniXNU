# Device packaging script

**Mandatory for every device repository.** A device repository carries
`scripts/package.sh`, which produces the boot image and the payload of the
device from a clean checkout in one command. Keep board-specific values
in `board.toml`.

## Rules

1. **One command.** `scripts/package.sh` runs the fixed steps below and writes
   the outputs and a manifest. It stops at the first failing step and names it.
2. **Configuration comes from TOML.** Keep device names, paths, sizes and
   kernel arguments in `board.toml` and the profiles and feeds it selects.
   The wrapper resolves OS aliases and default page sizes.
3. **Use the canonical script.** Copy `templates/package.sh` from UniXNU. It reads
   `[package] unixnu`, `[board] os_profile` and `[arch] page_size` and checks
   the defconfig settings when selecting a 4 KiB variant. The copy in
   `examples/device/` also supplies a default platform seed and can run
   `extract-files.py` without a vendor directory.
4. **The build target is a parameter.** One branch serves every OS profile.
   `--os 17|26|27|macos-27|PROFILE` selects the profile for the run. The values that differ
   per profile sit in `board.toml` under `[os_overrides."<profile>"]`; there is no
   branch and no second copy of a driver, patch or optimization per target.
5. **Sources are pinned.** `deps` fetches only the revisions that `feeds.toml`,
   `.gitmodules` and `unixnu.lock` name.

## Steps

`unixnu release` runs these steps in order and prints a `step <name>` line before each.

| Step | Does | Reads |
| --- | --- | --- |
| `deps` | Fetches the module submodules and git sources, writes `unixnu.lock`, extracts the IPSW members the board lists | `feeds.toml`, `.gitmodules`, `[ipsw]` |
| `preflight` | Selects the defconfig of the OS profile and writes the configuration | `[package.defconfig]`, `[kernel]` |
| `patches` | Resolves and lists the patch series in application order | `[kernel] patch_series` |
| `build` | Builds kernel, package, payload and firmware in dependency order | `[components]`, `[kernel]`, `[firmware]`, `[payload]` |
| `pack` | Packs the boot image from the firmware volume, the device tree and the payload | `[bootimg]`, `[device_tree]` |
| `verify` | Writes the manifest and checks the outputs against it | the outputs |

## Interface

```sh
scripts/package.sh [--os 17|26|27|macos-27|PROFILE] [--no-deps] [--check] [unixnu options]
```

| Option | Meaning |
| --- | --- |
| `--os` | Defaults to `[board] os_profile`. The wrapper also accepts `macos` for `macos-27` |
| `--page-size` | CPU pages. iPadOS 17 and 26 require `4k`. iPadOS 27 and macOS 27 default to `16k`. Other profiles use `[arch] page_size`. Switching a 16 KiB default to `4k` requires a matching `*_4k_defconfig` |
| `--gpu-backend` | `native` (wrapper default) or `m2v` for runtime GPU addon builds |
| `--dry-run` | Print the resolved paths and release command without invoking the build driver |
| `--no-deps` | Skips the `deps` step, for a machine whose sources are fetched and pinned |
| `--check` | Runs `deps`, `preflight` and `patches`, prints the patch list and stops before any build |

The wrapper passes release options such as `--uefi`, `--kernelcache`, `--out` and `-j` to `unixnu release`. Local settings can also come from `unixnu.local.toml`. For the boot image DTB, set `[bootimg] dtb` or `UNIXNU_DTB`. The `--dtb` option belongs to `unixnu bootimg`.
The platform seed (`--unique-chip-id HEX` or `UNIXNU_UNIQUE_CHIP_ID`) and the firmware checkout (`--uefi DIR` or `UNIXNU_UEFI`) are not stored in any repository; the firmware step passes `UNIXNU_UEFI` to the board's preflight scripts.

## On GitHub

The workflow in `examples/device/.github/workflows/package.yml` runs on macOS.
Replace `REPLACE/uefi-example` and the example output paths for your device.
The workflow checks out UniXNU, NativeMetal and the device UEFI beside the
device repository, installs the host tools and runs `scripts/package.sh`
with `--skip-extract`. Configure the board's firmware inputs and extraction
step before relying on a vendor archive.

1. Fork the device repository. The example workflow uses the `unique_chip_id`
   input, then the `UNIXNU_UNIQUE_CHIP_ID` secret, then the public fallback
   `00000001`. For local builds with `templates/package.sh`, provide a seed
   when `[payload.adt] unique_chip_id = "required"`.
2. Actions, package, Run workflow, and pick the OS profile.
3. Download the artifacts, then delete the run (`gh run delete`). The artifacts
   are boot images of one device and are not kept.

## board.toml keys

```toml
[package]
unixnu = "../UniXNU"

[package.defconfig]
"ipados-27.0.1-24A446" = "<device>_ipados27_defconfig"
"macos-27.3-26C5035r" = "<device>_macos_defconfig"

[os_overrides."ipados-17.7.11-21H461"]
remove = ["payload.runtime.appsync"]

[os_overrides."ipados-17.7.11-21H461".kernel]
defconfig = "<device>_ipados17_defconfig"
```

| Key | Meaning |
| --- | --- |
| `[package] unixnu` | Path of the UniXNU checkout, relative to the device repository |
| `[package.defconfig]` | Defconfig for each OS profile; `release` uses it |
| `[package] boot_partition_bytes` | Optional. `verify` refuses a larger `boot.img` |
| `[bootimg] dtb` | Device tree of the boot image, relative to the build tree. A firmware preflight script builds it |
| `[os_overrides."<profile>"]` | Tables merged over the board for that profile only |
| `remove` in an override | Dotted keys the board sets for other profiles and this one does not |

## Outputs

All paths are under `out/<device>/<os_profile>/<config>/`. The manifest records the size and
SHA-256 of each file, the resolved revision of every module, the patch order and the length
of the kernel command line.

| Output | Contents |
| --- | --- |
| `boot/boot.img` | Android boot image: shim, firmware volume, device tree, payload ramdisk |
| `payload/payload.img` | The FAT payload volume the boot image carries |
| `kernel/kernel.macho` | The prelinked kernel the payload boots |
| `package.manifest.json` | The manifest |

## Verification

`verify` fails when an output is missing or differs from the manifest, when the kernel
command line exceeds 1000 bytes, or when `boot.img` exceeds `boot_partition_bytes`.
Booting the artifacts is a separate step with its own record.

## Adoption

1. Copy `templates/package.sh` to `scripts/package.sh` in the device repository.
2. Add `[package]` and `[package.defconfig]` to `board.toml`, and `[os_overrides]` for each other profile.
3. Run `scripts/package.sh --check --os <profile>` for every profile and fix what it reports.
4. Record the run in the `packaging` area of `porting.toml`.

[Build and boot](/building), [Device repository](/porting/device-repository)

## Runtime inputs for iOS 27 and macOS 27.3 {#runtime-inputs-for-ios-27}

The payload's `runtime` table enables preparation before kernel compilation.
Apple static/System/App trust modules come from the selected IPSW unchanged.
[NativeMetal](/drivers/native-metal) (the mainline direct AIR -> NIR -> IR3 + PM4 Metal frontend)
and the board audio/wireless runtimes are built from source; their CDHashes are
appended as a separate owner trust module.

Match the code-signing page size to the board's [page table configuration](/porting/page-tables):
16 KiB CPU + 4 KiB GPU hybrid builds (`CONFIG_XNU_ARM64_16K_PAGES=y`, default on `sheng`)
sign userspace addons and plugins with 16 KiB CodeDirectory pages directly; 4 KiB CPU builds
(`CONFIG_XNU_ARM64_16K_PAGES=n`, `CONFIG_XNU_NATIVE_CS_HASH_CACHE=y`) derive 4 KiB page digests
at kernel load time from standard 16 KiB CodeDirectories.

The deprecated legacy `AdrenoMetal` (`metal2vulkan` + Turnip) plugin build path is retained only
for legacy installations and is not recommended for new ports.

Wallpaper overlays come from the read-only OS image. The official Xiaomi fastboot archive still supplies the
firmware inputs through the board preflight scripts.

An existing installation must reuse its original `data.dbr` with
`--data-ramdisk FILE`. GPU and audio updates travel in the addon and do not edit
that seed. The runtime step checks its APFS volume UUID against the generated
kernel configuration and records the input SHA-256 values in the package manifest.
A payload-only build refuses a different Data UUID and asks for a kernel rebuild.

The kernel addon writer sets the replacement file size and mode explicitly.
Shorter updates remove old tails; identical files skip writes.
`python3 scripts/check-addon-writer.py` checks this path with simulated VFS
operations and ASan/UBSan.

For a **first installation**, `scripts/package.sh --os 27 --init-data` creates an
APFS seed from the IPSW's initial `private/var`, uses the board's `data_gib` and
Setup preferences, and binds the new UUID into the kernel configuration. This
writes host build files only; it does not erase or flash a device. Keep the seed
at `out/<device>/<os_profile>/<config>/runtime/data.dbr` for every later
build of that installation. Its content identity, not just its UUID, identifies
the persistent Data store. Regenerating it cannot preserve an older installation.

The example Actions workflow for iPadOS 27 and macOS restores a cached
seed or accepts the original seed over HTTPS with its SHA-256. Its `init_data`
input defaults to `true`. For an existing installation, disable it so a cache
miss without an original seed stops the build. Save the separate one-day
seed artifact. Firmware archives do not contain your original seed.

With `target = "macos27"` and `data_seed_tool` configured, `--init-data` can
run the seed tool as root or via noninteractive `sudo` during a kernel build
that prepares runtime inputs. Otherwise, follow the printed command in the
[macOS profile guide](/porting/macos#data-seed).

`--gpu-addon FILE` and its matching `--owner-trust-cache FILE` remain available
for reproducing an existing image. Omit both to compile the addon and generate
its trust bundle. These generated binaries and installation seeds are not Git
inputs.

For the 24A446 fileset, `regression_policy` bounds the unresolved references by
original kernel address and importing component. New gaps fail packaging even
with `--allow-missing`; this check does not qualify the remaining experimental
paths or replace a device boot test.

Kernel updates retain the selected profile's signed root headers and public anchor. `scripts/import-root-policies.py BOOT.img --policies PROFILE_POLICY_DIRECTORY` authenticates and imports them from a verified boot image. The sheng macOS lab uses these inputs when `root_storage=false`. A replacement kernel travels with its matching `kernel.macho.vroot` policy bundle.
