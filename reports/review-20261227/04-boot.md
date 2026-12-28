# 04-boot — UniXNU peridot（SM8635 / iOS 27.0.1 24A446）引导链只读审查报告

- 审查日期：2026-12-27
- 审查范围：UEFI/DarwinBoot 加载、内存窗口与重定位、kernel_args 拼接与传递、ADT/DTB 生成与一致性、prelink/kext/trustcache 校验与装载顺序、临时 `fastboot boot` 打包、boot progress/panic 保存与复位恢复（BootLog/BootReset/BootWatchdogPolicy）、entry probe/符号补丁与 43-bit/4K 页假设、PSCI/MP 引导侧接口、白块/黑屏/panic 日志归因。
- 只读声明：本次审查未修改任何源码/配置，未执行构建、测试、fastboot、adb 或真机命令；唯一写入动作是本报告文件。
- 审查基准仓库：`F:\other_project\UniXNU`（核心 fork）、`F:\other_project\UniXNU-peridot`（设备仓库）。

> 严重度定义：**P0** 必然阻塞启动/必然崩溃且无规避；**P1** 高危，条件触发导致 panic、错误参数或早期挂死；**P2** 中等，局部不一致、移植可追溯性风险或诊断误导；**P3** 低，健壮性、可移植性或文档/耦合问题。
> 置信度：高 = 代码/日志可直接印证；中 = 代码与文档一致但触发条件或下游影响未在本轮真机/构建中复现；低 = 推断为主。

---

## 一、结论摘要（按优先级排序）

1. **[P1] 已废弃的 `smp-skip-cpu=1` 仍作为 builder 兜底自动追加**；调用方漏传 `cpumask=0xfd` 时会走进一条已知会在 `check_all_cpus_are_done_starting()` panic 的路径（`build-peridot-entry.py:583-586`，与 `board.toml:224-230`、playbook:137 互相印证）。建议在 timer 构建里去掉该兜底、缺 `cpumask` 时直接报错。
2. **[P1] 内核参数预算两侧不一致且已贴近上限**：固件 `BootArgs.CommandLine[1024]`、DarwinBoot 拒收阈值 1023、板级/构建侧"1000 字节预算"三处口径不同；最近 6 轮采集的 `entry.json` 中 `kernel_args` 长度均恰好为 1000。超长时尾部 token 是否被静默裁掉，本轮未在核心 payload 模块定位到截断点，属待确认风险（见 B-02 / S-04）。
3. **[P1] TrustCache 置于内核之后是 RELEASE 内核下的已知致命陷阱**：`arm_vm_prot_init()` 的非 DEVELOPMENT/DEBUG 分支会无条件 `panic("TrustCache region is in an unexpected place")`，并在 `_panic` 挂钩里静默等待 120s 看门狗（playbook:27）。这是必须长期守住的构建约束，不能误把 RELEASE 内核配进 `kernel.prelink.kernel`。
4. **[P2] peridot 板级固件裁剪了上游 DarwinBoot 的多项校验/对齐**：视频帧字节溢出保护被去掉、TrustCache 只按 4K 页对齐（上游 16K）、排除区间（excluded ranges）机制被裁剪导致 `MemorySizeActual` 不再扣除排除区间（`peridot/.../DarwinBoot.c:760-767,784,871` 对比上游 `UniXNU/.../DarwinBoot.c:678-683,731,1300-1301`）。建议回补上游保护或逐项说明裁剪理由。
5. **[P2] BootLog 不写入是"早期在 root layout 就绪前挂死/复位"的预期表现，不是日志链路本身故障**：writer 在 `native_ufs_log_open` 就绪前轮询等待、panic flush 要求窗口已开、缺弱符号直接返回（`BootLog.c:2177-2180,2384-2387,2482`）。根因应在更早的内核/映射/配对/prelink 阶段排查，而不是日志回收链路。

---

## 二、审查范围与覆盖清单

### 2.1 已通读/检索的关键文件

