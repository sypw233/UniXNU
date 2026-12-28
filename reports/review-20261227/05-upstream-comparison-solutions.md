# 05 — 上游/参考仓库对比与可落地优化解决方案（CPU 调度 / GPU 驱动 / 屏幕显示 / 引导链）

- 日期：2026-12-27
- 对象：UniXNU peridot（SM8635，Adreno 735/740，iOS 27.0.1 24A446 内核 ABI 移植）
- 来源：`01-cpu-scheduling.md`（5 已确认 + 7 疑点）、`02-gpu-driver.md`（8 已确认 + 12 疑点）、`03-display.md`（9 已确认 + 7 疑点）、`04-boot.md`（9 已确认 + 6 疑点），合计 **31 项已确认缺陷 + 32 项待验证疑点**。
- 读取方式与约束：对已有仓库仅执行 `git fetch`（upstream/origin/子模块）与只读的 `log/show/diff`，**未在用户工作树执行 pull/merge/rebase/checkout/reset，未修改任何源码/配置**（`F:\other_project\UniXNU` 40 项未提交改动、`F:\other_project\UniXNU-peridot` 未提交改动均原样保留）；参考仓库以 `git clone --depth 1 --no-recurse-submodules` 克隆到 `F:\other_project\_refs\`；未执行构建、测试、fastboot、adb 或真机命令。
- 引用格式：`仓库 @ shortSHA — 文件:行号`。上游驱动新提交的行号以 `git show <commit>:<path>` 定位（即该 commit 版本）；peridot 侧行号沿用 01–04 号报告（peridot 快照与 UniXNU 子模块本地基线一致）。
- 本次新增产物：本报告；`F:\other_project\_refs\` 下 15 个参考仓库浅克隆与 `_refs\_sections\{cpu,gpu,display,boot}.md` 分节草稿。

---

## 0. 执行摘要（最重要的 12 条）

1. **四条线上游/参考仓库没有 P0 级「一击致命」修复；但有 5 组可以「直接吃」的上游提交**：Adreno740 `1a52bb3`（owned-coherent 默认开）+ `7bc4d61`→`f24b2ab`→`e28e82b`→`b19dad6`→`8518725`→`5541832`（抢占/恢复整组修复）；GopFramebuffer `3d84569`/`3ff6eb4`/`379eaa8`/`94af491`/`0e2a917`（UBWC/多层/VBlank/PM standby 硬化）；NativeMetal `5a3b1bf`/`100be55`/`f1194d1`（三缓冲默认、纯 GPU CSC、scanout 取消）；ArmCpu `cec5600`+`3c8744f`（默认开 SMP/self-ipi/spi-ipi、IRQ 风暴保护）；DarwinBoot `e27fa7b`（Entry.S PoC clean）。**peridot 的驱动快照落后整代（本地 `0bd6c5e`/`c24022f`/`7b8620c`/`13a27d4`/`28bf7ae`）**。
2. **G1（GPU SPI 332 中断）：不是驱动缺陷，是板级门控 + GIC 路由未打通。** 上游驱动中断唤醒路径早已就绪；uke `GpuPowerProbe.cpp:789`、braveark `:635`、yyx2025-vermeer `:710` 都**无条件** `armcpu_spi_attach(332, …)`，只有 peridot `GpuPowerProbe.cpp:859-874` 默认 `sheng-gpu-irq=0` 关闭；DT 依据 `sm8635.dtsi:84` `interrupts=<0 0x12c 4 0>`（SPI 300→INTID 332）。需先补齐 GIC 读回诊断定位 `readback=a003`。
3. **G3（双环抢占）上游已有一整套针对性修复**（`7bc4d61` IFPC 前置关闭→`f24b2ab` MARKER 0x100 先于 YIELD→`e28e82b` Ring1 OOB 竞态/forgetVm 串行→`b19dad6` 死抢占守卫→`8518725` recovery replay 前证 ring0 空闲→`5541832` 回收死 idle-return 抢占）；peridot 快照全部落后。**更正 02 号报告**：上游切换看门狗常量是 1 s / 2 s（`Submit.h:181-184`），不是 10 s；快照 `Submit.h:170-171` 已对齐。
4. **G4（GMU delta `0x6a000`）上游 main 仍未修**（`Service.cpp:173-174` 仍写死）；但同文件 `:366-367` 已从 `gmu_base-gpu_base` 算 `delta=0x68000` 喂给 Timer；uke 板级早已用 `0x68000`。改为复用板级 delta，0.2 天。
5. **D-01/D-02（显示卡顿主因）上游未消除整面 flush**（`GopFramebuffer@526b52c NativeLegacyDisplay.cpp:4961` 仍整面 `flush_dcache64`）；方向是 owned-coherent（`Adreno740 1a52bb3` fail-closed，须板级证明 IO 一致性）以及把**已存在**的 GPU 转换 kernel（`peridot/drivers/AdrenoMetal/shaders/scanout_convert.ll:12-66`）接上热路径；三缓冲默认开、YCbCr CSC、UBWC4 解配都在 **NativeMetal**（peridot 仍用 deprecated AdrenoMetal，不迁移吃不到）。
6. **D-03（DPU 后端）是社区共性未竟工程**：上游共享驱动只有抽象 ops + weak 钩子，三个上游分支 `feat/ubwc-scanout-4`(`c4ac0aa`)、`chore/ubwc-4-submodule-pins`(`94f59b4`)、`feat/dpu-multilayer`(`e04616c`) 都**不含** concrete Qcom DPU 寄存器后端。唯一真实直扫参照是 uke `84197ad`（`NativeUfs.cpp:1772-1775`、`:1747`、`:1485-1490`，偏移见 `docs/DPU-PORT.md`：VIG0 `+0x4000`/VIG1 `+0x6000`/CTL flush `+0x15018`），但 uke 仍早期（~10–30 fps、有撕裂/占位），且偏移不能直接套 peridot（需 stock DTB 考古）。
7. **D-04（vblank/背光/standby/UBWC 全空桩）参照有限**：uke 背光走 `AppleARMBacklight.cpp`+`Wn8030.c`；OnePlus-Ace5 `aaa100d` 只有 DSI0 DCS 0x28/0x29 面板开关机（`ios16/display/giulia_display_power.inc`，非背光档位）；其余 GOP 设备背光均未实现。刷新率默认靠 weak `native_legacy_refresh_hz()`（`NativeLegacyDisplay.cpp:406-408`，默认 120）与 `hw.unixnu_panel_hz`（`NativeAdrenoMetalV2.mm:3205-3221`）覆盖。
8. **CPU D-01（运行时 DVFS）13 个参考仓库只有 uke 一套闭环**：`UniXNU-uke @ 84197ad package/CpuFreqProbe.cpp` mode 4 busy-load governor（`:614-824` 主循环、`:604-612` 写档、`:744-747` E 簇下限、`:763-770` 降频迟滞、`:525-561` boost 准入、`:563-568/:752-761` 热封顶、`:785-805` 内存 BCM 分级）；**前置**需补处理器 idle 访问器补丁（uke `patches/xnu-12377/zzye-sheng-cpu-idle.patch`），peridot 补丁集缺失。其余参考（amiaxf `hakios.cpufreq.c`、braveark、yyx vermeer、zeta）均是一次性最高档投票或仅热降档。
9. **CPU D-02（PMGR 8 个 panic 桩）没有任何参考实现**；社区共识是「默认不注册 + panic 前写观测槽」：uke `ShengPlatformPower.cpp:37-45/:71/:28-29`、braveark `:36-44/:70`、komodo、yyx vermeer 同一模板。peridot 反而在 `board.toml:239` 显式 `sheng-pmgr=2` 且桩无观测槽——应先补计数遥测再降级为记录+返回成功。
10. **BOOT-B01（`smp-skip-cpu=1` 兜底）是 peridot 独有**：全 `_refs` 14 仓 + 上游 main grep `smp-skip` 零命中；muyu（`unixnu-for-muyu @ a607e67 board.toml:687`）、uke（`board.toml:377`）、amiaxf（`loader.c:3030`）均走 `smp=1`+`cpumask=`。直接删除 `build-peridot-entry.py:583-586` 兜底并在缺拓扑参数时 `parser.error`（0.5h，低风险）。
11. **BOOT-B02/S-04（1000 字节）截断点已定位：是 host 硬报错，不是静默截断**。`UniXNU @ 9c280a2 — scripts/unixnu/payload.py:45-54`（`:52-53` `len>1000` raise）、`pipeline.py:12,59-61`（`>=1000` reject，放行到 999）；固件 `BootArgs.h:21` 缓冲 1024、`DarwinBoot.c:653` 拒收 1023。三处边界不一致（1000/999/1023）需收敛为单一常量；未发现任何尾部 token 丢弃逻辑。
12. **BOOT-B04/S-05（固件裁剪项回补）有现成参照**：`UniXNU-chenfeng27 @ a108e04 — scripts/verify-loader/DarwinBoot.c:667-673,719-720,1288-1289` 是最贴近上游 `DarwinBoot @ e27fa7b` 的副本（含排除区间扣除与视频字节溢出保护）；peridot 与 hoshikv/komodo 同属旧裁剪快照；排除区间在**所有**设备仓 ADT 侧均未接线。另：上游 `e27fa7b` 的 `Entry.S` PoC clean（`:30,82-105`）尚未回补。

---

## 1. 拉取结果与参考仓库清单

### 1.1 已有仓库 fetch 结果（只 fetch，未动工作树）

| 仓库 | 本地 HEAD / 状态 | 拉取结果 |
|---|---|---|
| `F:\other_project\UniXNU`（主仓） | `9c280a2` 2026-12-27 02:10，40 项未提交改动（原样保留） | `upstream/main`=`fed8ee0`（2026-12-27 21:16），比本地多 10 个提交：`fed8ee0` docs、`e839161` Merge PR #457、`afbbc2c` chore(submodules): bump Adreno740/GopFramebuffer/NativeMetal、`1fdfbc5`、`988d8af`、`e1a0c0b` feat(xnu-12377,drivers,ipsw): upstream generic patches, 128-job IPSW support, and driver submodule bumps (#450)、`1938361`、`191a210`、`ef97191`、`ccd2dc1`；已 fetch 相关分支：`origin/feat/ubwc-scanout-4`=`c4ac0aa`(2026-12-19)、`origin/chore/ubwc-4-submodule-pins`=`94f59b4`(2026-12-19)、`origin/feat/dpu-multilayer`=`e04616c`(2026-12-25)、`origin/chore/bump-driver-pins-20261220`=`8ae7372`、`origin/chore/bump-nativemetal-pr80`=`c93fb4e`；`origin/peridot/ios27`=`d97693c`(2026-12-26) |
| 子模块 `UniXNU/drivers/ArmCpu` | `13a27d4` | `origin/main`=`3c8744f`（#16 IRQ storm；+`cec5600` #15 默认开 smp/self-ipi/spi-ipi） |
| 子模块 `UniXNU/drivers/Adreno740` | `0bd6c5e` | `origin/main`=`9bf9160`（12-27，含 PR #48/#47/#45/#44/#43/#41） |
| 子模块 `UniXNU/drivers/GopFramebuffer` | `c24022f` | `origin/main`=`526b52c`（12-27，PR #32/#30/#29/#28/#26） |
| 子模块 `UniXNU/drivers/NativeMetal` | `7b8620c` | `origin/main`=`6e484f5`（12-27，PR #140/#137） |
| 子模块 `UniXNU/drivers/DarwinBoot` | `28bf7ae` | `origin/main`=`e27fa7b`（12-27，#15 PoC clean） |
| 子模块 `UniXNU/drivers/AdrenoMetal` | 工作树可用 | 已 fetch（未检出与 AdrenoMetal 相关的上游新提交） |
| 子模块 `kits/XnuPrelink` / `kits/ArmSmmu4K` / `kits/AdrenoFirmware` / `kits/AdrenoPM4` / `kits/AirNir` / `kits/VerifiedRoot` | 本地已同步（XnuPrelink `0ac4483`、VerifiedRoot `974f043`） | 已 fetch，无新提交需合并 |
| `F:\other_project\UniXNU-peridot` | `18102a7` 2026-12-27 07:21（未提交改动原样保留） | `origin` 已 fetch（无新提交自动合并） |
| `F:\other_project\UniXNU-uke` | `84197ad` 2026-12-06 | `origin/main` 已 fetch，与本地无差异 |
| `F:\other_project\NativeMetal` | `d3eaca6` 2026-12-02 | 已 fetch origin |
| `F:\other_project\UniXNU-sm8635-common` | `54435c9` 2026-12-27 | 无 remote（本地仓，未 fetch） |

### 1.2 参考仓库清单（统一编号，后文矩阵引用）

| 编号 | 仓库（URL） | 最新 commit / 日期 | SoC / 板 | 完成度亮点（与四领域相关） |
|---|---|---|---|---|
| R1 | Echo76945/unixnu-for-muyu — https://github.com/Echo76945/unixnu-for-muyu.git | `a607e67` 2026-12-22 | SM8635 / Adreno 735，小米平板 7 Pro（**与 peridot 同 SoC 最接近的兄弟板**） | 已到桌面；README 称 A735 原生 GPU 路径 300 s 无 GPU recovery。`board.toml:687` `smp=1 armcpu-spi-ipi=1`（无 smp-skip-cpu）；显示参数 `sheng-fb-gpu=1`、`fb-bgra=1`、`sheng-gpu-owned-coherent=1`、`sheng-backlight=1`、`sheng-vsync=60`、`ubwc_version=4`、`sheng-gpu-preempt=2`、`sheng-gpu-dcvs=1`、`gpu-pool=1`；`[gpu]` 已填 `gmu_pool_base=0xc8000000 / 0x2000000`（ADT/UEFI 仍 TODO）。**无 DPU 后端，仍 GOP/legacy**；板级源码在 git bundle 内未解包。 |
| R2 | Allenwdk/UniXNU-uke（本地 `F:\other_project\UniXNU-uke`）— https://github.com/Allenwdk/UniXNU-uke | `84197ad` 2026-12-06 | gen71100（A732，同 chip id） | **被验收的 GPU 基线 + 唯一 runtime cpufreq governor + 唯一 concrete DPU 直扫参照**。`GpuPowerProbe.cpp:789` 无条件 attach SPI 332；`board.toml:325` preempt=2、`:339` dcvs=1、`:367` gpu-pool=1、`:130-131` GMU 池；`package/CpuFreqProbe.cpp`（971 行，mode 4 busy-load governor）；`ShengPlatformPower.cpp:37-45/:71` panic 桩默认不注册+观测槽；`drivers/ShengUfs/NativeUfs.cpp:1772-1775/:1747/:1485-1490` DPU 阶段-1 映射、`package/DpuProbe.cpp` 探针；背光 `AppleARMBacklight.cpp`/`Wn8030.c`；`docs/VSYNC-ADT-ALIAS-20261111.md`（bootarg 别名教训）。 |
| R3 | Allenwdk/UniXNU-sm7675-common — https://github.com/Allenwdk/UniXNU-sm7675-common.git | `00ade5a` 2026-12-02 | SM7675 公共层 | A732/A735 GMU ops、GPU SMMU kit（`ShengGmu*.c`、`ShengGpuSmmu.c`）、`QcomRpmh`（RPMh BCM 传输）；**无 CPU 调频/EPSS 驱动，无显示节点**。 |
| R4 | WaLymT/UniXNU-sm8635-common — https://github.com/WaLymT/UniXNU-sm8635-common.git（本地同源 `54435c9`） | `e5e55fc` 2026-11-17 | SM8635 公共层 | `dts/sm8635.dtsi:84` GPU `interrupts=<0 0x12c 4 0>`、`:93` GMU hfi/gmu、`:99` `sm8635-smmu-500`；GICv3/CPU 节点；`kits/Sm8635Platform`（GMU/GPU SMMU/LLCC）；无 CPU DVFS/PMGR，无显示节点。 |
| R5 | hoshikv/UniXNU-peridot — https://github.com/hoshikv/UniXNU-peridot.git | `110dfa9` 2026-11-12 | SM8635 / peridot | 同设备早期并行快照：裁剪版 `DarwinBoot.c`（920 行，与本地同样缺排除区间/溢出保护）、`make-peridot-adt.py`、`d22ap_identity` 链；`drivers/*` 为空子模块；无显示/GPU 新实现。 |
| R6 | slayedkaito/xnu-kernel-peridot-amiaxf — https://github.com/slayedkaito/xnu-kernel-peridot-amiaxf.git | `f393a26` 2026-11-21 | 标题 POCO X5 Pro/642L，文档称 SM8635（口径混杂） | 独立 hakios XNU：`xnu/files/osfmk/arm64/psci_smp.c`（SMP 启动、`AFFINITY_INFO` 轮询 `:346-355`、次级核故障记录 `:73-76`）、`gic_v3_irq.c:151-160` 正确 SGI1R 位段、`drivers/power/hakios.cpufreq.c`（探测时一次性最高档）；`xnuloader/loader.c:51` `BOOT_LINE_LENGTH 608`、`:3026-3045` 分词识别 `cpus=`/`cpumask=`；GOP 1220×2712@120Hz。 |
| R7 | tattwamashi/UniXNU-braveark — https://github.com/tattwamashi/UniXNU-braveark.git | `76873f1` 2026-10-22 | SM8635 cliffsp / A735 | `GpuPowerProbe.cpp:635` 无条件 attach 332；`ShengPlatformPower.cpp:36-44/:70` 同 uke 模板；`CpuFreqProbe.cpp` 74 行静态；面板 1840×2880 DSC；`BravearkLastLog`/`BravearkPreflight`；无 `[gpu]` 表、无 GPU 上机。 |
| R8 | AodingGHS/UniXNU-chenfeng27 — https://github.com/AodingGHS/UniXNU-chenfeng27.git | `a108e04` 2026-12-14 | SM8635（Civi 4 Pro） | **本轮最完整的 DarwinBoot 副本** `scripts/verify-loader/DarwinBoot.c:667-673,719-720,1288-1289,1343-1346`（含排除区间扣除+视频溢出保护）；`scripts/build-platform-sleep-stub.py`（`arm64_platform_sleep_hook` 弱桩）；设备树 8 核仅启 CPU0，无 GPU。 |
| R9 | none24smu/UniXNU-zeta — https://github.com/none24smu/UniXNU-zeta.git | `6a47d07` 2026-12-25 | SM8475 / A660 | 已到 Home Screen（双屏）；`CpuFreqProbe.cpp`（344 行，静态 mode 3 + tsens 温度逐级降档 `:191-200`）；Metal over Turnip，慢、部分效果错误。 |
| R10 | tycykp/UniXNU-OnePlus-Ace5 — https://github.com/tycykp/UniXNU-OnePlus-Ace5.git | `aaa100d` 2026-10-24 | SM8650 | `docs/DISPLAY_POWER.md`、`ios16/display/giulia_display_power.inc`（DSI0 DCS 0x28/0x29 面板开关，内核 `3b6b4e1`）；GPU 仅准备服务；无 CPU 调频。 |
| R11 | zzweiqing/UniXNU-nabu — https://github.com/zzweiqing/UniXNU-nabu.git | `54b4f98` 2026-11-02 | SM8150 / A640 | `platform/NabuBootPMGR.cpp:35-46` panic 桩；`scripts/nabu_armcpu_source.py` 从 DTS `virtual-timer-intid` 解析定时器 INTID；GOP+GPU 合成。 |
| R12 | Lux12138/unixnu-nabu — https://github.com/Lux12138/unixnu-nabu.git | `156163f` 2026-11-17 | SM8150 | 已到桌面；GPU scanout `P4/PF` 生效但**每帧 CPU 16 MiB blit 到 GOP，3.5–7 fps**（CPU blit 带宽同类旁证）；`drivers/ArmCpu/ArmCpu.cpp:709-712` 与 peridot 相同的 SGI1R 坏编码；`0016-nabu-smp-8core.patch` MAX_CPUS=8；`native_ufs_dpu_map` 仍返 0 桩。 |
| R13 | Trijal08/UniXNU-komodo — https://github.com/Trijal08/UniXNU-komodo.git | `70c3ed2` 2026-10-26 | Tensor G4 | `ShengPlatformPower.cpp:36-44/:70` panic 桩；`drivers/DarwinBoot/.../DarwinBoot.c`（692 行旧裁剪快照）；`board.toml` 普通 SGI IPI 路径；ArmCpu 子模块未克隆；高通 GPU 全关。 |
| R14 | mansar1337/UniXNU-vermeer — https://github.com/mansar1337/UniXNU-vermeer.git | `d4dbb36` 2026-10-21 | SM8550 | 仅构建基线；无调频/PMGR/GPU 源码。 |
| R15 | yyx2025/UniXNU-vermeer — https://github.com/yyx2025/UniXNU-vermeer.git | `4d269f1` 2026-10-29 | SM8550 / Redmi K70 | `GpuPowerProbe.cpp:710` 无条件 attach 332；delta `0x6a000`（`:258/260/284/318`）；`ShengPlatformPower.cpp:36-44` panic 桩；`CpuFreqProbe.cpp` 155 行静态；`sheng-fb-gpu=1`；`armcpu-spi-ipi=1`。 |
| R16 | Allenwdk/NativeMetal（本地 `F:\other_project\NativeMetal`）— https://github.com/Allenwdk/NativeMetal.git | 本地 `d3eaca6` 2026-12-02；子模块 `origin/main=6e484f5` | — | 新 GPU/Metal 驱动；peridot 快照**无 NativeMetal 目录**（仍用 deprecated AdrenoMetal）。新提交 `5a3b1bf`/`100be55`/`f1194d1`/`b41ac01`/`bf2a094`/`3746f37`。 |
| R17 | IssacL04/UniXNU-Pagani_SM8750（**未克隆，未能确认**） | 记录于 R5 文档 `ba694e1b` | SM8750 | 文档记载 SCMI governor、`pagani-cpufreq=2`、热/触摸/启动策略；源码未在本次范围，细节无法确认。 |
| R18 | Allenwdk/ArmCpu（子模块上游）— https://github.com/Allenwdk/ArmCpu.git | 本地 `13a27d4`；`origin/main` `3c8744f` | — | `cec5600`(#15 默认开 smp/self-ipi/spi-ipi)、`3c8744f`(#16 IRQ 风暴保护：16384 净投递 mask SPI、200000 硬顶 panic)。 |

> 未拉取/未能确认：R17 Pagani 源码；R13 komodo 的 ArmCpu 子模块；R5/R7/R11/R14/R15 等浅克隆内 submodule 为空；R1 muyu 板级源码在 git bundle 内（只可读 `board.toml`/文档）；上游 `UniXNU-sheng@33e941a`、`UniXNU-caihong@fef30ed58e` 未克隆。

### 1.3 上游驱动相对 peridot 快照的提交差距（子模块，均无冲突可只读 cherry-pick/升级 pin）

| 子模块 | peridot/本地基线 → origin/main | 关键新提交（主题） | 覆盖的审查问题 |
|---|---|---|---|
| Adreno740 | `0bd6c5e` → `9bf9160` | `1a52bb3` owned-coherent 默认 0→1；`7bc4d61` emitPrologue 先关 IFPC；`e28e82b` UBW0 unpair + IFPC/Ring1 抢占/forgetVm OOB 竞态；`f24b2ab` MARKER 0x100 先于 YIELD；`8518725` recovery replay 前证 ring0 空闲；`b19dad6` 死抢占守卫/UBW4-0 unpair；`5541832` 回收死 idle-return 抢占；`f91b71b`/`320bac6` scanout 取消等待 aborted | G2/G3/G5/G8-S4 |
| GopFramebuffer | `c24022f` → `526b52c` | `3d84569` 多层 CTL_FLUSH 串行+UBWC layout 同步；`3ff6eb4` iOS27 layer transform/EDR/UBWC dry-run；`379eaa8` UBWC anchor PA 缓存；`94af491` HW VBlank CoarseOvershoot + frameCounter 前 arm；`0e2a917` PM standby lock DAG/延迟物理 wake/GOP copy 保护 | D-01/D-04/D-05/UBWC |
| NativeMetal | `7b8620c` → `6e484f5` | `5a3b1bf` 默认开 ca-triple-buffer（除非 `=0`）；`100be55` 纯 GPU YCbCr CSC/UBWC4 unpair/air-v3 缓存；`f1194d1` 取消 scanout 等待/UBWC companion 生命周期 | D-02/D-09/G5/S4 |
| ArmCpu | `13a27d4` → `3c8744f` | `cec5600` 默认开 smp/self-ipi/spi-ipi；`3c8744f` runaway IRQ 风暴保护（mask SPI + 硬顶 panic） | CPU-S02/S04/S06、D-03 |
| DarwinBoot | `28bf7ae` → `e27fa7b` | `e27fa7b` `Entry.S:30,82-105` 关 MMU/缓存前将 DarwinEnter 指令 clean 到 PoC | BOOT-§5.1 |
| 主仓分支 | `c4ac0aa` feat/ubwc-scanout-4（GF `0ca0543`、NM `bb5a94e`）；`94f59b4` chore/ubwc-4-submodule-pins（GF `8bb92fc`、NM `82c2454`）；`e04616c` feat/dpu-multilayer（GF `47513c7`）；`8ae7372` bump-driver-pins-20261220（NM `db624fa`、GF `53f49cd`） | UBWC4/多层前端/时序硬化；**均不含 concrete DPU 寄存器后端** | D-03 |

---

## 2. 四领域逐项对比矩阵

> 每行结构：**问题（编号/严重度）→ peridot 现状 → 参考做法（仓库@commit — 文件:行号）→ 可移植方案（改哪里 / 步骤 / 风险 / 优先级）**。未解决的归入 §4。

### 2.1 CPU 调度与 SMP

| 编号 | 严重度 | peridot 现状（文件:行号） | 参考做法（仓库@commit — 文件:行号） | 可移植方案 / 风险 / 优先级 |
|---|---|---|---|---|
| CPU-D01 运行时 DVFS/EPSS 投票 | P1 | `UniXNU-peridot/package/PeridotPower.cpp:62-64` 域基址 `0x17d91000/2000/3000`、掩码 `{0x07,0x78,0x80}`、核数 `{3,4,1}`；`:116-125` 仅 `bsd_init` 一次性写 `0x320`（`dcvsCtrl&1` 才补每核行）；`:139-160` L3 一次性；`board.toml:235` `peridot-cpufreq=2`；无 idle 访问器补丁 | **R2 uke `84197ad` `package/CpuFreqProbe.cpp`**：`governorThread:614-824`（8/16 ms 轮询 `:653`）、忙闲采样 `:682-690`（依赖 `patches/xnu-12377/zzye-sheng-cpu-idle.patch` 暴露 `recount_processor_usage`）、`setLevel:604-612`、E 簇下限 `gEFloorKHz=768000 :182,:744-747`、降频迟滞 64 ms `:763-770`、boost 准入 `:525-561`、热封顶 `:563-568,:752-761`、内存 BCM 分级 `:402-520,:785-805`、快照 ABI `package/CpuFreqSnapshot.h:23-40`。反例：**R6** `hakios.cpufreq.c:106-124` 一次性最高档（`cpuload:300-348` 只读）；**R9** zeta `CpuFreqProbe.cpp:191-200` 仅热降档；**R7**/**R15** 静态 | ① 先移植 idle 访问器补丁（必做前置）；② 阶段 A 低风险：保留静态 max，补每域 enable/state/vote MHz + 忙闲回读（`0.5d`）；③ 阶段 B：移植 uke mode 4 主循环到 peridot 板级包（复用 `PeridotPower.cpp:62-64` 布局，先开 E 簇下限+降频迟滞，**不开 boost/涡轮**，`2d`）；④ 阶段 C：触摸/帧地板/热封顶/BCM 后补（依赖热传感器与 R3 `QcomRpmh`）。风险：档位/电压曲线与 SM7675 差异；未接热传感器前禁涡轮；BCM 有 RPMh TCS 竞态。验证：三域 state/vote MHz+busy% 行输出、负载前后档位跟随、空闲不钉高档、每核行回读对齐。**P1** |
| CPU-D02 PMGR 核心/簇/空闲/上下电 | P1 | `PeridotPower.cpp:26-36` 8 个方法 `unsupported(slot)`→`panic("PERIDOT_PMGR_UNSUPPORTED %u")`，无观测槽；`:167` 门控 `sheng-pmgr != 2` 直接返回；`board.toml:239` 显式 `sheng-pmgr=2` → nub 已注册、桩可被回调 | **R2 uke `84197ad` `package/ShengPlatformPower.cpp:37-45`** 同 8 桩 + `:28-29` panic 前写观测槽 `sheng_pmgr_observation[0/1]` + `:71` 门控「`sheng-pmgr` 非零才继续，默认不注册」；**R7 braveark `76873f1` `:36-44/:70/:27`、R13 komodo `70c3ed2`、R15 yyx `4d269f1`** 同模板；**R11 nabu `54b4f98` `NabuBootPMGR.cpp:35-46`** 同 panic 桩。**全部参考仓库均未实现** | ① 给 8 桩补调用计数/参数槽（仿 uke `:28-29`）→ 实机确认是否被 ApplePMGR 探测/空闲合并/热管理回调；② 若未走到：默认改为记录+返回成功/空闲（保留 ABI 校验 panic）；③ 长期随 CPU-D01/D03 接通，热插拔/簇上下电无参考暂不规划。风险：空实现掩盖电源状态，须有计数可观测。验证：启动/空闲/热压场景计数槽全 0 或可解释、无 `PERIDOT_PMGR_UNSUPPORTED` panic。**P1**（0.5–1d） |
| CPU-D03 PSCI idle 未使能 | P2 | `ArmCpu.cpp:759-773` `armcpu-psci-idle` 默认 0；`board.toml:231-239` 未带该参数；retained 日志 `[idle] enter=0/...` | **R2 uke `84197ad` `board.toml:377-379` 同样未开**；ArmCpu 上游 `13a27d4..3c8744f` 仅 #15 默认开关+#16 IRQ 风暴，空闲策略未改；**R6 `psci_smp.c:220-222`** 仅 CPU_OFF；睡眠参考：R2 `sheng-platform-sleep.patch`、**R8 `build-platform-sleep-stub.py`** 弱桩 | ① 先区分「未使能」与「未走到」：核对 `ArmCpu.cpp:1063-1085` `idleNotify` 挂载与 `[idle]` 计数；② canary 核→分簇开 `armcpu-psci-idle=1`（保留 #14 外部显示守卫）；风险：PSCI suspend 唤醒失败/定时器漂移/唤醒风暴，无社区成熟调参。验证：`[idle] enter/disallowed` 增长且原因可解释、唤醒延迟可测、无二次 panic。**P2**（1d） |
| CPU-D04 cpumask vs smp-skip-cpu 口径矛盾 | P2 | `board.toml:224-230` 注释明确 `cpumask=` 才正确；残留：`scripts/build-peridot-entry.py:583-586` 兜底追加 `smp-skip-cpu=1`；`scripts/peridot-timed-test.py:244` 白名单含 `smp-skip-cpu=1`/`smp-mask=0x81/0x05`；`porting.toml:555` 旧描述；`ArmCpu.cpp:516-525` 驱动过滤 | 全参考仓 grep **无任何仓使用 `smp-skip-cpu=`/`smp-mask=`**：**R1 muyu `a607e67 board.toml:687`**、**R2 uke `84197ad board.toml:377`**、**R6 amiaxf `f393a26 docs/boot-args.md`**（`cpumask` 十六进制掩码）均走 `cpumask=`；ArmCpu 本地 `gSkippedCpuMask:25/:522/:968` 是遗留过滤 | 统一 `cpumask=0xfd`；删 `build-peridot-entry.py:583-586` 与白名单项；校正 `porting.toml:555`；驱动加「拓扑存在但驱动跳过」一致性告警。风险低。验证：timer 轮漏传 cpumask 快速失败；7 核/8 核参数复核；拓扑核数=在线核数。**P2**（0.5d）；与 BOOT-B01 合并实施为 **P1** |
| CPU-S01 MAX_CPUS/Aff2 | P2 疑点 | `patches/xnu/native-smp-secondary.patch:7-8` 4→8；`patches/xnu-12377/arm64-aff2-mpidr-and-16cpus.patch:36-37` 8→16；`ArmCpu.cpp:32` 16 槽；`cpu_data` 步长 patch:25 | 上游 main `fed8ee0` 同补丁**无 diff**；**R3 `native-smp-secondary.patch` 仅 4→8**、**R5 同**、**R12 `0016-nabu-smp-8core.patch` MAX_CPUS=8**（注释说明同时定 `topology_cpu_array[]`/`CpuDataEntries` 窗口/`ml_get_max_cpu_number()`） | 解包最终 kernelcache 核对 `MAX_CPUS` 实际值与 `cpu_data` 步长，核对驱动 16 槽与内核数组边界（尾部 8–15 槽不被写）。风险：内核 8/驱动 16 不一致会越界/未初始化。**P2**（0.5d 核对） |
| CPU-S02 SGI1R 回退编码 | P2 疑点 | `ArmCpu.cpp:1373-1376` 位段 `((aff&0xff00000000)<<16)｜((aff&0xff0000)<<16)｜((aff&0xff00)<<8)｜(1<<(aff&0xff))`；`:1391-1395` `gSpiIpi=1` 时死路径 | **R12 `156163f ArmCpu.cpp:709-712` 同坏编码**（上游继承）；**R6 `f393a26 gic_v3_irq.c:151-160` 正确位段** `(sgi<<24)｜(aff1<<16)｜(1ULL<<(aff0&15))`（注释 `:152`：Aff1 [23:16]、INTID [27:24]、TargetList [15:0]）；ArmCpu `3c8744f` 未修 | 按 R6 `gic_v3_irq.c:160` 校正：Aff2→[31:24]、Aff1→[23:16]、TargetList→[15:0]、中断号 [27:24]。风险：现网被 SPI-IPI 屏蔽，回退才暴露。验证：`armcpu_sgi_selfprobe`/`armcpu_ipi_selftest`（`ArmCpu.cpp:1456-1520`）。**P3/P2**（0.5d） |
| CPU-S03 末核完成计数/失败核兜底 | P2 疑点 | `ArmCpu.cpp:967-973` `started+1+skipped >= num_cpus` 才 `ml_cpu_init_completed()`；失败记录 `:850`（`armcpu_smp_fail=4`）、`:1002-1003` park → 可能永不达标 | **R6 `psci_smp.c:160-201`** `psci_smp_start_cpu` 等 RUNNING 超时 5s（`:58`）、`:346-355` CPU_ON 前后 `PSCI_AFFINITY_INFO` 轮询、`:73-76` 早期故障记录；**无参考仓实现「失败后通知调度器跳过」** | ① 补 `armcpu_smp_step[]/fail[]/psci_rc[]`/MPIDR 遥测定位止步阶段；② 评估失败 park 后是否仍触发完成回调/拓扑标记；借鉴 `AFFINITY_INFO` 预查。风险：与调度器完成检查/Edge 矩阵耦合。验证：注入单核失败后不悬挂不 panic。**P2/P3**（遥测 0.5d） |
| CPU-S04~S07 | P3 疑点 | S04 SPI 簇亲和 `ArmCpu.cpp:434-470/:301-307`，DTS `peridot.dts:24-31 unixnu,cluster-type`；S05 `PeridotPower.cpp:121-122` `dcvsCtrl&1` 每核行；S06 `ArmCpu.cpp:1407-1418` deferred 立即发 IPI、cancel 仅计数（注释 `:1404-1406` GIC 无延迟信号）；S07 `ArmCpu.cpp:157` PPI27 硬编码 | S04：**R5** `asteroids.toml` 同 `cluster-type` 标注；S05：**R2 `CpuFreqProbe.cpp:132-133,:608-609`** 同 bit0 约定；S06：全参考仓**无 deferred/cancel 实现**（设计取舍）；S07：**R11 `54b4f98 scripts/nabu_armcpu_source.py`** 从 DTS `virtual-timer-intid` 解析；**R5 `scripts/test-armcpu.py`** host 校验 timer 经 `rtclock_intr` | S04 实机核对 `cluster_id/type` 与 `armcpu_spi_target_mask`、排除 Prime(cpu7)；S05 回读 `0x320+4*i` 对齐 `{3,4,1}`；S06 仅补时延遥测；S07 补每核 timer 计数、可仿 R11 接入 DTS 属性。**P3**（0.5d） |

