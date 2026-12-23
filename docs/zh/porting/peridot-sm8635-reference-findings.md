# peridot SM8635 与同型号参考项目改动清单

本文整理同 SoC（SM8635 / 骁龙 8s Gen 3）、同型号（peridot）和同 GPU/cliffs 家族公开项目中对当前 peridot iOS 27.0.1（24A446）适配有用的改动。资料来自 2026-12-23 的 GitHub 公开仓库，并与本分支当前源码做了只读对照。

公开项目的结果主要来自各自 README、交接文档和提交记录，本文没有在 peridot 上独立复现。部分项目的 `porting.toml` 落后于最新 handoff，文中会分别注明。所有建议都保持本项目约束：只用临时 `fastboot boot`，保留 Android 核心分区和可恢复启动链，不绕过安全校验，不伪造成功状态。

## 结论与优先级

| 优先级 | 改动 | 来源 | 对 peridot 的价值 |
| --- | --- | --- | --- |
| P0 | 补 `security.mac.lockdown_mode_state_public` 只读 sysctl | `yehua123-oos/UniXNU-muyu-format2` 提交 `c5e1cc1ee7` | 对应 peridot 当前约 101 秒 `launchd` SIGABRT；本地已在 2026-12-23 01:20 左右加入 `darwin26-lockdown-mode-public.patch`，需要构建和真机确认 |
| P0 | 转换 Darwin 26 `_posix_spawnattr` 布局 | `muyu-darwin26-spawn-attributes.patch` | 不修复会把 Darwin 26 的 `psa_crash_count` 误读成 `psa_kqworkloop_soft_limit`，导致 `backboardd`、`SpringBoard` 在首次提交画面之前因 kqworkloop 资源超限被杀 |
| P0/P1 | 导出 `unixnu_kernel_stack_shift` 并核对 AMFI 栈检查槽位 | `muyu-kernel-stack-shift.patch` | 4 KiB 内核上 AMFI CoreEntitlements 的栈边界检查可能误判越界；D17AP fixture 当前把相关槽位绑定到 `_PAGE_SHIFT_CONST`，需要核对 |
| P0/P1 | 对齐 Adreno 735 + NativeMetal V2 + GopFramebuffer 工作栈 | `Echo76945/unixnu-for-muyu`、`Allenwdk/UniXNU-uke`、`Allenwdk/NativeMetal` | 同 SoC 的 muyu 已用这套栈到达 iPadOS 27.0.1 桌面；peridot 本地 `board.toml` 目前没有选 Adreno 组件，也仍是 `offline-*` 诊断参数 |
| P1 | GPU addon 可见性、launchd 缓存信任、着色器缓存 bindfs | `yehua123-oos/UniXNU-muyu-format2` 的 `patches/xnu` | 解决 addon 未到达设备、旧 launchd 缓存 cdhash 不在信任束、Metal 着色器缓存目录不被 Sandbox 信任等桌面阶段问题 |
| P1 | Data seed / 写入窗口机制 | `Echo76945/unixnu-for-muyu` | 可复用 Data 可写思路，但不能照搬其 `userdata` 根卷策略 |
| P1/P2 | peridot 专用显示、触摸、按钮、GPU GMU/SMMU、热管理、Wi-Fi、音频驱动 | `slayedkaito/xnu-kernel-peridot-amiaxf`、`Olegu621/xlamiOS-xnu-kernel` | 提供 peridot 自身的寄存器、引脚、时序和驱动参考；这些项目是 iOS 16.x 线，需要适配到 xnu-12377/24A446 |
| P2 | SM8635 Linux/Android 硬件资料 | `zeroHYH/muyu-mainline`、`LineageOS/android_kernel_xiaomi_sm8635`、`OnePlusOSS/android_kernel_oneplus_sm8635` | 用于核对时钟、供电、显示、触摸、Wi-Fi、热管理的寄存器与设备树 |

## 1. Darwin 26 用户态兼容补丁

### 1.1 lockdown public sysctl

`yehua123-oos/UniXNU-muyu-format2` 的提交 `c5e1cc1ee7` 定位了 `launchd` 的 PID 1 SIGABRT：

1. `launchd` 在 `spawn-begin` 路径调用 `_os_lockdown_mode_enabled`。
2. Darwin 26 的 `libsystem_darwin` 查询 `sysctlbyname("security.mac.lockdown_mode_state_public")`。
3. xnu-12377 只注册了私有名字 `security.mac.lockdown_mode_state`，public 查询返回 `ENOENT`。
4. `libsystem_darwin` 把该错误交给 `os_crash()`，最终走 `__pthread_kill(SIGABRT)`。

这与本地 peridot 之前的持久日志一致：`launchd` 启动任务走到 `init-exclavekit` 附近后约 101 秒收到 SIGABRT，PC 位于 syscall 桩，LR 位于 `libsystem_pthread` 的 abort 路径。muyu 修复后 PID 1 不再退出，16 个守护进程持续运行到 180 秒以上。

修复内容是在 `bsd/kern/lockdown_mode.c` 注册只读 public sysctl，返回现有的 `get_lockdown_mode_state()`：

```c
static int
sysctl_lockdown_mode_state_public SYSCTL_HANDLER_ARGS
{
#pragma unused(oidp, arg1, arg2)
	int state = get_lockdown_mode_state();
	return SYSCTL_OUT(req, &state, sizeof(state));
}

SYSCTL_PROC(_security_mac, OID_AUTO, lockdown_mode_state_public,
    CTLTYPE_INT | CTLFLAG_RD | CTLFLAG_LOCKED, 0, 0,
    sysctl_lockdown_mode_state_public, "I", "Lockdown Mode state");
```

该查询只暴露同一份只读状态，不改变 AMFI、Image4、Sandbox 或其他安全校验。

本地状态：`patches/xnu-12377/darwin26-lockdown-mode-public.patch` 已存在，并在 2026-12-23 01:20 左右加入 `profiles/os/ios-27.0.1-24A446/patches/xnu/series`。下一步需要确认本轮构建实际包含该补丁，并在持久日志中确认 public 查询不再返回 `ENOENT`、PID 1 不再在 101 秒附近退出。

参考文件：

- `yehua123-oos/UniXNU-muyu-format2` 提交 `c5e1cc1ee7`：<https://github.com/yehua123-oos/UniXNU-muyu-format2/commit/c5e1cc1ee7>
- `yehua123-oos/UniXNU-muyu-format2` 的 `patches/xnu/muyu-lockdown-sysctl-probe.patch`：在 lockdown 修复之外增加内核侧只读探针日志，便于在 `load_init_program` 前确认 public/private 查询结果。

### 1.2 Darwin 26 `_posix_spawnattr` 布局转换

`yehua123-oos/UniXNU-muyu-format2` 的 `patches/xnu/muyu-darwin26-spawn-attributes.patch` 记录了另一个直接阻断桌面启动的问题。

24A446 的 `libsystem` 传入 0x100 字节的 `_posix_spawnattr`。原生 xnu-12377 按自己的 `sizeof(psa_ports)` 读取并解释这段结构，但在 `psa_launch_type` 之后布局发生分叉：Darwin 26 在 `0xac` 把 `psa_sec_flags` 扩成 32 位，在 `0xb0` 增加一个字节，后续字段整体后移 8 字节。结果是原生 `psa_kqworkloop_soft_limit` 所在的 `0xb4` 正好落到 Darwin 26 的 `psa_crash_count` 上。

每个被 `launchd` 拉起的守护进程都会拿到一个从 crash count 误读出来的 kqworkloop 软上限。muyu 的 cycle `s410db` 在 300 秒内记录到 41 个进程共 699 次相关错误，其中 693 次是致命的：

```text
process backboardd[65] caught allocating too many kqworkloops...
process SpringBoard[30] caught allocating too many kqworkloops...
send_resource_violation_with_fatal_port(kqworkloops, ...): error 0x10000004
```