| 域 | 路径 |
| --- | --- |
| 上游 DarwinBoot 驱动 | `UniXNU/drivers/DarwinBoot/DarwinBootPkg/Driver/DarwinBoot.c`、`Entry.S`、`BootArgs.h`、`BootVideo.h`、`WindowSize.h`、`MemoryWindow.h`、`LoaderInputs.h`、`PackedRamdisk.h`；`Test/`（`Kernel.S`、`test-adt-window.py`、`test-kernel-parser.py`、`test-loader-inputs.py`、`test-memory-outside.py`、`test-memory-window.py`、`Validation.c` 等） |
| peridot 固件驱动 | `UniXNU-peridot/drivers/DarwinBoot/DarwinBootPkg/Driver/DarwinBoot.c`、`Fastboot.c`、`Fastboot.h`、`FastbootEntry.S` |
| 引导脚本（设备） | `UniXNU-peridot/scripts/`：`build-peridot-entry.py`、`ensure-pairing-pin.py`、`patch-xnu-entry-probe.py`、`make-peridot-adt.py`、`peridot-timed-test.py`、`peridot_fastboot.py`、`peridot_recovery.py`、`peridot-set-boot-args.py`、`peridot-startup.py`、`pull-peridot-log.py`、`peridot_evidence.py`、`build-peridot-wsl.sh`、`peridot-caller.S`、`peridot-timer.S` |
| 引导脚本（核心） | `UniXNU/scripts/`：`patch-xnu-entry-probe.py`、`probe-darwinboot-xnu.py`、`make-adt.py`、`build-darwinboot.sh`、`check-darwinboot-window-parser.py`、`test-darwinboot.py`、`probe-stock-entry.py` 等 |
| 板级引导包 | `UniXNU-peridot/package/`：`BootLog.c`、`BootDiagExport.c`、`BootReset.c`、`BootResetCore.h`、`BootProcessProbe.c`、`BootProcessWorker.c`、`BootWatchdogPolicy.c`、`BootUiTraceProbe.c`、`BootUiTraceCore.h`、`BootLatencyTrace.h` |
| 配置/文档 | `UniXNU-peridot/board.toml`、`porting.toml`、`docs/debugging-playbook.md`、`docs/upstreaming.md`、`README.md`、`AGENTS.md` |
| XNU 补丁 | `UniXNU/patches/xnu`、`UniXNU/patches/xnu-12377`、`UniXNU-peridot/patches/xnu`（含 `series`） |
| Kit | `UniXNU/kits/XnuPrelink`、`UniXNU/kits/VerifiedRoot` |
| 日志/捕获 | `UniXNU-peridot/out/logs/`（`smp8-panic.log`、`smp8-early.log`、`oldentry-replay.log` 等）、`out/captures/failed-145208-bootlog/` 及 2026-12-27 最新采集目录的 `entry.json`/`boot-inputs.json`/文本日志 |

### 2.2 引导链链路（本轮审查到的实际走向）

1. **打包（host）**：`build-peridot-entry.py` 汇总 `board.toml` 内核参数 + `--kernel-arg`，归一去重（`normalize_kernel_args`），按 `--timer/--panic-only/--fileset` 选择 CPU 拓扑与探针；生成 `entry.json` 元数据，打包 v0 boot.img（`base=0x80000000`、`kernel_offset=0x8000`、`ramdisk_offset=0x28000000`、`tags_offset=0x100`、`pagesize=4096`，`board.toml:274-282`）。
2. **临时启动（真机）**：`peridot_fastboot.py` 校验会话探针 `OKAYperidot` 后下载镜像并执行 `fastboot boot`（不落分区）；命令行不经过 fastboot 协议二次传递，参数已固化在 boot.img/ramdisk 侧。
3. **UEFI/DarwinBoot**：解析 Mach-O/ADT 节点、校验 trustcache/ramdisk/sidecar，在内存窗口内布局 Args/Tree/Ramdisk/TrustCache/Addon/Policy，填 `boot_args`（VA 版 DeviceTree、物理基址/大小、视频头），`ExitBootServices` 后经 `Entry.S` 关 MMU、`br x1` 交接到内核入口。
4. **内核早期**：`loader-return.patch` 安装早期异常向量与 `loader_stub_slot`；4K/43-bit 相关补丁设定页大小与 TTBR0 宽度；prelink/trustcache 在内核段后就位；`pe_init` 阶段读 ADT 与 panic region。
5. **板级诊断/恢复**：`BootWatchdogPolicy.c` 组装看门狗与任务策略；`BootProcessWorker.c` 挂 CPU1 自检线程；`BootLog.c` 打开持久窗口、按轮次写日志、panic flush；`BootReset.c` 经 PSCI/PMIC 复位；`BootProcessProbe.c` 提供用户态寄存器/栈回溯探针。

---

## 三、已确认缺陷与观察（代码/日志可直接印证）

### B-01 ［P1，高置信度］已废弃的 `smp-skip-cpu=1` 仍由 builder 兜底追加，可进入已知 panic 路径