### 2.2 GPU 驱动

| 编号 | 严重度 | peridot 现状（文件:行号） | 参考做法（仓库@commit — 文件:行号） | 可移植方案 / 风险 / 优先级 |
|---|---|---|---|---|
| GPU-G1 SPI 332 中断/唤醒 | P1 | `board.toml:239-248` 无 `sheng-gpu-irq`；`GpuPowerProbe.cpp:859-874` `useIrq` 默认 0，仅参数非零 attach `:865`，先 RBBM preclear `:862-864`；驱动唤醒 `NativeAdrenoPublish.cpp:426/:436/:1249/:2237-2238` 已就绪；日志 `slept=0 spun=55404` | **R2 uke `84197ad GpuPowerProbe.cpp:789`** 无条件 `armcpu_spi_attach(332,…)`，中断例程 `:730-751`（清 RBBM status、bit8 CP_SW/bit20 fence、空状态>100000 mask、`thread_wakeup`）；**R7 `:635`、R15 `:710`** 同无条件；DT `R4 sm8635.dtsi:84` `interrupts=<0 0x12c 4 0>`；上游驱动未改唤醒逻辑，`readback=a003` 无现成修复 | ① 先补 GIC 诊断读回（IGROUPR/ISENABLER/ISACTIVER/ISPENDR/ICFGR/IGRPMODR/IROUTER，对照 uke `native_gpu_irq[6] :719-720`）定位 `a003`；② 路由通后 attach 改为默认（留参数回退），带 uke 清状态/风暴 mask 范式；③ 验证 `fence pauses slept>0`、`spun` 降、attach=0/使能=1/IROUTER 非 `~0`。风险：电平触发未清会风暴。**P1**（0.5–1d 含上机 + 0.1d 改门控） |
| GPU-G2 fence 超时/recovery | P1 | `NativeAdrenoSubmit.cpp:1311-1316` 超时只 `++stats_.timeouts` 返 `kIOReturnTimeout`，不触发 recovery；hangCheck `Submit.cpp:1461-1466`、`Publish.cpp:494-502` 500 ms 周期；超时率 22–25% | 上游 main `Submit.cpp:1331` 同；**「等待超时即 recovery」上游也未做**；上游增强卡死判定：`5541832 Submit.cpp:1878-1907`、`8518725 :2013-2030`、`b19dad6 :633/:736` | ① 随 G3 合入上游 recovery 增强，让 stranded 首次采样即 recovery；② 不建议先改「等待超时即 recovery」（msm 模型靠 hangcheck，易误杀）；③ 补每 ring `progressState`/stall 阶段计数（`Submit.cpp:223,241-242`）。风险：recovery 改动面大须带上游 `test_submit`。**P1**（随 G3 约 1d） |
| GPU-G3 双 ring 抢占 | P1 | `board.toml:245` `sheng-gpu-preempt=0` 单环规避；`Submit.cpp:535-588/:603-621`、`Ring.cpp:407/:415`；快照 `Submit.h:170-171` 常量 1s/2s（**已与上游一致，更正 02 报告 10s 猜测**） | **R0 Adreno740 `0bd6c5e→9bf9160` 一组修复**：`7bc4d61`（IFPC 前置关）、`f24b2ab`（MARKER 0x100 先于 YIELD）、`e28e82b`（Ring1 OOB/forgetVm 串行）、`b19dad6`（`Submit.cpp:633/:736` 死抢占守卫）、`8518725`（`Submit.cpp:2013-2030` replay 前证 ring0 idle）、`5541832`（`Submit.cpp:1878-1907` 回收死 idle-return）；板级 **R2 uke `board.toml:325` preempt=2、R1 muyu `board.toml` preempt=2** | 按上游线性序 `7bc4d61→f24b2ab→e28e82b→b19dad6→8518725→5541832` 升级子模块/合入，带 `test_preempt/test_ring/test_submit`；`e28e82b` OOB hook 默认 nullptr no-op（对 sheng 零回归）；先 mode 1 再 mode 2 复测。风险：源自 SM8550(fuxi)，A735 需上机双环验证。验证：双环 `trig/done` 正常、ring1 不再 hang、无 stranded 弃环。**P1**（合入 1–1.5d + 上机 0.5–1d） |
| GPU-G4 GMU delta `0x6a000` | P2 | `NativeAdrenoService.cpp:211-212` 硬编码 `0x23b14u*4u-0x6a000u` / `0x23b13u*4u-0x6a000u`；同文件 `:364-368` 已算 `delta=gmu_base-gpu_base=0x68000` 喂 Timer | 上游 main `:173-174` **仍未修**（注释 `:168` 也写 0x6a000）；**R2 uke `GpuPowerProbe.cpp:314/:348/:393`** 用 `0x68000`；R15/braveark 是 SM8550 才 0x6a000；`sm8635.dtsi:81/89` gpu `0x3d00000`/gmu `0x3d68000` | 保存 `:366-367` delta 为成员，`:211-212` 两处换 `delta`，与 `NativeAdrenoTimer.cpp:23-26` 同源；补读回日志；可提上游 PR。风险低。**P2**（0.2d） |
| GPU-G5 缓存维护/相干 | P2 | submit/complete 维护各 ~5.68 s，A520 单核 26 MiB `dc civac` 54–55 ms/帧；快照已有相干跳过/impw/子范围维护（`Vm.cpp:505/571/654-666/729/747/775/790/:577-580/:848-869`）；`NativeAdrenoUserClient.cpp:12` `owned_coherent=0` | `Adreno740 1a52bb3` 默认 0→1（`UserClient.cpp:45-48`，`ownedCoherent()=owned&&io_coherent` fail-closed）；`100be55`/`f1194d1` UBWC4/companion；GopFB `#26/#28/#29/#30`；上游**未消除** legacy 整面 flush | 随上游合入；核对板级 `native_adreno_io_coherent` 置位与帧缓冲/import SMMU cacheability 一致（原报告 S11）；复核只读视图走跳过 write-back；评估维护移出热路径/多核异步（需先证别名脏行顺序）。风险：cacheability 误判花屏。**P2**（合入 0.5d + 细化 1–2d） |
| GPU-S8 GMU/GPU 内存池预留 | P2 疑点 | `prepare-peridot-gmu.py:587-613` 已支持 `gmu_pool_base/bytes`（派生 `SHENG_GMU_POOL_*`、`SHENG_GPU_POOL_BASE=pool+0x1600000` 8 MiB GPU 区）；缺三处板级配置 | **R2 uke `board.toml:130-131` `0xc8000000/0x2000000` + ADT `:508-510` `[adt.gmu-memory.bytes]` + UEFI「GMU Pool」；R1 muyu `board.toml` 同值（ADT/UEFI TODO）** | `board.toml [gpu]` 补 `gmu_pool_base=0xc8000000`、`gmu_pool_bytes=0x2000000`；`make-peridot-adt.py` 加 `gmu-memory` 节点；UEFI memory map 加「GMU Pool」条目；三处一致、避开 VM 页数组（脚本下限校验 `:593`）。风险：地址需落 2–4 GiB 空洞。验证：`sheng gpu reserved pool` status=0、无 `GMUCTX step1` 阻塞。**P2→P1**（0.5–1d） |
| GPU-G6 9s 固定延迟 | P3 | `board.toml:241 gpu-delay-ms=9000`；`GpuPowerProbe.cpp:2653` `IOSleep(delayMs)` | **R2 uke `GpuPowerProbe.cpp:2522` 仍硬编码 `IOSleep(10000)`**；所有参考无事件等待替代 | 属「参考未解决」；保留可配延迟；事件化需 launchd/backboardd 前等 Accelerator 发布事件（无参照，1–2d 自证）。**P3** |
| GPU-G7 mailbox 轮询 | P3 | `transport.rs:433-438` payload `0x700`；`:456-462` `6000×500µs` | 上游 main `transport.rs:36/:456/:461` 同；**R16 本地 `d3eaca6 :35/342/347` 同**；`f1194d1` 未改轮询 | 先确认真机走 tunnel 还是 mailbox；事件化上游无参照。**P3** |
| GPU-G8 隔离/校验/reset | P3 | `NativeAdrenoVm.h:30-31` 注释未落地；`Publish.cpp:8` 非生产恢复模型 | 上游 `Vm.h` 同声明未完成；仅补 UBWC owner-ID 隔离（`UserClient.cpp`）与 SMMU OOB fail-closed（`Vm.cpp VmOobScope, e28e82b`） | 属共性上游技术债，不建议 peridot 超前独进。**P3** |
| GPU 疑点 S1/S2/S3/S4/S5 | 待验证 | S1 IOVA=0 `Service.cpp:436`；S2 CP start fence 2000µs `:596`；S3 16K/4K+PA；S4 UBWC 描述；S5 DCVS floor | 上游 `Service.cpp:436` 仍 IOVA=0；`100be55`/`f1194d1`/GopFB `#28/#29` 覆盖 UBWC；`8518725` 修 replay TTBR0 | 上机逐项复测（SMMU aperture、慢时钟预算、PA>4 GiB、DCVS 投票、MAIRE 属性）。**随上机** |