`backboardd` 和 `SpringBoard` 在提交任何显示 swap 之前就被杀死，因此即使打开 `offline-legacy-validate=1`、`offline-legacy-pm=1`、`gop-swap-trace=1`，`validateSwap entered` 仍然是 0。

补丁在 `bsd/kern/kern_exec.c` 中把 Darwin 26 大小的 `_posix_spawnattr` 转换为原生 xnu-12377 布局，并用编译期偏移断言保护字段位置；当属性块不是 Darwin 26 大小时保持原来的 copyin 路径。

本地状态：在 `patches`、`profiles` 和 `scripts` 中没有找到 `spawnattr`、`psa_crash_count` 或 `kqworkloop_soft_limit` 相关转换。该补丁应作为 lockdown 修复之后的下一项 P0 工作。否则 `launchd` 存活后，`SpringBoard`、`backboardd` 仍可能在首次提交画面之前被资源违规终止。

参考文件：`yehua123-oos/UniXNU-muyu-format2` 的 `patches/xnu/muyu-darwin26-spawn-attributes.patch`。

### 1.3 4 KiB 内核的 stack shift 与 AMFI 栈边界检查

`yehua123-oos/UniXNU-muyu-format2` 的 `patches/xnu/muyu-kernel-stack-shift.patch` 处理 4 KiB 内核上的 AMFI/CoreEntitlements 栈检查问题。

Apple 的 16 KiB 页内核假设栈分配按 32 KiB 对齐，而原生 4 KiB 内核上栈从 32 KiB 对齐分配区内的 8 KiB 处开始。AMFI 的 `PAGE_SHIFT_CONST` GOT 槽被 CoreEntitlements DER 迭代器用来做 `sp & ((1 << shift) - 1) < 0x80` 检查，如果仍使用页移位数（12 或 14），合法栈会被误判为越界，表现为 `OSEntitlements copyDictionary failed with 14` 或 AMFI 创建 OSDictionary 失败。

补丁在 `osfmk/kern/stack.c` 导出 `unixnu_kernel_stack_shift`，把整个栈分配（包含保护页）按 2 的幂对齐，并把该值作为 AMFI GOT 槽的绑定目标。

本地核对结果：

- `kits/XnuPrelink/fixtures/fileset-24A446-symbols.json` 已出现 `_unixnu_kernel_stack_shift` 绑定说明。
- `kits/XnuPrelink/fixtures/fileset-d17ap-24A446-symbols.json` 目前把原始地址 `0xfffffff007bc5918` 绑定到 `_PAGE_SHIFT_CONST`，证据文字为 “used to form stack page mask in AMFI at 0xfffffff008ea5fb0”。
- `patches/xnu-12377` 和 `profiles` 中没有找到 `unixnu_kernel_stack_shift` 的定义。

这需要作为高风险项核对：如果 D17AP 内核实际走到该 AMFI 栈检查，当前绑定可能产生误判。若确认需要，移植 `muyu-kernel-stack-shift.patch` 到 peridot 的 xnu-12377 补丁系列，并在 D17AP fixture 中把对应槽位从 `_PAGE_SHIFT_CONST` 改绑到 `_unixnu_kernel_stack_shift`。修改 fixture 前应以 D17AP kernelcache 的实际槽位和符号为准，不能直接套用 muyu 的地址。

### 1.4 其他 Darwin 26 / 4 KiB 兼容改动

| 补丁 | 作用 | 对 peridot 的建议 |
| --- | --- | --- |
| `muyu-user-va-47.patch` | 当 `T0SZ_USER != T0SZ_BOOT` 时，把用户 pmap 设为 47 位 TTBR0（L0 根），并在 `arm_init` 中提前设置 TCR | peridot 当前是 43 位用户 VA（`native-pac-user-43bit.patch`、`peridot-set-tcr-43bit.patch`）。先核对硬件 PA/VA 和 loader 的 43 位约束，不直接替换 |
| `muyu-framebuffer-console.patch` | 没有 UART 时 `serial_exists` 为 false，后续 `kprintf`/`IOLog` 会被丢弃；补丁调用 `switch_to_video_console()` 并初始化 `kPETextScreen` | peridot 已有 `GopFramebuffer` 和持久日志；如果屏幕或内核日志缺失，可对照该补丁检查 console 是否被禁用 |
| `muyu-platform-sleep-hook.patch` | 为 `ArmCpu` 的 weak_import 提供 `arm64_platform_sleep_hook` 默认定义 | 若链接阶段出现该符号未定义，可直接参考 |
| `muyu-objc-no-preopt.patch` | 通过 boot arg `objc-no-preopt=1` 设置 `OBJC_DISABLE_PREOPTIMIZATION=1`，跳过共享缓存 Objective-C 预优化元数据 | 仅作为 ObjC/共享缓存问题的诊断开关，不作为默认配置 |
| `muyu-kernel-stack-shift.patch` | 见 1.3 | 高风险核对项 |

## 2. Adreno 735 与显示栈

### 2.1 muyu 的成功结果

`Echo76945/unixnu-for-muyu` 是小米平板 7 Pro（muyu，SM8635，Adreno 735）的公开进度仓库。README 和 `docs/HANDOFF-2026-12-22.md` 记录，2026-12-22 使用 `cycle-gm171-coherent-noautoreset.img` 临时启动后进入 iPadOS 27.0.1（24A446）激活/设置界面并到达桌面。

| 项目 | 记录值 |
| --- | --- |
| 成功镜像 | `cycle-gm171-coherent-noautoreset.img`，130,985,984 字节，SHA-256 `748bb0510c4b742db9cde54a05f3e455a09718e00e4728da0b8b6a01423b9a3f` |
| 内嵌 Data seed | `EFI/UniXNU/Payloads/scratch-data.img`，1,478,848 字节，SHA-256 `88176027403c5c4f8a5f7bca8ddc81f38550e4908d656d756b2d739855375264` |
| Data 逻辑容量 | 8 GiB（8,589,934,592 字节） |
| 根卷策略 | 直接使用 `userdata`，不设置 `muyu-root-partition` |
| 持久化参数 | `sheng-data-persist=2`，无 `data-reset=1`，无 `sheng-autoreset` |
| GPU 关键参数 | `sheng-gpu-power=9`、`sheng-gpu-metal=2`、`sheng-gpu-addon=1`、`gpu-pool=1`、`sheng-gpu-owned-coherent=1`、`sheng-gpu-preempt=2`、`sheng-gpu-dcvs=1`、`sheng-fb-gpu=1`、`sheng-fb-bgra=1`、`sheng-backlight=1` |

`docs/HANDOFF-2026-12-19.md` 记录，Adreno 735 的 NativeMetal V2 + AIR worker 路径在 300 秒测试中 `NativeAdreno recovery` 为 0，`owned cached coherent=1`，没有 panic，用户确认桌面和应用打开动画恢复。缺少 `sheng-gpu-owned-coherent=1` 的镜像 `cycle-gm169-uke-full.img` 和 `cycle-gm170-preflight.img` 在 300 秒内出现 157–158 次 recovery，桌面保持黑屏。

该仓库的 `porting.toml` 仍较保守：`gpu` 为 `implemented`，`memory` 为 `planned`，`power` 为 `host-verified`，`network` 为 `not-applicable`，`input` 为 `device-verified` 但 evidence 多停留在 21H461/11 月记录。`docs/WIFI-PORT.md` 明确 Wi-Fi 尚未接入，热管理与 DVFS 尚未完成，长时间运行需要人工看护。成功镜像没有上传，只有大小、哈希和本地路径记录。

### 2.2 muyu 使用的组件与引脚

`Echo76945/unixnu-for-muyu/board.toml` 的 `[components] include` 为：

