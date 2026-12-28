# UniXNU（peridot / SM8635 / iOS 27.0.1 24A446）显示领域只读审查报告

- 审查日期：2026-12-27
- 审查方式：只读静态审查（源码、构建/配置脚本、补丁、文档、离线日志与 captures 文本）；未运行任何构建、测试、fastboot、adb 或真机操作。
- 审查范围：`drivers/GopFramebuffer`、`drivers/AdrenoMetal` scanout 路径、`drivers/Adreno740` 同步头、`UniXNU-peridot` 构建/打包脚本、`board.toml`/`porting.toml`/`defconfig`/`dts`、相关 XNU 补丁、`docs` 与 `out/logs`、`out/captures` 文本。
- 行号为本次只读核对所得；个别跨文件引用以文件路径 + 符号名标注。
- 已知现象基线：界面可操作但特别卡；引导页后出现代表报错位置内存地址的白块（白块成因属引导/内核诊断链，本报告只在显示侧的呈现/回退/纯色填充路径上给出观察，不深入引导链）。

> 严重度定义：**P0** 崩溃/内存损坏/安全问题；**P1** 显著影响功能或帧率的主路径问题；**P2** 局部缺陷、硬件未接入或一致性缺口；**P3** 健壮性、边缘路径与待确认项。

---

## 1. 显示拓扑与链路现状（事实陈述）

### 1.1 代码组件与职责

| 组件 | 路径 | 职责（本次核对） |
| --- | --- | --- |
| Legacy 显示主类 | `drivers/GopFramebuffer/NativeLegacyDisplay.cpp`（4052 行） | 绑定原始 `IOMobileFramebufferLegacy` ABI；交换校验、format/边界校验、DPU backend 路由、vsync/定时呈现/两阶段 latch、fence 等待、CPU 回退拷贝与半浮点转换、快照钉扎。 |
| GOP 呈现器 | `drivers/GopFramebuffer/NativeGOPPresenter.cpp` | 把整面帧搬到 UEFI GOP 启动帧缓冲（bootMapping），按 GOP 几何/stride 对齐标量存储，不走通用 `memcpy`。 |
| 移动显示提供方 | `drivers/GopFramebuffer/NativeMobileDisplay.cpp` | 向 CA/渲染服务导出显示属性（层、format、刷新率等）。 |
| DPU backend 抽象 | `drivers/GopFramebuffer/NativeDpuBackend.h` | `NativeDpuBackendOps`（start/stop/blank/canScanout/querySurfaceFences/reserveScanout/pollLatched/scanoutBusy…）、层/UBWC/YUV/10bit/FP16 能力位、页面槽位表。 |
| 定时呈现/锁存 | `NativeTimedPresent.h`、`NativeLatchSchedule.h` | 帧延迟区间、两阶段 latch 调度、粗唤醒/轮询容差。 |
| 交换请求/扫描回退/快照 | `NativeLegacyRequest.h`、`NativeScanReturn.h`、`NativeSnapshotPin.h`、`NativeGOPWire.h` | 单/多层/空白交换状态校验、stride/bpp/矩形边界、扫描返回回退、快照防释放、GOP 线协议字。 |
| AdrenoMetal scanout | `drivers/AdrenoMetal/GpuScanoutPresenter.h`、`GpuScanoutClient.h`、`shaders/scanout_convert.ll`、`bridge/scanout_host.mm` | GPU compute 把半浮点/编码面转为显示字节；BGRA 拷出时 alpha 置不透明；未知 format 拒绝。宿主自测覆盖线性/编码分支。 |
| Adreno740 同步 | `drivers/Adreno740/NativeAdrenoScanoutSync.h` | 基于 GPU 环/表面 fence 的同步状态与槽位页面校验。 |
| 板级支持桩 | `UniXNU-peridot/package/LegacyDisplaySupport27.cpp`（74 行） | peridot 板级显示探针、默认 BGRA 表面工厂；未定义 `PERIDOT_HAS_ADRENO` 时落本地弱符号桩。 |

### 1.2 实际生效链路（结合代码、配置与离线日志）