### 2.3 屏幕显示

| 编号 | 严重度 | peridot 现状（文件:行号） | 参考做法（仓库@commit — 文件:行号） | 可移植方案 / 风险 / 优先级 |
|---|---|---|---|---|
| DISP-D01 每帧整面 CPU 缓存维护 | P1 | 03 报告实测 53–57 ms/帧（legacy present 整面维护+拷贝）；无 IO 一致性别名捷径 | 上游 main **仍整面 flush**：`GopFramebuffer@526b52c NativeLegacyDisplay.cpp:4961` `flush_dcache64(...source->getLength()...)`；GPU owned-coherent `Adreno740 1a52bb3 UserClient.cpp:45-48/:315/:372/:464`；R1 muyu 已开 `sheng-gpu-owned-coherent=1`；R12 nabu 教训：GOP carveout WIMG 改 Cached 后 P4/PF 才出现 | 牌级证明 IO 一致性置 `native_adreno_io_coherent` 让 `ownedCoherent()` 生效；核对 GOP/scanout WIMG=Cached。风险：一致性误判花屏/撕裂，须探针先证。验证：同场景 `flush_dcache64` 计时、画面无错色。**P1**（2–3d） |
| DISP-D02 RGBA16F→BGRA CPU 转换 | P1 | 13.6–15 ms/帧；`UniXNU-peridot/drivers/AdrenoMetal/shaders/scanout_convert.ll:12-66`（`scanout_convert`）与 `:73-107`（`scanout_opaque`）**GPU kernel 已存在，但未上热路径** | 新管线在 **R16 NativeMetal @ 6e484f5**：`100be55` 纯 GPU YCbCr CSC/UBWC4 unpair（`NativeAdrenoMetalV2.mm:4114/:4315-4317/:4324`，注意那是视频 YCbCr 层 CSC，非 RGB16F swap）；`f1194d1` scanout 取消等待；顺带 `5a3b1bf` 三缓冲默认 | 短期：把已存在 `scanout_convert` 接 scanout 热路径（GPU 提交须先可用，与 D-07/D-08 联动）；中期迁 NativeMetal 吃新修复。风险：GPU 挂时须回退 CPU 路径；查表精度需与 CPU 逐像素对齐（kernel 注释已保证）。**P1**（2–3d） |
| DISP-D03 无 DPU backend，`sheng-dpu-scanout=2` 未生效 | P1 | `package/LegacyDisplaySupport27.cpp:55-62` 桩；`LegacyDisplayProbe.cpp` 仅 `:570` 读 `fb-gpu`，无 `native_dpu_register_backend` 调用；`board.toml` 传 `sheng-dpu-scanout=2` | 上游**只有抽象 ops + weak sink**：`GopFramebuffer@526b52c NativeDpuBackend.h` v2 tail (`:350/:354/:357/:377/:378`)、`NativeLegacyDisplay.cpp:5973` `native_dpu_register_backend`；三上游分支无硬件后端；**唯一 concrete 直扫 R2 uke `84197ad`**：`drivers/ShengUfs/NativeUfs.cpp:1772-1775`→`mapDpuSlot:1758-1770`、`:1747`、`:1485-1490`，`package/DpuProbe.cpp`、`docs/DPU-PORT.md`（VIG `+0x4000/+0x6000`、CTL `+0x15018`）；上游常量 `NativeLegacyDisplay.cpp:1378` 属 uke/sheng 偏移**不可直接套**；R12 nabu `map=0/state=0` 死代码 | 阶段 A 只读 DPU 探针（参照 uke `DpuProbe.cpp`；避免 nabu 地址写错低 0x1000 的误判）`3–5d`；阶段 B stage-1 映射+`native_dpu_register_backend`；阶段 C VIG/CTL/FLUSH/fence/一帧延迟，先 BGRA 8-bit 后 10-bit/UBWC `10–20d`。风险最高（MDSS/DSI 时序、面板初始化、SMMU/latch 需真机考古；uke 同期仍 panic/撕裂）。**P2** |
| DISP-D04 vblank/背光/standby/UBWC 空桩 | P1 | `LegacyDisplaySupport27.cpp:65-72` 四钩子空桩 | 上游钩子：`sheng_dpu_vblank_register` `NativeLegacyDisplay.cpp:2711-2728`（`5f5b8a1`、`94af491`）、`qcom_dsi_backlight_set_level:4053-4055`、`sheng_display_standby_notify:3089/:3094/:3223/:3284`（`0e2a917`）、`native_dpu_ubwc_ready` 系列 `:326/:1438`；实现：**R2 uke `AppleARMBacklight.cpp`/`Wn8030.c` + `docs/VSYNC-ADT-ALIAS-20261111.md`**；**R10 OnePlus `aaa100d ios16/display/giulia_display_power.inc`**（仅面板开关 DCS 0x28/0x29，非亮度档位）；其余 GOP 设备背光均缺 | vblank：从 stock DTB/内核定位 IRQ 号实现钩子（先软件 timer 兜底）；背光：考古 peridot 通道（DSI DCS/PMIC wled），接 `sheng-backlight=1`（muyu 已用）；standby/UBWC 随 DPU。风险：DSI/PMIC 序列错黑屏。验证：IRQ 计数、档位可调、休眠唤醒不黑屏。**vblank/背光 P1**（各 3–5d），standby/UBWC **P2** |
| DISP-D05 DTS 无显示节点 | P2 | `dts/peridot.dts` 仅 `model/compatible`、空 `reserved-memory`、`memory@80000000`、`&ufs/&ufsphy/&apps_smmu`、cpu0-7 | `R4 sm8635.dtsi` 亦无显示节点；**R8 chenfeng27 `chenfeng27.dts:23-24 simple-framebuffer@e3940000`**、**R13 komodo `sheng.dts:18-19 splash_region@b8000000`**、**R12 nabu `nabu.dts:33-34 framebuffer@9c000000`**；结论：**所有 UniXNU 设备 DT 都无真正显示控制器** | 先补 `cont_splash_region`/GOP framebuffer 预留节点（对照 R8/R12）；DPU/DSI/panel/backlight 节点随后端阶段补。风险：reserved-memory 地址/大小错。**P2**（1–2d） |
| DISP-D06 vsync=120 未核对 | P1 | `board.toml` `vsync=120`，未读面板实际刷新率 | 上游 weak `native_legacy_refresh_hz()` `NativeLegacyDisplay.cpp:406-408` 默认 120；**R16 NativeMetal `NativeAdrenoMetalV2.mm:3205-3221` `hw.unixnu_panel_hz`（回退 60）**；R2 uke `VSYNC-ADT-ALIAS` 教训：bootarg 别名 allowlist 只认 `sheng-*`，canonical `vsync` 被拒→120Hz timer 不起 | 核对/归一 bootarg 别名（`vsync`/`vsync-fixed`/`dpu-scanout`/`fb-gpu`/`backlight`）；板级上报面板实际 Hz 到 `native_legacy_refresh_hz()` 或 `hw.unixnu_panel_hz`；对齐 `vsync=`（参考 R1 muyu `sheng-vsync=60`）。风险低。验证：日志 `vsync hz=` 与面板一致、无 late/overrun。**P0/P1**（`1–2d`） |
| DISP-D07 CPU 逐行拷贝/缩放 | P2 | 合成帧经 CPU 逐行拷贝/缩放；`offline-legacy-cpu-present=1` | R1 muyu / R15 yyx 用 `sheng-fb-gpu=1`；R12 nabu GPU scanout P4/PF 生效（仍伴随 CPU blit）；`Adreno740 5541832/320bac6` 保 GPU 提交不僵死 | 打通 `fb-gpu` 让 GPU 合成直给 scanout、缩放交 GPU；与 D01/D02 联动。**P1**（1–2d） |
| DISP-D08 fb-gpu 默认关闭 | P2 | `board.toml` 无 `fb-gpu=1`；`LegacyDisplayProbe.cpp:570` 可解析；`vmm-present=1` | **R1 muyu `board.toml`：`sheng-fb-gpu=1` + `sheng-fb-bgra=1` + `sheng-gpu-owned-coherent=1` + `sheng-gpu-metal=2` + `vmm-present=1` + `sheng-vsync=60` + `ubwc_version=4` + `swizzle=6`（README 称 native GPU 路径 300s 稳定）**；R15 yyx `sheng-fb-gpu=1` | 在 GPU 探测可用后小步开 `fb-gpu=1`（保留 CPU present 回退），对照 muyu 参数集。风险：GPU 不稳须回退可用。验证：日志 GPU scanout 客户端上台。**P1**（1–2d） |
| DISP-D09 三缓冲被 `ca-triple-buffer=0` 关闭 | P3 | `entry.json` `ca-triple-buffer=0`；快照 AdrenoMetal 未含上游三缓冲默认逻辑 | **R16 NativeMetal `5a3b1bf` `NativeAdrenoMetalV2.mm:3259-3260`** `kDefaultTriple = !(optTriple==0)`，`ca-free-wakeup` 默认开 `:3327` | 迁 NativeMetal 后去掉 `ca-triple-buffer=0`；或核对 AdrenoMetal `FramePacing` 等价开关。风险：内存/延迟。**P2/P3**（0.5d 随迁移） |
| DISP 其他上游硬化 | — | 当前无后端，校验不触发 | `GopFramebuffer@526b52c`：`3ff6eb4`（layer transform/EDR/UBWC dry-run）、`379eaa8`（anchor PA `:922-928/:1782/:5479-5498`）、`3d84569`（多层 CTL_FLUSH）、`94af491`（VBlank CoarseOvershoot `:170/:821/:2444-2446/:2711-2728`）、`0e2a917`（PM standby DAG `:2911-3089/:3117/:3221/:3283/:3907/:4182/:4212`） | 升级子模块白拿；多层/UBWC 后端落地时直接受益。**随子模块升级 P0** |

