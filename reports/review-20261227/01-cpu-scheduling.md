# UniXNU（peridot / SM8635 / iOS 27.0.1 24A446）CPU 调度与 SMP 领域只读审查报告

- 审查日期：2026-12-27
- 审查方式：只读静态审查（驱动源码、板级配置、DTS、XNU 补丁、构建/打包脚本、离线日志与 captures 文本）；未运行任何构建、测试、fastboot、adb 或真机操作。可执行的命令仅为只读的目录枚举、文件读取与文本检索。
- 审查范围：`drivers/ArmCpu`（`ArmCpu.cpp`、`ArmCpuPsciIdle.h`、`ArmCpuSleep.h`、`tests/`）、`UniXNU-sm8635-common`（`kits/Sm8635Platform`、`patches/xnu` 与 `patches/xnu-12377`、`configs/sm8635.config`、`dts/sm8635.dtsi`、`soc.toml`、`AGENTS.md`）、`UniXNU-peridot/package`（`PeridotPower.cpp`、`BootWatchdogPolicy.c`）、`configs/peridot_defconfig`、`board.toml`、`porting.toml`、`dts/peridot.dts`、相关 `patches/xnu` 与 `patches/xnu-12377` 补丁，以及 `out/logs`、`out/captures` 下的日志文本。
- 行号为本次只读核对所得；跨文件引用以“路径 + 符号名”标注。
- 已知现象基线：界面可操作但操作员反馈特别卡；历史 `kernel_args` 仅 `cpus=1`，目标 8 核可用；曾出现 SMP 相关 panic 记录（`smp8-panic.log` 等，见 1.3 核实结论）。

> 严重度定义：**P0** 崩溃/内存损坏/安全问题；**P1** 显著影响功能或调度/帧率的主路径问题；**P2** 局部缺陷、硬件未接入或一致性缺口；**P3** 健壮性、边缘路径与待确认项。
> 证据分级：**已确认缺陷**＝代码/配置/日志可直接证实；**待验证疑点**＝需实机遥测或补充构建产物才能定论。

---

## 1. CPU 拓扑、启动与调度现状（事实陈述）

### 1.1 代码组件与职责

| 组件 | 路径 | 职责（本次核对） |
| --- | --- | --- |
| ArmCpu 主驱动 | `drivers/ArmCpu/ArmCpu.cpp`（2122 行） | Qualcomm CPU 节点探测、PSCI CPU_ON 启动、secondary 注册/上线、GIC redistributor 唤醒、架构定时器使能、SPI 模拟 IPI、自 IPI 清 SIGPdisabled、PSCI CPU_SUSPEND 空闲策略、平台睡眠/唤醒、SPI 外设中断路由与统计。 |
| PSCI 空闲策略 | `drivers/ArmCpu/ArmCpuPsciIdle.h` | 可选（`armcpu-psci-idle`）CPU_SUSPEND 掉电策略、canary CPU（CPU 2）、最小驻留与调试唤醒记账。 |
| 平台睡眠上下文 | `drivers/ArmCpu/ArmCpuSleep.h` | 深睡/唤醒状态、tick 挂起恢复、唤醒源与风暴计数。 |
| 板级 EPSS/PMGR 桥 | `UniXNU-peridot/package/PeridotPower.cpp`（209 行） | 解析三域 EPSS 表、一次性静态投票（`peridot-cpufreq`）、注册 ApplePMGR 族 ABI；核心/簇/空闲/上下电方法为 panic 桩。 |
| 启动看门狗策略 | `UniXNU-peridot/package/BootWatchdogPolicy.c` | 写入内置启动参数，禁用 `watchdogd` 启动；非硬件看门狗后端。 |
| SM8635 共享 DT | `UniXNU-sm8635-common/dts/sm8635.dtsi` | 8 个 CPU 节点、PSCI（SMC）、GICv3 分布器/重分发器与 stride；无独立 timer 节点。 |
| 板级簇类型 | `UniXNU-peridot/dts/peridot.dts:24-31` | `unixnu,cluster-type`：cpu0-2=E，cpu3-7=P。 |
| 板级配置 | `UniXNU-peridot/board.toml` | SMP/IPI/Edge/调频启动参数、EPSS PMGR 接入、看门狗超时与诊断开关。 |
| 调度/线程组补丁 | `patches/xnu-12377/arm64-connectivity-tg-isolation.patch`、`arm64-ui-critical-tg-ageout.patch`、`jetsam-thread-wake-guard.patch`、`swapin-io-priority.patch` | 线程组隔离、UI 关键组严格定时器、jetsam 唤醒保护、swapin 优先级；与 SMP 启动正确性无直接耦合。 |

### 1.2 拓扑与启动链路（结合代码、配置与离线日志）

