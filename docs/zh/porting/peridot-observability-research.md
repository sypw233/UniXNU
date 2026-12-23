# peridot 诊断通道横向研究

本文比较公开 UniXNU 设备仓库中的日志和诊断通道，目标是减少 peridot 对低清晰度摄像头的依赖。

## 结论

peridot 应采用分层观测方案：

1. UFS 持久日志和双槽快照保存完整启动证据。
2. USB CDC 只负责实时内核日志和有界诊断命令。
3. UEFI Advanced Logger 的二维码保留为固件阶段的人工备份。
4. 屏幕诊断页继续显示阶段、寄存器和可读地址。

当前 peridot 的 `BootLog.c` 已具备 UFS 写入器、双半区导出和启动头。它比继续扩大二维码内容更适合作为主通道。

## 可复用项目

### UniXNU-zeta

`ZetaUsbSerialDxe` 在 UEFI 阶段提供 USB CDC ACM，并把启动前的 1 MiB 内存日志环重放到主机。主机脚本会自动发现串口、保存原始日志、记录连接事件、等待内核阶段重新枚举，并验证设备回到 fastboot。它还定义了跨 USB 分片识别的重启控制帧。

可以复用：

- 启动前日志环和 CDC 重放。
- `serial.log`、`kernel.log`、`events.jsonl` 分离保存。
- USB 断开和重新枚举后的自动重连。
- 重启请求后验证 fastboot 产品和序列号。

需要重新适配：

- peridot 的 USB 控制器、端点、VBUS/session 配置和 USB 描述符。
- 返回 bootloader 的 PMIC 或 PSCI 路径。
- CDC 与 fastboot 的接口隔离。

peridot 不能直接复制 zeta 的寄存器或 reset reason 地址。

### UniXNU-OnePlus-Ace5

Ace5 的 Giulia 终端把 CDC 设计成有界命令通道。主机端支持按主题查询历史日志、保存分类报告、记录原始字节和会话元数据，并通过 CRC 分帧传输屏幕快照。屏幕传输具有输入租约、停止时释放触点、校验失败丢弃坏帧和单独保存 PNG 的行为。

可以复用：

- 有界命令集，而不是开放式内核 shell。
- `session.json` 记录命令、字节数、帧数和解码错误。
- 日志、屏幕帧、输入控制分离。
- 每个屏幕帧带长度、序号和 CRC。
- `reboot.fastboot` 在设备确认同步和卸载后才执行。

对 peridot 的优先级应低于 UFS 读取器。当前设备 USB 枚举曾出现描述符失败和 fastboot bulk stall，必须先确认独立 CDC 接口稳定，再考虑实时投屏。

### UniXNU-nabu

nabu 实际使用了三条互补通道：

- CDC 提供实时内核 printf。
- `NABUDIAG` 双槽快照保存用户态 `os_log`。
- `NABULOG1` 在 USB 功能失效时提供滚动 UFS 日志。

这个设计明确记录每条通道的覆盖时间，避免把“没有收到数据”误判成“系统没有执行”。

peridot 已有 `BootLog.c` 的双半区导出和 UFS 日志区域，可以沿用 nabu 的通道覆盖元数据：

- 每次启动写入唯一 `boot_id`。
- 每个快照带 `generation`、完整性校验和完成状态。
- 读取器报告日志覆盖的起止时间。
- 连接中断后保留最后一个完整快照。

### UniXNU-komodo

komodo 的文档记录了两个重要边界。`BootLog.c` 依赖 NativeUfs 的弱导出，底层 UFS 没有提供同名接口时日志会保持静默。`BootReset.c` 的 reset 路径来自特定 SoC 的 SPMI PMIC，不能直接用于其他平台。

对 peridot 的启示：

- 日志写入器必须在构建阶段检查 NativeUfs 导出是否存在。
- 日志状态中要区分“尚未打开日志区域”和“写入失败”。
- reset 方案必须单独以 peridot 的实际复位路径验证。

### Muyu

muyu 的记录显示 USB CDC ACM 在多轮测试中没有成功枚举，最后停在 `DEPCFG` 阶段。该项目随后放弃 USB CDC 和 Linux pstore，改用屏幕作为唯一输出通道。

这条经验适用于 peridot 的当前 USB 故障：

- 在 USB 描述符、端点和控制请求通过前，不应增加复杂的 CDC 协议。
- 不能把主机看到的未知 USB 节点当成可工作的日志接口。
- CDC 失败时必须自动回退到 UFS 和屏幕通道。

### UniXNU-vermeer

vermeer 的横向记录把需求映射到 UniXNU 生态中已经验证的组件。USB 终端对应 `scripts/debug_terminal.py`，持久化日志对应 `BootLog.c`、`BootReset.c`、`package/linux-log/` 和 `scripts/read-sheng-log.py`，固件日志对应 `AdvancedLogDxe`。

它还强调不同 SoC 的板级代码不能直接复制。地址、USB 控制器、复位寄存器和显示几何必须回到目标设备的原厂 DTB 或设备记录复核。

## peridot 的最优组合

### 第一层，UFS 权威日志

继续使用现有 UFS 日志区域。读取器输出应包含：

- 原始日志块。
- 启动头和 `boot_id`。
- 最后完整 generation。
- 写入错误、同步错误和 GPT 检查结果。
- 导出区域的 SHA-256。

这一层覆盖内核和用户态，是相机不可用时的主证据。

### 第二层，USB CDC 实时辅助

设备恢复后，先做固件只读 CDC 探针：

1. 独立 VID/PID 和接口。
2. 只发送启动日志和心跳。
3. 每个记录带长度、序号和 CRC32。
4. 主机记录断开、重新枚举和最后序号。
5. 不提供任意 shell。

只有稳定枚举和连续收包通过后，再增加有界查询命令。屏幕传输应排在日志通道之后。

### 第三层，二维码和屏幕

UEFI QR 页现在显示 `diag://` 地址、OneSend 序号、总帧数和校验值。低清晰度照片至少可以确认帧身份。XNU 阶段继续使用屏幕诊断页和持久日志，不把二维码编码器放入关键内核启动路径。

## 不建议采用的做法

- 直接复制其他 SoC 的 PMIC reset 地址。
- 在 fastboot 接口上叠加 CDC 控制帧。
- 先做实时投屏，再补日志可靠性。
- 用单张二维码照片证明整轮启动结果。
- 以主机没有收到 USB 数据推断目标内核没有运行。
- 在没有完成端点和控制请求验证前增加开放式 shell。

## 建议的实施顺序

1. 为现有 `BootLog` 增加覆盖时间、generation 和最后完整快照字段。
2. 编写只读主机端日志摘要，优先读取 UFS 原始日志。
3. 设备恢复后单独验证 peridot USB device controller 的 CDC 枚举。
4. 通过后移植 zeta 的重连和 fastboot 验证流程。
5. 再评估 Ace5 的有界查询和 CRC 屏幕帧协议。

## 当前可立即使用的检查器

主机端检查器已经加入仓库。它不连接设备，只读取 `window.bin`、`log.bin`
或 `read-sheng-log.py` 生成的目录：

```powershell
python scripts/check-peridot-log-completeness.py out/logs/peridot/<run>/window.bin
```

检查器会报告：

- 启动头是否存在，是否只能从槽位链恢复。
- 期望的槽位序号范围。
- 缺失和重复的槽位。
- 槽位 uptime 是否单调递增。
- 最后 heartbeat 的序号、轮次和阶段。

返回码为 `0` 时表示当前窗口拥有连续槽位覆盖。返回码为 `2` 时表示发现
缺口、重复、非单调时间或只能恢复出缺失头部的日志。

