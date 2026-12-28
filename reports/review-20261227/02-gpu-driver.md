# UniXNU / peridot（SM8635, Adreno 735, iOS 27.0.1 24A446）GPU 驱动领域只读审查报告

- 审查日期：2026-12-27
- 审查对象：peridot 板（Poco F6 / Redmi Turbo 3，SM8635，Adreno 735 `0x43030b00`，gen71100）的 GPU 提交/上电/内存/中断/抢占链路
- 审查方式：只读静态代码走读 + 板级配置/构建脚本/补丁/历史文档 + 真机持久 BootLog 文本比对；**未修改任何源码/配置，未运行构建、测试、fastboot、adb 或真机操作**
- 运行时驱动树：`F:\other_project\UniXNU-peridot\drivers\Adreno740\`（板级钩子在 `F:\other_project\UniXNU-peridot\package\GpuPowerProbe.cpp`、`GpuMemoryPool.cpp`）；`F:\other_project\UniXNU\drivers\Adreno740\` 为同源基线镜像，下文行号以 peridot 运行时树为准，镜像树的差异处单独标注
- 关键运行证据目录：`F:\other_project\UniXNU-peridot\out\captures\20261227-224356-8c09081f2f\persistent\untagged-1e0f08fa\latest.txt`（下称 latest.txt）；历史结论见 `F:\other_project\UniXNU-peridot\docs\device-tests\native-metal-v2-addon.md`

## 0. 结论先行（优先级排序）

1. **P1｜GPU 中断链路在板级参数中未启用，fence 等待全部退化为时钟轮询/自旋**：等待者无法被完成中断即时唤醒，是当前「界面可操作但特别卡」与高 fence 超时率最直接、最可操作的诱因。先修 SPI 332 中断路由/挂起清除，再启用 `sheng-gpu-irq=1`。
2. **P1｜双 ring 抢占并非已修复，当前 `sheng-gpu-preempt=0` 单环只是规避态**：历史上 ring1 切换后必现 hang，切换看门狗与 ring1 首判 recovery 未对齐上游；恢复双环前需重写切换/失败降级路径。
3. **P2｜帧级/提交级 CPU 缓存维护带宽是卡顿主因之一**：A520 单核对 26 MiB 帧做 `dc civac` 约 54–55 ms/帧；GPU 侧提交与回收维护在持久日志中累计达秒级，需与 owned-coherent、DCVS、映射属性协同优化。
4. **P2｜GMU AHB fence status 寄存器偏移仍硬编码 SM8550 的 `0x6a000`，与 peridot 板 `0x68000` 不符**，应与定时器路径一样从 DT delta 取值。
5. **P3｜生产级能力尚未补齐**：per-client 隔离、命令流校验/保护、真实中断 fence、GPU reset 等在代码注释中明确标注未完成；启动前 9 s 固定延迟应替换为事件等待。

本轮**未发现可归因于 GPU 内核驱动的确定性 P0（内核 panic / 致命崩溃）**；历史 `__stack_chk_fail`、`fileset unmapped` panic 与 GPU 链路无关（见 §5 证据缺口）。

---

## 1. 审查范围与覆盖情况

| 范围 | 覆盖情况 |
| --- | --- |
| `UniXNU-peridot\drivers\Adreno740`（Service/UserClient/Gmu*/Ring/Submit/Preempt/Pwrup/Memory/Vm/Smmu*/Irq/Timer/Pool/Publish/Profile/CpInit/Firmware/Board/GpuContext/A740HwInit） | 已走读核心编排与校验路径；Submit(99 KB)/Publish(133 KB)/Vm(89 KB) 按风险点定向阅读 |
| `UniXNU\drivers\Adreno740`、`AdrenoMetal`、`NativeMetal` | Adreno740 基线镜像已比对；AdrenoMetal（metal2vulkan）前端标记为废弃，未逐行深读；NativeMetal Rust 后端 `backend-xnu-adreno`、`native-metal-v2-ffi` 定向审查 |
| `kits\ArmSmmu4K`、`AdrenoFirmware`、`AdrenoPM4`、`AirNir`、`VerifiedRoot`、`XnuPrelink` | SMMU 上下文/编程/流/审计、HFI 启动/投票、PM4 头构造已审查；AirNir/VerifiedRoot/XnuPrelink 按离线编译/信任阶段定位 |
| 构建/检查脚本（两仓库 `scripts`）、`board.toml`、`porting.toml`、`configs\peridot-gpu_defconfig` | 已核对 GPU 段、固件 pin、OPPs/流/窗口、固件对象 ABI 校验 |
| XNU / mesa 补丁 | 已审 `non-apple-iommu-bootstrap`、`offline-native-gpu-broker`、`native-arm-pan`、`zzw/zzx`、`sheng-platform-power`、`native-dt-panic-region` 等；mesa turnip 用户态补丁未逐行比对 |
| 日志/captures | 已解析 2026-12-27 最新持久 BootLog 文本；摄像头图片未解析 |

---

## 2. 板级配置一致性核对（已通过项）

`F:\other_project\UniXNU-peridot\board.toml` 的 `[gpu]` 段与 `scripts\data\peridot-gpu-inputs.json` 逐项一致：

| 项 | board.toml | inputs.json | 结论 |
| --- | --- | --- | --- |
| chip_id | `0x43030b00` | `0x43030b00` | 一致 |
| GPU 型号 | Adreno735（gen71100） | `adreno735` / `735` | 一致；驱动目录名为 `Adreno740`，按 chip_id 做 profile 匹配（`NativeAdrenoService.cpp:266`） |
| gmem | `0x180000` | `0x180000` | 一致 |
| gmu_chip | `0x70b0000` | `0x70b0000` | 一致 |
| preempt_record | `0x225000` | `0x225000` | 一致；`NativeAdrenoProfile.cpp:27` |
| SMMU | `0x3da0000` / `0x40000` | `0x3da0000` / `0x40000` | 一致 |
| SID | user `0x00` / secure `0x02` / gmu `0x05` | 同 | 一致 |
| GMU/GPU 窗口 | gmu `0x3d68000`、gpu `0x3d00000` | 同 | delta = `0x3d68000 − 0x3d00000 = 0x68000`（425984，见 inputs.json `core_gpu_delta`） |
| 固件 pin | `[gpu.firmware_pins]` 4 份（gmu/icache/regs/sec）名称、字节数、SHA-256 | `gpufw_*` | 脚本 `build-adreno740-kits.py:93` 按名称/字节/sha 校验；本轮未逐字节重算 SHA（见 §5） |

当前 kernel_args 中 GPU 相关项（`board.toml:239–248`）：`sheng-gpu-power=9`、`gpu-delay-ms=9000`、`sheng-gpu-owned-coherent=1`、`sheng-gpu-metal=2`、`gpu-addon=1`、`sheng-gpu-preempt=0`、`sheng-gpu-dcvs=1`、`fb-bgra=1`、`sheng-dpu-scanout=2`。**未设置** `sheng-gpu-irq`、`gpu-pool`、`gpu-maint-all`、`gpu-fence-wake`、`sheng-gpu-llcc`、`sheng-gpu-zap`、`gpu-ttbr`。

---

## 3. 已确认缺陷

> 严重度定义：P0 致命/阻断启动或内核崩溃；P1 明显影响正确性或主路径性能；P2 局部错误/可规避的性能与可靠性问题；P3 健壮性、遗留技术债或待加固项。

### G1〔P1〕GPU 中断未在板级启用，fence 等待退化为时钟轮询，完成事件无法即时唤醒等待者

- **文件:行号**
  - `F:\other_project\UniXNU-peridot\board.toml:239–248`（kernel_args 无 `sheng-gpu-irq`）
  - `F:\other_project\UniXNU-peridot\package\GpuPowerProbe.cpp:860–874`（`useIrq` 仅在该参数非零时 `armcpu_spi_attach` SPI 332）
  - `F:\other_project\UniXNU-peridot\drivers\Adreno740\NativeAdrenoPublish.cpp:1177`（`const bool wake=timeout_us && g.interrupts && g.wake_by_interrupt && g.wake_lock;`）
  - 同文件 `:419`（`g.interrupts=true;`，仅在板级钩子 `native_adreno_gpu_interrupt` 被调用后置位）
  - 同文件 `:1213–1222`（无中断时仅靠 `g.clock.idle` 暂停一次即跳出轮询）
- **证据**
  - 配置侧：kernel_args 中确实缺少 `sheng-gpu-irq`；SPI attach 代码默认不执行。
  - 日志侧（latest.txt）：`[coherence] ... fence pauses slept=0 spun=55404 timed out=0`（睡眠 0 次、自旋 55404 次）；`[gpu preempt] off/busy trig 0 done 0 ... cpsw irq 0`。
  - 代码侧：`g.interrupts` 只在板级 `gpuIrq`→`native_adreno_gpu_interrupt` 路径上置真；该路径未 attach，故 `wake=false`，等待者走 `:1213` 的 idle-pause 轮询分支。
- **根因**：中断路由在历史上未打通（`native-metal-v2-addon.md:459–465`：`preclear=100000 now=0`、`attach=0 readback=a003`，阻塞在 20 ms 等待或首个 NOP fence），当前默认关闭 IRQ、依靠定时轮询推进 Metal 验证；该规避态被保留到了当前 board.toml。
- **影响**：fence 完成后等待者不能被中断即时唤醒，叠加 500 ms hangcheck 周期（`Publish.cpp:499` `IOSleep(500)`），等待延迟被放大；是 fence 高超时率与卡顿的直接诱因之一。
- **建议修复**：先定位 SPI 332 的挂起清除/路由/使能读回问题（`readback=a003`），打通后在 board.toml 增加 `sheng-gpu-irq=1` 实测；确认完成中断能置位 `g.interrupts`、`IOLockWakeup` 能唤醒 armed waiter（`Publish.cpp:400–406`）。
- **置信度**：高（配置 + 日志 + 代码三方闭合）。

### G2〔P1〕Fence 等待超时率约 22–25%，GPU 退休始终落后提交 1 个 fence；fence 等待超时本身不触发 recovery

- **文件:行号**
  - `F:\other_project\UniXNU-peridot\drivers\Adreno740\NativeAdrenoSubmit.cpp:1311–1316`（`NativeAdrenoRingFenceTimeout` 仅 `++stats_.timeouts`、记录 stall 后返回 `kIOReturnTimeout`，不触发恢复）
  - `NativeAdrenoSubmit.cpp:1461–1466`（hangCheck：需 fence 不变且 `!madeProgress()` 才判 hang）
  - `NativeAdrenoPublish.cpp:494–502`（hangcheck 每 500 ms 周期一次）
- **证据**
  - latest.txt：`[fence wait] calls=1302 timeouts=320 last timed-out fence=989 gpu wrote=988 submitted=989 completed=988`（超时 320/1302 ≈ 24.6%，退休落后 1 个 fence）；`[gpu methods] 6:1301/320/215214`（方法 6 = WaitFence，1301 次调用、320 次失败、累计 215 ms）。
  - 跨捕获复现：`20261227-025529` 955/3794 ≈ 25.2%；`20261226-153442` 系 2975/13208 ≈ 22.5%；`20261227-015550` 1487/391 ≈ 26.3%；`20261227-070719` 15/2 ≈ 13.3%。
  - `native-metal-v2-addon.md:737` 明确：「fence wait 超时本身不触发 recovery」，hang 判定要等到 hangcheck 周期采样到无进展。
- **根因（待拆分）**：中断未接（G1）+ 单环无抢占（G3）+ DCVS 可能压在低时钟（S5）+ 提交/回收缓存维护带宽瓶颈（G5）+ 轮询路径锁内派发，多因叠加；本轮未能在静态层面唯一归因。
- **影响**：用户态 WaitFence 走外层睡眠/等待，超时后返回错误；后台/短帧负载下表现为交互掉帧与卡顿。
- **建议修复**：先打通中断（G1）；核对 DCVS 投票是否在短帧负载下把 GPU 压在 floor（500 MHz）；评估在无进展 ring 的首次采样（~500 ms）即进入 recovery，而不是等到多周期确认；补充每 ring 的 fence 进度观测。
- **置信度**：症状确认高；根因待验证。

### G3〔P1〕双 ring 抢占在 ring1 切换后必现 hang，当前单环是规避态而非修复

- **文件:行号**
  - `F:\other_project\UniXNU-peridot\board.toml:245`（`sheng-gpu-preempt=0`，单环）
  - `F:\other_project\UniXNU-peridot\drivers\Adreno740\NativeAdrenoPreempt.cpp`（抢占记录/切换/释放）
  - `NativeAdrenoSubmit.cpp:535–588`（driveSwitch/nudge）、`:603–621`（completeSwitch/restoreWptr）
  - `NativeAdrenoRing.cpp:407` `restoreWptr()`、`:415` `nudgePreemptYield()`
- **证据**（`native-metal-v2-addon.md:735–739`，与代码路径对应）
  - `sheng-gpu-preempt=2` 两轮（`20261227-032210-bf44b858d0`、`20261227-025529`）：唯一一次切到 ring1 后作业不再前进；一次切换本身 310 ms，hangcheck 到 `us=152135436` 才报 hang #1，等待者最长 1.3126 s；recovery 全程仅 2.38 ms；ring1 被永久 `markPreemptDead` 弃用。
  - 规避态：`20261227-033138` 轮 preempt=0 单环 `hangs 0 restarts 0 failed 0`、最长 fence wait 5169 µs。
- **根因**：ring1 切换看门狗未对齐上游 10 s 常量；切换完成/restoreWptr/nudge 路径在 ring1 停住后没有及时判死；失败时整卡 restart + 弃 ring1，降级策略过激。上游 `drm/msm a6xx_preempt.c` 在抢占初始化失败时降级 `nr_rings=1`。
- **影响**：当前单环下多客户端并发无法切环，长任务阻塞短任务；双环能力尚未达到可恢复生产的状态。
- **建议修复**：若恢复双环，先降到 mode 1（仅后台/低优先级进 ring1）；切换看门狗与上游 10 s 对齐；失败时不直接整卡 restart + 弃 ring1；重点复核 `driveSwitch/nudge`、`completeSwitch/restoreWptr`；对无进展 ring1 在第 1 次采样即触发 recovery，把等待上限压到 ~0.5 s。
- **置信度**：高（文档结论 + 代码路径 + 规避后实测对照）。

### G4〔P2〕GMU AHB fence status 寄存器偏移硬编码 SM8550 delta `0x6a000`，与 peridot 板 `0x68000` 不符

- **文件:行号**
  - `F:\other_project\UniXNU-peridot\drivers\Adreno740\NativeAdrenoService.cpp:211–212`
    - `if(clear)return io->write32(io->cookie,ShengGmuCore,0x23b14u*4u-0x6a000u,0x7u);`
    - `return io->read32(io->cookie,ShengGmuCore,0x23b13u*4u-0x6a000u,status);`
  - 基线镜像 `F:\other_project\UniXNU\drivers\Adreno740\NativeAdrenoService.cpp:173–174` 同样硬编码 `0x6a000`。
  - 对照：定时器路径已改为从 DT 取 delta——`Service.cpp:366–368`（`gmu_base-gpu_base` 计算后 `NativeAdrenoTimer::setGmuBaseDelta(delta)`）、`NativeAdrenoTimer.cpp:23–26`。
- **证据**：peridot-gpu-inputs.json board 段 gmu `0x3d68000`、gpu `0x3d00000`，`core_gpu_delta=425984=0x68000`；定时器注释（`NativeAdrenoTimer.cpp:20–26`）已记录 SM7675 delta 为 `0x68000`、counter 偏移 `0x16220`。fence status 仍按 SM8550 delta `0x6a000` 计算，两板相差 `0x2000`。
- **根因**：该寄存器偏移换算沿用了早期 SM8550 钉版常量，未与定时器路径统一到 DT 生成的 `SHENG_GMU_CORE_GPU_DELTA`。
- **影响**：若 `ShengGmuCore` 窗口按 GMU base 寻址，fence status 读/写会落到偏移差 `0x2000` 的邻近位置；当前该回调在 `gmu_io_bound_?gmu_fence_status:nullptr`（`Service.cpp:551`）条件下才接入，实际影响取决于窗口划分，需上机读回确认。
- **建议修复**：用与定时器相同的 delta（生成头 `SHENG_GMU_CORE_GPU_DELTA` 或 `setGmuBaseDelta` 同源值）替换两处 `0x6a000`；补一条该寄存器读回校验日志。
- **置信度**：中-高。

### G5〔P2〕帧级/提交级 CPU 缓存维护带宽是卡顿主因之一（A520 单核瓶颈）

- **文件:行号**
  - `F:\other_project\UniXNU-peridot\drivers\Adreno740\NativeAdrenoVm.cpp:509`（`publishForDevice(0,memory->bytes(),permissions&ArmSmmu4KWrite,distrust_write_combined_)` 每映射做 cache 维护）
  - 相干/同步路径：`NativeAdrenoMemory.cpp:125/136`（owned-coherent 位图原子操作）；`board.toml:242` `sheng-gpu-owned-coherent=1`
- **证据**
  - latest.txt：`[maint] alloc 33/42004 map 38/54104 submit 3875/5680268 complete 2303/5669064`（会话内 submit 维护 5.68 s、complete 维护 5.67 s）；`[direct scanout] flips ... held for the GPU 541 total 1360262us longest 6642us`（541/922 帧被 GPU 持有，累计 1.36 s）。
  - `native-metal-v2-addon.md:677–684`：A520 单核对 26 MiB 帧 `dc civac` 实测 `f=54.8 ms`、整帧 73–77 ms；跳过维护后 `c=` 从 14.1 ms 涨到 74.5–75.4 ms（延迟转入 `convertHalfRows`）；`fb-half m=0.26 ms / f=53.6–54.4 ms / c=15.0 ms`。
- **根因**：CPU 侧在单核、owned-coherent/映射属性约束下逐帧做物理页 cache 维护，带宽受 A520 限制；GPU 渲染本身在当前轮次并非主瓶颈（`20261226-165052` vmm=0 对照：BGRA8888 offer/done 35–36 ms，但 GPU 提交降到 8 次）。
- **影响**：每帧固定数十 ms 的维护开销直接表现为「明显卡顿、基本无法连续操作」。
- **建议修复**：复核 framebuffer/import IOSurface 的 SMMU cacheability 与 owned-coherent 路径，减少重复 clean/invalidate；评估只读视图跳过 write-back；将帧缓冲维护移出热路径（多核/异步）；结合 G1 中断与 G2 fence 观测区分 GPU 侧与 CPU 侧耗时。
- **置信度**：高（实测帧时间 + 文档对照 + 代码路径）。属性能瓶颈，非功能错误。

### G6〔P3〕上电初始化存在 9 s 固定延迟；GMU coldStart 短等待历史上多次阻塞启动

- **文件:行号**
  - `F:\other_project\UniXNU-peridot\board.toml:241`（`gpu-delay-ms=9000`）
  - `F:\other_project\UniXNU-peridot\drivers\Adreno740\NativeAdrenoGpu.cpp` / `GpuPowerProbe.cpp`（probeThread 等待后进入 GPU 路径）
- **证据**：`native-metal-v2-addon.md:554–570`：该延迟用于让日志监视器先启动、避开 `bsd_autoconf()` 后半段竞争；历史上 GMU `coldWait()` 的 `IODelay(100)` 在单核启动环境被放大到远超轮询预算，后改为 `mach_absolute_time` 有界自旋（`:254–257`）。
- **根因**：用固定睡眠替代上游 fuxi/uke 的事件等待（等 AGXAccelerator 发布信号）。
- **影响**：启动路径阻塞 9 s；短等待在慢时钟/单核心环境下仍是时序敏感点。
- **建议修复**：对齐 fuxi/uke：导出 `native_gpu_metal_stage` / `native_gpu_probe_done`，在 launchd/backboardd 前等待 Accelerator 发布事件，去掉固定 9 s 睡眠；coldStart 轮询保持有界自旋并带子阶段日志。
- **置信度**：中。

### G7〔P3〕NativeMetal mailbox RPC 轮询 500 µs/次、上限 3 s，payload 上限 0x700

- **文件:行号**
  - `F:\other_project\UniXNU\drivers\NativeMetal\rust\backend-xnu-adreno\src\transport.rs:433–438`（payload max `0x700`）
  - 同文件 `:456–462`（6000 次 × `std::thread::sleep(Duration::from_micros(500))`，总预算 3 s）
- **证据**：轮询循环在 mailbox 模式下每次 RPC 固定睡 500 µs；真机当前是否走 tunnel（直接 IOKit）还是 mailbox（共享页 RPC）未在本轮确认。
- **根因**：mailbox 模式缺乏中断/事件唤醒，靠定时轮询。
- **影响**：若真机走 mailbox，每次命令派发引入固定轮询粒度与最坏 3 s 等待。
- **建议修复**：确认 on-device 传输模式；mailbox 路径补事件/信号量唤醒；缩小轮询粒度或改为中断驱动。
- **置信度**：低（路径未确认）。

### G8〔P3〕生产级能力未补齐：per-client 隔离、命令流校验/保护、真实中断 fence、GPU reset 仍在推进中

- **文件:行号**
  - `F:\other_project\UniXNU-peridot\drivers\Adreno740\NativeAdrenoVm.h:30–31`（注释：VM 在 per-client 隔离、提交校验/保护、真实 IRQ fence、reset 实现之前不得向 app 暴露）
  - `NativeAdrenoPublish.cpp:8`（注释：hang 后通过板级 hook restart，只有肇事客户端看到 device lost；不是 Metal 生产就绪的恢复模型）
- **证据**：代码自述的阶段状态；当前单环 + 轮询 + 诊断日志仍属 bring-up 阶段。
- **影响**：多客户端并发、恶意/异常命令流、GPU 崩溃隔离等场景尚未加固。
- **建议修复**：按 VM 头注释清单逐项补齐：隔离页表/句柄隔离、PM4/IB 命令流合法性校验、中断驱动 fence、可恢复的 GPU reset 与客户端隔离。
- **置信度**：高（设计状态记录）。

---

## 4. 待验证疑点（未闭合，不下缺陷结论）

### S1 启动 bringUp 路径 ring/fence/sqe/pwrup IOVA 固定为 0
- `NativeAdrenoService.cpp:436`（`const uint64_t ring_iova=0,fence_iova=0,sqe_iova=0,pwrup_iova=0;`）、`:540–543`、`:570–582`；`NativeAdrenoVm.cpp:519`（`changes[i]={iova+span.offset,...}`）。
- 疑点：这些驱动自有缓冲映射在 GPU VA 0 + span.offset；需确认 GPU VA 0 是否为预期入口、SMMU aperture 是否覆盖、CP init 取址是否正确。运行日志显示 ring 可推进（fence=989、words 54），疑似可用，但代码无注释说明该约定。**置信度**：低。

### S2 CP 启动 fence 等待仅 2000 µs
- `NativeAdrenoService.cpp:596`（`ring_.wait(start_fence,&clock,2000,nullptr)`）。
- 疑点：冷启动慢时钟/GMU 刚上电时 2 ms 预算可能过早超时；本轮日志未见该路径超时统计，需结合 `C10ok R1 I100000` 轮次复核。**置信度**：低。

### S3 16K CPU / 4K GPU 混合页与 PA 宽度
- `kits\ArmSmmu4K\ArmSmmu4KContext.c`（TG1=4K、TG0=4K，VA/PA 32–48 bit）；`NativeAdrenoMemory.cpp:11–12`（PA 宽度白名单 32/36/40/42/44/48）、`:191`（`1<<bits`）。
- 疑点：需核对 peridot DRAM 起始与 >4 GiB 物理地址在 GPU 映射路径无 32 位位移截断；`zzx-pmap-sync-64bit-pa.patch` 已修 `pp << PAGE_SHIFT` 高位丢失（见 §6），需确认 GPU 映射路径无同类写法。**置信度**：中。

### S4 UBWC 格式与 IOSurface 压缩描述匹配
- `NativeAdrenoProfile.cpp:27`（`ubwc_version=4`）。
- 疑点：需确认 A735 UBWC 格式与导入 IOSurface 的压缩描述（`[import] alive=2`）匹配；日志未见压缩相关 fault，但未逐字段比对。**置信度**：低。

### S5 DCVS 在短帧负载下是否压在 floor
- `board.toml:246` `sheng-gpu-dcvs=1`；latest.txt `rings ... dcvs=139`。
- 疑点：HFI 频率投票在后台/短帧负载下是否把 GPU 压在 500 MHz floor，放大 fence 滞后；需结合 DCVS 投票/读回日志逐帧核对。**置信度**：中。

### S6 AdrenoMetal 废弃前端未深读
- `drivers\AdrenoMetal\NativeBridgeMetalFrontend.mm`（488 KB）、`HostMetalCommandServer.mm`（42 KB）、`NativeAdrenoMetalPlugin.mm`。
- 疑点：该 metal2vulkan 路径已标记废弃，真机走 NativeMetal V2（`backend-xnu-adreno` + ObjC `NativeAdrenoMetalV2`）；本轮未逐行审查。**置信度**：不适用（范围排除）。

### S7 Rust 生产路径两处 `pm4_ring.as_ref().unwrap()`
- `drivers\NativeMetal\rust\backend-xnu-adreno\src\lib.rs:3164`、`:3916`。
- 疑点：unwrap 依赖前置 `ensure_pm4_ring_for_bytes` / `reserve_pm4_ring_slice` 守卫；守卫不当时会在 Rust 侧 panic。建议补 None 检查并返回 ABI 错误，与 `Submit` 路径的 `kIOReturn*` 错误语义对齐。**置信度**：中。

### S8 GMU / GPU 预留池未在 ADT 预留
- `scripts\prepare-peridot-gmu.py:584–594`（注释：peridot ADT 未预留 GMU pool 与 GPU 22 MiB 池，当前走内核 VM fallback）。
- 疑点：碎片化内存上连续大 payload 分配风险（历史 `GMUCTX step 1` 阻塞，见 `native-metal-v2-addon.md:149–153`）；当前已改分散页，但池预留仍是稳定性隐患。**置信度**：中。

### S9 双 ring 恢复后的降级/看门狗细节（承接 G3）
- `Submit.cpp:535–588`、`:603–621`；`Ring.cpp:407/:415`。
- 疑点：`driveSwitch/nudge`、`completeSwitch/restoreWptr`、`markPreemptDead` 的具体时序竞态需在上机双环复测时用 CP 寄存器快照定位；本轮静态无法闭合。**置信度**：中。

### S10 方法 3/4/19 累计耗时未定位
- latest.txt `[gpu methods] 3:954/0/143487 4:709/0/102953 19:981/0/237829`（BoMap/BoFree/Queue 类调用累计 143/103/238 ms）。
- 疑点：未在本轮拆分是 CPU 维护、锁等待还是驱动对象扫描开销；`[gpu pending] <1=196 <2=6 <4=9 ...` 挂起深度同理。**置信度**：低。

### S11 SMMU 上下文 MAIRE 属性与帧缓冲 cacheability 一致性
- `ArmSmmu4KContext.c:97`（MAIRE=`0xff44`：普通 WB 与设备属性混合）。
- 疑点：需核对 GPU 对 framebuffer/import 的 shareability/cacheability 与 `owned-coherent`、`makeWriteCombined` 路径一致，避免 CPU/GPU 视图属性不匹配导致的脏行/别名问题（历史 GMU payload WC 实验反复回撤，见文档 `:232–242`、`:314–319`、`:371–386`）。**置信度**：中。

### S12 固件 pin 逐字节比对未执行
- `board.toml:63–75` 与 inputs.json `gpufw_*`；`build-adreno740-kits.py:93`。
- 疑点：脚本门禁按名称/字节/sha 校验，但本轮未离线重算 4 份固件 SHA-256 与 pin 表逐一对齐。**置信度**：低。

---

## 5. 证据缺口与本轮未覆盖项

1. **无新上机 dmesg**：本轮仅读取持久 BootLog 文本（`latest.txt`/`msgbuf.txt`/`kernel.rings.txt`）；摄像头 `full*.jpg` 未解析，画面/网格/帧缓冲问题未做图像级复核。
2. **用户态 ObjC 大件未逐行审**：`NativeAdrenoMetalV2.mm`（2.4 MB）、`NativeBridgeMetalFrontend.mm`（488 KB）未逐行阅读；`HostMetalCommandServer.mm`、`NativeAdrenoMetalPlugin.mm` 仅按提交路径定位。
3. **Mesa turnip 用户态补丁未逐行比对**：`patches\mesa` 下 KMD 桥、timeline wait-many、BO finish/lock 等补丁仅按标题与提交/内存/缓存主题归类，未核对具体改动。
4. **离线 kit 未深挖**：AirNir（编译器后端）、VerifiedRoot（信任链）、XnuPrelink（重定址）、AdrenoPM4（PM4 头/常量/光栅/VPC/着色器）按离线阶段定位，未逐一展开 GPU 相关逻辑。
5. **SMMU/VM 深层正确性缺真机佐证**：16K 混合页、PA>4 GiB、UBWC 格式、别名冲突判定（`exclusivePages`/preflight）本轮无真机 fault/挂载日志交叉验证。
6. **历史崩溃归因**：`__stack_chk_fail`（`20261225-200342`，corecrypto `bl ___stack_chk_fail`）、`fileset unmapped` panic、`EXC_ARM_DA_ALIGN`（dyld LINKEDIT 对齐）均已定位到用户态/启动布局/链接期问题，与 GPU 内核驱动无关；本轮未发现 GPU 驱动导致的内核 panic 证据。
7. **CPU 多核态 GPU 结论有限**：SMP 7 核/8 核轮次 GPU 样本仅 1–6 次 IB（`20261226-220726`、`c9547491`），8 核下 GPU 提交/回收性能尚未有足够样本。

---

## 6. 相关补丁审查要点（XNU / mesa）

| 补丁 | 与 GPU 的关系 | 审查结论 |
| --- | --- | --- |
| `patches\xnu\non-apple-iommu-bootstrap.patch` | 非 Apple IOMMU 引导，为 SMMU/设备 DMA 提供 bootstrap 路径 | 引导表/上下文路径清晰，未见越界引用 |
| `patches\xnu\offline-native-gpu-broker.patch` | 原生 GPU broker 发布/挂载 | 与 `gpu-addon=1`、addon 挂载链对应 |
| `patches\xnu\zzw-native-adreno-sandbox-grant.patch` | 放行 backboardd 等打开 `AGXDeviceUserClient`（`0x4147`） | 含 `NativeSandboxGrantProcess="*"` 通配，调试态放行；正式路径应收敛进程名单（文档 `:726` 注：原位改 plist 不匹配原 `.sig`，仅 `launchd_unsecure_cache=1` 可用） |
| `patches\xnu\zzx-pmap-sync-64bit-pa.patch` | 修复 `pp << PAGE_SHIFT` 32 位位移丢失高位物理地址 | 已确认修复方向正确；需在 GPU 映射路径复查无同类截断（S3） |
| `patches\xnu\native-arm-pan.patch` | ARM PAN 用户态/内核隔离 | 与 GPU 导入任务地址校验协同（`Memory.cpp:367` 地址/对齐/溢出检查） |
| `patches\xnu\sheng-platform-power.patch` | 平台电源/时钟域 | 与 GMU/GCC/DCVS 投票链路相关；本轮未逐行核对时序 |
| `patches\xnu\native-dt-panic-region.patch` | 宕机保留区 | 与 GPU 驱动无直接耦合 |
| `patches\mesa\turnip-darwin-*.patch` | turnip KMD 桥/timeline/BO 缓存 | 未逐行比对（§5.3） |

---

## 7. 附：本轮引用的关键日志行（latest.txt，20261227-224356-8c09081f2f）

```text
[gpu ibs] submissions=982 ibs=982
[fence wait] calls=1302 timeouts=320 last timed-out fence=989 gpu wrote=988 submitted=989 completed=988
[gpu methods] 6:1301/320/215214   3:954/0/143487  4:709/0/102953  19:981/0/237829
[coherence] ... submit=107826 complete=0 ... fence pauses slept=0 spun=55404 timed out=0
[gpu preempt] off/busy trig 0 done 0 ... cpsw irq 0
[rings] tl=982 stall=15 dcvs=139
[maint] alloc 33/42004 map 38/54104 submit 3875/5680268 unmap 1/12 complete 2303/5669064
[direct scanout] flips 922 ... held for the GPU 541 total 1360262us longest 6642us
[gpu tables] mode 2 cp 78 cpu 1 made 10 freed 6 live 4 peak 5 fail 0
[gpu recovery] hangs 1 restarts 1 failed 0
[gpu pending] <1=196 <2=6 <4=9 <8=0
```

> 说明：`[coherence] complete=0` 为该统计槽位的当前快照口径，不代表完成计数为 0；完成数以 `[fence wait] completed=` 与 `[gpu ibs]` 为准。