1. **帧缓冲来源**：显示不依赖 DSI/DPU 面板驱动，而是复用 UEFI 交接的 GOP console 帧缓冲（`PE_current_console` 映射）。`dts/peridot.dts` 全文 31 行，**没有任何 DPU/DSI/panel/backlight 节点**（见 D-05）。
2. **直出路由**：`gDpuBackendOps` 只能由 `native_dpu_register_backend()` 赋值（`NativeLegacyDisplay.cpp:4019-4023`）；全树检索**没有第二个注册调用方**。peridot 板级桩把 DPU/UBWC/vblank/背光全部返回 false/0（`LegacyDisplaySupport27.cpp:55-72`），因此 `backendActive` 实际为 false，多层/UBWC/YUV/P010/10bit/FP16 直出能力未生效（见 D-03、D-04）。
3. **帧路径**：Metal 渲染出的 RGBA16F（`RGhA`）面显示管线无法直出，必须 CPU 逐像素转 BGRA；BGRA 面走 CPU 行拷贝/缩放 blit。GPU compute 转换能力（`scanout_convert.ll`）存在，但 peridot 上 GPU 提交量极少（见 D-02、S-07）。
4. **vsync**：无硬件 vblank IRQ 接入，由 work-loop 定时器兜底；仅当至少一个客户端开启 vsync 通知才真正发送（`NativeLegacyDisplay.cpp:395-398、2330-2372`）。
5. **离线日志基线**：`out/captures/20261227-211840-9cba9429c2/.../slots.txt` 等显示 `[direct scanout] flips 0 mapped 0 mapfail 0 copied 0 to boot 0`、`vsync hz=120 sent=0 arms=0`、`req=1 ... head=0 cli=0`；这些 captures 为 `fileset-probe`/离线回放（`entry.json: hardware_tested=false`），渲染服务未提交真实帧，故槽位计数为 0，**不能作为实机帧路径已验证的证据**（见证据缺口）。

---

## 2. 已确认缺陷（代码 / 配置 / 日志可直接证实）

### D-01　[P1] 每帧整面 CPU 缓存维护（clean + invalidate），是卡顿主因之一

- **文件:行号**：`drivers/GopFramebuffer/NativeLegacyDisplay.cpp:3116`（`flush_dcache64(source->getVirtualAddress(),(unsigned)source->getLength(),false)`，位于每帧 transfer 路径）；映射见 `:3112`（`kIOMapCopybackCache`）。
- **问题描述与证据**：CPU 回退路径每帧先把源 IOSurface 的整块映射清缓存并失效，以避免复用上一帧脏行。移植记录中的实测耗时：
  - `porting.toml:299`：`fb-half flush_dcache64 f=56.7 ms`、`convertHalfRows c=13.6 ms`；
  - `porting.toml:301`：`m=0.26 ms, f=54.8 ms, c=14.1 ms`，结论为 55 ms 开销来自 A520 缓存维护带宽而非 kvtophys/屏障；
  - `porting.toml:303`：`f=53.6-54.4 ms, c=15.0 ms`；
  - `porting.toml:7`：26 MiB RGBA16F 的 dc civac 约 55 ms/frame。
- **根因**：源面以 copyback 缓存重映射，驱动选择整面 clean/invalidate 来保证一致性；单核 A520 上整面缓存维护带宽成为瓶颈。`porting.toml:304` 反证：去掉缓存维护后冷 DRAM 读延迟全部压到转换阶段（`c=74.5-75.4 ms`），帧率与可操作性进一步恶化，说明缓存维护不能简单关闭。
- **建议修复**：
  1. 首选把帧交到 GPU 2D blit / DPU 直出，避免 CPU 读源面（配合 D-02、D-03）；
  2. 若仍走 CPU，按脏行/增量维护而非整面；先在实机确认源面真实 cache 属性，再选最小必要维护动作（clean 还是 invalidate）。
- **置信度**：高。

### D-02　[P1] RGBA16F 半浮点帧强制 CPU 逐像素转换 + 整面拷贝，直出管线不支持 RGhA