- **位置**：`UniXNU-peridot/scripts/build-peridot-entry.py:581-586`；约束注释见 `board.toml:224-230`；操作手册 `docs/debugging-playbook.md:137`。
- **证据**：
  ```python
  # build-peridot-entry.py:583-586
  elif ('smp=1' in board['payload']['kernel_args']
        and 'smp-skip-cpu=1' not in board['payload']['kernel_args']
        and not any(a.startswith('cpumask=') for a in board['payload']['kernel_args'])):
      board['payload']['kernel_args'].append('smp-skip-cpu=1')
  ```
  `board.toml:224-227` 明确记载：`smp-skip-cpu=` 会让一个逻辑 CPU 从不 `processor_boot()`，随后 `sched_cpu_init_completed()` 在 `check_all_cpus_are_done_starting()` 因 `popcount == logical_cpu_max` 不成立而 panic；`cpumask=` 才是从拓扑移除 CPU 的正确做法。
  playbook:137：所有 timer 轮必须显式带 `cpumask=0xfd`，否则 builder 会追加已废弃的 `smp-skip-cpu=1` 路径。
- **根因**：兜底分支保留了一条已知有问题的旧路径；调用方漏传 `cpumask` 时不会被报错，而是静默落到 panic-prone 拓扑。
- **建议修复**：去掉 583-586 的 `smp-skip-cpu=1` 追加；在 `smp=1` 且既无 `cpumask=` 也无 `cpus=` 时直接 `parser.error` 失败，而不是回退到废弃参数。
- **置信度**：高（代码、配置注释、手册三处一致）。

### B-02 ［P1，中置信度］内核参数预算三处口径不一致，且实测固定 1000 字节，超长截断/丢弃处置不明确

- **位置**：固件结构 `UniXNU/drivers/DarwinBoot/.../BootArgs.h:13`（`CommandLine[1024]`）；DarwinBoot 长度检查 `UniXNU/drivers/DarwinBoot/.../DarwinBoot.c:1045`；板级预算注释 `board.toml:217-218`、`package/BootWatchdogPolicy.c:49`；采集证据 `out/captures/*/entry.json`。
- **证据**：
  - `BootArgs.h`：`CHAR8 CommandLine[1024];`
  - `DarwinBoot.c:1045`：`if (Index >= sizeof (CommandLine) - 1) { return EFI_COMPROMISED_DATA; }`（拒收阈值 1023）。
  - `board.toml:217` 注释："stay within the 1000-byte kernel argument budget"；`BootWatchdogPolicy.c:49`："at most 1000 bytes"。
  - 对最近 6 个采集目录的 `entry.json` 实测：`kernel_args.Length` 均为 **1000**（如 `20261227-232016-5a7c2c394d/entry.json`）。手册记录历史轮为 996 / 983 字节（playbook:127、136），已贴近上限。
- **根因**：1000 字节的截断/封顶逻辑位于核心 payload 组装模块（本轮只读范围未覆盖到具体实现，见 S-04）；固件侧按 1024 缓冲、1023 拒收，与板级 1000 预算之间留有 23 字节余量，但缺少"组装后超长即显式报错"的统一门禁。
- **建议修复**：在构建门禁处统一预算口径（建议以固件 `CommandLine` 实际容量为准并留显式余量）；组装后若超长，打印被裁掉的尾部 token 并 `SystemExit`，而不是静默截断。
- **置信度**：中（1000 封顶为实测事实；截断点与是否丢 token 待 S-04 核实）。

### B-03 ［P1，高置信度·已知高危约束］RELEASE 内核 + TrustCache 后置会无条件 panic，属必须长期守住的构建约束

- **位置**：手册 `docs/debugging-playbook.md:25-27`；布局 `UniXNU/drivers/DarwinBoot/.../DarwinBoot.c:680-683`、peridot 变体 `UniXNU-peridot/.../DarwinBoot.c:762-764`。
- **证据**：playbook:27：若误把 `kernel.prelink.kernel` 指向 RELEASE 内核，`osfmk/arm64/arm_vm_init.c` 的 `arm_vm_prot_init()` 激活 `#if !(DEVELOPMENT || DEBUG)` 分支，因 `PlaceImage()` 把 `TrustCache` 放在内核之后（`trustCacheRegion > segLOWEST`），触发无条件 `panic("TrustCache region is in an unexpected place")`，并在 `_panic` 挂钩里静默等待 120s 看门狗。
- **根因**：TrustCache 相对内核段的摆放位置与内核构建 flavor（DEVELOPMENT/DEBUG vs RELEASE）存在耦合；RELEASE 分支不接受该布局。
- **建议修复**：在 prelink/打包门禁增加"内核 flavor 与 TrustCache 布局"一致性校验；CI/脚本拒绝 RELEASE 内核进入该布局。
- **置信度**：高（手册记载 + 代码布局一致）。

### B-04 ［P2，高置信度］peridot 板级固件裁剪了上游 DarwinBoot 的溢出保护、对齐与排除区间处理