1. **硬件拓扑**：SM8635 共 8 核——cpu0-2 Cortex-A520（E 簇）、cpu3-6 Cortex-A720（P 簇）、cpu7 Cortex-X4（Prime）。`sm8635.dtsi:21-28` 的 `reg` 按 Aff1 编号（`0x0 / 0x100 / 0x200 … 0x700`）；`peridot.dts:24-31` 标注 E/P 簇类型。
2. **二级核 opt-in**：`ArmCpu::probe`（`ArmCpu.cpp:511-525`）仅在 `smp=1` 且未被 `smp-skip-cpu=`/`smp-mask=` 剔除时返回 `IOCPU::probe`；启动参数 `smp=1`（`board.toml:231`）。
3. **注册与上线序列**：`finishSecondary`（`:831-857`）唤醒 redistributor、填充 `ml_processor_info_t`（phys_id/log_id/cluster_id/cluster_type/powergate_latency）、`ml_processor_register`；`startSecondary`（`:982-990`）起内核线程 `startThread`（`:955-980`），线程内 `processor_start`（`:961`）触发 `startCPU`。
4. **PSCI CPU_ON**：`startCPU`（`:1848-1896`）解析 PSCI conduit（`/psci` method，`smc`/`hvc`，`:860-873`），回写复位向量/`ResetHandlerData`/boot args/页表与 `cpu_data` 缓存行后，以 SMC64 `0xc4000003` 带 `affinity & 0xff00ffffff` 与复位向量入口发起 CPU_ON（`:1889`）。
5. **secondary 初始化**：`initCPU`（`:992-1053`）校验 MPIDR 与 affinity 一致（`:1002`）、唤醒 redistributor、安装中断处理、使能定时器、置上线位、自投 IPI 清 SIGPdisabled（`:1019`）；boot 核回睡路径同样自投 IPI（`:1035`、`:1052`）。
6. **末核完成回调**：`startThread` 计数 `started+1+skipped >= num_cpus` 时，若 `armcpu-edge!=0` 调用 `ml_cpu_init_completed()` 建立调度器 Edge 矩阵（`:967-973`），随后重定向 SPI。
7. **IPI 机制**：本机 SGI 无法送达 GIC（`ArmCpu.cpp:47` 注释），故 `armcpu-spi-ipi=1` 时 IPI 走软件挂起的 SPI `1004+core`（`kIpiSpiBase=1004`，`:213`）；`signalCPU`（`:1366-1402`）在 SPI-IPI 与 SGI1R 两条路径间选择（`:1391-1395`）。
8. **离线日志基线**：
   - `out/captures/20261227-052423-1bab120886/.../msgbuf.txt`：保留 `cpu_start() cpu 0..7` 与 `arm_cpu_init(): cpu 3,4,5,6,1,2,7 online`（7 个 secondary 全部上线，boot 核不重复列出）；同槽位 `peridot-epss: d0 voted idx=14 (2016000 kHz) ps=0xa->0xe`、`peridot-l3: voted idx=39`。
   - `out/captures/20261227-164539-445594ade7/.../slots.txt`：`[sigp] recovered=0`、`[idle] enter=0/0/0/0/0/0/0/0 disallowed=0/0/0/0/0/0/0/0`、`psci v10001 reset=0`。
   -  retained 20261227 启动分两批：03:31–13:54 为 `smp=1`（8 核，无 `cpumask`）；15:19 起为 `smp=1 cpumask=0xfd`（7 核，移除 cpu1）。`entry.json` 内核参数均无 `cpus=`。

### 1.3 对“历史 SMP panic / smp8-panic.log”的核实

- `out/logs/smp8-panic.log`（201s 快照）**不是内核 panic**：无 panic 字符串、无内核异常栈；`entry.json` 检查点 `unixnu_fileset_unmapped:before panic #1` 是 fileset 探针的阶段标签。快照内 `launchd`/`backboardd`/`SpringBoard` 线程处于 `syscall_410`/`mach_msg2_trap`，看门狗在 201s 记录 `event=0xff000000`（`smp8-panic.log:53-58`）。
-  retained captures 文本检索未发现 `Kernel panic`/`SIGPdisabled` 卡死/`deadlock`/`hung` 内核栈；`out/captures` 最新条目 `hardware_tested=false`、模式 `fileset-probe`，其槽位计数不能作为实机 SMP 已稳定运行的证据。
- 历史 `cpus=1` 单核配置见 `porting.toml:7、310、445、617`；现行 retained 启动参数已去除 `cpus=1`（见 1.2 第 8 点）。

### 1.4 刻意取舍（不作为缺陷计，仅记录其正确性与风险）