```text
ArmDTPlatform, ArmCpu, RamBlock, ShengUfs, AppleKeyStoreState,
XnuPrelink, DarwinBoot, GopFramebuffer, QcomGeniSpi,
ShengNovatekTouch, Adreno740, AdrenoMetal, AdrenoFirmware,
AdrenoPM4, ArmSmmu4K, AirNir, Sm7675Platform
```

其中 `ShengNovatekTouch` 是 muyu 平板触摸，不适用于 peridot 的 Goodix 触摸。`docs/HANDOFF-2026-12-19.md` 记录的 GPU 组件引脚：

| 组件 | 引脚 / 来源 | 说明 |
| --- | --- | --- |
| Adreno740 | `06c4c3a6fb54c528d3af46404232bd00719fdac4`（Uke 当前 pin，本地 checkout `reference/Adreno735-06c4`） | `Allenwdk/Adreno735` 挂在 `drivers/Adreno740`，支持 Adreno 735 |
| GopFramebuffer | `2848d67262707487eabdfc2eca4a84da49348bd2` | 包含 Uke panel latch、timed present、`native_legacy_last_display_wait` |
| AdrenoMetal | `68c292a533f10e10342b73b18da6a78baa68b244` | Uke 记录的名字为 `732ee4e8...`，该对象在公开仓库不可达；`68c292a5` 是可获取的 pin |
| NativeMetal / AIR worker | 源码 pin `6204e70` | 构建出 `NativeAdrenoMetalV2.bundle` 和 AIR worker |
| Sm7675Platform | `UniXNU-sm7675-common` 的 `kits/Sm7675Platform` | SM8635 与 SM7675 共用 cliffs 平台支持 |

GPU addon 和 owner trust 的产物名为 `build/gpuaddon-icon-backlight-native-metal-air.bin` 和 `build/owner-trust-icon-backlight-native-metal-air.bundle`，后者是 GPU 插件的 owner trust 输入。

### 2.3 本地 peridot 的差距

本地 `board.toml` 的 `[gpu]` 段已经描述了 Adreno 735，但组件和启动参数还没有接到生产 GPU 栈：

| 项目 | 本地 peridot 当前值 | muyu 成功基线 | 处理建议 |
| --- | --- | --- | --- |
| `soc_source` | `sm8550` | `sm7675` + `Sm7675Platform` | peridot DTS 已是本地 `dts/sm8635.dtsi`（源自 `WaLymT/UniXNU-sm8635-common`），可评估切到 `sm7675` 共享基础或把 `Sm7675Platform` 接到本地 SM8635 DTSI |
| `[components] include` | 没有 `Adreno740`、`AdrenoMetal`、`AdrenoFirmware`、`AdrenoPM4`、`ArmSmmu4K`、`Sm7675Platform` | 已包含上述组件 | 先补齐组件选择，再处理板级差异 |
| GPU 启动参数 | 只有 `offline-*` 诊断参数 | 生产 GPU 参数见 2.1 | 保留诊断阶段参数用于对照，但出桌面需要切换到生产 GPU 参数 |
| `gmu_pool_base` / `gmu_pool_bytes` | 未配置；注释说明尚无 GPU 内存池，驱动暂时从内核 VM 分配 | `0xc8000000` / `0x2000000` | peridot 需要从自身原厂 DTS/内存图确认保留区，不能直接复制 muyu 地址 |
| `gmu_core_clock_hz` / `gmu_hub_clock_hz` | 未配置 | `220000000` / `200000000` | 从 peridot 原厂时钟/OPP 数据核对 |
| `frequencies_mhz` | 未配置 | `[1100, 1000, 950, 900, 835, 736, 684, 633, 500, 353, 255]` | 以 peridot DTS 的 13 个功率档为准，不直接复制 muyu 的 11 档表 |
| `ubwc_swizzle` | `3` | `6` | 保留 peridot 原厂值 `3`，该值影响 UBWC 内存布局 |
| `num_pwrlevels` / `min_pwrlevel` | `13` / `12` | `11` / `10` | 保留 peridot 的功率档配置 |
| `gen71100_sqe.fw` / `gen71100_gmu.bin` | SHA-256 分别为 `b6df660d...`、`435c7bac...` | 与本地相同 | 这两个文件可直接沿用，说明 GPU 微码/固件代际匹配 |
| `gen71100_zap.mbn` | `1294992888e8...`，12088 字节 | `463ba9b7d2e3...`，12088 字节 | 必须使用 peridot 自己的已签名 ZAP，不能替换成 muyu 的 ZAP |
| `firmware_sqe` / `gmu` / `zap` 列表 | 仅 `gen71100_*` | 同时列 `gen71100_*` 和 `gen71500_*` | 只有拿到 peridot 对应签名文件时才添加 `gen71500` |

两者相同的 GPU 参数包括：`gpu_base = 0x3d00000`、`gpu_size = 0x40000`、`gmu_base = 0x3d68000`、`gmu_size = 0x37000`、`gmu_pdc_base = 0xb280000`、`gmu_pdc_size = 0x10000`、`gpucc_base = 0x3d90000`、`smmu_base = 0x3da0000`、`smmu_size = 0x40000`、`sid_user = 0x0`、`sid_secure = 0x2`、`sid_gmu = 0x5`、`gmem_bytes = 0x180000`、`gmu_chip_id = 0x70b0000`、`gmu_cgc_mode = 0x00020202`、`preempt_record_bytes = 0x225000`。这说明 peridot 的 Adreno 735 硬件窗口和 muyu 基本同构，主要差异在功率档、UBWC swizzle、ZAP 签名、GPU 保留内存和板级显示/供电。

### 2.4 同 GPU/cliffs 上游：uke 与 NativeMetal

muyu 的 Adreno 735 栈主要来自小米平板 7（uke，SM7675）项目。uke 与 peridot 同属 cliffs 家族，GPU `chip_id` 都是 `0x43030b00`，Mesa 设备表使用 FD735，固件同为 `gen71100`。相关仓库：

- `Allenwdk/UniXNU-uke`：SM7675 设备仓库，README 说明默认使用 `Allenwdk/Adreno735`（挂在 `drivers/Adreno740`）和 `Allenwdk/NativeMetal` 的 `feat/a735-bringup`，通过 `sheng-gpu-metal=2` 选择 NativeMetal V2。
- `Allenwdk/NativeMetal` 分支 `feat/a735-bringup`：独立 Metal-to-Adreno 驱动，包含 AIR → NIR → Mesa IR3 编译器、PM4 发射器、XNU NativeAdreno ABI v2 后端、GopFramebuffer 扫描输出、iPadOS 27 arm64e 前端和 AIR 缓存 worker。README 明确支持 Adreno 732/735（`chip_id = 0x43030b00`，Mesa FD735，1.5 MiB GMEM）。
- `Allenwdk/Adreno735`：Adreno 735 内核 GPU 驱动源。
- `Allenwdk/UniXNU-sm7675-common`：SM7675/cliffs 共享平台、GMU、SMMU、GPU 固件和电源投票。
- `Allenwdk/UniXNU-uke` 的 `docs/GPU-NATIVE-METAL-A732.md`：记录从首次进入桌面到图标、壁纸、动画、首轮卡顿、AIR 缓存、PAC 跳板修复的完整迭代过程。

需要注意：`Allenwdk/UniXNU-uke` README 的安装流程包含向 `boot_a`、`vendor_boot_a`、`boot_b`、`vendor_boot_b` 刷写镜像。peridot 只参考其代码和构建配置，不复制刷写流程。

### 2.5 WaLymT 的 SM8635 共享资料

`WaLymT/UniXNU-sm8635-common`（提交 `e5e55fc06b`，2026-11-17）提供了 SM8635 的共享 `soc.toml`、`configs/sm8635.config`、`dts/sm8635.dtsi`、`kits/Sm8635Platform` 和生成脚本。其 `kits/Sm8635Platform/README.md` 明确标注为 skeleton，目录中的代码尚未在硬件上编译或运行，GPU 固件数组是占位。

