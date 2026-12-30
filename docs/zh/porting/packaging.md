# 设备打包脚本

**每个设备仓库必须遵守。** 设备仓库带有 `scripts/package.sh`，用一条命令从干净检出产出该设备的启动镜像和 payload。
板级参数写入 `board.toml`。

## 规则

1. **一条命令。** `scripts/package.sh` 按下列固定步骤运行，写出产物和清单。第一个失败的步骤会终止运行并指出步骤名。
2. **配置来自 TOML。** 设备名、路径、尺寸和内核参数写入 `board.toml` 及其选择的配置和 feeds。脚本根据所选的 OS 配置解析版本别名和默认页大小。
3. **使用统一脚本。** 从 UniXNU 复制 `templates/package.sh`。脚本读取 `[package] unixnu`、`[board] os_profile` 和 `[arch] page_size`，选择 4 KiB 变体时还会检查 defconfig 设置。`examples/device/` 内的副本另有默认平台种子，未指定厂商目录时也能调用 `extract-files.py`。
4. **构建目标是参数。** 单一分支服务所有 OS 配置。`--os 17|26|27|macos-27|PROFILE` 为本次运行选择配置。随配置不同的取值写在 `board.toml` 的 `[os_overrides."<profile>"]` 下；不按目标建分支，也不为第二个目标另存驱动、补丁或优化。
5. **源码已固定。** `deps` 只获取 `feeds.toml`、`.gitmodules` 和 `unixnu.lock` 指定的版本。

## 步骤

`unixnu release` 按顺序运行下列步骤，每步之前打印一行 `step <名称>`。

| 步骤 | 作用 | 读取 |
| --- | --- | --- |
| `deps` | 获取模块子模块和 git 源，写 `unixnu.lock`，解出板级列出的 IPSW 成员 | `feeds.toml`、`.gitmodules`、`[ipsw]` |
| `preflight` | 选择该 OS 配置的 defconfig 并写出配置 | `[package.defconfig]`、`[kernel]` |
| `patches` | 解析并按应用顺序列出补丁系列 | `[kernel] patch_series` |
| `build` | 按依赖顺序构建内核、package、payload 和固件 | `[components]`、`[kernel]`、`[firmware]`、`[payload]` |
| `pack` | 由固件卷、设备树和 payload 打包启动镜像 | `[bootimg]`、`[device_tree]` |
| `verify` | 写清单并按清单检查产物 | 产物 |

## 接口

```sh
scripts/package.sh [--os 17|26|27|macos-27|PROFILE] [--no-deps] [--check] [unixnu 选项]
```

| 选项 | 含义 |
| --- | --- |
| `--os` | 默认取 `[board] os_profile`，脚本也接受 `macos` 作为 `macos-27` 的别名 |
| `--page-size` | CPU 页大小。iPadOS 17 和 26 要求 `4k`，iPadOS 27 和 macOS 27 默认 `16k`，其他配置取 `[arch] page_size`。把默认 16 KiB 改为 `4k` 时需提供对应的 `*_4k_defconfig` |
| `--gpu-backend` | 构建运行时 GPU 附加包时选择 `native`（脚本默认）或 `m2v` |
| `--dry-run` | 仅显示解析后的路径和 release 命令，不调用构建工具 |
| `--no-deps` | 跳过 `deps`，用于源码已获取并固定的本机 |
| `--check` | 运行 `deps`、`preflight` 和 `patches`，打印补丁列表后在任何构建之前停止 |

脚本把 `--uefi`、`--kernelcache`、`--out`、`-j` 等选项传给 `unixnu release`。本地设置也可来自 `unixnu.local.toml`。打包用的 DTB 通过 `[bootimg] dtb` 或 `UNIXNU_DTB` 指定。`--dtb` 是 `unixnu bootimg` 的选项。
平台种子（`--unique-chip-id HEX` 或 `UNIXNU_UNIQUE_CHIP_ID`）和固件检出（`--uefi DIR` 或 `UNIXNU_UEFI`）不保存在任何仓库中；固件步骤把 `UNIXNU_UEFI` 传给板级的 preflight 脚本。

## 在 GitHub 上

`examples/device/.github/workflows/package.yml` 在 macOS 上运行。移植时先替换
`REPLACE/uefi-example` 和示例输出路径。该工作流在设备仓库旁检出 UniXNU、
NativeMetal 和设备 UEFI，安装主机工具，并以 `--skip-extract` 运行
`scripts/package.sh`。需要厂商归档时先配置固件输入和提取步骤。

1. fork 设备仓库。示例工作流优先读取 `unique_chip_id` 输入，其次读取
   `UNIXNU_UNIQUE_CHIP_ID` secret，最后使用公开默认值 `00000001`。
   本地使用 `templates/package.sh` 时，若 `[payload.adt] unique_chip_id = "required"`，需自行提供平台种子。
2. 在 Actions 的 package 中 Run workflow，选择 OS 配置。
3. 下载产物后删除该运行（`gh run delete`）。产物是一台设备的启动镜像，
   不保留。

## board.toml 键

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