### 2.4 引导链

| 编号 | 严重度 | peridot 现状（文件:行号） | 参考做法（仓库@commit — 文件:行号） | 可移植方案 / 风险 / 优先级 |
|---|---|---|---|---|
| BOOT-B01 smp-skip-cpu 兜底 | P1 | `UniXNU-peridot @ 18102a7 scripts/build-peridot-entry.py:583-586`（`smp=1` 且无 skip/cpumask 时追加）；`:589-591` 剥离 `cpus=1` 但不剥离已追加的 skip；约束 `board.toml:224-230`、`docs/debugging-playbook.md:137` | 全 `_refs`+上游 grep `smp-skip` **零命中**；**R1 muyu `a607e67 board.toml:687`**、**R2 uke `84197ad board.toml:377`**、**R6 amiaxf `f393a26 xnuloader/loader.c:3030`** | 删 `:583-586` 分支，保留 `:581-582` `cpus=1` 兜底；`smp=1` 且无 `cpumask=`/`cpus=`（同时扫 `args.kernel_arg`）时 `parser.error`。风险低。验证：漏传 cpumask 快速失败、带 cpumask 正常出包且 entry.json 无 skip。**P1**（0.5h） |
| BOOT-B02 / S-04 kernel_args 预算 | P1 | `BullArgs.h:21` `CommandLine[1024]`、`DarwinBoot.c:653` 拒收 1023；`board.toml:217-218`、`BootWatchdogPolicy.c:49` "1000 bytes"；entry.json 恒 1000 | **截断点已定位**：`UniXNU @ 9c280a2 scripts/unixnu/payload.py:45-54`（`:52-53 len>1000` raise）、`pipeline.py:12 MAX_COMMAND_LINE=1000`、`:59-61` `>=1000` reject（放行 999）；文档 `docs/concepts/payload.md:87`、`docs/xnu/boot-arguments.md:28`；**R6 `loader.c:51 BOOT_LINE_LENGTH 608`、`:3136-3143` 逐字符守卫** | 收敛单一常量（固件 1024/拒 1023，host 建议 ≤1000），统一 `payload.py:52` 与 `pipeline.py:60` 边界；超长报错打印越界 token 与字节数。无静默截断。风险低。验证：999/1000/1001 用例；manifest `kernel_command_line_bytes`（`pipeline.py:40`）与 entry.json 一致。**P1**（1h） |
| BOOT-B03 RELEASE+TrustCache 后置 | P1 约束 | `docs/debugging-playbook.md:25-27`：`arm_vm_prot_init()` 在 `#if !(DEVELOPMENT||DEBUG)` 无条件 `panic("TrustCache region is in an unexpected place")` 并静默等 120s 看门狗；布局 `DarwinBoot.c:760-767` | **R0 kits/XnuPrelink `0ac4483`、VerifiedRoot `974f043` 均无 flavor 门禁**；全 `_refs` 无自动化 flavor 校验；R6 `miniamfi.c` 独立信任链不构成门禁 | prelink/打包预检读取 kernel macho flavor，TrustCache 后置布局时拒绝 RELEASE 内核；CI 断言。风险低。验证：release macho 打包前快速失败、development 正常。**P1**（1–2h） |
| BOOT-B09 内置串/命令行两套参数 | P3 | `BootWatchdogPolicy.c:54 PE_builtin_boot_args[]`；`patches/xnu/peridot-builtin-boot-args.patch:19-25` 命令行先读、内置串 fallback；`board.toml:194-255` 不含 focus3，builder `:515-516` 追加 | **R2 uke `84197ad package/BootWatchdogPolicy.c:52-53`** 同模型同优先级（命令行覆盖内置） | 非 peridot 独有；文档写明覆盖顺序，核对各 flavor focus3。**P3**（0.5h） |
| BOOT-S01 resident fastboot 追加 cpus=1 | P2 疑点 | `drivers/DarwinBoot/.../Fastboot.c:1519-1521` `FastbootContains(Args->CommandLine,"cpus=")` 裸子串匹配 → 追加 ` cpus=1`（`FastbootContains:313-331` 不分词） | **R6 `xnuloader/loader.c:3026-3045`** 分词边界 `c == cmdline || c[-1]==' '`，`:3030` 识别 `cpus=`/`cpumask=`，`:3139-3143` 仅 `!more_cores` 追加 | 改为按空白分词精确键匹配；追加前检查 `smp=`/`cpumask=`；保留 `AsciiStrnCatS` 长度守卫。风险低。验证：带 cpumask 不再追加 cpus=1。**P2**（1h） |
| BOOT-B04 / S-05 固件裁剪项 | P2 | `peridot DarwinBoot.c:760` Args 16K、`:761-763` Tree/Ramdisk 用 `EFI_PAGE_SIZE`、`:764 TrustCache=Ramdisk+RamdiskBytes` 未对齐、`:765-766` Addon/Policy 16K；`:783-784 MemorySize=WindowSize` 无排除区间；`:871 Video[2]*Video[4]` 无溢出保护；`:694 AdtNode` 无 Excluded；ADT `make-peridot-adt.py:240-241` 只发 `darwinboot-memory-size`；`board.toml:261 owned_memory_excluded_ranges=64` | 上游 `DarwinBoot @ e27fa7b :678-683` 全部 16K 对齐、`:369/:727-731/:1355-1365` 排除区间、`:1300-1301` 视频溢出判空、`:1044-1049` 命令行；**R8 chenfeng27 `a108e04 scripts/verify-loader/DarwinBoot.c:667-673,719-720,1288-1289,1343-1346`**（有排除区间+溢出保护，但 Ramdisk/Head 仍 4K）；R5/R13 同旧裁剪；**全 `_refs` ADT 侧均未实际填排除区间** | ① 视频溢出保护照上游 `:1300-1301`；② TrustCache 16K 对齐照 `:681`；③ 排除区间二选一：接线（ADT 发 `darwinboot-memory-excluded` + 固件解析扣 `MemorySizeActual`）或确认无保留区间后写文档并删未用配置；④ 回补 `e27fa7b` `Entry.S:30,82-105` PoC clean。风险中（固件内存布局需启动冒烟）。验证：日志 `window head/usable/excluded`（`e27fa7b:1362-1365`）、ADT 转储含属性。**P2**（3–5h） |
| BOOT-B05 BootUiTrace 39/43-bit | P2 | `package/BootUiTraceCore.h:10-12 BT_USER_ADDRESS_BITS 39`、`:24-26 bt_user() <1<<39`；43-bit 假设 `peridot-loader-return-43bit.patch:11-26`、`peridot-set-tcr-43bit.patch:12-19` | **R2 uke `84197ad package/BootUiTraceCore.h:10-11`** 同默认 39，但 `BT_USER_ADDRESS_BITS`/`BT_STRIP_USER_PC` 都是 `#ifndef` 可覆盖宏（peridot `:10-14` 同） | 先确认运行时用户 VA 宽度；若 43-bit 则**板级构建宏覆盖=43**（不改共享核心）+ 40–43 位指针回归用例。风险低。**P2**（0.5h） |
| BOOT-B06 PMIC/复位寄存器注释 | P2 | `package/BootResetCore.h:3` 注释 SM8550；`BootReset.c:12-13` SPMI 窗口 `0xc400000/0xc440000/0xc500000/0xc42d000`、SDAM `0x7100`、reboot-reason `0x48` bits 7:1 | R2 uke `BootResetCore.h:3` 改泛称但同窗口；`sm8635.dtsi`（本地与 R4）**无 SPMI/PMIC/看门狗节点**，无法核对 | 取 stock peridot DTB 逐项核对后回写注释/常量。风险中。**P2**（1–2h，待 DTB） |
| BOOT-S03 PAC 失败诊断 | S P1 | `patches/xnu/loader-return.patch:338,341-369` 已抓 ESR/ELR/FAR/LR/SP，未抓 x29(FP)/栈；本轮可读日志无转储 | **R6 `f393a26 psci_smp.c:73-76` `struct psci_smp_start_fault {valid,mpidr,esr,elr,far,lr,sp}`**（64B cache line）；`loader_return.c` 独立返回桩 | 扩展异常向量传参与落盘结构，增加 `x29` 与栈窗口；下次复现保留 `loader_log` 原始帧+BootLog 对照 `+0x30` 反汇编。风险低。**P1**（2–3h） |
| BOOT-B07 ADT 身份 D22AP | P3 | `scripts/make-peridot-adt.py:19-22` D22AP 注释、`:38 import d22ap_identity`、`:205-207` 注入 IDENTITY/PRODUCT/BUTTONS；`board.toml:5-6` D17AP profile | **R2 uke `make-uke-adt.py:16/:153`** 用合成标识 `uke-first-boot`（可选 iPad7,1）；R5 沿用同 d22ap 链 | 对齐 ADT 字段与 D17AP ABI 并落文档。风险低-中。**P3**（1h） |
| BOOT-B08 WSL 硬编码路径 | P3 | `scripts/ensure-pairing-pin.py:24-38,88` 写死 `/home/sypw/.cache/peridot27`、`/mnt/f/other_project`；playbook `:32` | 共享脚本/参考仓用相对路径或环境变量 | 参数化/环境变量覆盖。风险低。**P3**（0.5h） |
| BOOT-S02 lastkerneldataconst pad | P2 疑点 | `patches/xnu/lastkerneldataconst-pad.patch:7-9` 16K→1K | 全 `_refs`/uke/sm8635-common 仅 peridot 携此补丁，无对照 | 结合 4K 基线段布局检查段尾边界，无理由恢复 `PAGE_MAX_SIZE`。风险低-中。**P2**（1–2h） |
| BOOT-S06 DRAM 口径 | P3 疑点 | `board.toml:185 dram_size=0x80000000`、`:260 owned_memory_size=0x180000000`；`make-peridot-adt.py:48-49 DRAM_SIZE=0x380000000`、`:164 --dram-size` | R5 hoshikv `board.toml:143 0x380000000`、`:177 0x200000000` | 核对最终 ADT `dram-base/size/memory-map` 与物理布局，消除 2/6/14 GiB 歧义。**P3**（1h） |