- **文件:行号**：`NativeLegacyDisplay.cpp:3135-3149`（半浮点 `convertHalfRows` 分支）；转换定义 `:526`；直出限制注释 `:362-366`；format 识别 `:415-417`。
- **问题描述与证据**：Metal 设备一旦渲染，渲染服务为该面板选 RGBA16F（`RGhA`）；显示管线/DPU 直出不支持该格式，每一帧都要 CPU 做半浮点→BGRA 转换并整面写到 GOP 帧缓冲。实测 `c=13.6-15.0 ms`（`porting.toml:299、303`）；`porting.toml:304` 无缓存维护时 `c=74.5-75.4 ms`，仅 130 次交换，操作员反馈慢到难以操作。
- **根因**：GPU/DPU 直出链路未就绪，半浮点面只能在 CPU 完成格式降级；转换表（负/NaN/Inf 截断）与逐像素 64 位读写在单核上成本高。
- **建议修复**：
  1. 用 AdrenoMetal 已有的 compute kernel（`scanout_convert.ll`）在 GPU 完成半浮点→BGRA，再由 DPU/2D blit 上屏；
  2. 或在合成/表面分配阶段固定 8-bit BGRA，避免渲染服务选择半浮点；
  3. 转换循环保留同像素缓存与 64 位存储等已落地优化（`porting.toml:299`），但不应作为长期方案。
- **置信度**：高。

### D-03　[P1] peridot 上没有任何 DPU backend 注册，`sheng-dpu-scanout=2` 直出/多层/UBWC 等能力实际未生效

- **文件:行号**：注册唯一入口 `NativeLegacyDisplay.cpp:4019-4023`；backend 激活判断 `:1239-1245`；多层能力门控 `:1249-1253`；板级桩 `UniXNU-peridot/package/LegacyDisplaySupport27.cpp:55-62`；启动参数 `board.toml:248`（`sheng-dpu-scanout=2`）。
- **问题描述与证据**：
  - `gDpuBackendOps` 仅在 `native_dpu_register_backend()` 内通过原子写赋值；全树（`drivers/**`）检索无其它 `register_backend` 调用方。
  - 板级桩：`native_adreno_both_rings_fences=false`、`native_dpu_query_ubwc_surface=false`、`native_dpu_retain_ubwc_companion=false`、`native_dpu_ubwc_ready=false`（`LegacyDisplaySupport27.cpp:55-62`）。
  - 离线槽位：`[direct scanout] flips 0 mapped 0 mapfail 0 copied 0 to boot 0`（见 1.2 第 5 点）。
  - 结果：`backendActive=false`，`wantMulti=false`，`dpuLayers` 回落到 1；UBWC 压缩面被拒或回退 CPU 拷贝；多图层合成不在 DPU 完成。
- **根因**：SM8635 的 DPU/层合成驱动（`NativeDpuBackendOps` 实现）尚未接入并注册；弱符号落到本地空桩。`sheng-dpu-scanout=2` 只是开启内置两路 VIG 直取候选，并不等于 DPU backend 在线。
- **建议修复**：
  1. 实现 SM8635 DPU backend（寄存器/层提交/ fence 回调/UBWC 伙伴面），在 probe 阶段调用 `native_dpu_register_backend`；
  2. 在 backend 就绪前，文档与配置层明确“直出未验证、回退 GOP/CPU 拷贝”，避免 `sheng-dpu-scanout=2` 被误读为 DPU 已启用；
  3. 补直出命中率/回退原因的实机遥测。
- **置信度**：高。

### D-04　[P1] 板级支持把硬件 vblank、背光、显示 standby、UBWC 探测全部桩为空操作

- **文件:行号**：`LegacyDisplaySupport27.cpp:65-72`（backlight/standby/vblank/UBWC 桩）、`:55-56`（双环 fence 桩）；vblank 注册与降级 `NativeLegacyDisplay.cpp:2387-2401`；无硬件 vblank 时的定时器兜底 `:2333-2339`；vblank 锚点 `:1128`、`:2392`。
- **问题描述与证据**：
  - `sheng_dpu_vblank_register(...)` 返回 false → `gopHwVblank=false`；`sheng_dpu_vblank_last_abs()` 恒 0；
  - `qcom_dsi_backlight_set_level/nits`、`sheng_backlight_set_level`、`sheng_display_standby_notify/wait_awake` 均为空函数；
  - `native_dpu_ubwc_ready()` 恒 false。
- **根因**：真机 DSI/DPU vblank IRQ、背光 PWM/regulator、standby 回调尚未接到板级钩子；当前依赖 bootloader 点亮的面板。
- **影响**：vsync 无硬件时间锚点（PLL 无法对齐面板真实 vblank）；背光不可由系统调节；UBWC 面无法走直出。
- **建议修复**：接入真机 vblank IRQ 与背光/standby 控制；补齐 UBWC 探测与伙伴面绑定；在未接入前不要在属性里声称多层/压缩能力。
- **置信度**：高。