| 取舍 | 位置 | 说明与本次核对结论 |
| --- | --- | --- |
| 单核 `cpus=1` | 历史启动参数；`porting.toml:617` | 早期隔离变量用；现行 retained 启动已去除，与 `PeridotPower.cpp:171-172`（仅 `cpus=0` panic）一致。 |
| `cpumask=0xfd` 保留 cpu1 看门狗 | `board.toml:219-230`；`scripts/peridot-timed-test.py:244` | 定时器构建把 DT cpu1 留给 `peridot-timer.S` 进度看门狗，拓扑压缩到 7 核；非定时器构建把 cpu1 留给 XNU。`cpumask=` 在内核拓扑层压缩，与驱动级 `smp-skip-cpu`/`smp-mask` 是两条路径（见 D-04）。 |
| SPI 模拟 IPI | `ArmCpu.cpp:47、213、1391-1395` | 因 SGI 不到 GIC，IPI 由 `1004+core` SPI 软件挂起；中断处理 `:1339-1346` 识别该区间。 |
| 自 IPI 清 SIGPdisabled | `ArmCpu.cpp:1019、1035、1052` | 每个 secondary/boot 核在 `initCPU` 自投 IPI，触发内核首次取 IPI 回调以清除 `SIGPdisabled`；日志 `recovered=0` 表示之后未再出现需重试的 SIGP 目标。 |
| `armcpu-edge=1` | `board.toml:234`；`ArmCpu.cpp:967-973` | 末核调用 `ml_cpu_init_completed()` 建 Edge 矩阵；`edge=0` 时矩阵全禁，调度器一致性检查改为上报而非断言（`:964-965` 注释）。 |

---

## 2. 已确认缺陷（代码 / 配置 / 日志可直接证实）

### D-01　[P1] 运行时 DVFS/调频未接入，EPSS 仅在启动时一次性静态投票，无按负载的频率聚合

- **文件:行号**：`UniXNU-peridot/package/PeridotPower.cpp:63-64`（`describeDomains` 掩码/核数）；投票写入 `:114-122`（域内/每核 DCVS 行）、`:140-158`（L3 投票）；入口 `sheng_pmgr_run` `:165-167`；`porting.toml:551、561`（“不投票频率、调频/热策略未验证”）；Android 策略区间 `porting.toml:554`。
- **问题描述与证据**：
  - 三域 EPSS 基地址/掩码/核数硬编码：`base={0x17d91000,0x17d92000,0x17d93000}`、`mask={0x07,0x78,0x80}`、`domainCpus={3,4,1}`（`:63-64`），与 DTS 拓扑（E 3 核 / A720 4 核 / X4 1 核）一致。
  - 投票只在 `bsd_init` 调 `sheng_pmgr_run` 时做一次：`peridot-cpufreq=2` 把各域 normal 档（非 turbo）最大索引写入 `REG_PERF_STATE(0x320)`；`dcvsCtrl&1` 时补写域内每核行（`:121-122`）；L3 写 `0x17d90000+0x90`（`:155`）。此后**没有任何运行时按任务负载/调度负载聚合的频率投票或回读闭环**。
  - 日志实证：`peridot-epss: d0 voted idx=14 (2016000 kHz) ps=0xa->0xe dcvs=0x9b30`（052423 msgbuf）；Android 实测策略 `policy0 364.8-2016 MHz`、`policy3 480-2803.2 MHz`、`policy7 480-3014.4 MHz`（`porting.toml:554`），当前内核未按这些档位做动态调度。
  - 代码库内未见第二个 cpufreq/EPSS 运行时投票驱动；`kits/Sm8635Platform` 下为 GPU/GMU/SMMU/LLCC，不含 CPU 调频。
- **根因**：ApplePMGR 的 CPU 频率/簇投票路径在本移植中被桩化（见 D-02），XNU 调度器的 cpufreq/cluster 带宽投票未接到 EPSS；EPSS 只被当作只读诊断表 + 一次性 max 投票。
- **影响**：多核负载下核心频率钉在固件/normal 档，空闲/忙碌核之间无频率聚合；结合显示侧 CPU 回退拷贝，是“特别卡”在 CPU 调度/电源侧的主要贡献项之一。
- **建议修复**：
  1. 接通 PMGR 运行时投票：把调度器/簇的频率需求映射到 EPSS `REG_PERF_STATE` 与每核 DCVS 行，保留 OPP/turbo/热门控过滤（当前 `:105-108` 已跳过 turbo 行）；
  2. 先补实机遥测：各域当前频率、每核投票档位、DCVS 行回读、热/压降限制；
  3. 在调频闭环就绪前，文档与配置层明确“当前为固定档投票”，避免 `peridot-cpufreq=2` 被误读为动态调频已启用。
- **置信度**：高（代码与移植文档一致）。

### D-02　[P1] PMGR 核心/簇/空闲/上下电方法全部为 panic 桩，电源管理一旦回调即直接 panic