- **位置**：
  - 视频帧字节：上游 `UniXNU/drivers/DarwinBoot/.../DarwinBoot.c:1300-1301` 对比 peridot `UniXNU-peridot/.../DarwinBoot.c:871`。
  - 布局对齐：上游 `DarwinBoot.c:678-683`（Args/Ramdisk/TrustCache/Addon/Policy 全 `SIZE_16KB` 对齐）对比 peridot `DarwinBoot.c:760-767`（Args 16K、Tree/Ramdisk 用 `EFI_PAGE_SIZE`=4K、`TrustCacheAddress = RamdiskAddress + RamdiskBytes` 无对齐）。
  - 排除区间：上游 `DarwinBoot.c:730-731`（`MemorySizeActual = WindowSize - Excluded`）对比 peridot `DarwinBoot.c:783-784`（`MemorySize = MemorySizeActual = WindowSize`，无排除区间扣除）。
- **证据**：
  ```c
  // 上游 1300-1301：先判 Video[2] <= MAX_UINT64/Video[4]，溢出则字节数为 0
  VideoBytes = ((Video[0]!=0)&&(Video[2]!=0)&&(Video[4]!=0)&&(Video[2]<=MAX_UINT64/Video[4]))
               ? (Video[2]*Video[4]) : 0;
  ```
  ```c
  // peridot 871：直接相乘，无溢出保护
  DarwinEnter(..., Video[0], Video[2] * Video[4]);
  ```
  peridot 布局 764：`TrustCacheAddress = RamdiskAddress + RamdiskBytes;`（未 `ALIGN_VALUE`）；784：`Args->MemorySizeActual = WindowSize;`。
- **根因**：peridot 固件是上游 DarwinBoot 的裁剪变体，部分上游防御性检查/对齐/排除区间机制未同步回板级树。
- **建议修复**：逐项回补上游保护（视频字节溢出保护、TrustCache 16K 对齐、排除区间扣除）；若确需裁剪，在文件头/板级说明中写明裁剪理由与残余风险。
- **置信度**：高（两版代码逐行可比）。

### B-05 ［P2，中置信度］BootUiTrace 栈回溯按 39 位用户地址过滤，与 43-bit TTBR0 用户 VA 假设可能冲突

- **位置**：`UniXNU-peridot/package/BootUiTraceCore.h:10-12,24-26`；43-bit 假设见 `UniXNU-peridot/patches/xnu/peridot-loader-return-43bit.patch:11-26`、`UniXNU/patches/xnu-12377/peridot-set-tcr-43bit.patch:12-19`。
- **证据**：
  ```c
  // BootUiTraceCore.h:11-12
  #define BT_USER_ADDRESS_BITS 39
  // :24-26  bt_user(): 地址 < (1<<BT_USER_ADDRESS_BITS) 才合法
  ```
  `peridot-set-tcr-43bit.patch` 注释：Peridot 硬件 TTBR0 使用 43-bit VA、单条目 L0；`peridot-loader-return-43bit.patch` 以 `PERIDOT_USER_VA_43BIT` 计算 `loader_stub_slot[1]`。
- **根因（怀疑）**：若实际用户空间 VA 宽度为 40–43 位，`bt_user()` 会把合法用户 PC/帧误判为越界（`error=2`），导致用户态栈回溯/PC 记录缺失或误报。
- **建议修复**：核对 trace 时刻用户 VA 实际宽度；若为 43-bit，将 `BT_USER_ADDRESS_BITS` 与 `BT_STRIP_USER_PC` 对齐到 43-bit，并补一条回归用例覆盖 40–43 位指针。
- **置信度**：中（两处代码假设明确冲突；运行时实际 VA 宽度需在真机/内核配置确认，见 S-02 相关）。

### B-06 ［P2，中置信度］复位/PMIC 寄存器注释来源标注为 SM8550，板级为 SM8635，偏移需逐一核对

- **位置**：`UniXNU-peridot/package/BootResetCore.h:3`；`BootReset.c:13`（SPMI 窗口 `0xc400000` 等）。
- **证据**：`BootResetCore.h:3` 注释："The SPMI/PMIC and watchdog register facts below are copied from the SM8550 devicetree's"。板级目标为 SM8635（README、`board.toml`）。
- **根因**：复位/看门狗寄存器事实从相邻 SM8550 设备树移植而来；SM8635 上偏移是否一致尚未在本轮逐项核对。
- **建议修复**：对照 SM8635 设备树/参考手册核对每个 SPMI 窗口、PMIC 寄存器与看门狗寄存器偏移；把核对结论回写注释。
- **置信度**：中（移植来源可确认；偏移一致性待硬件手册核对）。

### B-07 ［P3，中置信度］ADT 身份注释/导入仍为 D22AP（iPhone10,3），目标 profile 为 D17AP（iPhone 13）