### D-05　[P2] 设备树缺少显示硬件节点（DPU/DSI/panel/backlight）

- **文件:行号**：`UniXNU-peridot/dts/peridot.dts`（全文 31 行）；`configs/peridot_defconfig` 未选择显示相关 DT/板级驱动。
- **问题描述与证据**：对 dts 检索 `display|dpu|dsi|panel|backlight|fb|framebuffer|vsync|ubwc` 无命中；显示完全依赖 UEFI GOP 交接的启动帧缓冲。
- **根因**：未在 DT 中描述显示控制器与面板资源；板级显示探测走 bootloader 交接而非内核枚举。
- **建议修复**：随 DPU backend 一起补 DSI/DPU/panel/backlight DT 节点与对应匹配驱动；至少在 DT 中保留 bootloader 帧缓冲预留内存节点并标注其 stride/几何。
- **置信度**：高（节点缺失已核实；硬件具体寄存器映射待补）。

### D-06　[P2] vsync 定时器频率与面板实际刷新率未核对（配置 120 Hz，历史捕获用 60 Hz）

- **文件:行号**：默认/启动参数 `NativeLegacyDisplay.cpp:402-404`（`native_legacy_refresh_hz`，默认 120，可被 `vsync=` 覆盖）；间隔计算 `:2381`；`board.toml:205`（`vsync=120`）；历史捕获 `porting.toml:298`（`vsync=60`）。
- **问题描述与证据**：board.toml 固定 `vsync=120`，但未见从面板 EDID/模式寄存器读取刷新率；2026-12-26 捕获 e489940303 实际使用 `vsync=60`。若面板为 60 Hz，120 Hz 定时器会产生双倍节拍与冗余唤醒。
- **根因**：面板 timing 未被枚举，刷新率靠启动参数兜底；平台子类回调（原本负责回答面板模式）未在本移植中提供（见 `:395-396` 注释）。
- **建议修复**：启动时读取面板模式确定 hz，并把定时器限制在面板支持的档位（30/60/120）；未读到前按保守 60 Hz 运行。
- **置信度**：中（缺面板实测刷新率数据）。

### D-07　[P2] CPU 回退路径逐行 readBytes + 标量拷贝，缩放/裁剪走 CPU blit，无 GPU 2D 接入

- **文件:行号**：逐行读取 `NativeLegacyDisplay.cpp:1379`（`readBytes(...rowBytes)`）；CPU 缩放 blit `:3120-3124`（`native_legacy_blit_scaled`）；整面拷贝 `:3150-3154`（`native_legacy_copy_layout`）；对齐约束 `NativeLegacyRequest.h:73-80`。
- **问题描述与证据**：在没有 GPU 2D/DPU blit 的情况下，源面按行经 `readBytes` 取入、按行标量写 GOP 帧缓冲；裁剪/缩放由 CPU blit 完成。结合 D-01/D-02，CPU 同时承担缓存维护、格式转换与拷贝，是高帧耗的直接来源之一。
- **根因**：2D 加速路径未接入；CPU 回退被当成常驻路径而非兜底。
- **建议修复**：接入 GPU 2D blit / DPU 层合成；CPU 路径仅保留为后端完全不可用时的兜底，并在遥测中区分直出/GPU/CPU 三条路径占比。
- **置信度**：高（代码路径确认）；各路径耗时占比为中（缺实机分路径统计）。

### D-08　[P2] GPU hand-off 模式默认关闭；BGRA 回退下 GPU 提交近乎停摆

- **文件:行号**：`board.toml:194-254` 内核参数列表（无 `fb-gpu=1`）；`vmm-present = 1`（`board.toml:134`）；BGRA 实测 `porting.toml:300`。
- **问题描述与证据**：`porting.toml:300`：切到 13824K BGRA8888 后 35-36 ms/frame（576 次交换），但 GPU 提交从 962 降到 8；`vmm-present` 仍为 1，等待视觉与 GPU 路径验证。
- **根因**：GPU 上屏/交接路径未被稳定验证，配置保持保守的 CPU 拷贝；渲染服务把设备当作虚拟机时选择半浮点，进一步绕开 GPU 8-bit 路径。
- **建议修复**：在 GPU fence/提交稳定性实测通过后，开启 `fb-gpu=1` 并把 `vmm-present` 切到 0；用实机遥测对比两条路径的帧耗与掉帧。
- **置信度**：中。