该仓库仍有价值的资料：

- `dts/sm8635.dtsi` 的 GPU 窗口：Core `0x3d68000/0x37000`、Rscc `0x3d50000/0x10000`、Pdc `0xb280000/0x10000`、Gpu `0x3d00000/0x40000`、CxMisc `0x3d9e000/0x1000`。
- GPU SMMU：基址 `0x3da0000`、大小 `0x40000`、streams `{0,2}`、GMU SID 5。
- GMU command DB：`0x81c60000`，131072 字节，来自 `/reserved-memory/aop_cmd_db_region`。
- GMEM 1.5 MiB、`SHENG_GMU_CGC_MODE = 0x00020202`、GPU 流 `gfx3d_user = 0`、`gfx3d_secure = 2`。

该仓库的 `dts/sm8635.dtsi` 注释写有 “Not an A740: Adreno740/AdrenoMetal do not apply without adaptation”。muyu/uke 的实践说明，使用 `Allenwdk/Adreno735` 挂到 `Adreno740` 组件并配合 NativeMetal V2 可以跑通，但需要正确适配，不能把 WaLymT 的公共骨架直接当作可工作 GPU 驱动。WaLymT 的寄存器窗口资料可以用于核对 peridot 本地 DTS，工作代码优先采用 muyu/uke 的栈。

## 3. GPU addon、launchd 信任与着色器缓存

`yehua123-oos/UniXNU-muyu-format2` 的 `HANDOFF-2026-12-08-addon-launchd-trust.md`、`HANDOFF-gpu-desktop-2026-12-08.md` 和 `patches/xnu/` 记录了进入桌面阶段的几项关键修复。

### 3.1 addon 可见性探针目标

`muyu-gpu-addon-24a446-targets.patch` 把 addon 可见性探针从 `AGXMetalA10.bundle` 改为 24A446 实际存在的 `AGXMetalG17G.bundle`。24A446 的 `/System/Library/Extensions` 中没有 `AGXMetalA10.bundle`，旧探针永远停在 stage 3，导致 stage 4/5 从未检查我们自己的 `NativeAdrenoMetal.bundle/Info.plist`。

对 peridot 的 D17AP/24A446 系统卷，需要先确认实际存在的 AGX bundle 名称，再采用同样的探针目标修正。不要直接假定 D17AP 与 iPad17,3 的 bundle 集合完全相同。

### 3.2 旧 launchd 缓存与 `gpu-addon-xpc` 覆盖层

`muyu-gpu-addon-xpc-opt-in.patch` 记录了一个约 100 秒退出的根因：payload addon 只带 `addons/`、`bin/`、`daemons/`、`appsync/`，没有 `xpc/` 目录，但内核仍把 `/private/var/ngpu/xpc` bindfs 覆盖到 `/System/Library/xpc`。持久 Data 上残留的旧 launchd 缓存 cdhash 不在当前 addon 的信任束中，`launchd_cache_loader` 校验失败后退出。

补丁把 xpc 覆盖层改为 `gpu-addon-xpc=1` 才启用。默认启动使用系统自己的 launchd 缓存，其 cdhash 在 Apple 模块中，启动可以越过 100 秒。只有 addon 自身携带 `xpc/launchd.plist` 和 `.sig`，并且 `addon_hashes()` 把该 cdhash 写入 owner trust 模块时，才应启用该覆盖层。

对 peridot 的启示：使用 RAM Data 时残留旧缓存的概率较低，但如果后续改用可持久 Data 或 GPU addon 覆盖 `/System/Library/xpc`，必须保留同样的信任校验，不能通过跳过 trust cache 检查来绕过。

### 3.3 Metal 着色器缓存目录与 bindfs devvp

`muyu-metal-cache-directory.patch` 和 `muyu-bindfs-devvp.patch` 是一组修复：

- Metal 插件只有在着色器缓存候选目录位于系统卷的 `/System/Library/Extensions` 下时才接受它。
- 内核用四步 bindfs 挂载提供这个目录。
- `muyu-bindfs-devvp.patch` 让该挂载返回被覆盖的 `MNT_ROOTFS` devvp，使 Sandbox 把该目录视为受信任系统卷路径。

peridot 已有 `addon-add-dir.py`、`add-gpu-plugin-data.py` 等 GPU addon 工具，后续接入 NativeMetal V2 时需要检查是否有等价的内核 bindfs/缓存目录处理。不要复制 muyu 的具体路径或插件名，按 peridot 的 addon 布局适配。

### 3.4 Kext 注册锁序

`uke-kext-registration-lock-order.patch` 给 `libkern/c++/OSKext.cpp` 增加带 `sKextLock` 锁序的 `uke_kext_class_begin/end`。缺少该补丁时，`GpuPowerProbe.cpp` 的 `ukeClassBegin()` 在无 kext 上下文时返回空，Metal 加速器发布失败并报 `kIOReturnNoResources`。muyu 补上后发布状态从 `s2/e00002be r0` 变为 `s5/0 r1`（已发布、状态 0、已注册）。

如果 peridot 采用 AdrenoMetal/NativeMetal 发布路径，应一并移植该锁序补丁并验证加速器注册日志。

### 3.5 `sheng-gpu-addon` 与裸名 `gpu-addon`

`HANDOFF-gpu-desktop-2026-12-08.md` 明确记录，addon 挂载受裸名 `gpu-addon=1` 控制，而不是 `sheng-gpu-addon`。muyu 后续的 `HANDOFF-2026-12-19.md` 列出了内核补丁 `zzzzzzzzzzzzzzzzzzzz-muyu-gpu-sheng-addon-alias.patch`，说明其成功基线通过别名补丁把 `sheng-gpu-addon` 接到 addon 挂载路径。

因此，peridot 在照搬 `sheng-gpu-addon=1` 之前，要确认自己的内核是否有等价别名，或直接使用裸名 `gpu-addon=1`。最终以实际日志中的 `UKE GPU ADDON` 写入结果和 `NativeAdrenoMetal.bundle/Info.plist` 可见性为准。

### 3.6 其他 addon 相关补丁

| 补丁 | 作用 | 对 peridot 的适用性 |
| --- | --- | --- |
| `muyu-gpu-addon-24a446-targets.patch` | 修正 addon 可见性探针的 AGX bundle 名称 | 需要按 D17AP 实际系统卷确认 bundle 名 |
| `muyu-gpu-addon-xpc-opt-in.patch` | 将 xpc 覆盖层改为 opt-in，避免旧缓存 cdhash 信任失败 | 若使用持久 Data 或 xpc 覆盖层则需要 |
| `muyu-metal-cache-directory.patch` | 限定 Metal 着色器缓存目录必须在系统卷 `/System/Library/Extensions` 下 | 与 NativeMetal V2 着色器缓存相关 |
| `muyu-bindfs-devvp.patch` | bindfs 挂载返回 `MNT_ROOTFS` devvp，获得 Sandbox 信任 | 需要 bindfs 覆盖系统卷目录时参考 |
| `uke-kext-registration-lock-order.patch` | 修正 OSKext 类注册锁序，保证 Metal 加速器发布 | 使用 AdrenoMetal/NativeMetal 时参考 |
| `muyu-framebuffer-console.patch` | 无 UART 时切换并初始化视频 console | 若日志被禁用或屏幕日志缺失时参考 |
| `muyu-objc-no-preopt.patch` | `objc-no-preopt=1` 诊断开关 | 仅用于 ObjC/共享缓存调试 |
| `muyu-platform-sleep-hook.patch` | 提供 `arm64_platform_sleep_hook` 默认定义 | 链接缺符号时参考 |

## 4. Data 与根卷策略

### 4.1 muyu 的成功 Data 方案

muyu 的成功基线依赖一个可写 Data 卷：