- **文件:行号**：`UniXNU-peridot/package/PeridotPower.cpp:26-37`（`enableCPUCore` 两个重载、`disableCPUCore`、`enableCPUCluster`、`disableCPUCluster`、`initCPUIdle`、`enterCPUIdle`、`exitCPUIdle`、`updateCPUIdle` 均转 `unsupported()`）；`unsupported` `:35-37` `panic("PERIDOT_PMGR_UNSUPPORTED %u", slot)`。
- **问题描述与证据**：
  - 上述 8 个覆写方法无任何板级实现，进入即 `panic`；结构体按 D17AP ABI 占位 `storage[0x738d8 - sizeof(IOPMGR)]`（`:19`），大小静态校验 `:42`。
  - 当前 SMP 上线走 `IOCPU`/`ArmCpu`（PSCI CPU_ON），不经 PMGR 核心使能接口，故 retained 日志中尚未观察到该 panic；但 XNU 的 ApplePMGR 在空闲合并、省电、热管理或簇上下电路径中若调用任一被桩方法，会直接停机。
- **根因**：板级 PMGR 仅完成 ABI 注册与 EPSS 表读取，电源控制/空闲/簇管理方法未实现即按“未知硬件操作即停”处理。
- **影响**：潜在 P0/P1 级 panic 源；在 SMP 空闲合并、热节流或未来热插拔接入时最先暴露。
- **建议修复**：
  1. 先明确这些方法在当前 native 路径下是否会被调用；若不会，把桩改为“记录未支持并返回成功/空闲”，避免被误触发即 panic；
  2. 随调频/空闲落地（D-01、D-03）接通对应实现；
  3. 补一条实机启动后 PMGR 方法调用计数遥测，确认哪些桩被走到。
- **置信度**：高（桩代码确认）；当前被触发的概率：中（取决于 ApplePMGR 探测/空闲路径）。

### D-03　[P2] 8 核空闲进入计数全 0，PSCI/WFI 空闲挂起在 retained 日志中无任何记录

- **文件:行号**：`ArmCpu.cpp:1197-1251`（`psciIdleEnter`）；早退分支 `:1200`（`gPsciCore==nullptr || gPsciResetEntry==0 → FALSE`）；空闲记账注册 `:786、:844`（`gStats || gPsciIdleInstalled`）；PSCI idle 开关解析 `:759、:771`；日志 `slots.txt` `[idle] enter=0/0/0/0/0/0/0/0 disallowed=0/0/0/0/0/0/0/0`。
- **问题描述与证据**：
  - 现行 `board.toml:194-255` 内核参数**未携带 `armcpu-psci-idle`**，因此 `gPsciIdleInstalled=false`，`psciIdleEnter` 在 `:1200` 直接返回 FALSE，核心不走 PSCI CPU_SUSPEND 掉电。
  - `[idle]` 行 8 个槽位 `enter`/`disallowed` 全 0；`idleNotify`（`:1063-1085`）虽可能因 `gStats`（`sheng-diag=1`）挂上，但只做记账，不代表空闲挂起路径被执行。
  - 两种可能：(a) PSCI idle 按设计未使能，核心始终走普通 WFI；(b) 空闲回调未正确挂上，或核心在快照时刻全部被占满。仅凭 retained 文本无法区分。
- **根因（待验证）**：`armcpu-psci-idle` 未在启动参数中开启；PSCI 掉电策略未接入调度器空闲合并。
- **影响**：空闲核不做 PSCI 级挂起，空闲核功耗/唤醒与簇级电源管理不可控；对“卡”的直接影响小于 D-01，但会放大空闲轮询与 IPI 开销。
- **建议修复**：
  1. 实机确认 `processor_idle`/空闲钩子是否被调用、WFI 与 PSCI idle 的实际进入次数；
  2. 在 PSCI 掉电策略验证通过后，按 canary→分簇逐步开启 `armcpu-psci-idle`，保留 `panel_off`/active GPU/调试会面守卫（`:1215-1229`）；
  3. 补每核 idle 进入/退出/拒绝原因遥测，避免 `enter=0` 无法区分“未使能”与“未走到”。
- **置信度**：中（计数为 0 的现象已确认；根因归属待实机确认）。

### D-04　[P2] 移除 CPU 的两条机制在板级注释与移植文档/脚本之间矛盾，误用 `smp-skip-cpu` 有 panic 风险