### D-09　[P3] 多缓冲/空闲唤醒被启动参数关闭，叠加慢拷贝放大卡顿与撕裂风险

- **文件:行号**：`entry.json`（`20261227-231632-5a7c2c394d` / `20261227-232016-5a7c2c394d`）内核参数含 `ca-triple-buffer=0`（最新一轮未见 `ca-free-wakeup=0`；参数白名单 `UniXNU-peridot/scripts/peridot-timed-test.py:252` 仍列出相关选项）。
- **问题描述与证据**：三缓冲被关闭后，渲染与上屏更容易串行化；在 CPU 单帧 35-92 ms 的前提下，缓冲不足会直接表现为操作迟滞与潜在撕裂。`kernel_args` 实测长度恒为 1000（与引导报告 B-02 参数预算问题联动，尾部小参数可能受截断影响）。
- **根因**：历史定时测试为隔离变量而关闭缓冲/唤醒，该参数被带入后续启动；未随性能优化恢复。
- **建议修复**：恢复双/三缓冲与 GPU 空闲唤醒，在实机对比帧耗、掉帧与撕裂；若为隔离回归而保留，应在参数注释中写明仅调试用途。
- **置信度**：中。

---

## 3. 待验证疑点（需实机或补充证据确认）

### S-01　[P2] 槽位页面校验可能多读一页叶子（边界越界嫌疑）

- **文件:行号**：`NativeDpuBackend.h:117-121`（`read(s.pages)` 校验后一槽位为 guard/next 映射）；同类 `drivers/Adreno740/NativeAdrenoScanoutSync.h:111`。
- **疑点描述**：校验函数在 `s.pages < kMaxSlotPages` 时读取叶子索引 `s.pages`。若底层 `ptes`/叶子数组长度恰好为 `pages`，则该读取越界；当前依赖“数组多留一页”的隐含约定。
- **建议核实**：对照页面分配处确认数组长度 ≥ pages+1；若不满足，改为显式 guard 位比较而非多读一页。
- **置信度**：低。

### S-02　[P2] 源面 copyback 重映射的一致性未在驱动内二次校验

- **文件:行号**：`NativeLegacyDisplay.cpp:3110-3116`（注释承认读 uncached 表面代价高，映射为 copyback）。
- **疑点描述**：原始 IOSurface 可能是 write-combined/uncached；重映射到 copyback 后，脏行复用/缓存一致性是否在所有表面类型上成立，驱动内未见二次断言或按属性分支处理。
- **建议核实**：实机读取各候选表面的 cache/coherency 属性，检查是否存在上一帧残留、花屏或颜色串帧；按属性选择映射与维护策略。
- **置信度**：中。

### S-03　[P2] fence 等待无硬上限，慢 GPU 时旧帧滞留

- **文件:行号**：fence 慢阈值 `NativeLegacyDisplay.cpp:1774-1778`（250 ms 记 slow）；IRQ/轮询定时器 `:1780-1788`（IRQ 12 ms、轮询 200 ms）；家族取消窗口 `:3268` 附近（5 s 级别）。
- **疑点描述**：fence 未就绪时持续轮询/武装，慢 GPU 会让前一帧留在屏幕直到交换被取消；未见对“等待超时即放弃本帧并上报”的显式路径。
- **建议核实**：实机统计 fence 等待分布、超时/悬挂次数；补超时放弃路径与降级策略（丢帧而非阻塞渲染队列）。
- **置信度**：中。

### S-04　[P3] early-retire 默认开启，交换在 CPU 拷贝完成前回退，生命周期依赖引用计数兜底

- **文件:行号**：`NativeLegacyDisplay.cpp:3100-3107`（`early-retire` 默认 1，先 `retireSwap`）；退休门控 `:3213-3218`（`offline-legacy-retire` / `offline-legacy-cpu-present`）。
- **疑点描述**：提前回退交换以解除渲染/拷贝串行；表面生命周期由 `transferred` 引用与快照钉扎兜底。需确认在取消/异常路径下，被引用的表面不会被过早释放。
- **建议核实**：走查超时取消、后台挂断、层禁用等路径的表面 retain/release 配对；补压力测试观察悬空/复用。
- **置信度**：低。

### S-05　[P3] 视频/扩展色域矩阵默认值与面板色域匹配待确认