---

## 3. 按性价比排序的可落地优化路线图（P0 → P1 → P2）

> 工时粗估（人日，不含真机往返等待）；优先级按「收益×确定性 / 风险」排序。每条注明依赖的仓库与代码段。

### P0 — 本周可做：低风险、高确定性（0.5–2 天合计约 4–5 天）

| # | 事项 | 依赖仓库/代码 | 步骤 | 工时 | 风险 | 验证 |
|---|---|---|---|---|---|---|
| P0-1 | **升级 5 个驱动子模块到 upstream/main**（最大性价比） | `UniXNU` 主仓 `afbbc2c`/`e839161`（#457）→ Adreno740 `9bf9160`、GopFramebuffer `526b52c`、NativeMetal `6e484f5`、ArmCpu `3c8744f`、DarwinBoot `e27fa7b` | 在独立构建分支核对 pin 与 patch series 兼容后升级；把 peridot 快照同步；带上游测试 `test_preempt/test_ring/test_submit/check-multilayer/check-pm-standby` | 1d | 中（GopFB 改动 2361 行）、低（其余） | 离线用例全过；peridot 现有日志行为无回退 |
| P0-2 | 删除 `smp-skip-cpu=1` 兜底 + 清理白名单/文档 | `UniXNU-peridot @ 18102a7 scripts/build-peridot-entry.py:583-586`、`peridot-timed-test.py:244`、`porting.toml:555`、`board.toml:224-230` | 删分支；`smp=1` 且无 `cpumask=`/`cpus=`（扫 args.kernel_arg）时 `parser.error` | 0.5h | 低 | 漏传 cpumask 快速失败；带 `cpumask=0xfd` 正常出包 |
| P0-3 | 收敛 kernel_args 预算边界（1000/999/1023） | `UniXNU @ 9c280a2 scripts/unixnu/payload.py:45-54`、`pipeline.py:12,59-61`；固件 `BootArgs.h:21`、`DarwinBoot.c:653` | 单一常量；超长打印越界 token 与字节数 | 1h | 低 | 999/1000/1001 用例；manifest 与 entry.json 一致 |
| P0-4 | prelink 前 RELEASE+TrustCache flavor 门禁 | `kits/XnuPrelink @ 0ac4483`（新增预检）；参照 `docs/debugging-playbook.md:25-27` | 读 macho flavor，后置 TrustCache 布局拒绝 RELEASE | 1–2h | 低 | release 打包前失败、development 正常 |
| P0-5 | bootarg 别名归一 + 面板刷新率上报 + `vsync` 对齐 | peridot 板级解析；`GopFramebuffer@526b52c NativeLegacyDisplay.cpp:406-408`；`NativeMetal@6e484f5 NativeAdrenoMetalV2.mm:3205-3221`；参照 R2 uke `VSYNC-ADT-ALIAS-20261111.md` | 入口归一化 `vsync`/`vsync-fixed`/`dpu-scanout`/`fb-gpu`/`backlight`；上报面板实际 Hz（muyu 用 `sheng-vsync=60`） | 1–2d | 低 | 日志 `vsync hz=` 与面板一致、无 late/overrun |
| P0-6 | GPU SPI 332 诊断与默认 attach | peridot `package/GpuPowerProbe.cpp:859-874`；参照 R2 uke `GpuPowerProbe.cpp:789,:730-751`；DT `sm8635.dtsi:84` | 补 GIC 读回（IGROUPR/ISENABLER/…/IROUTER），定位 `readback=a003`；通后默认 attach（留参数回退） | 0.5–1d（含上机） | 低-中（IRQ 风暴有 mask 兜底） | `fence pauses slept>0`、`spun` 降 |
| P0-7 | GMU fence status 改用板级 delta `0x68000` | peridot `NativeAdrenoService.cpp:211-212` + `:364-368`；参照 R2 uke `GpuPowerProbe.cpp:314/348/393` | 存成员 delta，两处偏移换 delta | 0.2d | 低 | 上机读回正确窗口 |
| P0-8 | GMU/GPU 内存池三处配置 | `scripts/prepare-peridot-gmu.py:587-613` 已就绪；参照 R2 uke `board.toml:130-131` + ADT `:508-510` | `board.toml [gpu]` 补 `gmu_pool_base/bytes`；ADT 加 `gmu-memory`；UEFI map 加「GMU Pool」 | 0.5–1d | 中（地址空洞/不与 VM 页重叠） | `sheng gpu reserved pool` status=0 |