- **文件:行号**：`board.toml:219-230`（注释：`cpumask=` 拓扑压缩；`smp-skip-cpu=` 留下未 `processor_boot()` 的逻辑核，`check_all_cpus_are_done_starting` 判 `popcount == logical_cpu_max` 失败而 panic）；`porting.toml:555`（“Timer builds append `smp-skip-cpu=1` … 7 CPUs 上线”）；白名单 `scripts/peridot-timed-test.py:244`（同时列出 `smp-skip-cpu=1`、`smp-mask=0xfd`、`cpumask=0xfd` 等）；驱动过滤 `ArmCpu.cpp:516-525`。
- **问题描述与证据**：
  - 板级注释明确：拓扑层 `cpumask=` 会把移除的核从 `ml_topology_info` 中压缩；而驱动级 `smp-skip-cpu=` 只让 ArmCpu 不 probe 该核，内核仍认为该逻辑核存在，却从未 `processor_boot()`，调度器在“所有 CPU 是否启动完成”检查时 panic。
  - 但 `porting.toml:555` 仍把定时器构建描述为追加 `smp-skip-cpu=1`；脚本白名单也保留该选项。两条路径在文档中被混用。
  - retained 7 核启动（15:19 起）实际用的是 `cpumask=0xfd`（`entry.json` 内核参数），未用 `smp-skip-cpu`。
- **根因**：定时器构建（cpu1 看门狗）与非定时器构建的核剔除方式未在文档/脚本中统一；历史上 A/B 测试两套参数都跑过。
- **建议修复**：
  1. 统一口径：定时器构建移除 cpu1 一律走拓扑层 `cpumask=0xfd`；从脚本/文档中移除或明确禁用 `smp-skip-cpu=` 作为常规路径；
  2. 在 `ArmCpu::probe` 对“拓扑存在但驱动跳过”的情形补一次启动完成一致性告警/自检，避免静默留下未上线逻辑核；
  3. 校正 `porting.toml:555` 表述。
- **置信度**：中（文档矛盾已确认；panic 路径为板级注释与调度器检查逻辑推断，未见 retained 实机栈）。

### D-05　[P3] 移植文档对 `PeridotPower` 单核限制的描述已过时，与现行源码不符

- **文件:行号**：`porting.toml:553`（称 `PeridotPower.cpp:101` 强制 `cpus==1`，去掉 `cpus=1` 即 `panic("PERIDOT_PMGR_MODE")`）；现行源码 `PeridotPower.cpp:171-172`（`PE_parse_boot_argn("cpus",...) && cpus == 0` 才 panic；缺省/正值接受）。
- **问题描述与证据**：现行代码注释 `:168-170` 已说明“smp=1 启动去掉 `cpus=`，拓扑解析拒绝 `cpus=` 与 `cpumask` 同用并标记 config modified”，只拒绝 `cpus=0`。文档 553 行仍保留早期“`cpus==1` 强制、去单核即 panic”的结论，易误导 SMP 排障（把 PMGR 启动失败误判为单核限制）。
- **根因**：代码放宽后文档未同步更新。
- **建议修复**：更新 `porting.toml:553` 为“仅 `cpus=0` panic，缺省/正值接受”，并标注现行 SMP 启动不再携带 `cpus=`。
- **置信度**：高（已逐行比对源码）。

---

## 3. 待验证疑点（需实机或补充证据确认）

### S-01　[P2] `MAX_CPUS` 在两套补丁间取值不一致（8 与 16），需核对最终构建产物

- **文件:行号**：`patches/xnu/native-smp-secondary.patch:7-8`（`MAX_CPUS 4 → 8 /* sheng: SM8550 has eight cores */`）；`patches/xnu-12377/arm64-aff2-mpidr-and-16cpus.patch:36-37`（`MAX_CPUS 8 → 16`）；驱动槽位 `ArmCpu.cpp:32`（`ARMCPU_SMP_SLOTS=16`）；cpu_data 步长 `arm64-aff2...patch:25`（`16 * MAX_CPUS`）。
- **疑点描述**：`board.toml:95` 补丁系列同时包含 `arch:patches/xnu`（含 `native-smp-secondary`）与 `soc:patches/xnu-12377`（含 `arm64-aff2-mpidr-and-16cpus`）。若两套都改同一 `board_config.h` 的 `MAX_CPUS`，最终值取决于应用顺序（8 还是 16）；内核 `cpu_data`/拓扑数组大小、汇编 `cpu_data` 条目步长与驱动 16 槽索引必须一致。若内核 `MAX_CPUS=8` 而驱动按 16 槽写统计/亲和性数组，尾部槽位存在越界/未初始化风险。
- **建议核实**：解包最终 kernelcache，确认 `MAX_CPUS` 实际值、`cpu_data` 条目数与 `arm64-aff2` 步长；核对 `armcpu_smp_*[16]`、`gCore[16]`、`gCoreAffinity[16]` 等驱动数组与内核侧数组边界。
- **置信度**：中（补丁取值已确认；最终生效值与边界一致性需构建产物核对）。

### S-02　[P2] SGI1R 回退编码的 Aff 位段映射存疑；当前被 SPI-IPI 屏蔽，属潜在误投风险