- 启动镜像内嵌 `Payloads/scratch-data.img`，packed 大小 1,478,848 字节，SHA-256 `88176027403c5c4f8a5f7bca8ddc81f38550e4908d656d756b2d739855375264`。
- Data seed 逻辑容量为 8 GiB，使用 `sheng-data-persist=2` 打开写入窗口。
- 启动参数不包含 `data-reset=1`，不包含 `sheng-autoreset`。
- 根卷直接使用 `userdata`，不设置 `muyu-root-partition`。
- `HANDOFF-2026-12-22.md` 要求冻结该 Data seed，不再重建、替换、刷写或格式化。

这套方案让 `/private/var` 和用户态持久化正常工作，是 muyu 能完成激活/设置并进入桌面的关键之一。它的缺点是直接使用 `userdata` 作为根卷，与 peridot 保留 Android 分区和恢复链的约束冲突，不能照搬。

### 4.2 peridot 可复用的部分

本地 `board.toml` 当前配置为：

```text
dram_size = "0x80000000"
owned_memory_size = "0x80000000"
packed_data_ramdisk = true
persistent_data = false
```

本地已通过 `--data-ramdisk out/artifacts/data/peridot-24A446.dbr` 的 RAM Data 路径到达 SystemCryptex 和 RAM Data 挂载，并启动了 `/sbin/launchd`。下一步可以：

1. 先沿用 RAM Data，确认 `launchd` 稳定、`backboardd`/`SpringBoard` 能启动并完成首次画面提交。
2. 若 RAM Data 容量或写入语义不足以支撑 SpringBoard，再评估独立的可写 staging 卷。
3. 如需持久化，使用本项目允许的独立容器/分区方案，不修改 `super`、`userdata`、`vbmeta` 或 Android 启动分区。

### 4.3 WaLymT 的双启动 APFS 容器布局

`WaLymT/UniXNU-peridot` 的 `wip/ufs-smmu` 分支（最新提交 `398f969938`，2026-11-22）记录了面向双启动的存储改动：

- `01a1bbd9d3`：把双启动 APFS 容器移动到 super block `2180000`。
- `a06fe7a09e`：让 APFS 根容器避开 `userdata`。
- `a0aacc1a99`：记录 pram window 的 live UEFI memory map 结果。

这些提交说明 peridot 的双启动容器布局有可参考的设计，但其公开 `docs/STATUS.md` 仍卡在 SystemOS cryptex graft 与 dyld shared cache，Data 只读，GPU 公共版仍是骨架。该项目的容器 relocation 只作为设计参考，当前临时验证阶段不修改 `super` 或 `userdata`。

## 5. peridot 专用硬件改动

### 5.1 slayedkaito/xnu-kernel-peridot-amiaxf（HakiOS，iOS 16.5）

`slayedkaito/xnu-kernel-peridot-amiaxf` 是 HakiOS/HackiOS 的 peridot fork，分支 `peridot-2.3.4`，最新提交 `f393a2659c`（2026-11-21）。它使用 iOS 16.5（Darwin 22.5.0 / xnu-8796.121.2），不是 UniXNU/iOS 27，但包含大量 peridot 硬件驱动。

其 `devices/peridot/device.conf`（文件更新提交 `2c7699d06f`，2026-11-12）列出的设备状态：

| 子系统 | 状态 | 关键参数 / 说明 |
| --- | --- | --- |
| 显示 | works | UEFI GOP framebuffer `0xe3940000`，1220×2712 @ 120 Hz；`fb_hz=120`、`fb_threads=6` |
| 触摸 | works | Goodix GT9916R Berlin-D，SPI；`touchscreen=1`、`touch_no_rpmh=1`、`touch_poll_us=4000` |
| 按键 | works | PMXR2230 电源键 + 音量减，SPMI GPIO6 音量加，映射到 Darwin HID consumer keys |
| CPU | partial | 8 核（3×A520 + 4×A720 + 1×X4），PSCI；`bootcpu=7`、`cpus=8`、`cpufreq=1` |
| GPU | works | Adreno 735 `0x43030b00` + GMU `0x07020100` + AdrenoMetal/Turnip |
| 存储 | works | UFS 通过 loader block service（`ufs=2`） |
| 音频 | works | ADSP ELF + Sound/Speaker（`adsp=1`、`sound=4`） |
| 电池 | works | QMIBattMgr 通过 ADSP Glink（`battery=1`） |
| 触觉 | works | Awinic AW8697 LRA，内置 peridot 波形（`haptic=5`） |
| Wi-Fi | works | WCN6750 WPSS + ath11k PCIe/QMI（`wifi=1`，BDF `n16t`） |
| 蓝牙 | partial | WCN6750 H4 UART 传输已移植（`bt=1`） |
| 网络 | works | `en0` over Wi-Fi |
| 热管理 | works | 3 个 TSENS 块共 81 个热区 + thermal governor（`thermal=2`） |
| 相机 / 手电 / 蜂窝 / 传感器 | missing | 未移植 |

需要注意，README 的表格比 `device.conf` 更保守：README 把 Wi-Fi 标为部分工作（扫描和开关可用，WPA2 四次握手与 DHCP 仍在改进），音频标为部分工作（ADSP 固件认证进行中），蓝牙标为进行中。`device.conf` 可能是该分支后续的乐观状态表，使用前应以其实际提交日志和真机日志为准。

`devices/peridot/peridot.conf` 中的板级参数：

```text
UEFI_TARGET=peridot
HEADER_VERSION=4
DTB=devices/peridot/prebuilt/peridot.dtb
FD_BASE=0xA7100000
FD_SIZE=0x300000
PAYLOAD_BASE=0xF0000000
FB_BASE=0xE3940000
WIFI_ATH11K=1
WIFI_BDF=n16t
```

`devices/peridot/soc.args` 中的 SM8635 地址参考：

```text
soc_ipa_base=0x3e40000
soc_gsi_base=0x3e04000
soc_ipcc=0x406000
soc_rsc=0x17a20000
soc_apps_smmu=0x15000000
soc_imem=0x14600000
soc_ipa_stream=0x4a0
soc_ipa_stream_uc=0x4a2
soc_pas_ipa=0xf
soc_pas_wpss=6
soc_ipa_fw=ipa_fws
```

这些值是 peridot 板级硬件事实，适合用于 UniXNU 的 ADT、驱动和启动参数适配。该项目的启动路径是 `fastboot boot xnu-usb.img` 后由 UEFI/loader 在 RAM 中接收 kernel 和 system image，不直接适用于 UniXNU 的 payload 打包，但它的零刷写 RAM 启动思路与本项目约束一致。

最新提交 `f393a2659c` 还记录了 ADSP TZ DTB 分配限制在 `0x960000000` 以下、TZ 关机重试和 Xiaomi 3A 快充（`chg_max=1`）改动，对后续电源/ADSP 适配有参考价值。

### 5.2 Olegu621/xlamiOS-xnu-kernel（iOS 16.7）

`Olegu621/xlamiOS-xnu-kernel` 最新提交 `be3f35e394`（2026-10-25）。README 记录它运行 iOS 16.7 用户态，锁屏、主屏、设置和控制中心能在 POCO F6 上出现，触摸已验证（844 条有效报告，45 对按下/抬起），电源键、音量键和面板供电已工作。GPU 仍是实验性 Mesa/freedreno GLES，界面不完整且慢；没有 Wi-Fi、蓝牙、蜂窝、音频、相机、传感器或 Secure Enclave。它把 `userdata` 格式化成 HFS+ 根卷，会清除 Android 数据，不能照搬其存储方案。

该仓库的 `xnu/patches` 提供了大量 peridot 寄存器级和时序级参考，最新到 `0165-peridot-scene-submit-bound.patch`。值得优先阅读的分组：