### P1 — 主路径性能与正确性（约 10–18 天，多在 P0 之后/需上机）

| # | 事项 | 依赖仓库/代码 | 步骤 | 工时 | 风险 | 验证 |
|---|---|---|---|---|---|---|
| P1-1 | **双环抢占切回 `sheng-gpu-preempt=2`** | Adreno740 `9bf9160`（`5541832/8518725/b19dad6/e28e82b/f24b2ab/7bc4d61`）已随 P0-1 进入；R2 uke `board.toml:325`、R1 muyu 为 preempt=2 | mode 1 复测→mode 2；观察 `trig/done`、stranded | 0.5–1d 上机 | 中-高（A735+GMU 固件差异） | ring1 不再 hang；fence 超时率下降（G2 联动） |
| P1-2 | **CPU 运行时调频 governor（CPU-D01）** | 前置：uke `patches/xnu-12377/zzye-sheng-cpu-idle.patch`；主体：R2 uke `package/CpuFreqProbe.cpp:614-824/:604-612/:744-747/:763-770`；布局沿用 `PeridotPower.cpp:62-64` | ① idle 访问器补丁；② 遥测回读；③ mode 4 主循环（E 簇下限+迟滞，先禁 boost）；④ 热/帧地板/BCM 后补 | 2.5–3d | 中（档位电压曲线差异；BCM 竞态） | 三域 state/vote+busy% 行；档位随负载；空闲不钉高档 |
| P1-3 | PMGR 8 桩遥测 + 安全降级（CPU-D02） | `PeridotPower.cpp:26-36,167`；参照 R2 uke `ShengPlatformPower.cpp:28-29,37-45,71` | 加计数槽→确认未回调→记录+返回成功/空闲 | 0.5–1d | 低-中 | 计数槽全 0 或可解释；无 `PERIDOT_PMGR_UNSUPPORTED` |
| P1-4 | **显示减负：owned-coherent 生效 + `fb-gpu=1` 参数对齐 muyu（DISP-D01/D07/D08）** | Adreno740 `1a52bb3 UserClient.cpp:45-48`；R1 muyu `board.toml` 参数集；R12 nabu WIMG=Cached 教训 | 板级证明 IO 一致性→置 `io_coherent`；核对 WIMG；小步开 `fb-gpu=1`+`fb-bgra=1`（保留 CPU 回退） | 2–3d | 中（一致性误判花屏） | GPU scanout 客户端上台；flush 占帧时间下降 |
| P1-5 | **GPU `scanout_convert` 上热路径（DISP-D02）** | `peridot/drivers/AdrenoMetal/shaders/scanout_convert.ll:12-66/:73-107` | 接 scanout 呈现路径做 RGBA16F→BGRX；保留 CPU 回退 | 2–3d | 中（依赖 GPU 提交） | GPU 转换计时；逐像素对齐 CPU 路径 |
| P1-6 | HW vblank 钩子（DISP-D04） | `GopFramebuffer@526b52c NativeLegacyDisplay.cpp:2711-2728`、`94af491`；参照 R2 uke | 从 stock DTB 定位 IRQ，先软 timer 兜底 | 3–5d | 中 | IRQ 计数、相位锁定 |
| P1-7 | 背光（DISP-D04） | 考古 peridot DSI/PMIC 通道；参照 R2 uke `AppleARMBacklight.cpp`/`Wn8030.c`；R10 OnePlus 仅面板开关 | 实现 `qcom_dsi_backlight_set_level`，接 `sheng-backlight=1` | 3–5d | 中（序列错黑屏） | 档位可调、无黑屏 |
| P1-8 | 早期异常落盘补 FP/栈（BOOT-S03） | `patches/xnu/loader-return.patch:338,341-369`；参照 R6 `psci_smp.c:73-76` | 增加 x29 + 栈窗口落盘 | 2–3h | 低 | 异常记录含 ESR/ELR/FAR/LR/FP/SP/栈顶 |
| P1-9 | 固件保护回补（BOOT-B04/S05 + `e27fa7b` PoC clean） | `peridot DarwinBoot.c:760-767,784,871`；参照 `DarwinBoot@e27fa7b:678-683,1300-1301`、R8 chenfeng27 `:667-673,719-720,1288-1289` | 溢出保护、TrustCache 16K 对齐、排除区间接线或文档化、PoC clean | 3–5h | 中 | 窗口 head/usable/excluded 日志；ADT 属性；启动冒烟 |