- **文件:行号**：`ArmCpu.cpp:1375-1376`（`signalCPU`）、`:1173-1174`（`psciDebugKick`）、`:1471`（`armcpu_sgi_selfprobe`）、`:1513`（`armcpu_ipi_selftest`）。
- **疑点描述**：SGI1R 编码为 `((aff&0xff00000000)<<16) | ((aff&0xff0000)<<16) | ((aff&0xff00)<<8) | (1<<(aff&0xff))`。按 GICv3 `ICC_SGI1R_EL1`，TargetList 为 bits16-23、Aff1 为 bits8-15、Aff0 为 bits0-3；代码把 Aff2（`aff&0xff0000`）左移 16 位落进 TargetList 字段，位段对应关系需对照规格复核。本机 `gSpiIpi=1` 走 SPI-IPI，SGI1R 为死路径；一旦 `armcpu-spi-ipi=0` 回退 SGI，IPI 可能误投到错误核/簇。
- **建议核实**：对照 GICv3 规格校正 Aff0/Aff1/Aff2/TargetList 位段；在 SGI 可达的仿真/真机上跑 `armcpu_ipi_selftest`/`armcpu_sgi_selfprobe` 验证自投递与跨核投递。
- **置信度**：中低（位段按规格比对；SGI 路径未在本机实测）。

### S-03　[P2] 末核完成回调依赖全部 secondary 成功启动；任一失败被 park 后调度器可能等待完成

- **文件:行号**：`ArmCpu.cpp:969-973`（计数达标才 `ml_cpu_init_completed`）；失败记录 `:850`（register 失败 `armcpu_smp_fail=4`）、`:1002`（MPIDR 不符 `fail=1`，`parkCore`）、`:1003`（redistributor 唤醒失败 `fail=2`）。
- **疑点描述**：启动计数 `started` 每核加 1，达标条件 `started+1+skipped >= num_cpus`；若某 secondary 在 `ml_processor_register` 或之后阶段失败，驱动记录 `armcpu_smp_fail` 并 park（而非 panic），计数可能永不达标，`ml_cpu_init_completed` 不被调用，调度器 Edge 初始化/启动完成检查可能等待。当前 retained 8 核启动 7 个 secondary 全部 online（052423 msgbuf），未见失败；失败路径下的调度器行为需补证据。
- **建议核实**：读取 `armcpu_smp_step[]`/`armcpu_smp_fail[]`/`armcpu_smp_psci_rc[]` 槽位，确认失败核的止步阶段；补“某核失败时是否通知调度器跳过该核”的路径。
- **置信度**：中。

### S-04　[P3] SPI 外设路由的簇亲和性依赖 `cluster_type` 正确填充；回退到 boot 簇类型时可能误投

- **文件:行号**：`ArmCpu.cpp:434-470`（`spiSelectAffinity` 自动模式）、`:301-307`（`clusterType` 回退 `ml_get_boot_cluster_type()`）；簇类型来源 `peridot.dts:24-31`。
- **疑点描述**：自动模式收集在线非 boot 的 P 核，并在 ≥2 个时剔除编号最大的 P 核（Prime，cpu7）做轮转（`:450-459`）。若某核 ADT `cluster_type` 缺失，`clusterType` 回退到 boot 簇类型，可能把外设 SPI 投到 Prime 或错误簇。需确认拓扑解析已把 `unixnu,cluster-type` 带入 `ml_topology_info.cpus[i].cluster_type`。
- **建议核实**：实机读取拓扑各核 `cluster_id/cluster_type`，核对 SPI 路由掩码 `armcpu_spi_target_mask` 与实际在线 P 核一致；Prime 核（cpu7）是否被正确排除出轮转。
- **置信度**：中低。

### S-05　[P3] 域内每核 DCVS 行仅在 `dcvsCtrl&1` 时补写，否则 secondary 核留在固件默认投票

- **文件:行号**：`PeridotPower.cpp:114-122`（`voteThis` 与每核行循环）、`:72-73`（注释：bit0 置位时每核独立 perf_state 行，只写 row0 会留 secondary 核默认）。
- **疑点描述**：当 `REG_DCVS_CTRL(0xb0)` bit0 为 0 时，代码只写 row0，域内其余核留在固件默认档位；当前日志 `dcvs=0x9b30`（bit0=1），补写生效。跨档位/固件状态变化后是否漏写、每核行索引是否与 `domainCpus[d]` 对齐，需实机回读确认。
- **建议核实**：回读各域 `0x320` 起每核 perf_state 行，核对与 `domainCpus={3,4,1}` 一致；在 bit0=0 的固件状态下补写或显式记录“未写每核行”。
- **置信度**：中。

### S-06　[P3] 延迟 IPI 不可取消：GIC 无延迟信号，取消请求只计数，冗余唤醒无法回收