- **位置**：`UniXNU-peridot/scripts/make-peridot-adt.py:1-4,175`（导入 `d22ap_identity`）；目标身份 `board.toml:4-5`、`README.md`、`profiles/os/ios-27.0.1-24A446`。
- **证据**：`make-peridot-adt.py:1` 注释："identity of the tree is the iPhone X (iPhone10,3 / D22AP)"；而 README/board.toml 明确目标为 D17AP arm64e 内核与 ADT ABI。
- **根因**：脚本身份沿用旧 profile 名称，未随 D17AP 目标更新；需确认实际注入 ADT 的兼容/身份字段到底来自 D22AP 还是 D17AP profile。
- **建议修复**：核对 `d22ap_identity` 提供的字段与 D17AP ABI 要求；命名与注释同步到实际身份。
- **置信度**：中（注释/命名为事实；注入字段是否正确需比对 profile 与导出 ADT）。

### B-08 ［P3，高置信度］脚本硬编码 WSL 绝对路径与 Windows 挂载映射，环境耦合

- **位置**：`UniXNU-peridot/scripts/ensure-pairing-pin.py:24-39`；同类耦合见 playbook:32（WSL 缓存树 `/home/sypw/.cache/peridot27/...`）。
- **证据**：脚本内直接写死 `/home/sypw/...`、`/mnt/f/...` 等路径。
- **根因**：工具为当前单人 WSL 构建环境定制，未参数化。
- **建议修复**：路径改为可配置（环境变量/CLI 参数），默认回退到仓库相对路径。
- **置信度**：高（属可移植性问题，非运行时引导缺陷）。

### B-09 ［P3，中置信度］内核参数存在"板级默认列表"与"板级内置串"两套来源，默认 focus 行为需核对

- **位置**：`UniXNU-peridot/package/BootWatchdogPolicy.c:54`（`PE_builtin_boot_args`）；`board.toml:194-255`（`kernel_args`）；优先级 `UniXNU-peridot/patches/xnu/peridot-builtin-boot-args.patch:19-25`（命令行先于内置串读取）。
- **证据**：内置串含 `boot-ui-focus3=WidgetRenderer_Default`；而 `board.toml` 默认 `kernel_args` 列表不含该 focus3（focus3 由 builder 的 diag 分支按需追加，见 `build-peridot-entry.py:516`）。补丁注释：`pexpert/gen/bootargs.c` 先读内置串、命令行后读且命令行优先。
- **根因**：两套参数来源分工不同（内置兜底 vs 命令行覆盖），但默认 focus 角色在"无命令行 focus3"时由内置串决定，需确认与诊断预期一致。
- **建议修复**：在文档中写明内置串与命令行的覆盖顺序；核对默认 focus3 角色在各构建 flavor 下是否符合预期。
- **置信度**：中。

---

## 四、待验证疑点（证据不足或需真机/构建进一步确认）

### S-01 ［P2，中置信度］resident fastboot 模式下固件子串追加 `cpus=1`，与 `smp=1`/`cpumask` 组合可能冲突

- **位置**：`UniXNU-peridot/drivers/DarwinBoot/.../Fastboot.c:1519-1521`。
- **证据**：
  ```c
  if (!FastbootContains (Args->CommandLine, "cpus=")) {
      AsciiStrnCatS (Args->CommandLine, sizeof (Args->CommandLine), " cpus=1", 7);
  }
  ```
  该分支仅在 `fastbootdebug=1` 选择的 resident UEFI 诊断模式生效（peridot `DarwinBoot.c:819`）。子串匹配 `"cpus="` 不会误命中 `cpumask=`/`armcpu=`（首三字符后为 `m` 而非 `s`），但若命令行存在其它含 `cpus=` 子串的 token，或 resident 模式同时携带 `smp=1`/`cpumask=`，追加的单核参数可能与拓扑参数冲突。
- **待确认**：resident 诊断模式的实际参数组合；`cpus=1` 与 `smp=1`/`cpumask=` 同时出现时 XNU 的最终拓扑选择。
- **建议**：把匹配改为按空白分词后的精确键比较；追加前检查是否已有 `smp=`/`cpumask=`，避免组合冲突。

### S-02 ［P2，低置信度］`lastkerneldataconst` 填充从 16K 缩到 1K，4K 页布局下段尾边界是否被相邻覆盖待验证

- **位置**：`UniXNU-peridot/patches/xnu/lastkerneldataconst-pad.patch:7-9`。
- **证据**：ARM64 下 `PAD_SIZE` 由 `PAGE_MAX_SIZE`（16K）改为 `PAGE_MIN_SIZE/4`（4K/4=1K）。
- **待确认**：4K 页布局下该填充是否足以覆盖 `lastkerneldataconst` 段尾到下一段之间的对齐空隙，是否存在相邻只读/数据段被越界覆盖的风险。
- **建议**：结合 4K 基线内核段布局与段尾符号做一次边界/重叠检查。