### P2 — 结构性/长周期（按需排期）

| # | 事项 | 依赖/参照 | 工时 | 风险 |
|---|---|---|---|---|
| P2-1 | 迁到 NativeMetal（吃三缓冲默认/纯 GPU CSC/UBWC4/scanout 取消，DISP-D09/部分 D02） | `NativeMetal@6e484f5`：`5a3b1bf NativeAdrenoMetalV2.mm:3259-3260`、`100be55`、`f1194d1` | 5–10d | 高（回归面大） |
| P2-2 | DPU 探针（只读寄存器快照，确认数据门） | 参照 R2 uke `DpuProbe.cpp`；避坑 R12 nabu 地址错 | 3–5d | 中 |
| P2-3 | DPU stage-1 映射+backend 注册+VIG/CTL 翻帧/latch/fence（先 BGRA 8-bit） | R2 uke `NativeUfs.cpp:1772-1775/:1747/:1485-1490`、`docs/DPU-PORT.md`；上游抽象 `NativeDpuBackend.h`；偏移需 peridot 考古 | 10–20d | 高 |
| P2-4 | standby 通知/PM DAG、UBWC4 anchor/companion 后端 | `GopFramebuffer 0e2a917/379eaa8/3d84569` | 5–10d | 中-高 |
| P2-5 | PSCI idle 遥测 + canary 开 `armcpu-psci-idle=1`（CPU-D03） | `ArmCpu.cpp:759-773/:1063-1085` | 1d | 中 |
| P2-6 | SGI1R 位段校正（CPU-S02） | R6 `gic_v3_irq.c:151-160` | 0.5d | 低（当前死路径） |
| P2-7 | MAX_CPUS 产物核对 + 末核失败兜底 + SPI 亲和/timer 遥测（CPU-S01/S03/S04/S07） | 解包 kernelcache；R6 `psci_smp.c:160-201/:346-355`；R11 `nabu_armcpu_source.py` | 0.5–1d | 低-中 |
| P2-8 | resident fastboot `cpus=` 分词精确匹配（BOOT-S01） | R6 `loader.c:3026-3045/:3139-3143` | 1h | 低 |
| P2-9 | BootUiTrace 43-bit 板级宏（BOOT-B05）、PMIC 偏移核对（B06）、pad 核对（S02）、DT 预留节点（DISP-D05） | R2 uke `BootUiTraceCore.h:10-14`；stock peridot DTB；R8/R12/R13 dts | 1–3h/项 | 低-中 |
| P2-10 | 9 s 延迟事件化、mailbox 事件化、per-client 隔离/校验/reset、D22AP/WSL/DRAM 等收尾项 | 均无参考实现或低优先 | 1–2d/项 | 视实现 |

---

## 4. 参考仓库也没有解决 / 属本设备硬件或上游限制的清单

1. **Concrete Qcom MDSS/DPU 寄存器后端（含面板初始化、DSI 时序、时钟/带宽）**：上游共享驱动仅抽象 ops + weak 钩子；uke 仅早期直扫（~10–30 fps、panic/撕裂/占位）；nabu/komodo 直扫为桩或死代码；其余 GOP。最大未竟工程，非开关可解。
2. **显示背光**：多数 GOP 设备未实现；可见仅 OnePlus DSI DCS 0x28/0x29（面板开关、ios16 legacy 路径）与 uke PMIC/AppleARM 路径；peridot 背光通道需自行考古。
3. **UBWC4 直出**：上游仅锚点/companion/校验硬化，后端查询仍板级提供；无后端时无法直出。
4. **高帧率流畅度**：uke/nabu/amiaxf/zeta 均未稳定高帧率（nabu 每帧 CPU 16 MiB blit，3.5–7 fps 为同类旁证）；GPU 带宽/合成/scanout 等待是共性瓶颈，非单一修复。
5. **CPU 单核缓存维护带宽天花板**：上游仅做相干/子范围/impw 跳过，未消除 WB 映射整帧维护；A520 单核带宽仍是帧时间硬约束。
6. **PMGR CPU 核心/簇/空闲/上下电 8 方法**：所有参考仓均为 panic 桩，社区无实现；ApplePMGR 私有 ABI 未落地。
7. **PSCI CPU_SUSPEND 调度器聚合**：无参考落地；ArmCpu `3c8744f` 空闲策略未改；amiaxf 仅有 CPU_OFF。
8. **GIC 延迟 IPI 取消**：硬件无延迟信号，上游 ArmCpu 设计即不可回收；无参考改进。
9. **GPU「等待超时即 recovery」、per-client 隔离/命令校验/真实 reset、mailbox 事件唤醒、9 s 上电延迟事件化**：上游均未做（`Submit.cpp:1311-1316`、`Vm.h:30-31`、`transport.rs:456-462`、uke `GpuPowerProbe.cpp:2522`）。
10. **GMU fence status 板级 delta 派生**：上游仍写死 SM8550 `0x6a000`，需本地补丁/提 PR。
11. **TrustCache 后置 + RELEASE panic**：上游 `PlaceImage()` 布局约定，所有参考仓未重排；只能靠 host flavor 门禁规避。
12. **SMP 次级核 PAC 陷阱**：muyu 与 amiaxf 均记载未彻底解决；peridot 同属跨仓库未决项（BOOT-S03 需补转储再定位）。
13. **SM8635 PMIC/SPMI/看门狗偏移、43-bit 用户 VA 运行时宽度、排除区间实际接线**：公共 `sm8635.dtsi` 不带 PMIC/SPMI 节点；参考仓也未在 ADT 侧填排除区间、未在真机确认 43-bit；需 stock peridot DTB/真机证据。
14. **SCMI 调频**：仅 R17 Pagani 文档提及（未克隆，未能确认）；社区可参照的 EPSS 直写 governor 只有 uke 一套。
15. **内核硬件看门狗后端**：所有参考仓均未实现；`watchdogd` 禁用 + 诊断 autoreset 为社区通行做法。
16. **SM8635 A735 双环/IFPC 上机验证**：上游抢占修复源自 SM8550(fuxi)，声明 A7XX 通用但需 A735 复现确认。

---

## 5. 未拉取 / 未确认项（如实标注）

- **R17 IssacL04/UniXNU-Pagani_SM8750** 未克隆，`pagani-cpufreq=2`/SCMI governor 实现与档位策略无法确认（仅见 R5 文档 `ba694e1b` 记载）。
- **R13 komodo 的 ArmCpu 子模块**不在浅克隆内，其普通 SGI 路径实测表现未确认。
- **R6 amiaxf 目标内核 `MAX_CPUS` 具体取值**未在克隆内检出板级配置头。
- **R1 muyu 板级 DPU/背光/vblank 实现源码**在 git bundle（`source/`）内未解包，只能依据 `board.toml`/文档。
- 浅克隆参考仓库 submodule 目录为空（各设备仓 drivers 快照若存在才纳入）；上游 `UniXNU-sheng@33e941a`、`UniXNU-caihong@fef30ed58e` 未克隆。
- peridot 快照 `drivers/AdrenoMetal` 是否含与 NativeMetal `5a3b1bf` 等价的三缓冲/pacing 逻辑未逐行核对（`FramePacing.h`/`frame_pacing_host.cpp`）。
- peridot 实机每核频率/空闲进入/IPI 时延/簇间迁移/tick 对齐、DPU/vblank/背光寄存器状态、GPU 16K/4K 混合页与 UBWC fault 日志、4 份 GPU 固件 SHA 重算等运行期证据仍缺（沿用 01–04 号报告证据缺口）。
- 所有参考仓库结论基于静态代码/文档；参考仓实机遥测数据未随源码提供。

---

## 6. 2026-12-28 peridot 真机复核与修正

- **P0-1 前提修正**：实际构建树 `.../tree/drivers` 的 Adreno740/AdrenoMetal/DarwinBoot/GopFramebuffer 指向 `UniXNU-peridot/drivers/*`，不是主仓旧子模块 pin `0bd6c5e`。peridot 的 Adreno740 来自 `_legacy/UniXNU-official-20261223/peridot-ios27/drivers/Adreno740`（`ca2e6b0` 谱系，含 M4.x/GL broker/性能分支）并继续本地修改；其 GMU 窗口偏移已改为动态 `gmu_base-gpu_base`（P0-7 实际已完成）。因此不能直接按主仓 pin 覆盖升级，GopFramebuffer/NativeMetal 需先逐提交核对 peridot 分支差异。
- **P0-2 已落地**：`scripts/build-peridot-entry.py` 删除 `smp-skip-cpu=1` 自动兜底，`smp=1` 时强制要求显式 `cpumask=`/`cpus=`，否则 `parser.error`；`peridot-timed-test.py` 同步移除白名单项。peridot 提交 `96ab01a`。
- **P0-3 未实施**：主仓与固件 1000/999/1023 边界仍待统一。
- **launchd 组查询风暴取证**：`20261228-095808-5a175f5a21` 捕获 415s / 208 slots，`HOTX` 采样到 `x20=/etc/group`（22 次）、`x20=mobile`（14 次）、`x20=appstored`（2 次），累计 IO `open=205068 grp=203185`；热点线程 `pc=0x244eae734` 位于 dyld 共享缓存 libc 内，`x23` 并不保存服务名。已加 SP 向上扫描 launchd 影像内返回地址的探针（peridot `97c8b1d`），但因下述 autoreset 缺陷该轮未取回日志。
- **新发现并修复的 autoreset 缺陷**：探针轮将 `--sheng-diag-export 200 --sheng-autoreset 260` 收紧后，full-vfs 诊断导出改变 GPT 计数，`BootLog.c` 的 `h.gpt_last != h.gpt_open` 分支在到达 260s 前直接 `return`，导致设备停在 Settings 无法自动复位。已改为日志停止后继续等待并执行 `sheng-autoreset`，peridot 提交 `55397de`；真机复验前无人值守轮继续使用 415/350。
- **当前阻塞**：测试后设备停在 Settings 页面，USB 无 adb/fastboot 接口，按系统安全限制不得远程执行重启/复位，需要人工长按电源键重启后再继续真机验证。

---

## 7. 2026-12-28 阶段落地记录