| 领域 | 补丁 | 用途 |
| --- | --- | --- |
| SPMI / 按键 | `0095-sweet-spmi-peridot-probe.patch`、`0097-peridot-spmi-v7-keys.patch` | PMIC/SPMI 探测和电源、音量键 |
| Geni SPI / Goodix 触摸 | `0098-peridot-geni-spi-goodix-probe.patch`、`0099-peridot-spi-fifo-route-and-loopback.patch`、`0100-peridot-gpi-smmu-readonly-profile.patch`、`0101-peridot-gpi-spi-bounded-private-dma.patch`、`0102-peridot-smmu-physical-context-route.patch`、`0103-peridot-gpi-page-aligned-arena.patch`、`0104-peridot-gpi-transfer-diagnostics.patch`、`0106-peridot-gpi-completion-and-events.patch`、`0108-peridot-bitbang-spi-and-touch-power.patch`、`0109-peridot-touch-poller.patch`、`0110-peridot-touch-poller-heartbeat.patch`、`0111-peridot-touch-ack-and-panel-coordinates.patch`、`0113-peridot-full-panel-scale-and-touch-map.patch` | Goodix 9916R、GPI DMA、SMMU 路由、触摸轮询与坐标映射 |
| 显示 / IOSurface | `0046-sweet-iosurface-iomfb.patch`、`0061-sweet-iphone-x-display-size.patch`、`0079-sweet-display-power.patch`、`0091-peridot-logical-display-and-peripheral-guard.patch`、`0105-sweet-frame-console-capture.patch`、`0162-peridot-120hz-deadline-present.patch`、`0164-peridot-native-refresh-and-render-profiling.patch`、`0165-peridot-scene-submit-bound.patch` | IOSurface/IOMFB、显示尺寸、120 Hz deadline present、渲染统计与提交限制 |
| GPU / GMU / SMMU | `0112-peridot-gpu-clock-handoff-probe.patch`、`0114`–`0116`（CX 电源与时钟）、`0118`（GX domain）、`0119`–`0121`（时钟测量与 GMU 时钟）、`0122`–`0123`（GMU inventory 与 gen7 偏移）、`0124`–`0129`（GPU SMMU、context、SID5）、`0130`/`0133`/`0135`/`0136`（GMU 冷启动、固件页、专用 context bank）、`0137`–`0142`（HWSched、HFI、CP、ZAP、RSC sleep、持久 GPU runtime）、`0143`/`0144`/`0146`/`0147`/`0151`/`0152`（IOKit BO/IOSurface、GLES、raw command、UI client surface、CPU ownership） | peridot 的 GPU 上电、GMU 冷启动、SMMU、HWSched、CP/ZAP 和用户态表面参考 |
| CPU / GIC / UFS / panic | `0078-sweet-smp-8-cores.patch`、`0089-sweet-ufs-device-init.patch`、`0090-peridot-ramoops-before-ufs.patch`、`0153-peridot-secondary-reset-data-and-early-log.patch`、`0155-peridot-gic-redistributor-stride.patch`、`0159-peridot-gunyah-scalar-gic-mmio.patch` | 8 核 SMP、UFS 设备初始化、ramoops、GIC redistributor stride、Gunyah 下 GIC MMIO 标量访问 |

这些补丁基于 xnu-8796 和 HFS+ 用户态，不能直接 `git apply` 到 peridot 的 xnu-12377。它们的主要价值是提供 peridot 的真实硬件地址、上电顺序、GPI/SMMU/GMU 时序和失败点记录。GPU 的最终可用方案仍应优先参考 muyu/uke 的 Adreno 735 + NativeMetal V2 栈，Olegu621 的 GPU 线自述仍属实验性。

### 5.3 hoshikv/xnu-kernel-peridot 的 arm64e-27 分支

`hoshikv/xnu-kernel-peridot` 的 `arm64e-27` 分支（提交 `7e72b5d3b8`，2026-11-17）提交说明为 “xnu: arm64e peridot port checkpoint on Darwin 25.5.0”。该分支：

- `VERSION` 记录 `DARWIN = 25.5.0`、`XNU = xnu-12377.121.6`。
- 包含约 6.6 MB 的 `xnu/arm64e-27.patch`，以及 `xnu/apply.sh`、`xnu/files/` 等文件。
- `xnu/apply.sh` 仍以 `xnu-8796.121.2` 为基础，应用 `hakios.patch` 后再用脚本加入 arm64e/PAC 编辑；此前切换到 xnu-10063 的尝试已回退，以保持 `hakios.patch` 兼容。
- 公开 README 没有该分支的真机桌面结果，因此应把它视为构建检查点和 arm64e/PAC 补丁参考，不能当作已验证可启动的 iOS 27 内核。

`hoshikv/UniXNU-peridot` 的 main 最新提交为 `110dfa9a20`（2026-11-12），包括 Advanced Logger、DarwinBoot 常驻 fastboot boot 菜单、Qualcomm USB fastboot ABI 等；其 `board.toml` 已配置 iOS 27.0.1 24A446、Adreno735/SM8635 GPU 参数、`peridot-touch`、`native-source-storage=1`、`native-ufs-probe=2` 等。该仓库没有 `porting.toml` 的真机结果，主要价值是 UEFI/fastboot 和 arm64e-27 构建参考。

### 5.4 WaLymT 的 peridot 进展

`WaLymT/UniXNU-peridot` 的公开 main 和 `wip/ufs-smmu` 最新更新到 2026-11-22。其 `docs/STATUS.md` 记录的真机进展：

- UEFI 从 `fastboot boot` 启动，显示 Mu-Silicium 和 UniXNU 菜单。
- XNU 从预链接内核启动，安装设备树平台，启动副 CPU，绘制 framebuffer console。
- GIC、PSCI、SMP、平台电源钩子可用。
- 原生 UFS host/PHY/ICE/MCQ 可用，GPT 以 4 KiB 逻辑块读取。
- UFS 窗口作为 bdevsw 根设备，APFS 通过 restore/ramdisk 路径挂载。
- iPadOS System APFS 容器 `6,077,546,496` 字节已挂载为根卷并执行 `/sbin/launchd`。
- Apple `newfs_apfs` 可格式化 8 GiB staging volume。
- SHNGROOT 官方 userdata 镜像已刷入，OS 窗口作为根卷并启动 `launchd`。

尚未完成：

- `launchd` 启动后 dyld 因 `Library not loaded: /usr/lib/libSystem.B.dylib` 中止，SystemOS cryptex 没有 graft，dyld shared cache 未解决。
- Data 卷仍是只读 plumbing，没有可工作的持久 Data。
- 输入、网络、USB、cellular、音频、电源仍为 `planned`。
- GPU 公共版是 Adreno 735 和 SM8635 GMU 骨架，私有 Adreno735 组件保留在 `wip/ufs-smmu`，未在公开构建中启用。

该项目对 peridot 最有价值的是 UFS/GPT/4K 根卷、APFS 根认证和双启动容器布局记录。它的 dyld shared cache/cryptex graft 问题与本项目当前已能挂载 SystemCryptex 并启动 `launchd` 的状态不同，不要用它替代本项目已有的 SystemOS cryptex 工作。

## 6. 其他同 SoC 项目与硬件参考

### 6.1 Brave Ark 平板（SM8635/cliffsp）

`tattwamashi/UniXNU-braveark` 是 Brave Ark 平板（KU1381，SM8635 “cliffsp”）的 UniXNU 设备仓库，派生自 `Allenwdk/UniXNU-uke`。其 README 状态：

| 阶段 | 状态 |
| --- | --- |
| Mu-Silicium `bravearkPkg` UEFI | 通过 `fastboot boot` 工作 |
| UniXNU 菜单 | 工作 |
| `vendor_boot` payload | 工作 |
| DarwinBoot / XNU entry | 工作，XNU 在 8 核上到达 BSD init |
| 根卷 | 进行中，iPadOS 17.7.11 根镜像放在 userdata |