- **文件:行号**：矩阵默认选择 `NativeLegacyDisplay.cpp:475`（高度 ≤576 用 601，否则 709）；属性覆盖 `:478-483`；Gamma/矩阵硬件无实现 `:3982-3985`。
- **疑点描述**：驱动无颜色矩阵硬件，按表面属性透传；2020/宽色域内容在默认矩阵下可能偏色。需结合面板色域与实机画面确认。
- **建议核实**：读取面板色域/gamut 属性，验证 SDR/HDR 与 601/709/2020 内容的颜色表现。
- **置信度**：低。

### S-06　[P3] 引导页后白块：显示侧仅观察到回退实面与纯色填充路径，根因属诊断链

- **文件:行号**：空白/纯色填充 `NativeLegacyRequest.h:36-42`（blank state）；CPU 回退到 bootMapping `NativeLegacyDisplay.cpp:3120-3154`；直出回退槽位 `:3589-3616`。
- **疑点描述**：显示侧可见“无有效层 → 纯色填充 0xff000000”与“直出失败 → 回退 GOP 实面”两条路径；白块代表报错内存地址，属引导/内核诊断链输出，本次不深入。需结合新 BootLog 中的地址与 PC/lr 再定位是否为显示提交失败或更早的内核异常。
- **建议核实**：取实机白块出现时刻的 BootLog/栈，对照显示侧 `native_legacy_surface_rejected`、回退原因码（reason 0-5）与直出统计。
- **置信度**：低（显示侧证据不足）。

### S-07　[P3] GPU 半浮点转换 kernel 在 peridot 未被高频实机验证

- **文件:行号**：`drivers/AdrenoMetal/shaders/scanout_convert.ll`；宿主自测 `bridge/scanout_host.mm:45-75`；GPU 提交实测 `porting.toml:300`（提交 8）。
- **疑点描述**：半浮点/编码→显示字节的 compute kernel 已通过宿主自测（线性与编码、BGRA 不透明、未知 format 拒绝），但 peridot 上 GPU 提交量极少，kernel 的真机稳定性与编码分支尚未经高帧频验证。
- **建议核实**：在 GPU 路径恢复后，用自测用例的同组输入跑实机比对输出字节与画面。
- **置信度**：中。

---

## 4. 配置项一致性与回退行为核对表

| 配置/参数 | 位置 | 现状 | 核对结论 |
| --- | --- | --- | --- |
| `offline-legacy-gop=1` | `board.toml:199` | 启用离线 legacy GOP 回退 | 与 D-07 CPU 回退路径一致；GOP 为最终兜底。 |
| `offline-legacy-transfer=1` | `board.toml:203` | 启用帧转移 | CPU 拷贝/转换路径在线。 |
| `offline-legacy-cpu-present=1` | `board.toml:204` | 允许 CPU 侧退休 | 与 `NativeLegacyDisplay.cpp:3215-3218` 一致；关闭后退休需 `offline-legacy-retire=1`。 |
| `fb-bgra=1` | `board.toml:247` | 倾向 BGRA 面 | 与 D-08 相关；BGRA 仍走 CPU 拷贝。 |
| `sheng-dpu-scanout=2` | `board.toml:248` | 开启 DPU 直出候选 | **名实不符**：无 backend 注册（D-03），实际为内置 VIG 直取 + CPU 回退。 |
| `vsync=120` | `board.toml:205` | 120 Hz 定时器 | 面板刷新率未核实（D-06）；历史捕获用过 60 Hz。 |
| `fb-gpu=1` | 未出现在 `board.toml` | 关闭 | GPU hand-off 未启用（D-08）。 |
| `dpu-layers` | 未设置 | 缺省 | backend 未激活，回落单层（D-03）。 |
| `vmm-present=1` | `board.toml:134` | 虚拟机呈现模式 | 等待视觉/GPU 路径验证（`porting.toml:300`）；该模式易诱导渲染服务选半浮点（D-02）。 |
| `ca-triple-buffer=0` / `ca-free-wakeup=0` | 定时测试入口参数 | 关闭缓冲/唤醒 | 见 D-09，建议核实是否应恢复。 |
| UBWC / YUV / 10bit / FP16 直出 | `NativeDpuBackend.h` 能力位 | peridot 桩返回 false | 直出压缩/宽格式不可用（D-03、D-04）。 |
| 回退链 | 代码 | DPU backend → 内置 VIG 直取 → GOP 帧缓冲 CPU 拷贝/转换 | 与离线日志 `copied 0 to boot 0`（probe 态）一致；实机回退落点待遥测确认。 |