| 键 | 含义 |
| --- | --- |
| `[package] unixnu` | UniXNU 检出相对设备仓库的路径 |
| `[package.defconfig]` | 各 OS 配置的 defconfig，`release` 使用 |
| `[package] boot_partition_bytes` | 可选。`verify` 拒绝更大的 `boot.img` |
| `[bootimg] dtb` | 启动镜像的设备树，相对构建树。由固件 preflight 脚本生成 |
| `[os_overrides."<profile>"]` | 仅对该配置合并到板级之上的表 |
| 覆盖中的 `remove` | 板级为其他配置设置、而本配置没有的点分键 |

## 产物

路径都在 `out/<device>/<os_profile>/<config>/` 下。清单记录每个文件的尺寸和 SHA-256、每个模块解析后的版本、补丁顺序和内核命令行长度。

| 产物 | 内容 |
| --- | --- |
| `boot/boot.img` | Android 启动镜像：shim、固件卷、设备树、payload ramdisk |
| `payload/payload.img` | 启动镜像携带的 FAT payload 卷 |
| `kernel/kernel.macho` | payload 启动的预链接内核 |
| `package.manifest.json` | 清单 |

## 验证

产物缺失或与清单不符、内核命令行超过 1000 字节、`boot.img` 超过 `boot_partition_bytes`，`verify` 都会失败。启动这些产物是另一步，另行记录。

## 采用

1. 把 `templates/package.sh` 复制为设备仓库的 `scripts/package.sh`。
2. 在 `board.toml` 加 `[package]` 和 `[package.defconfig]`，为其他配置加 `[os_overrides]`。
3. 对每个配置运行 `scripts/package.sh --check --os <profile>`，修正报告的问题。
4. 把运行记录到 `porting.toml` 的 `packaging` 区域。

[构建与启动](/zh/building)、[设备仓库](/zh/porting/device-repository)

## iOS 27 运行输入

`payload.runtime` 在编译内核前准备运行输入。Apple 静态、System 和 App 信任模块从所选
IPSW 原样提取；主线 [NativeMetal](/zh/drivers/native-metal)（取代已废弃的旧版 `AdrenoMetal`/Turnip）和设备音频/无线运行时从源码编译，其 CDHash 按目标 [页表配置](/zh/porting/page-tables)（16 KiB 默认或 4 KiB 可选）写入
单独的 owner 信任模块。壁纸覆盖文件从只读 OS 镜像生成。小米官方 fastboot 固件
继续由设备 preflight 脚本下载、校验和提取。

保留现有安装的数据时，必须通过 `--data-ramdisk FILE` 复用原来的 `data.dbr`。
GPU 和音频更新放在 addon 中，不修改 seed。构建会检查 APFS 卷 UUID，将它绑定到
本次生成的内核配置，并把输入 SHA-256 写入打包清单。只打包 payload 时，若 UUID
与内核配置不同则报错，要求重新编译内核。

内核插件写入器显式设置替换后的文件长度与权限，较短的更新会截掉旧尾巴，内容
相同的文件跳过写入。`python3 scripts/check-addon-writer.py` 使用 VFS 模拟及
ASan/UBSan 检查该路径。

**首次安装**可用 `scripts/package.sh --os 27 --init-data`，从 IPSW 的初始
`private/var` 生成 APFS seed，采用设备配置的 `data_gib` 和 Setup 偏好，并把新
UUID 写入内核配置。该命令只写本机构建文件，不擦除或刷写设备。此后应一直保留
`out/<device>/<os_profile>/<config>/runtime/data.dbr`。
持久化 Data 绑定的是 seed 的内容身份，仅保留 UUID 或从同一 IPSW 重做都不能替代原文件。

示例 Actions 工作流在 iPadOS 27 和 macOS 下恢复缓存种子，也接受原种子的 HTTPS 地址和 SHA-256。
`init_data` 默认开启。复用已有安装时关闭此项，这样缺少缓存和原种子时构建会停止。
工作流单独保留一天的种子备份，请长期保存原件。固件包不包含这份种子。

设置 `target = "macos27"` 和 `data_seed_tool` 后，在同时准备运行时输入和编译内核的构建中，
`--init-data` 可以 root 身份或通过免交互的 `sudo` 运行种子工具。
手动生成时按构建输出的命令操作，见 [macOS 配置](/zh/porting/macos#data-seed)。

要复现已有镜像，可同时指定 `--gpu-addon FILE` 和配套的
`--owner-trust-cache FILE`；省略二者则从源码构建。生成的二进制和 seed 不提交 Git。

24A446 的 `regression_policy` 按原内核地址和导入组件限制未解析引用；即使启用
`--allow-missing`，新增缺口也会使打包失败。这不代表剩余实验路径已验证，仍需上机启动测试。

内核更新复用选定 profile 的签名根策略头和公钥。`scripts/import-root-policies.py BOOT.img --policies PROFILE_POLICY_DIRECTORY` 从已验证的启动镜像认证并导入这些输入。sheng macOS lab 在 `root_storage=false` 时复用它们。替换内核时同时替换配套的 `kernel.macho.vroot` 策略包。