- **文件:行号**：`ArmCpu.cpp:1407-1412`（`signalCPUDeferred` 立即发 IPI）、`:1414-1418`（`signalCPUCancel` 仅累加 `cancelled`）；注释 `:1404-1406`；日志 `X2 IPI k297329 r296906`（kernel.rings.txt:25）。
- **疑点描述**：调度器唤醒空闲核的延迟 IPI 在 GIC 层无法撤回，取消时找不到已发出的信号；所有延迟请求都立即投递。29.7 万级 IPI 计数说明 IPI 流量可观，无法回收的取消请求会带来冗余跨核唤醒。这是已知硬件取舍，需实机评估其对调度时延/功耗的影响。
- **建议核实**：统计 deferred 请求数、cancel 数、IPI 收发时延分布；若冗余唤醒显著，再评估是否在驱动层做短暂合并/延迟投递窗口。
- **置信度**：中。

### S-07　[P3] 架构定时器中断计数与调度 tick 对齐缺少实机遥测；DT 无独立 timer 节点

- **文件:行号**：`ArmCpu.cpp:157`（虚拟定时器 PPI 27）、`:1806-1810`（`enableCPUTimeBase` 切 `cntv_ctl_el0`）、`:1323-1330`（中断处理中 PPI27 → `rtclock_intr`）；补丁 `patches/xnu/architectural-timer-entry.patch`；`sm8635.dtsi` 无 timer 节点（继承 stock DTB）。
- **疑点描述**：定时器入口补丁已合入，但 retained 槽位未见每核定时器中断计数与调度 tick 对齐的实机统计；`kSgiPpiEnable = 1 | (1<<27)`（`:211`）使能 SGI0 与 PPI27。需确认各核虚拟定时器在 secondary 上线后确实中断、`rtclock` 节拍正常。
- **建议核实**：读取 `armcpu_core_timer[]`/`timerTaken` 计数与 `rtclock` 节拍；在 `armcpu-spi-ipi`/自 IPI 路径下核对每核定时器不丢失、不风暴。
- **置信度**：低（缺实机计数）。

---

## 4. 配置项一致性与回退行为核对表

| 配置/参数 | 位置 | 现状 | 核对结论 |
| --- | --- | --- | --- |
| `smp=1` | `board.toml:231` | 启用 secondary 启动 | 与 `ArmCpu.cpp:514、518` 门控一致；retained 8 核/7 核启动均带 `smp=1`。 |
| `armcpu-spi-ipi=1` | `board.toml:232`；`ArmCpu.cpp:47、213、1391` | IPI 走 SPI `1004+core` | SGI 不到 GIC 的取舍；SGI1R 回退编码存疑（S-02）。 |
| `armcpu-self-ipi=1` | `board.toml:233`；`ArmCpu.cpp:1019、1052` | 每核 initCPU 自投 IPI 清 SIGPdisabled | 日志 `recovered=0`；机制在位，未观测到重试。 |
| `armcpu-edge=1` | `board.toml:234`；`ArmCpu.cpp:967-973` | 末核调 `ml_cpu_init_completed` 建 Edge 矩阵 | 末核达标计数依赖全部 secondary 成功（S-03）。 |
| `peridot-cpufreq=2` | `board.toml:235`；`PeridotPower.cpp:114-158` | 三域 + L3 一次性 max 投票 | 名实需注意：非运行时动态调频（D-01）。 |
| `cpumask=0xfd` | 7 核启动 `entry.json`；`board.toml:224-230` 注释 | 拓扑层移除 cpu1（看门狗保留） | 与 `smp-skip-cpu` 路径文档矛盾（D-04）。 |
| `cpus=` | 现行 retained 启动无；`PeridotPower.cpp:171-172` | 仅 `cpus=0` panic | 文档 553 行过时（D-05）。 |
| `armcpu-psci-idle` | 未出现在 `board.toml:194-255` | PSCI 空闲掉电未使能 | 空闲计数全 0（D-03）。 |
| PSCI conduit | `sm8635.dtsi:31`（`method="smc"`，psci-1.0）；`ArmCpu.cpp:860-873` | SMC 调用 | 日志 `psci v10001`；CPU_ON/CPU_SUSPEND 走同一 conduit。 |
| GIC 地址/stride | `sm8635.dtsi:41-49`（dist 0x17100000、re dist 0x17180000、stride 0x40000）；`ArmCpu.cpp:552-556` | stride 白名单 0x20000/0x30000/0x40000 | 与 DTS 一致；非法 stride 回退 0（自动探测）。 |
| 启动看门狗 | `BootWatchdogPolicy.c`；`board.toml:253`（`sheng-disable-watchdogd=1`）；`peridot-timer.S` | 禁用 watchdogd；硬件看门狗后端未实现 | 非内核硬件看门狗；`gunyah watchdog left unarmed; CPU1 watchdog is the recovery bound`（kernel.rings.txt:159）。 |
| `sheng-autoreset=415` | `board.toml:236`；`entry.json` `sheng_autoreset_seconds=415` | 超时自动回 bootloader | 诊断复位，不代表内核看门狗已武装。 |