### S-03 ［P1，低置信度］PAC 失败 `_serial_putc_crlf+0x30`（`autibsp`，`lr=0`）根因未在可读文本中复现

- **位置**：诊断重定向 `UniXNU-peridot/patches/xnu/loader-return.patch:507-513`（`fastbootdebug=1` 时 `PE_kputc` 重定向到 `loader_log_putc`，否则走 `serial_putc_crlf`）；早期异常向量 `loader-return.patch:341-369`。
- **现象**：历史记录中出现过内核在 `_serial_putc_crlf+0x30` `autibsp` 处 PAC 失败，异常 state 的 `lr=0`。
- **本轮证据缺口**：`out/logs/` 与 `out/captures/` 可读文本/`entry.json` 中未检索到 `serial_putc`/`autibsp`/`lr=0` 的对应转储；手册把同类早期挂死归因于配对 pin 修复前的映射或 prelink 产物缺陷（playbook:130）。`lr=0` 表示返回链接被破坏，方向上更像栈帧/返回链接损坏、错误分支或未初始化上下文，而非单纯串口驱动问题。
- **待确认**：需要串口/`loader_log` 原始转储（含 ESR、LR、FP、栈内容、是否走了 `Lloader_early_exception`），才能区分是栈溢出、prelink 符号错位、还是未签名 PAC 链接跳转。
- **建议**：下次复现时同时保留 `loader_log` 原始帧与 BootLog；在异常向量里把 `lr/x30/x29` 与栈顶一并导出，再对照反汇编定位 `+0x30` 之前的调用链。

### S-04 ［P2，中置信度］1000 字节参数封顶的具体实现与截断行为未定位

- **位置**：构建组装入口 `build-peridot-entry.py:589-591`（归一去重）；实测 `entry.json` 长度恒为 1000。
- **待确认**：1000 是"主动截断"还是"当前参数恰好凑到 1000"；截断发生在 host 打包、ramdisk 写入还是固件侧；被裁掉的尾部 token 是否会在日志/元数据中留痕。
- **建议**：在核心 payload 组装模块定位参数串写入点，确认长度校验与告警路径（与 B-02 联动）。

### S-05 ［P2，中置信度］peridot 固件裁剪排除区间后，大内存窗口/越界映射是否仍被校验拒绝

- **位置**：peridot `DarwinBoot.c` 未实现上游 `DarwinWindowExclusions`/`DescribeWindow`/`DarwinOutsideRanges` 对应路径（上游 `DarwinBoot.c:687-731`）。
- **待确认**：peridot 板级是否真的不需要排除区间；若内存窗口内存在固件保留/MMIO/高 bank 区域，裁剪后 XNU 是否会被传入不可用区间。
- **建议**：对照 `board.toml:260-261`（`owned_memory_size=0x180000000`、`owned_memory_excluded_ranges=64`）与 `MemoryWindow.h`，确认排除区间在 peridot 变体上的语义是否被 ADT/其它路径覆盖。

### S-06 ［P3，低置信度］DRAM 容量在配置、ADT 脚本默认值与高 bank 注释之间口径需对齐

- **位置**：`board.toml:185`（`dram_size=0x80000000`，2 GiB）、`board.toml:260`（`owned_memory_size=0x180000000`，6 GiB）；`make-peridot-adt.py:46-49,164-167`（默认 `DRAM_SIZE=0x380000000`，注释高 bank 在 `0x880000000`/`0x980000000`）。
- **待确认**：`--dram-size` 是否由 `board.toml` 覆盖默认值；2 GiB 窗口、6 GiB owned 与脚本 14 GiB 默认值三者在内存拓扑上的关系；高 bank 是否纳入 XNU 可见窗口。
- **建议**：核对最终 ADT 的 `dram-base`/`dram-size`/`memory-map` 与实际物理内存布局一致。

---

## 五、日志与已知现象归因

### 5.1 「root-trust 内核 BootLog 窗口不写入，pmgr-bound 内核可写」

- **代码路径**：
  - `BootLog.c:2177-2180`：writer 循环等待 `native_ufs_log_open`；在 UFS root layout 就绪前拒绝写日志（"no root layout"）。
  - `BootLog.c:2384-2387`：panic flush 要求 `live` 且窗口/缓冲已开、`native_ufs_log_panic()` 可用；早期在窗口打开前 panic 不写任何内容。
  - `BootLog.c:2482`：缺 `native_ufs_log_open`/`native_ufs_log_write` 弱符号时直接返回，不建窗口。