- **P0-3 已落地**（主仓 `10915db`）：`scripts/unixnu/payload.py` 新增单一常量 `MAX_COMMAND_LINE = 1000`，超长报错打印越界参数与字节区间；`scripts/unixnu/pipeline.py` 复用该常量并将判断改为 `length > MAX_COMMAND_LINE`（999/1000 放行、1001 拒绝）；新增 `scripts/unixnu/test_payload.py`，与 `test_kernel.py` 共 11 项用例全部通过。
- **P0-4 已落地**（主仓 `10915db`）：`kernel.prelink()` 之前调用 `check_trustcache_layout_flavor()`，用 `root:[A-Za-z0-9_.-]+/(DEVELOPMENT|RELEASE|DEBUG)_ARM64_...` 匹配原生 XNU 的版本串；仅含 `RELEASE` 时立即报错，阻止在 DarwinBoot 固定后置 TrustCache 的布局下进入 prelink。实测最终 `kernel.macho` 同时含原 kernelcache 的 `RELEASE_ARM64_T8110`（2 次）与本机 `ios-obj/DEVELOPMENT_ARM64_BCM2837`（1020 次），因此门禁针对 prelink 前的原生内核文件，不扫描最终产物；纯 RELEASE、DEVELOPMENT 与混合样例均有单测。
- **P0-8 修正（报告假设不适用于当前 peridot 分支）**：当前构建实际使用 peridot 自己的窗口外 GPU 内存池：DarwinBoot 提供 `/chosen/darwinboot-memory-outside` 空闲区表，`package/GpuMemoryPool.cpp` 将其注册到 `Adreno740/NativeAdrenoPool.cpp`，`gpu-pool=0` 可关闭；`prepare-peridot-gmu.py` 的 `SHENG_GMU_POOL_*` 与 `board.toml [gpu] gmu_pool_*` 是 uke 旧路径，peridot 驱动未引用这些宏。已修正 `board.toml` 与 `prepare-peridot-gmu.py` 中“尚未预留 GPU 池”的过期注释，无需再补 `gmu-memory`/UEFI「GMU Pool」三项。
- **工作区与提交整理**：本次把此前留在工作区的有效改动全部原子提交：主仓 `10915db`（P0-3/P0-4）、`956a008`（窗口内存排除区补丁、`Sm8635Platform` kit、32 GiB 稀疏卷、ArmCpu/GopFramebuffer/RamBlock 指针）及审计报告提交；ArmCpu 子模块 `026a955`（SMP 次级核 CPU data 清理 + SPI GIC 诊断）、GopFramebuffer `133c815`（60Hz 刷新与 `nativeSurfaceStride`）、RamBlock `d35966b`（≤2 GiB 保留旧 seed、大容量稀疏卷）；peridot 仓 `6717bdf`/`78a3c84`/`8ce4701`/`15d76a0`/`8f10d52`（探针、GMU delta 修复、GPU SPI 332 IRQ 默认开启与 GIC 读回、壁纸 overlay/内外补丁、SM8635 common 重构）。

---

## 8. 2026-12-28 60Hz 刷新与显示启动参数别名阶段

- **P0-5 部分落地**：`NativeLegacyDisplay.cpp` 新增 `nativeLegacyBootArg()`，`vsync` 缺失时回退 `sheng-vsync`，非法刷新率夹到 60Hz；`publishDisplayAttributes`/EDID 与 vsync tick 共用 `native_legacy_refresh_hz()`，不再各自硬编码 120Hz；`dpu-scanout` 兼容 `sheng-dpu-scanout`，`NativeGOPPresenter.cpp` 的 `fb-gpu` 兼容 `sheng-fb-gpu`。GopFramebuffer 子模块提交 `02af01e`，主仓 `9f85b39`；peridot 仓提交 `f005dc6`（驱动副本同步），`d3ddd93`（`board.toml`、入口脚本改为 `vsync=60`）。
- **构建结果**：`out/logs/noxpcache-kernel.log` EXIT:0，新内核 `kernel.macho` sha256 `e2e433aa47bfe1800468a9e3f883cc4208cc24a20ed6f0381ca5d62293d0dc13`；重打 32GiB 入口 `unmappedPanic-3s-timer-wd430-460-15-trust-ufs-root-data-gpu-builtin-wallpaper-fullwall-notriple-vsyncfixed-p1xarg-widgetrend/peridot-xnu-entry-ram-only.img` sha256 `89fb8393433ee7286f8bc7bad5efb5bdc371f97762cc3b27f47ef8f0f27dbc77`，`kernel_sha256` `73bd49f714a95c11edf6d47df736633f048db017c987321937da52e75d8b0570`，`payload_kernel_sha256` `16fd67a06890b8aa5faf2b5fafbe7dec1626cf0ca637d2aabb77ca3f601154e4`，`data_logical_bytes=34359738368`，`kernel_args` 已确认为单个 `vsync=60`（无重复）、`sheng-dpu-scanout=2`、`ca-triple-buffer=0`、`cpumask=0xfd`、`sheng-autoreset=415`、`sheng-diag-export=350`。
- **当前阻塞**：真机当前处于 Android ADB 在线（`cbaedb69 device`），按安全限制不得由代理触发重启/复位/fastboot；需用户物理进入 Fastboot 后执行 `fastboot boot` 验证本入口。

---

## 9. 2026-12-28 launchd fcntl/spawn 诊断与长进程名采样阶段

- **PID1 诊断补丁**：新增 `patches/xnu/peridot-pid1-spawn-fcntl-stats.patch` 并追加到 `patches/xnu/series`（peridot 提交 `ba893bc`）。在 `sys_fcntl_nocancel` 的 `F_ADDFILESIGS*` 路径统计 PID1 调用次数、缓存命中、错误、慢调用（阈值 24,000,000 ticks）、最近/最慢偏移、签名大小与耗时，并按前 8 次及错误/慢调用打印 `[fcntl1]`；在 `posix_spawn` 入口保存 PID1 前 64 字节路径，统计调用/错误数并保存首个错误路径、末个错误路径与末个成功路径，打印 `[spawn1]`。`BootDiagExport.c` 导出 `FC1 n= cache= err= slow= maxus= off= sz= lc= le= lastus=` 与 `SP1 n= err= e= ep= ok= okp=` 两类行；`BootLog` 现有 8 行预算无需改动。
- **长进程名采样修复**：`p_comm` 上限 15 字符，`iconservicesagent`（18 字符）与 `containermanagerd`（16 字符）此前因 `strcmp` 永不匹配；`BootProcessProbe.c` 新增 `target_match()` 按 15 字符前缀匹配并替换 3 处比较（`ba893bc`）。入口脚本新增 `--trace-role4 iconservicesagent`；由于新 1000 字节命令行上限，显式传 `--trace-role3 ""` 关闭默认 `launchd_cache_loader`，否则 1030 字节被拒。
- **离线构建环境修复**：`port/scripts/prepare-xnu-source.py` 的 `restore()` 改为优先读取 `/home/sypw/.cache/peridot27/xnu-headers-backup`（47 个 DriverKit/TrustCache 头文件），解决 WSL 访问 `raw.githubusercontent.com` 断连；`out/_build_kernel_noxpcache.sh` 补充 `CPATH`/`LIBRARY_PATH` 指向 `host/usr/include/{x86_64-linux-gnu,}` 与 `host/usr/lib/x86_64-linux-gnu`，并在 `CommandLineTools/.../usr/include/bsd/unistd.h` 补最小 `setmode/getmode` 声明，解决 host SETUP 工具链头文件缺失。上述工具链/SDK 改动位于构建机环境，不在 git 仓库内。
- **构建结果**：`out/logs/noxpcache-kernel.log` EXIT:0，新内核 `kernel.macho` sha256 `d5e2d457a64e51ba47fe8e965772e4003c9e5cc5f162c400c64aed646e936575`；重打入口 `.../unmappedPanic-3s-timer-wd430-460-15-trust-ufs-root-data-gpu-builtin-wallpaper-fullwall-notriple-vsyncfixed-p1xarg-widgetrend/peridot-xnu-entry-ram-only.img` sha256 `7782ae87db204ada5653d0e7ba81ccb56e30a1311bc2cc85a4f83faf0ae405f5`，`payload_kernel_sha256` `cb9965d4ac5482cc35a78fb0a0d3206da75c436711ce1e057d26128351c98868`，`data_logical_bytes=34359738368`；`entry.json` 确认 `kernel_args` 为单个 `vsync=60`、`boot-ui-focus=backboardd`、`boot-ui-focus4=iconservicesagent`、无 `boot-ui-focus2/focus3`、`sheng-autoreset=415`、`sheng-diag-export=350`、`cpumask=0xfd`、`ca-triple-buffer=0`。
- **待真机验证与当前阻塞**：设备仍为 Android ADB 在线（`cbaedb69 device`、`fastboot devices` 空），无法由代理触发重启/复位/fastboot；需物理进入 Fastboot 后临时 `fastboot boot` 上述入口，以验证 60Hz 生效、`FC1/SP1` 诊断、`iconservicesagent` 采样与 Settings 启动情况。

---

## 10. 2026-12-28 Data 容器骨架修复与 32 GiB 入口重建

- **根因证据**：最新 capture `20261228-101228-b26c51a5d8` 中 daemon 持续报缺少容器路径：`SystemGroup` 缺失 19 个组（含 `systemgroup.com.apple.lsd.iconscache`、`systemgroup.com.apple.mobileactivationd`），并另报 `systemgroup.com.apple.mobilegestaltcache`、`AppGroup` 56 个及 16 个系统 `System` 容器。检查 `/tmp/data32-raw.img` 确认种子只有空的 `containers/Shared/SystemGroup`，没有 `containers/Data/Application`、`containers/Bundle/Application`、`containers/Shared/AppGroup` 及任何 SystemGroup 子目录；launchd 随后约 250 次/秒 spawn 且反复读取 `/etc/group`，SpringBoard 有 21 个线程等待 `iconservicesagent`（`STKS#3 x21 p94(iconservices)`），Settings（Preferences）从未启动。参照 `docs/devices/opi5plus.md` 的 `mobileactivationd/_performMigration` 失败 trap 与 `docs/devices/aston.md` 缺容器目录经验。
- **修复落地**：`scripts/peridot-data-seed.py`（peridot 提交 `a62ad71`）新增 `SYSTEM_GROUP_IDS` 与 `add_container_skeleton()`，在 Data 种子中预置 `containers/Data/Application`、`containers/Bundle/Application`、`containers/Shared/AppGroup`（root:root 0755），以及 20 个 `SystemGroup/<id>/{,Library,Library/Caches,Library/Preferences}`（`mobile` 501:501 0755，`mobileactivationd` 额外 `Library/{ucrt,dcrt,internal}`），并接入 `prepare()`。此阶段未改 `com.apple.migration` 标记，仍保留 skip-setup 语义。
- **32 GiB Data 镜像重建**：使用已有 `/tmp/data32-raw.img` 经 APFS 虚拟机写入骨架，`apfsck` 通过后打包为 `/tmp/scratch-data-32g-containers.img`（sha256 `7b9f665d62201be2ba1c22f9bbc161838aba05ba4861b24b7788aab91e93a5d1`，logical 34,359,738,368 bytes）；`pyfsapfs` 读回确认 `SystemGroup` 有 20 个组、`lsd.iconscache/Library/Caches` 与 `mobileactivationd/Library/ucrt` 存在（0755）。
- **入口镜像重建结果**：`out/_build-entry-32g-wallpaper2.sh` 改用新 Data 镜像并重新构建 EXIT:0；`out/artifacts/driver-fileset/unmappedPanic-3s-timer-wd430-460-15-trust-ufs-root-data-gpu-builtin-wallpaper-fullwall-notriple-vsyncfixed-p1xarg-widgetrend/peridot-xnu-entry-ram-only.img` sha256 `481d67c93083d4e8c7a5f7f2a9cd10e073b05cda6d18de449a97fe8bedba27a7`，`entry.json` 确认 `data_logical_bytes=34359738368`、`sheng_autoreset_seconds=415`、`sheng_diag_export_seconds=350`、`payload_kernel_sha256=cb9965d4ac5482cc35a78fb0a0d3206da75c436711ce1e057d26128351c98868`，`kernel_args` 与第 9 节一致（`vsync=60`、`boot-ui-focus4=iconservicesagent`）。
- **当前阻塞**：设备仍为 Android ADB 在线（`cbaedb69 device`，`fastboot devices` 空），按安全限制不能由代理执行重启/复位；需物理进入 Fastboot 后临时 `fastboot boot` 此新入口验证容器骨架是否消除 launchd 组查询风暴、恢复设置与图标缓存。