补丁侧：`native-smp-secondary.patch` 提升 `MAX_CPUS` 并打开 secondary 启动；`arm64-aff2-mpidr-and-16cpus.patch` 处理 Aff2 MPIDR 与 16 核 cpu_data 布局（S-01）；`native-at-par-sync.patch` 在 AT 指令后读 `PAR_EL1` 前补 ISB（内存序修正，属 MMU 侧）；`architectural-timer-entry.patch` 接入架构定时器入口。本次未发现补丁内直接改动调度器负载均衡/簇间迁移策略的内容；`connectivity-tg-isolation`/`ui-critical-tg-ageout`/`jetsam-thread-wake-guard`/`swapin-io-priority` 为线程组/优先级范畴，与 SMP 启动正确性无直接耦合。

---

## 5. 结论摘要与优先级排序

1. **8 核 SMP 启动链路在代码层完整，retained 证据显示 7 个 secondary 均可上线。** 探测门控、PSCI CPU_ON、MPIDR 校验、redistributor 唤醒、SPI 模拟 IPI、自 IPI 清 SIGPdisabled、末核 Edge 回调均在位；8 核启动 msgbuf 记录 `cpu_start 0..7` 与 7 核 `online`。当前未见 retained 实机内核 panic。
2. **CPU 调度/电源侧最主要的卡顿缺口是运行时调频未接入（D-01）。** EPSS 仅启动时一次性静态 max 投票，无按负载的频率聚合；空闲核不掉电（D-03）。多核负载下核心频率与空闲状态不由调度器管理，是“特别卡”在 CPU 侧的首要待办。
3. **PMGR 电源桩是潜在 panic 源（D-02）。** 核心/簇/空闲/上下电方法全部 `panic` 桩，当前走 IOCPU/ArmCpu 路径暂未触发，但空闲合并/热管理/热插拔一旦回调即停机；应先改为安全降级或尽快接通。
4. **核剔除机制与 `MAX_CPUS` 两处一致性需在构建/文档层收口。** `cpumask` 与 `smp-skip-cpu` 文档矛盾（D-04），`MAX_CPUS` 8/16 待最终产物核对（S-01）；SGI1R 编码、末核失败计数、SPI 簇亲和性、每核 DCVS 行、延迟 IPI、定时器计数等疑点（S-01～S-07）需实机遥测复核。
5. **现有离线证据不足以判定实机调度正确性。** captures 多为 `fileset-probe`/回放，缺每核频率、空闲进入、IPI 时延、簇间迁移与调度 tick 对齐统计；7 核看门狗构建与真 8 核构建的对比证据不足。

**优先级建议（先 P1 后 P2/P3）**：D-01（接通运行时 DVFS 投票与遥测）→ D-02（解除 PMGR panic 桩或安全降级）→ D-03（确认并按需开启 PSCI 空闲挂起）→ D-04/S-01（统一核剔除机制、核对 `MAX_CPUS` 与数组边界）→ S-02～S-07（SGI 编码、失败计数、SPI 亲和性、DCVS 每核行、延迟 IPI、定时器计数实机复核）→ D-05（更新过时文档）。

---

## 6. 证据缺口（本次未能确认的部分）

- **无实机当前调度遥测**：未见每核频率/档位、空闲进入/退出、IPI 收发时延与丢包、簇间迁移/负载均衡、调度 tick 对齐的统计；D-01、D-03、S-06、S-07 的定量结论受此限制。
- **`MAX_CPUS` 最终值未核对**：未解包 kernelcache，无法确认 `MAX_CPUS=8` 还是 16，以及驱动 16 槽数组与内核 `cpu_data` 边界是否一致（S-01）。
- **7 核看门狗构建与真 8 核构建对比不足**：20261226 的 smp7/smp8 捕获目录在本地已不保留；`smp7-cpumask.log`、`smp7-p2/p3/p4` 等仅有报告文本，缺少对应 `msgbuf`/`slots` 佐证。
- **PSCI idle 是否被调用未证实**：`armcpu-psci-idle` 未开启，`enter=0` 无法区分“未使能”与“空闲回调未走到”（D-03）。
- **SGI 路径未实测**：本机走 SPI-IPI，SGI1R 编码未经真机/仿真投递验证（S-02）。
- **检查脚本未运行**：`drivers/ArmCpu/tests/`（`armcpu_psci_idle_host.c`、`armcpu_sleep_host.c`）及相关 host 自测为只读审查对象，本次未执行其断言；PSCI 空闲/睡眠不变量结论以静态阅读为准。
- **GIC/定时器 DT 细节**：`sm8635.dtsi` 无独立 timer 节点，定时器中断号/PPI 继承 stock DTB；本次未对照 stock DTB 复核 PPI 分配（S-07）。