README 明确说明其原生 GPU 驱动只认识 Adreno 740，Adreno 735 尚未支持。其代码提交集中在 2026-10-22，进度落后于 muyu。它的价值是提供了 SM8635 的 GIC、UFS、UFS PHY、SMMU stream、19.2 MHz timer、`cont_splash_region`、`llcc_lpi` panic log 等共享 SoC 值，可作为 peridot DTS 的交叉核对。

### 6.2 Xiaomi Civi 4 Pro（chenfeng，SM8635）

`AodingGHS/UniXNU-chenfeng27`（最新提交 `a108e04d47`，2026-12-13）建立了 iPhone 版 iOS 27.0.1（24A446）arm64e 设备仓库骨架，目标 `iPhone17,1 / d93ap`。其 README 记录：

- 已通过 `ios27/check_iphone.py`、`check_memory.py`、`test_memory.py`、`check_sm8635.py` 等离线检查。
- 板级配置加载同级 `UniXNU-sm8635-common`，设备树描述 8 核但只启用 CPU0，向 `arm-io` 导出 GICv3 和定时器，UFS 保持禁用。
- 只验证了硬件描述和配置解析，iPhone 内核构建与真机启动尚未验证。
- 原厂内核为 XNU 13432.2.10，与当前 xnu-12377 的 ABI 待验证；板级预链接策略仍绑定 iPad 摘要。

该项目对 peridot 的价值是 iPhone iOS 27.0.1 profile 的离线配置方法和风险提示，尤其是原厂 iPhone 内核版本与公开 xnu-12377 的 ABI 差距。它没有可用于桌面的真机结果。

### 6.3 同 SoC Linux/Android 参考

| 仓库 | 最新动态 | 可用内容 |
| --- | --- | --- |
| `zeroHYH/muyu-mainline` | 2026-11-24，Linux 7.4-rc3 | muyu（SM8635）mainline 移植，包含双 DSI 显示、Novatek nt36532e 触摸、gt9764、ath12k rfkill、Xiaomi battmgr 修复 |
| `yym108/xiaomi-pad-7-pro-mainline-linux` | 2026-12-21 | muyu 的 mainline Linux 7.4 + Arch Linux ARM 双启动环境 |
| `Sunshow/xiaomi-pad-7-pro-omarchy` | 2026-12-22 | muyu 的 Linux/Arch/Hyprland、USB-C OTG、触摸和中文输入移植 |
| `LineageOS/android_kernel_xiaomi_sm8635` | 2026-12-15 | SM8635 Android 内核源码、设备树、时钟/电源/GPU/UFS/PCIe 驱动 |
| `OnePlusOSS/android_kernel_oneplus_sm8635` | 2026-10-30 | 同 SM8635 的另一套 Android 内核参考 |
| `Xiaomi-Pad-7-Pro-Resources/android_device_xiaomi_sm8635-common` | 2026-11-03 | Xiaomi Pad 7 Pro 的 SM8635 设备配置和固件路径 |

这些不是 iOS/Darwin 移植，不能直接给 XNU 使用，但可用于核对 peridot 的显示、触摸、Wi-Fi、热管理、时钟和供电寄存器。muyu 的 Linux 侧显示/触摸/无线资料尤其适合作为 peridot 后续外设调查的硬件参考。

### 6.4 早期骨架项目

`wzy114514sb/UniXNU-peridot`（2026-10-25）的 `NOTES.md` 记录 UEFI 已在真机验证，但 `unixnu build kernel` 卡在 `storage-abi/interface-audit.json` 和 `xnu-prelink/native-apfs-load-positive.macho` 的循环依赖，尚未进入内核/用户态真机阶段。

`kvfsrl/UniXNU-peridot`（2026-10-28）和 `miku02darling/unixnu-peridot`（2026-10-30）主要是设备仓库骨架和 CI/UEFI 构建，没有公开的真机桌面结果。这些仓库目前没有比上述项目更值得移植的新改动。

## 7. 不建议照搬的内容

| 内容 | 原因 |
| --- | --- |
| muyu 的 `userdata` 根卷、`fastboot flash userdata`、`fastboot erase userdata`、`fastboot -w` | 会破坏 Android 核心分区和恢复链，违反本项目只做临时 `fastboot boot` 的约束 |
| `Allenwdk/UniXNU-uke` 的 `fastboot flash boot_a/vendor_boot_a/...` 流程 | 属于持久刷写流程，只能参考其构建和代码 |
| muyu 的 `payload.text_fixups` | 这些地址针对 muyu 的 iPadOS 27 dyld shared cache；peridot 的 iPhone iOS 27 缓存地址不同，必须按自己的缓存重新计算 |
| muyu 的 `gen71100_zap.mbn` pin（`463ba9b7...`） | peridot 本地 pin 是 `12949928...`，必须使用 peridot 自己的已签名 ZAP |
| muyu 的 `ubwc_swizzle = 6`、`num_pwrlevels = 11`、`min_pwrlevel = 10` | 这些是 muyu 的硬件/OPP 值；peridot 原厂 DTS 对应为 `3`、`13`、`12`，需以 peridot 为准 |
| muyu 的 `gmu_pool_base = 0xc8000000`、`gmu_pool_bytes = 0x2000000` | peridot 的保留内存布局不同，必须先核对 peridot 原厂 DTS/UEFI memory map |
| `no-lc=1`、`zzyc-owner-skip-launch-constraints.patch`、`owner-skip-launch-constraints`、`fileset-unmapped-soft=1` | 这些路径可能跳过或弱化启动约束、AMFI/文件集校验，不符合不绕过安全校验的要求 |
| `zzw-native-adreno-sandbox-grant.patch`、`zzwb-native-sandbox-grant-set-properties.patch`、`NativeSandboxGrantProcess="*"` | 这些路径在指定驱动进程内跳过 `mac_iokit_check_open_service`、`mac_iokit_check_open`、`mac_iokit_check_set_properties` 或 IOKit resolver。muyu 的 Uke 驱动在未加入该放行时仍能进入桌面，只留下 4 条非致命 `backboardd ... AGXDeviceUserClient` 拒绝记录，因此 peridot 不启用全局沙盒放行 |
| `sheng-aks=1`、`sheng-aks-sls=3` | muyu 的 handoff 明确记录 AKS 已被排除为 PID 1 SIGABRT 的根因；不要用 AKS 绕过来替代正确的 sysctl 和 spawn 属性修复 |
| `gpu-addon-xpc=1` 默认开启 | 只有 addon 自带 `xpc/launchd.plist` 和 `.sig` 且 cdhash 进入 owner trust 时才应开启，否则会复现旧 launchd 缓存信任失败 |
| Olegu621 的 HFS+ `userdata` 根卷 | 会清空 Android 数据，且其 GPU/界面仍为实验性 |
| hoshikv 的 `arm64e-27` 分支作为已验证内核 | 该分支是构建检查点，公开 README 没有真机桌面结果，且 `apply.sh` 仍基于 xnu-8796.121.2 加 arm64e 编辑 |

## 8. 建议执行顺序