- **观测证据**：
  - 可写轮：`smp8-panic.log:46` `rounds=101 errors=0`；`failed-145208-bootlog/untagged-36aaac1f/` 心跳 `round=199`、`rounds=199`、`errors=0`（`heartbeat.txt`、`header.txt`）。
  - 不写入轮：手册记录旧失败入口 `3cbccf1a...` 在 UEFI 阶段挂死、从未写 BootLog；重建为 `8c9577bd...` 后早期启动正常（playbook:130）。
- **归因结论**：BootLog 不写入是"早期在 root layout/日志窗口就绪前挂死、复位或被看门狗拉回"的**预期表现**；日志回收链路本身不是首要嫌疑。早期挂点应沿 `playbook:22` 的里程碑链（`mmu_enable → arm_init → PE_init_platform → cpu_init → processor_bootstrap → arm_vm_init → ...`）用 `--reset-symbol` 二分。配对 pin / prelink 产物缺陷是手册已记录的同类诱因。

### 5.2 「引导页后白块 = 报错位置的内存地址」

- **机制**：entry-probe 补丁在 `___stack_chk_fail+4`（保留 `pacibsp`）安装 LR 捕获钩子，触发后在帧缓冲网格上显示 `0x4xxxxxxx`（即 `0xfffffff00xxxxxxx`），供对照反汇编定位（playbook:47-49）。`entry.json` 的 `progress_sites`/`native_exec_layout` 记录的站点 VA 均为 `0xfffffff00...` 48-bit 内核 VA（如 `20261227-232016-5a7c2c394d/entry.json`）。
- **归因结论**：白块是内核侧报错/探针站点的编码地址，不是显示链路花屏；解码应结合 `peridot-caller.S`/`peridot-timer.S` 的网格编码与 `native_sha256` 对应反汇编。

### 5.3 黑屏 / 早期挂死与看门狗兜底

- **看门狗分层**：`BootReset.c`（Gunyah/PMIC 复位、SPMI 窗口）、`BootWatchdogPolicy.c`（任务/看门狗策略，`sheng-disable-watchdogd=1` 可禁用 watchdogd）、`BootProcessWorker.c`（CPU1 自检线程）、`BootProcessProbe.c`（用户态寄存器/回溯探针）。
- **兜底时序**：timer 轮在 kernel entry 即启动 CPU1 计时器；即便内核早期挂死，绝对看门狗（如 `wd420/460`）也会拉回（playbook:135）。`sheng-autoreset` 到点经 PSCI `SYSTEM_RESET` 自动返回 fastboot/Android（`BootLog.c:2362-2381`、`peridot_recovery.py` 元数据记录 `reset_reason=autoreset`）。
- **注意**：`--panic-only` 8 核轮不带看门狗，中途卡死需人工重启（playbook:136）。

### 5.4 ADT / 设备树一致性

- **生成**：`make-peridot-adt.py` 从 `dts/peridot.dts` 编译的硬件 DTB 生成 XNU ADT；`build-peridot-entry.py` 合并整个 `adt`（不能只取 `adt.chosen`，否则漏掉 `adt.defaults.u32`，playbook:70）。
- **校验点**：`vmm-present`、`sleep-disabled` 需为 32 位整数 1；`system-volume-auth-blob` 为官方 208 字节 payload，打包前对 SHA-256 校验（`board.toml:115-118,188-191`、`AGENTS.md:39-45`）；`root_match_volume_uuid` 与 OS profile 根 UUID 一致（`build-peridot-entry.py:535-540`）。
- **疑点**：见 B-07（D22AP 命名）、S-06（DRAM 口径）。

### 5.5 prelink / kext / trustcache 校验与装载顺序

- **顺序**：DarwinBoot 在内核段后依次布局 Ramdisk → TrustCache → Addon → Policy（上游 678-683 / peridot 760-767）；内核启动后 `native-trust-cache-runtime.patch` 放开 BC2837 上的 trust cache 运行时初始化；`XnuPrelink` kit 负责 prelink 绑定，`VerifiedRoot` kit 负责根卷/信任探针。
- **关键约束**：
  - prelink 必须用同 flavor DEVELOPMENT 内核；漏更新 `reference_sha256` 会导致缓存 map 被丢弃、退回约 427 个 stub（playbook:35）；基线 stubbed 模块 17（playbook:130）。
  - TrustCache 后置布局只在 DEVELOPMENT/DEBUG 被接受，RELEASE 触发 B-03 的 panic。
  - 根认证输入仅为检查项，不证明密封 manifest 传输、个性化 Image4 验证、根卷挂载或桌面启动成功（`AGENTS.md:44`）。

### 5.6 PSCI / MP 启动（仅引导侧接口）

