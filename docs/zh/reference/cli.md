# 命令行

```
./unixnu <command> [options]
```

选项写在命令之后。驱动从 `-D`、`UNIXNU_DEVICE`、本地构建文件或 `out/state.json` 读取设备仓库。

`kernel`、`package`、`firmware`、`payload`、`prelink`、`runtime` 和 `userdata` 是 `build <step>` 的快捷命令。在 [unixnu.local.toml](/zh/reference/configuration#local-build-inputs) 保存路径和启动参数后，可运行 `./unixnu kernel`、`./unixnu firmware`、`./unixnu payload` 和 `./unixnu bootimg`。`--config FILE` 选择其他本地构建文件，`status --json` 的 `build_config` 字段显示其路径。

## 命令

### defconfig

```
unixnu defconfig [NAME]
```

列出设备仓库的 `configs/*_defconfig`。指定名称时复制到 `out/<device>/<os_profile>/<config>/.config` 并解析。

### fetch

```
unixnu fetch [NAME...] [--update]
```

更新本仓库和设备仓库的模块子模块，然后拉取 git 源码。指定名称时只拉取这些源码。`--update` 解析 ref 时忽略已有锁记录，格式 2 中显式指定的 source commit 优先。commit 写入设备仓库的 `unixnu.lock`。

### tree

```
unixnu tree
```

解析模块、拉取步骤需要的参考源码，并组装 `out/<device>/<os_profile>/<config>/tree`。

### ipsw

```
unixnu ipsw info
unixnu ipsw fetch [COMPONENT...]
```

`info` 打印产品、build、device class 和 manifest 中每个组件的大小与路径。`fetch` 提取指定组件，未指定时使用 `[ipsw] fetch` 列表。

### build

```
unixnu build [all] [userdata] [runtime] [kernel] [prelink] [package] [payload] [firmware]
```

省略步骤或指定 `all` 会选择 kernel、package、payload 和 firmware。需要可选步骤时逐项列出，不加 `all`。选中 `userdata` 时先执行它。`runtime` 或 `payload` 会在编译内核前准备运行时输入。kernel 包含预链接，之后依次执行 package、payload 和 firmware。按[构建指南](/zh/building)分步执行可检查各项产物。

`build prelink` 只重做预链接。

`build kernel` 按顺序准备补丁，生成编译记录，并在链接前执行所选组件的构建步骤和 `[kernel] archives` 命令。`component:<ID>` 指定组件构建步骤的位置。

`build userdata --dry-run` 检查 IPSW 和分区大小。

### bootimg

```
unixnu bootimg [--fd FILE] [--dtb FILE] [--ramdisk FILE|none] [-o FILE]
```

即使已用 `--fd` 指定固件卷，`bootimg` 仍需通过 `--uefi` 或 `UNIXNU_UEFI` 等方式指定 Mu-Silicium 仓库。默认使用固件构建产物，存在 payload 镜像时将其用作 ramdisk。可用 `--ramdisk none` 指定空 ramdisk。

### vendor_boot

```
unixnu vendor_boot --stock FILE [--ramdisk FILE|none] [--ramdisk-addr ADDR] [--verify-against] [-o FILE]
```

替换原厂 `vendor_boot` v4 镜像中的 ramdisk，保留设备树、ramdisk 表、bootconfig 和 vbmeta，并调整 AVB footer 的位置。原窗口不足时用 `--ramdisk-addr` 指定新地址。`--verify-against` 会先用原厂 ramdisk 重打包，逐字节核对原镜像。默认输出为 `--stock` 同目录下的 `vendor_boot.img`。

### status

显示设备、输出路径、配置层、组件范围、源码版本、本地覆盖和补丁顺序。`--json` 输出最终配置，字段包括 `profiles`、`board`、`components`、`modules` 和 `patch_order`。状态读取缓存或本地 SoC 源码；缺少源码时先运行 `fetch`。

```
unixnu status [--json]
```

### clean

```
unixnu clean
```

删除板级输出下的 `tree`、`logs`、`kernel`、`package`、`boot` 和 `edk2-conf`，保留已拉取源码。

### release

```
unixnu release [--os VERSION] [--no-deps] [--check]
```

为设备依次运行固定步骤 `deps`、`preflight`、`patches`、`build`、`pack` 和 `verify`，然后写出 `package.manifest.json`。设备仓库的 `scripts/package.sh` 调用它。见[设备打包脚本](/zh/porting/packaging)。

## 选项

| 选项 | 含义 |
| --- | --- |
| `-D DIR`、`--device DIR` | 设备仓库 |
| `--os VERSION` | `17`、`26`、`27` 选择 iPadOS，`macos-27` 选择 macOS。也可指定核心 `profiles/os/` 或设备 `os-profiles/` 下的完整配置名。 输出目录随配置变化。 |
| `--out DIR` | 输出根 |
| `-j N`、`--jobs N` | 并行任务 |
| `--local DIR` | 与本仓库布局相同的本地树 |
| `--local-drivers DIR` | 本地 drivers 目录 |
| `--local-kits DIR` | 本地 kits 目录 |
| `--local-patches DIR` | 本地 patches 目录 |
| `--local-scripts DIR` | 本地 scripts 目录 |
| `--local-package DIR` | 本地 package 目录 |
| `--local-module [KIND:]NAME=PATH` | 单个本地模块，可重复 |
| `--uefi DIR` | Mu-Silicium 仓库 |
| `--edk2 DIR` | Mu_Basecore 仓库 |
| `--clang-bin DIR` | EDK II 使用的 clang、lld-link、llvm-lib 和 llvm-rc 所在目录 |
| `--kernel-sdk DIR` | 内核和预链接使用的导出 iPhoneOS SDK |
| `--kernel-tools DIR` | 内核和预链接使用的导出工具链 bin 目录 |
| `--kernelcache FILE` | 原始解压 kernelcache |
| `--skip-prelink` | 将原生内核写入 `kernel.macho`，跳过 kernelcache kext 合并 |
| `--skip-preflight` | 跳过板级预检 |
| `--kernel FILE` | 负载使用的预链接内核 |
| `--kernel-arg NAME[=VALUE]` | 额外内核参数；与 `[payload] kernel_args` 同名时替换，可重复 |
| `--boot-menu-theme THEME` | 写入 `EFI/UniXNU/unixnu.toml` `[ui]` 段的启动菜单主题：`default` 或 `oc-like`（`UNIXNU_BOOT_MENU_THEME`） |
| `--trust-cache FILE` | trust cache 包 |
| `--owner-trust-cache FILE` | owner 签名的包，包含原始缓存和额外模块。替换 `--trust-cache`，并跳过板级允许列表 |
| `--skip-setup` | 在 Data 种子副本中标记 Setup 完成 |
| `--data-ramdisk FILE` | Data ramdisk 种子 |
| `--init-data` | 在包含内核构建和运行时准备的首次安装中创建并保留 Data 种子，与 `--data-ramdisk` 互斥 |
| `--gpu-addon FILE` | 指定 GPU 附加包。复用已有运行时输入时配合对应的 `--owner-trust-cache` |
| `--gpu-backend native\|m2v` | 构建运行时附加包时选择 NativeMetal 或旧版 AdrenoMetal 后端 |
| `--unique-chip-id HEX` | ADT 平台种子 |
| `--ipsw PATH_OR_URL` | 目标 IPSW |
| `--dry-run` | userdata 试运行 |
| `--object NAME=FILE[:OFFSET]` | 为 userdata 添加数据对象，可指定文件起始字节偏移，可重复使用 |
| `--target DEBUG\|RELEASE` | EDK II 目标 |
| `--fd FILE` | bootimg 的固件卷 |
| `--dtb FILE` | bootimg 的编译设备树 |
| `--ramdisk FILE\|none` | bootimg 的 ramdisk |
| `-o FILE`、`--output FILE` | 启动镜像输出 |
| `--stock FILE` | vendor_boot 使用的原厂镜像 |
| `--ramdisk-addr ADDR` | vendor_boot 的 ramdisk 装载地址 |
| `--verify-against` | 用原厂 ramdisk 重新打包并要求逐字节一致 |

## 环境变量

| 变量 | 等价选项 |
| --- | --- |
| `UNIXNU_DEVICE` | `-D` |
| `UNIXNU_OUT` | `--out` |
| `UNIXNU_UEFI` | `--uefi` |
| `UNIXNU_EDK2` | `--edk2` |
| `CLANG_BIN` | `--clang-bin` |
| `UNIXNU_KERNEL_SDK` | `--kernel-sdk` |
| `UNIXNU_KERNEL_TOOLS` | `--kernel-tools` |
| `UNIXNU_GPU_BACKEND` | `--gpu-backend` |
| `UNIXNU_BOOT_MENU_THEME` | `--boot-menu-theme` |
| `UNIXNU_KERNELCACHE` | `--kernelcache` |
| `UNIXNU_DTB` | `--dtb` |
| `UNIXNU_IPSW` | `--ipsw` |
| `UNIXNU_UNIQUE_CHIP_ID` | `--unique-chip-id` |
| `JOBS` | `-j` |

## 退出行为

| 条件 | 结果 |
| --- | --- |
| 缺少设备仓库 | 提示 `-D` |
| 内核构建缺少配置 | 提示先运行 `defconfig` |
| 固件缺少 Mu-Silicium 仓库 | 拉取前报错 |
| IPSW 身份不匹配 | 报错并给出期望和实际镜像 |
| sha256 不匹配 | 报错并给出成员名 |
| 固件卷大小不匹配 | 报错并给出大小 |
| 负载超过 `size_mib` | 报错并给出需要提高的大小 |
| 内核参数非法 | 报错并给出参数 |
| 内核命令行超过 1000 字节 | 报错并给出长度和上限 |
| 缺少平台种子 | 提示 `--unique-chip-id` |
| 示例设备仓库 | `build` 或 `bootimg` 前报错 |

## 下一步

- [设备配置](/zh/reference/configuration)
- [输出布局](/zh/reference/output-layout)
- [故障排查](/zh/reference/troubleshooting)