1. **确认 lockdown sysctl 修复。** 构建包含 `darwin26-lockdown-mode-public.patch` 的内核，按本项目 fastboot 规则做一次临时启动，检查持久日志中 `launchd` 不再在 101 秒附近 SIGABRT，用户态守护进程能继续运行。
2. **移植 Darwin 26 spawn attributes 转换。** 把 `muyu-darwin26-spawn-attributes.patch` 适配到 peridot 的 xnu-12377 补丁系列，加入 `profiles/os/ios-27.0.1-24A446/patches/xnu/series`。验证 `backboardd`、`SpringBoard` 不再出现 `caught allocating too many kqworkloops` 或 `send_resource_violation_with_fatal_port(kqworkloops, ...)`。
3. **核对 4 KiB 内核 stack shift 与 AMFI 栈检查。** 对照 `muyu-kernel-stack-shift.patch` 和 D17AP fixture 的 `0xfffffff007bc5918` 槽位，确认是否需要导出 `unixnu_kernel_stack_shift` 并改绑。若 D17AP 路径尚未触发该问题，也应在文档中记录核对结果。
4. **对齐 Adreno 735 与显示栈。** 参考 muyu/uke，补齐 `Adreno740`、`AdrenoMetal`、`AdrenoFirmware`、`AdrenoPM4`、`ArmSmmu4K`、`Sm7675Platform`、`GopFramebuffer` 等组件和 NativeMetal V2/AIR worker，加入 `sheng-gpu-owned-coherent=1`、`sheng-gpu-metal=2`、`gpu-pool=1`、`sheng-gpu-power=9`、`sheng-gpu-dcvs=1`、`sheng-fb-gpu=1`、`sheng-fb-bgra=1` 等参数。保留 peridot 的 `ubwc_swizzle = 3`、13 档功率表、自己的 ZAP 签名和独立的 GPU pool 规划。
5. **处理 addon、信任与着色器缓存。** 按 peridot D17AP 的实际系统卷确认 AGX bundle 名称，适配 `muyu-gpu-addon-24a446-targets.patch`、`muyu-gpu-addon-xpc-opt-in.patch`、`muyu-metal-cache-directory.patch`、`muyu-bindfs-devvp.patch`、`uke-kext-registration-lock-order.patch`，并确认 `sheng-gpu-addon` 别名或使用裸名 `gpu-addon=1`。
6. **Data 先用 RAM Data 验证桌面。** 保持 `persistent_data = false` 或只使用本项目现有的 RAM Data 路径，不修改 `userdata`/`super`/`vbmeta`。如果 SpringBoard 需要更多写入空间，再设计独立的可写 staging 卷或经你批准的持久化容器。
7. **最后补 peridot 专用外设。** 触摸、按钮、触觉、热管理、Wi-Fi、音频和电池可参考 `slayedkaito`、`Olegu621`、`zeroHYH/muyu-mainline` 和 Android 内核资料；Wi-Fi 和完整 thermal/DVFS 在 muyu 上也尚未完成，不应阻塞首次桌面验证。

## 9. 粗略时间预期

| 阶段 | 乐观 | 保守 | 说明 |
| --- | --- | --- | --- |
| lockdown sysctl 构建与真机确认 | 半天到 1 天 | 1–2 天 | 补丁已在本地出现，主要成本是构建和一轮临时启动 |
| spawn attributes + stack shift 核对 | 1–2 天 | 2–4 天 | 需要补丁适配、prelink 验证和日志确认 |
| Adreno 735 + 显示栈对齐，首次出现 SpringBoard 画面 | 3–7 天 | 1–2 周 | 组件和参数可复用 muyu/uke，主要工作在 peridot 板级 DTS、显示、供电和内存池 |
| 桌面稳定、Data 可写、触摸和按钮可用 | 再 1 周 | 再 2 周 | 取决于 RAM Data 容量和 peridot 显示/触摸适配 |
| Wi-Fi、热管理、音频、长期稳定 | 2–4 周 | 更长 | muyu 自身也尚未完成 Wi-Fi 和完整 thermal/DVFS |

按复用 muyu/uke 公开成果的路线，peridot 首次进入桌面的合理预期是 1–2 周，偏保守 3–4 周。这个估计取决于 peridot 的板级差异和每轮构建/真机验证的实际耗时，不是完成承诺。

## 10. 参考来源

- `Echo76945/unixnu-for-muyu`：<https://github.com/Echo76945/unixnu-for-muyu>
  - `README.md`
  - `board.toml`
  - `porting.toml`
  - `docs/HANDOFF-2026-12-22.md`
  - `docs/HANDOFF-2026-12-19.md`
  - `docs/NATIVE-METAL-A735.md`
  - `docs/WIFI-PORT.md`
  - `docs/THERMAL-PORT.md`
- `yehua123-oos/UniXNU-muyu-format2`：<https://github.com/yehua123-oos/UniXNU-muyu-format2>
  - 提交 `c5e1cc1ee7`：PID 1 lockdown sysctl 修复
  - 提交 `24e454d7b4`：bindfs devvp 与 Metal 缓存目录
  - 提交 `9937eab10c`：addon/launchd 信任、backboardd 时序 handoff
  - `patches/xnu/muyu-lockdown-sysctl-probe.patch`
  - `patches/xnu/muyu-darwin26-spawn-attributes.patch`
  - `patches/xnu/muyu-kernel-stack-shift.patch`
  - `patches/xnu/muyu-user-va-47.patch`
  - `patches/xnu/muyu-gpu-addon-24a446-targets.patch`
  - `patches/xnu/muyu-gpu-addon-xpc-opt-in.patch`
  - `patches/xnu/muyu-metal-cache-directory.patch`
  - `patches/xnu/muyu-bindfs-devvp.patch`
  - `patches/xnu/uke-kext-registration-lock-order.patch`
  - `HANDOFF-2026-12-08-addon-launchd-trust.md`
  - `HANDOFF-gpu-desktop-2026-12-08.md`
- `Allenwdk/UniXNU-uke`：<https://github.com/Allenwdk/UniXNU-uke>
  - `docs/GPU-NATIVE-METAL-A732.md`
- `Allenwdk/NativeMetal` `feat/a735-bringup`：<https://github.com/Allenwdk/NativeMetal/tree/feat/a735-bringup>
- `Allenwdk/Adreno735`：<https://github.com/Allenwdk/Adreno735>
- `Allenwdk/UniXNU-sm7675-common`：<https://github.com/Allenwdk/UniXNU-sm7675-common>
- `WaLymT/UniXNU-peridot`：<https://github.com/WaLymT/UniXNU-peridot>
  - `docs/STATUS.md`
  - `wip/ufs-smmu` 分支提交 `01a1bbd9d3`、`a06fe7a09e`、`a0aacc1a99`、`398f969938`
- `WaLymT/UniXNU-sm8635-common`：<https://github.com/WaLymT/UniXNU-sm8635-common>
  - `dts/sm8635.dtsi`
  - `kits/Sm8635Platform/README.md`
- `tattwamashi/UniXNU-braveark`：<https://github.com/tattwamashi/UniXNU-braveark>
- `AodingGHS/UniXNU-chenfeng27`：<https://github.com/AodingGHS/UniXNU-chenfeng27>
- `slayedkaito/xnu-kernel-peridot-amiaxf` `peridot-2.3.4`：<https://github.com/slayedkaito/xnu-kernel-peridot-amiaxf/tree/peridot-2.3.4>
  - `devices/peridot/device.conf`
  - `devices/peridot/peridot.conf`
  - `devices/peridot/metal.args`
  - `devices/peridot/soc.args`
  - `CHANGELOG.md`
- `Olegu621/xlamiOS-xnu-kernel`：<https://github.com/Olegu621/xlamiOS-xnu-kernel>
  - `README.md`
  - `xnu/patches/`
- `hoshikv/xnu-kernel-peridot` `arm64e-27`：<https://github.com/hoshikv/xnu-kernel-peridot/tree/arm64e-27>
- `hoshikv/UniXNU-peridot`：<https://github.com/hoshikv/UniXNU-peridot>
- `zeroHYH/muyu-mainline`：<https://github.com/zeroHYH/muyu-mainline>
- `LineageOS/android_kernel_xiaomi_sm8635`：<https://github.com/LineageOS/android_kernel_xiaomi_sm8635>
- `OnePlusOSS/android_kernel_oneplus_sm8635`：<https://github.com/OnePlusOSS/android_kernel_oneplus_sm8635>
- `wzy114514sb/UniXNU-peridot`：<https://github.com/wzy114514sb/UniXNU-peridot>
- `kvfsrl/UniXNU-peridot`：<https://github.com/kvfsrl/UniXNU-peridot>
- `miku02darling/unixnu-peridot`：<https://github.com/miku02darling/unixnu-peridot>