- **引导侧交接**：非 resident 模式 `DarwinEnter` 直接以 `x0=Args, x1=Entry, x2=Memory, x3=Size, x4=VideoBase, x5=VideoBytes` 跳入内核（`Entry.S:43-57`，关 MMU、清栈对齐校验后 `br x1`）；resident 模式 `DarwinFastbootMode` 在 UEFI 驻留、XNU 跑在第二 CPU（`Fastboot.c`）。
- **拓扑参数**：`smp=1`、`armcpu-spi-ipi=1`、`armcpu-self-ipi=1`、`armcpu-edge=1`、`cpumask=0xfd`（7 核 timer）、`cpus=1`（单核/兜底）；SGI 不送达 GIC，IPI 用软件 pending SPI（1004+core）（`board.toml:219-230`）。
- **未深入**：CPU 调度/secondary 唤醒实现不在本轮审查范围。

---

## 六、证据缺口与未覆盖项

1. **PAC 失败转储缺失**：`S-03` 的 `_serial_putc_crlf+0x30 autibsp lr=0` 未在可读文本/捕获中复现；缺少 ESR、x30/x29、栈顶与 `loader_log` 原始转储，无法定论。
2. **参数截断实现未定位**：1000 字节封顶/截断点在核心 payload 组装模块，本轮未覆盖；无法确认尾部 token 是否被静默丢弃（`B-02`/`S-04`）。
3. **43-bit 用户 VA 运行时宽度未直接确认**：`B-05` 的 39/43 位冲突需在内核配置或真机地址宽度上核实。
4. **寄存器偏移未对照硬件手册**：`B-06` 的 SM8550→SM8635 SPMI/PMIC/看门狗偏移未逐项核对。
5. **图片捕获未逐张查看**：按任务要求只读文本报告与日志，未对 `out/captures/` 内帧图片做人眼/网格解码。
6. **补丁全集未逐 hunk 审查**：`patches/xnu`、`patches/xnu-12377`、`patches/xnu` 系列中与引导无直接关系的用户态/图形/沙箱补丁未逐行核对；`stage-corefp`（`UniXNU/scripts/stage-corefp.py`）属 host 侧 corefp helper 部署脚本，不在引导链运行时路径。
7. **核心仓库 payload 组装/打包模块未展开**：`entry.json`/boot.img 最终写入与参数长度门禁位于核心 fork 更深层模块，本轮以设备仓库配置与固件入口为主。

---

## 七、问题清单速览

| 编号 | 严重度 | 类型 | 一句话描述 | 置信度 |
| --- | --- | --- | --- | --- |
| B-01 | P1 | 已确认 | 废弃 `smp-skip-cpu=1` 仍被 builder 兜底追加，可进入已知 panic 拓扑 | 高 |
| B-02 | P1 | 已确认/部分待证 | 参数预算三处口径不一致，实测恒 1000 字节，超长截断行为不明 | 中 |
| B-03 | P1 | 已确认·约束 | RELEASE 内核 + TrustCache 后置无条件 panic | 高 |
| B-04 | P2 | 已确认 | peridot 固件裁剪上游溢出保护/16K 对齐/排除区间扣除 | 高 |
| B-05 | P2 | 已确认·疑点 | BootUiTrace 39 位地址过滤与 43-bit TTBR0 假设冲突 | 中 |
| B-06 | P2 | 已确认·待核对 | 复位/PMIC 寄存器注释来自 SM8550，SM8635 偏移待核对 | 中 |
| B-07 | P3 | 已确认·待核对 | ADT 身份命名/导入仍为 D22AP，目标为 D17AP | 中 |
| B-08 | P3 | 已确认 | 脚本硬编码 WSL 绝对路径，环境耦合 | 高 |
| B-09 | P3 | 已确认·待核对 | 内置串与命令行两套参数来源，默认 focus3 行为需核对 | 中 |
| S-01 | P2 | 待验证 | resident fastboot 子串追加 `cpus=1` 与拓扑参数可能冲突 | 中 |
| S-02 | P2 | 待验证 | lastkerneldataconst 填充缩到 1K，4K 段尾边界待验证 | 低 |
| S-03 | P1 | 待验证 | PAC 失败 `lr=0` 根因缺转储证据，未在文本日志复现 | 低 |
| S-04 | P2 | 待验证 | 1000 字节封顶实现与截断行为未定位 | 中 |
| S-05 | P2 | 待验证 | 裁剪排除区间后窗口内保留/MMIO 区域是否仍被校验 | 中 |
| S-06 | P3 | 待验证 | DRAM 容量在配置/ADT 默认值/高 bank 注释间口径需对齐 | 低 |

> 统计：已确认缺陷/观察 9 项（P1×3、P2×3、P3×3）；待验证疑点 6 项（P1×1、P2×4、P3×1）。本轮未发现可直接定性为 P0 的已确认缺陷。