补丁侧：`patches/xnu/offline-legacy-start.patch` 在 `bsd_init.c::bsd_autoconf` 内 `IOKitBSDInit()` 之后调用 `native_legacy_display_late_probe()`（仅 `DEVELOPMENT/DEBUG` 且 `XNU_NATIVE_LEGACY_DISPLAY`）；`offline-component-load-probes.patch` 为 APFS/IOGPU 等离线加载探针。显示 late probe 依赖 Metal/加速器发布完成，与 `porting.toml:292-294` 记录的“Metal 前端加载先于显示状态就绪”相互印证；本次未发现补丁内直接改动帧缓冲映射/格式的内容。`native-4k-*` 与 `zzx-pmap-sync-64bit-pa.patch` 属 MMU/物理地址同步范畴，显示侧仅通过表面物理段映射间接相关，未在本次判定为显示缺陷。

---

## 5. 结论摘要与优先级排序

1. **卡顿的主因在 CPU 回退路径，不在单次渲染。** 每帧同时承担整面缓存维护（实测约 53-57 ms，D-01）、半浮点→BGRA 转换（约 13.6-15 ms，D-02）与行拷贝/缩放（D-07）；单核 A520 上整面带宽被打满。优先级最高的动作是**把帧搬到 GPU 2D/DPU 直出**，让 CPU 路径退回纯兜底。
2. **DPU/多层/UBWC 直出链路在 peridot 实际未接入。** 无 backend 注册（D-03），板级 vblank/背光/standby/UBWC 全为空桩（D-04），DT 无显示节点（D-05）；`sheng-dpu-scanout=2` 不能作为 DPU 已启用的证据。这是后续显示性能与功能的结构性缺口。
3. **vsync 与面板模式未对齐。** 无硬件 vblank 锚点（D-04），定时器频率按 120 Hz 配置而面板可能为 60 Hz（D-06）；需读取面板模式后固定档位，并接入真实 vblank 作为 PLL 锚点。
4. **GPU 路径长期处于保守关闭态。** `fb-gpu` 未启用、`vmm-present=1` 待验证（D-08），BGRA 回退下 GPU 提交近乎停摆；建议在 fence/提交稳定性实测通过后切到 GPU 上屏，并恢复三缓冲/空闲唤醒（D-09）。
5. **当前离线证据不足以判定实机帧路径正确性。** captures 为 `fileset-probe`/回放，槽位交换数为 0；颜色矩阵、fence 超时、early-retire 生命周期等疑点（S-01～S-05）需在真机遥测下复核。

**优先级建议（先 P1 后 P2/P3）**：D-01/D-02（GPU 化帧路径）→ D-03/D-04（接 DPU backend 与板级 vblank/背光）→ D-07/D-08（GPU 2D 与 hand-off 开关）→ D-06/D-09（刷新率对齐、缓冲/唤醒恢复）→ D-05（DT 补节点）→ S 系列疑点实机复核。

---

## 6. 证据缺口（本次未能确认的部分）

- **无实机当前 BootLog/画面证据**：`out/captures` 最新条目 `hardware_tested=false`、模式 `fileset-probe`，槽位 `flips/copied/sent/arms` 均为 0；无法据此判定实机帧路径、回退落点与画面正确性。
- **面板参数缺失**：分辨率、物理刷新率、色域/gamut、stride/UBWC 偏好未读到；D-06、S-05 的结论受此限制。
- **DPU/DSI 枚举与寄存器日志缺失**：未见控制器基地址、层提交、vblank 计数、背光状态等实机遥测；D-03/D-04 的硬件细节待补。
- **脚本断言未执行**：`scripts/check-native-legacy-display.py`、`check-offline-legacy-swap.py`、`check-display-client.py`、`check-mobile-display-provider.py`、`audit-mobile-graphics-legacy.py` 及 `GopFramebuffer/Test/` 下检查脚本为只读审查对象，本次未运行其断言输出；ABI/生命周期结论以静态阅读为准。
- **白块根因未定位**：按任务边界，白块（报错地址）归属引导/内核诊断链；显示侧仅记录回退与纯色填充路径（S-06），需结合新 BootLog 地址/栈再分析。
