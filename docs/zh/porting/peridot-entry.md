# Redmi Turbo 3（peridot）XNU 入口临时启动测试

> 本文记录早期 D17AP 测试包。文中的 WSL 全量复制脚本和产物路径仅用于追溯当时的构建，当前 V57AP 分仓构建见[设备仓库说明](https://github.com/sypw233/UniXNU-peridot/blob/donor/v57ap/docs/upstreaming.md)。

本包仅供已解锁的备用机实验。Android v0 镜像内含 peridot UEFI、DarwinBoot、本地 arm64e DEVELOPMENT 内核和 32 MiB FAT16。测试用 D17AP 设备树使用临时身份值。未加入 Apple kernelcache 扩展、根卷或 Data 镜像。目标是在 XNU 启用 MMU 后请求复位，不会进入 iOS 桌面。未做真机验证，可能黑屏、卡死或意外重启。临时启动也会执行实验固件，不能保证数据安全。

以下准备、单次启动和恢复步骤适用于最初的 MMU 测试包。已有专用根卷的开发机请看下方的 fileset 测试。

## 准备

1. 备份手机数据，记录当前系统版本，保存对应地区和版本的原厂线刷包及其校验值。确认可以用按键重新进入 Fastboot 并正常退出。锁定设备请停止，解锁可能清空数据。
2. 在 Windows 安装 Python 3 和 Android SDK Platform-Tools。解压到单独目录，在该目录打开 PowerShell。仅连接一台手机。关机后按住音量下和电源键进入引导加载程序 Fastboot，松开按键。
3. 执行 `python .\peridot_test.py`。记录 current-slot。脚本只查询机型、Fastboot 模式、解锁状态、当前槽位和最大下载量。任何查询不支持、返回值不符或校验失败都应停止。通过检查仍无法保证设备接受临时启动。

## 单次启动

准备好另一台设备录像。把下面的 SHA256 替换为交付时独立核对的镜像摘要。脚本会重新检查设备并只发送一次 `fastboot boot`。不要使用 flash，不要切槽或修改 vbmeta、super、userdata。此镜像设计为自动复位，持久写入可能造成循环重启。

```powershell
python .\peridot_test.py --boot SHA256
```

- 菜单应显示 `peridot XNU MMU test - reset 8s`，倒计时 5 秒。出现其他菜单时不要选择安装或其他启动项。
- 顶部绿色条表示 DarwinBoot 到达交接点，蓝色条表示 XNU 入口，紫红色条表示即将开启 MMU。颜色可能受屏幕通道顺序影响。
- 按 19.2 MHz 计数器估算，进入第三阶段约 8 秒后请求 PSCI 复位。仅有重启不能证明成功。记录最后画面、耗时、Fastboot 输出以及是否回到 Android。

## 恢复

命令被拒绝时不要改刷分区。若仍在 Fastboot，执行 `fastboot reboot`。若卡住约一分钟，长按电源键约 15 秒尝试强制重启。仍异常时用音量下加电源返回 Fastboot，核对 `fastboot getvar current-slot` 与原记录，停止实验。无法恢复时使用官方售后或经过核验的原厂恢复流程。不要盲目切槽、清除数据或重锁。脚本没有写分区命令，正常情况下无需回刷。

## 带复位保护的 fileset 测试

`scripts/peridot-timed-test.py` 会先检测设备是否已经处于 bootloader Fastboot。已经在
Fastboot 时会跳过 `adb reboot bootloader` 和 Android-only 预检，直接执行只读
`getvar` 检查及一次 `fastboot boot`。从 Android 启动测试时仍会先通过 ADB 进入
Fastboot。需要连续准备下一轮测试时，可以在命令末尾加入 `--leave-fastboot`，脚本在
Android 自动恢复或直接 autoreset 回 fastboot 后完成日志采集，再停留在 bootloader。
该选项不会写入任何分区。

### Fastboot 无响应的判定和处理

peridot 在临时启动结束或手动重启的切换窗口中，Windows 可能短时间保留旧的
`Android Bootloader Interface` 枚举项。此时 `fastboot devices` 仍可能显示序列号，
但 `getvar` 和 `reboot` 会返回 `no link`、`too many links` 或 `status read failed`。
这表示 USB bulk 端点已经失效，不能通过继续轮询恢复，也不代表 Android 分区损坏。

测试脚本现在同时检查 ADB。只要同一序列号已经以 `device` 状态出现在 ADB，就不会
把残留的 fastboot 枚举项当成真实 bootloader。`fastboot boot` 在已经打印
`Sending` 和 `Booting` 后出现状态读取失败时，脚本会把它视为设备已开始切换，避免
重复发送第二次启动请求。若端点在真正的 bootloader 状态下仍持续无响应，应停止
主机轮询并通过按键或重新插拔 USB 让设备重新枚举，然后再运行测试脚本。

真机临时启动使用 `--timer --fileset --ipsw-trust --cpu-init 3 --checkpoint unmappedPanic --progress-grid --lock-grid`。使用专用根卷时另加 `--ufs-root --data-ramdisk` 和已核对的 Data 种子文件路径。检查 `entry.json` 中的 `secondary_timer_seconds=420`、`watchdog_idle_seconds=420`、`watchdog_max_seconds=900`、`watchdog_reset_grace_seconds=8`，同时确认 `flash_supported` 和 `data_persistent` 为 false，内核参数含 `cpus=1`。

CPU_ON 失败或一秒内未确认时，主核请求复位。进度构建把网格起点 `G = framebuffer + 1344 * 4880` 直接作为 CPU1 的 PSCI 上下文。网格上方的 32 位共享槽位分别为 `G-4` 已提交事件字、`G-8` 已提交网格字、`G-12` 当前显示帧、`G-16` 复位原因、`G-20` 完整心跳计数、`G-24` CPU1 最后接受的网格字、`G-36` 已显示的互斥锁异常网格字。每个系统调用返回都会把 `G-20` 加一并把 `G-8` 低两位循环加一，同时保留事件位。CPU1 每秒比较 `G-8`、`G-12` 与完整心跳，只有这些真实执行证据变化才重新计算 420 秒空闲期限。纯定时器中断不会续期。

连续 420 秒没有进度记为 idle，从启动计时达到 900 秒记为 absolute。带锁探针的构建在互斥锁异常地址完整显示后，直接启动 8 秒复位等待。CPU1 在 `G-16` 分别记录 `0xa11d0001`、`0xa11d0002` 或 `0xa11d0003`，在 `G-24` 写入对应网格字，留出 8 秒供画面采集及可用的持久日志记录，随后发出 PSCI SYSTEM_RESET。未启用 autoreset 时，主机根据 `entry.json` 动态计算等待上限 `watchdog_max_seconds + watchdog_reset_grace_seconds + 120`，当前为 1028 秒。启用默认 90 秒 autoreset 后，主循环上限为 390 秒，日志读取另有独立的 180 秒 Android 启动窗口。旧镜像使用 180/360 秒且没有 grace 字段时，主机按 0 秒 grace 和 480 秒上限兼容处理。时间不包含下载、固件和 Android 重启。固件早期卡死、整机停钟或 PSCI 失效时仍可能需要长按电源键。无人值守测试禁用 `--panic-only`，它没有定时复位。

第 3 和第 4 版网格占面板第 1344 至 2623 行。当前固定摄像头位置下，手机完整
轮廓约为 `640×480` 画面中的 `(211,51)–(351,336)`，诊断网格落在下半屏。默认
裁剪已固定为 `(175,175)–(385,345)`，同时保留完整 `full*.jpg` 并写入
`camera.json`。临时换位时仍可用 `PERIDOT_CROP=x0,y0,x1,y1` 覆盖。使用
`python scripts/peridot_grid.py out/captures/对应目录` 读取同目录的 `entry.json`
和照片。高四位 1、2、3、4、5 分别表示未映射调用的返回地址、panic 返回地址、
异常 PC、解锁错误返回地址和持锁异常的上层返回地址。进度标记只证明到达相应调用前。解码器仅在本地
native 文件摘要匹配时显示内核符号。init 的 exec 返回值仅保留低 16 位，返回 0
仍需独立验证用户态服务和桌面。

第 4 版的 `0xd5` 页记录 14 个事件。位 16 至 23 先记录首次空查询后的成功读取次数，系统调用 536 或 244 返回后改记最近一次返回值的低字节。首次查询 294 返回 ENOMEM 后仍可能成功加载共享区。

关键进程退出时每四秒轮换退出状态或原因、进程前缀和事件页。带 `user_exception_site` 的构建在 `OS_REASON_PAC_EXCEPTION` 和 `EXC_ARM_PAC_FAIL` 同时出现时另显示 A、B、C 三页。它们保存用户 PC 低 40 位和 XNU 已读取的 32 位指令。每页需至少三帧，冲突或缺页时不拼接。解码器只在 `out/dyld-24A446.macho`、`out/launchd-24A446.macho` 的摘要匹配后按 4 KiB 页内偏移和指令搜索候选位置。候选匹配仍须结合实际映射和调用上下文判断。

`20261220-145513-9e3a06970f` 记录了共享区映射返回 0，随后 init 退出。用户 PC `0x100c3cb74` 和指令 `0xdac11a30` 在上述两个程序中只匹配 dyld 的 `prepare+0xd44`，涉及 `__DATA_CONST,__helper`。本次约 184 秒后恢复 Android 槽位 `_b`。

## 持久日志共享缓存符号化

`scripts/peridot-symbolicate-trace.py` 把 `kernel.rings.txt` 或旧版 `slots.txt` 中的
用户地址映射到 iOS 27 共享缓存中的库、符号和字节偏移。脚本默认自动查找 WSL 中
peridot 使用的 APFS-FUSE cryptex 挂载，也可以显式传入包含
`dyld_shared_cache_<arch>` 的目录：

```powershell
wsl python3 scripts/peridot-symbolicate-trace.py `
  out/captures/对应目录/persistent/运行目录/slots.txt `
  --cache-root <cryptex-mount>/System/Library/Caches/com.apple.dyld
```

加上 `--json` 会把每个 PC、LR、栈帧、线程组和热点行的结果写入同一报告的
`symbolication` 字段。原有报告入口也支持 `--symbolicate`，传入 `--cache-root`
时会自动启用：

```powershell
python scripts/peridot-trace-report.py out/captures/对应目录 `
  --symbolicate --cache-root <共享缓存目录>
```

解析器使用 `imagesText` 表定位库范围，并从相邻的 `.symbols` 文件读取
`localSymbolsOffset` 指向的 nlist、字符串表和每个库的局部符号条目。用户地址先按
arm64e `xpaci` 的语义清除 bit 48 至 63，再减去 trace 中的 `cache+` slide。只有
实际出现在栈里的库才建立内存符号索引，避免把 1.2 GiB 的符号表整体载入 Python
对象。当前 iOS 27 缓存的 `mappingWithSlideOffset` 和计数也会记录在 JSON 中，但库
边界查找使用已验证的 `sharedRegionStart` 与 `imagesText` 组合。

结果状态包含：

- `ok`：命中库，并给出 `symbol+字节偏移`。
- `image_only`：命中库，但该库没有局部符号条目、符号文件缺失或地址早于首个符号。
- `not_in_cache`：地址不属于共享缓存，launchd、mount 等主程序自身地址会保留在该状态。
- `skipped`：空地址，仅用于保持栈帧位置。

共享缓存或 `.symbols` 缺失时，文本输出会明确显示
`symbolication unavailable` 或 `symbols unavailable`，不会猜测符号。主程序自身
的地址需要另外用对应 Mach-O 的符号表解析，不能因为共享缓存工具显示
`not_in_cache` 就当成错误地址。

对 `20261221-031200-0be9c9ee27` 的 launchd 与 mount 捕获，当前工具解析出 73 个
共享缓存地址、5 个仅有库名的地址、4 个主程序地址和 35 个空栈帧。例如 launchd
线程的 `0x182673284` 解析为
`libsystem_pthread.dylib` 的 `__pthread_mutex_firstfit_unlock_slow+628`，mount
主线程的 `0x182552a98` 解析为 `libobjc.A.dylib` 的
`prepareMethodLists+200`。

## 持久日志 writer 的故障隔离

`package/BootLog.c` 与 `package/SourceStorage.cpp` 现在把日志当作诊断设施，
不会再因为日志未打开或 writer 连续 20 秒没有提交新轮次而主动 `panic`。只有
启动参数显式给出 `sheng-log-panic=1` 时，才恢复原来的 fail-fast 行为，便于
单独复现 writer 故障。

日志和诊断导出的 UFS I/O 与前台 APFS 共用宿主锁和 DMA 缓冲。生成脚本
`scripts/build-sheng-source-storage.py` 只为 `native_ufs_log_write`、
`native_ufs_export_write` 和 `native_ufs_log_sync` 注入有界等待：

- 有界宿主锁等待最多 200 ms，使用 `IOLockTryLock()` 加 `IOSleep(1)` 让出 CPU。
  等待耗尽时只增加 `lock_wait_timeouts` 并返回 `PERIDOT_UFS_IO_BUSY`；此时尚未
  提交命令，也没有写入 DMA 缓冲区。
- 获得锁并提交命令后，单次日志写和同步命令的超时为 2 秒。超时、fatal、控制器
  busy 或 UPIU protocol 错误都会进入原有的 `hostQuarantine()`：增加
  `command_failures`，设置 `gHost.poisoned=1` 和 `gHost.ready=0`，禁止再次复用
  DMA/UTRD。此前“诊断命令失败不 poison”的设计不安全，已经移除。
- 普通 APFS/Data store 读写继续使用原来的阻塞语义，panic 路径也保留原有的
  try-then-unlocked 行为。

`kIOReturnBusy` 同时可能来自“尚未发命令的锁等待超时”和“控制器忙”两种路径。
生成代码通过 `gHost.ready && !gHost.poisoned` 区分二者：前者返回
`PERIDOT_UFS_IO_BUSY`，后者已经由 `hostQuarantine()` 清除状态，只能返回错误。

日志 writer 使用候选 header `next = h`。slot、message buffer、header 或显式 sync
任一步返回 BUSY 时，writer 立即停止本轮、睡眠 100 ms 后使用原来的
`h.slots_written` 重试同一轮；它不增加 `errors`/`write_errors`，不更新
`boot_log_rounds`，也不把候选 header 复制到 `h`。只有整轮成功后才执行
`h = next` 并发布轮次。真实命令失败仍累计三次后停止 writer。导出路径同样要求
`PERIDOT_UFS_IO_OK`，BUSY 映射为独立负状态 `-12`，不会再被非零返回值误判为成功。

每轮日志默认使用 `sheng-log-sync=0`，写完 slot、message buffer 和 header 后不再
发送 `SYNCHRONIZE CACHE`，数据保留在 UFS cache。需要显式测试同步路径时传入
`sheng-log-sync=1`。同步路径的锁等待超时按 BUSY 重试，但一旦同步命令已发出并
失败，仍按真实命令失败隔离传输。`entry.json` 的 `sheng_log_sync` 记录最终是否
启用同步。

生成脚本还在 NativeUfs 中加入只读的 `native_ufs_runtime_snapshot()`。
快照只观察缓存软件状态，使用非阻塞 `IOLockTryLock()`，不做 MMIO、分配或命令提交。
`BootLog` 每轮在 `[ufs runtime]` 下输出 `UF` 行，包含宿主
`present/ready/poisoned/lock/lock_busy/host_panic`，累计
`lock_wait_timeouts/command_failures`，当前诊断命令的
`lba/command/type/opcode/lun/ocs/result/scsi` 与轮询、门铃、中断字段，以及读写、
诊断 I/O 和 sync 尝试/失败计数；旧的 `log_io_failures` 保留为
`command_failures` 的兼容别名。`last_failure` 行来自独立的失败锁存，保存最近
一次真实 `recordTransport` 失败的类别、阶段、命令、状态寄存器和 LBA；快照和后续
成功命令不会清除它，只有下一次真实失败会更新。锁等待超时不进入该锁存。

这个失败锁存目前只存在内核内存中。宿主一旦 poison，后续 UFS 日志写也会被拒绝，
因此最终失败现场不能靠同一条 UFS 日志路径可靠落盘；当前 peridot 也还没有确认
可安全复用的 framebuffer 文本诊断通道。后续仍需把 `native_ufs_runtime_snapshot`
接到不依赖 UFS 的屏幕或 panic 输出，才能在锁长期不释放或最终 poison 时保留现场。

持久 header 的 `phase=5` 是 `LogPhaseHeaderWrite`。每轮成功提交时，header 正是在
该阶段写入，所以正常完成的最后一轮在磁盘上通常就显示 `phase=5`；它不能单独证明
writer 卡在 header 写入。只有后续成功写入的新 slot/header 才会发布更晚的计数和
失败锁存。

writer 的 `compose` 在调用昂贵探针前检查 `log-gpu`、`log-display`、
`log-wifi`、`log-audio`、`log-input`、`log-power` 和 `log-sys` 开关。未启用的
legacy display、GPU、HID、WiFi、音频和电源组不会先读取寄存器或遍历 IOKit
对象再丢弃文本。

`BootUiTraceProbe` 为每个被追踪角色（peridot 默认是 `launchd`、`backboardd`、
`SpringBoard`、`launchd_cache_loader`、`prng_seedctl`）的主线程保存最多 12 个
内核返回地址和 `state/hint/pri/event`。这五个角色一次配置即可同时覆盖早期
`launchd_cache_loader`/`prng_seedctl` 以及进入 UI 后的 `backboardd`/
`SpringBoard`。这些信息写入 slot 的 `[stacks]` 段和 `kernel.rings.txt`，格式为
`STK<role> K st=... hint=... pri=... ev=...` 与两行 `K01`/`K07`。运行中线程的
保存内核链可能是旧值，因此必须结合同一行的线程状态解释。

每轮采样只记录当前仍存活的角色。发布快照时若某个角色这一轮没有匹配进程，
`BootUiTraceProbe` 保留该角色上一次成功观测到的完整主线程记录，并在首行以及屏幕
`MAIN` 页追加 `last=1`。新进程再次成功采样后会覆盖这条记录并去掉标记。这样
`launchd_cache_loader`、`prng_seedctl` 等短命 boot task 退出后，持久日志仍包含
其用户态 PC/LR、线程状态和内核栈，同时不会把保留项误称为本轮仍存活。

writer phase 保存在内存变量和版本 4 header 的扩展字段
（`phase`、`phase_round`、`phase_uptime`、`phase_errors`）中，由下一次正常
header 写入发布，不增加额外 UFS 写或 cache sync。`boot_log_rounds` 只有在文本
slot、message buffer、header 写入以及显式启用的 cache sync 全部成功后才更新；
失败轮次保留旧的已提交计数。`scripts/read-sheng-log.py` 会根据 header 扩展
输出 `phase.txt`，同时继续读取旧版 header。

## 持久日志中的看门狗与共享区阶段

`BootLog` 不新增框架符号，直接弱导入入口探针已经使用的
`boot_progress_panic_vinfo`。它先核对 `2712×1220`、32 位和 `4880` 字节
行跨度，再以 `G = base + 1344 × 4880` 读取网格上方的六个 32 位共享字：

| 相对 `G` | 字段 | 含义 |
|---:|---|---|
| `-4` | `event` | CPU0 当前事件字 |
| `-8` | `commit` | 最近一次提交给 CPU1 和显示端的事件字 |
| `-12` | `shown` | 最近一次绘制完成的网格字 |
| `-16` | `reset` | CPU1 复位原因，`0xa11d0001` 为 idle，`0xa11d0002` 为 absolute |
| `-20` | `heartbeat` | 已完成的系统调用完整计数 |
| `-24` | `last` | CPU1 在超时复位前锁存的最后网格字 |

每轮最多读取三次。只有在读取其余字段前后，`event` 和 `commit` 都没有变化，
`flags` 才设置稳定位；否则仍保存原始现场，但不声称这是稳定快照。该读取不做
MMIO、命令提交、内存分配或阻塞锁等待，也不会增加 UFS 写次数。

快照同时进入两个位置。slot 开头写入 `[watchdog]` 和一行
`WD flags=... event=... commit=... shown=... reset=... heartbeat=... last=...`，
该段不依赖任何 `log-*` 分组开关。版本 4 header 在原有 164 字节之后追加
28 字节快照，因此新 header 的 `header_bytes=192`。旧读取器按
`header_bytes` 忽略尾部；`scripts/peridot-trace-report.py` 会从同一运行目录的
原始 `log.bin` 读取这个扩展，并与 slot 快照分开报告。

报告使用 `entry.json` 的 `grid_events` 解码事件位，给出已提交的检查点、
最高检查点、`event` 中尚未提交到 `commit` 的检查点，以及 reset reason 和
`event/commit/shown/heartbeat` 一致性。这样日志 writer 在 `t=72s` 停更时，
下一轮可以直接区分共享区检查点、显示帧、系统调用心跳和 CPU1 超时原因，不再
依赖照片网格或只看 `phase=5`。

诊断文件导出默认在日志时间 65 秒触发，采用快速 ring-only 模式。writer 在完成
当前轮 `compose` 和分组过滤后、写入或覆盖 slot/msgbuf 之前，把完整文本冻结到
独立缓冲；独立诊断线程随后只写一个 `SHEXR001`/`M2VCACH1` 流，流中唯一文件是
`kernel.rings.txt`。该路径不扫描 VFS，不调用 `rings_build`、进程快照或其他
文件采集，最多重试 3 次、每次间隔 50 ms。`entry.json` 记录
`sheng_diag_export_seconds=65`、`sheng_diag_full=false` 和
`sheng_diag_mode=ring-only`。

需要完整 VFS、进程和缓存导出时显式传入 `sheng-diag-full=1`，此时
`entry.json` 标记为 `full-vfs`。`sheng-diag-export=<秒>` 可调整触发时间，
`sheng-diag-export=0` 关闭文件导出。`scripts/build-peridot-entry.py` 提供
`--sheng-diag-export`、`--sheng-diag-full` 和 `--sheng-log-sync` 对应开关。

启用 `--sheng-log` 时，构建脚本默认追加 `sheng-autoreset=90`。这个参数由
`BootLog` 读取。启动早期通过 SPMI/SDAM 探测复位原因单元，仅在探测成功后
尝试写入 bootloader 标记。当前实现没有武装 Gunyah 看门狗。正常的 BootLog
writer 在日志时间达到指定秒数且本轮日志已经提交后，尝试写入复位原因并
执行 PSCI 复位。writer 停住时依赖 CPU1 的 420 秒空闲、900 秒绝对上限
和 8 秒宽限。是否真正复位、最终返回 fastboot 还是 Android，必须以每轮
主机观察为准，不能用构建参数当作恢复成功的证据。

可用 `--sheng-autoreset <秒>` 调整时间，或传入 `--sheng-autoreset 0` 关闭。
非零值必须小于 420 秒，避免在 BootLog 复位前先触发 CPU1 空闲看门狗。构建
报告写入以下字段，供主机脚本核对：

```text
sheng_autoreset_seconds
sheng_autoreset_bootloader
sheng_autoreset_gunyah_armed
sheng_autoreset_gunyah_ping_until_seconds
sheng_autoreset_gunyah_bite_seconds
```

`scripts/peridot-timed-test.py` 会识别“启动后先离开 fastboot，随后在预期时间内
重新枚举为 fastboot”的直接复位路径。若保留默认的 `--persistent-report`，
脚本会从 fastboot 启动一次 Android，以只读方式拉取持久日志。传入
`--leave-fastboot` 时，日志读取完成后再回 bootloader。需要完全留在 fastboot、
不读取日志时，可同时使用 `--no-persistent-report --leave-fastboot`。主机等待
上限覆盖 CPU1 绝对上限、宽限和 120 秒恢复余量，当前为 1028 秒。新报告将
Gunyah 标为未武装，相关时间为空，不再使用未经验证的 Gunyah 时间缩短等待。
整个流程仍只执行临时 `fastboot boot` 和重启，不增加任何
`fastboot flash` 路径。

本轮离线验证覆盖：

```text
python tests/peridot/test_bootlog_policy.py -v
python tests/peridot/test_log_layout.py -v
python tests/peridot/test_trace_report.py -v
python -m unittest discover -s tests/peridot -p "test_*.py" -v
```

此前一次完整 WSL 构建和临时入口封装通过。该历史内核 SHA-256 为
`4835543230f6c00d657f3cd33c68256d24e2a080722110ef8804e1d6e82d88e5`，
diagnostics boot image SHA-256 为
`2fc49c205a3a4115c5a405a959817aa30a1b35462c67086c88ffe92173598d93`，
临时入口镜像 SHA-256 为
`4d1318978f44d1113b957dfa286277721648b1b8adfac4e4488d1e592e7dc37e`。
旧捕获中的镜像 `entry.json` 仍记录 65 秒 `ring-only`、`sheng_log_sync=false`、
180/360 秒看门狗和 `flash_supported=false`。当前源码将新构建统一为
420/900 秒看门狗、8 秒原因持久化窗口，并把复位原因和共享槽位偏移写入
`entry.json`。内核报告仍为 `mapping_complete=true`、
`runtime_qualified=false`、`loadable=false`，不能当作可持久刷写镜像。
上述验证均为离线编译、对象检查和主机测试，尚未据此声称真机日志或桌面启动
已经通过。

### 持久日志优先及故障回退

当前调试顺序采用持久日志优先，屏幕格子回退。先保存启动前日志基线，
临时启动结束并返回有 root 权限的 Android 或 recovery 后，只读回收专用
`unixnu` 预留窗口，核对日志归属，再生成文本报告。该方案需要重启后回读，
目前不能在 iOS 运行中通过 USB 实时查看日志。没有 root ADB、没有新日志
或启动停在存储初始化之前时，保留格子、地址显示和摄像头原始帧供回退。
读取已有日志不需要再次提交启动镜像。

主机优先分析返回 Android 后回读的持久日志，先比对启动前基线、窗口摘要
和启动 ID。旧日志或无法确认归属的日志不作为本轮进展。格子探针和摄像头
原始帧继续保留，在日志没有更新或读取失败时回退分析。运行中的 USB 实时
日志尚未实现。

`peridot-trace-report.py` 还会从同一份 `msgbuf.txt` 提取
`[peridot-init-signal]`、`[peridot-user-record]`、`[panic]`、`Boot task failed`
和 `exclaves_boot failed` 等关键行，便于直接定位用户态退出原因。原始
`msgbuf.txt` 始终保留，格子只承担日志不可用时的回退取证。

配置中的重复链接参数曾使真正的 BootLog.o 未进入成品，实际调用的是 weak
占位函数。已删除重复定义并保留存储 archive 的 force-load，构建流程增加
真实日志实现及启动调用检查。详见 `peridot-fastboot.md` 的离线修复记录。

panic flush 现在要求消息写入成功后才能提交 panic header，并采用原子单次
执行保护。写入失败或忙状态都停止该次提交，不重发含糊的存储命令。
`tests/peridot/test_panic_flush.py` 提取实际 C 函数，在主机上模拟成功、
两阶段写入失败及忙状态、缺少缓冲或日志窗口、panic 通道拒绝和重入。
这些测试不能证明硬件掉电后的持久性。

同一启动中可能同时存在 65 秒冻结的诊断导出和更晚的 slots.txt。分析器
依据日志记录的时间和轮次选择，避免解包较晚的旧导出覆盖较新的文本槽。
从 capture 目录读取时优先限定到 persistent，排除 persistent-before 基线。
用户显式指定某个文件时仍读取该文件。

最新离线核验的完整构建记录为
`out/logs/rebuild-bootlog-panic-commit.log`，退出状态为 0。native 内核摘要为
`cf0971aa57a90afcf468c306d9f0cd654de0008ad9e5ea57980c829eb82b8f24`，
fileset 内核摘要为
`6d046a29a2d00c0051d4eff790d552f17aee2f59b9dff8e2686b96e357e90ea7`。
构建检查确认真实日志函数位于 `0xfffffff007c38758`，存储启动路径在
`0xfffffff007c3502c` 调用它。

Windows 主机回归共 123 项，通过 122 项，因缺少 C 编译器跳过 1 项。
被跳过的实际 panic flush C 函数测试已在 WSL 独立通过，覆盖 9 种模拟场景。
记录见 `out/logs/host-persistent-primary-current.log`。历史窗口离线回放
正确选择 slot 50、100 秒记录，结果位于
`out/logs/persistent-primary-replay.json`，该回放不代表新镜像的启动结果。

新的临时入口已完成封装，镜像 SHA-256 为
`5dd97b9b9062c0faba08b6719252bbfdd4d71fd164e31e4935f4477199aab1ca`，
大小为 98,734,080 字节。封装沿用此前 120 秒的 BootLog 复位参数，保留
progress grid、caller grid、420/900 秒 CPU1 看门狗和 8 秒宽限。
`entry.json` 的 native 与 fileset 摘要均已和实际文件核对。
`sheng_autoreset_gunyah_armed=false`，相关两个时间字段为空。
`--archive-only` 已将成套输入保存到
`out/artifacts/driver-fileset/boot-inputs/5dd97b9b9062c0faba08b6719252bbfdd4d71fd164e31e4935f4477199aab1ca/`。
封装日志位于 `out/logs/repack-persistent-primary.log`。
历史 `873d206f8f` 镜像不包含本次修复，不用于验证新日志实现。

回读脚本的普通 ADB 命令限制为 30 秒，文件拉取限制为 90 秒，超时不自动
重试。设备端 `dd` 返回失败后立即停止，不能因旧临时文件长度吻合而继续
拉取旧内容。`tests/peridot/test_log_pull.py` 的 6 项离线测试覆盖失败、
超时、远端长度不符、主机短读和成功路径。

上述构建、回归及归档阶段均未联系手机。启动前只执行 ADB 枚举和现有日志回读。
手机以 `<serial>` 正常出现在 ADB，专用预留窗口成功读出。
回读结果保存到 `out/logs/peridot/persistent-primary-readback/`。窗口摘要为
`af4f57cca300676bd80bb5ab3d17290b7fadfaa9cf3d43b60d4125b73296e4b1`，
启动 ID 为 `4390296357`，日志时间为 100 秒，和此前历史窗口完全一致。
带基线的分析器以退出码 2 拒绝将其归属到新测试，比较记录位于
`out/logs/persistent-primary-readback-comparison.json`。该结果证明已有日志
能够回读，不能证明本次日志写入修复已在手机上生效。

该启动前回读未验证修复后的硬件日志写入、自动复位或 iOS 桌面。
新镜像仍标记 `flash_supported=false`，对应内核仍为
`loadable=false`、`runtime_qualified=false`，归档成功不代表真机可启动。

### 2026-12-22 持久日志主路径真机结果

随后对上述 `5dd97b9b90` 镜像执行了一次临时启动，证据目录为
`out/captures/20261222-024833-5dd97b9b90/`。下载完成并收到 OKAY，
boot 最终回执丢失，主机将其保留为 `unconfirmed`。摄像头拍到 UniXNU
诊断页，证明设备执行了启动路径。约 528.84 秒后重新观察到 bootloader
fastboot，同一会话获得精确 `OKAYperidot` 后，脚本只发出一次 reboot，
约 564.61 秒时确认 Android 已完成启动，槽位仍为 `_b`。这些记录不能单独
确定最终复位由哪条看门狗路径触发，配置的 120 秒复位没有按期发生。

Android 成功回读专用 `unixnu` 日志窗口，新的窗口 SHA-256 为
`3718fd333bc469c065adc147954689ffd0562a3a7d7e2746508df799c2032df8`，
日志 boot_id 为 `412130385`，不同于启动前基线。共保存 40 轮，最后时间为
78 秒，记录的写入错误为 0，消息缓冲为 34,572 字节。`evidence.json` 记录
基线比较和报告解析通过，主证据选择 `persistent-log`。该结果确认这轮新日志
已经写入并可回读。78 秒以后的日志连续性、panic 最终提交和准时复位仍未证实。

`persistent-report.txt` 采样到 `launchd pid=1` 及
`launchd_cache_loader pid=24`，`backboardd`、`SpringBoard` 均为 absent。
因此已有 launchd 运行证据，仍未进入可用桌面。屏幕回放的主要重复页面为
`critical exit namespace=2 code=0x6`，不能用其替代完整退出原因和调用链。

持久日志为默认分析来源。只有日志回收失败、未更新或无法确认归属时才启用
格子回退，摄像头完整帧始终保留。原裁剪受手机位置影响，新增显式完整帧回放
命令 `python scripts/peridot_grid.py <capture目录> --full-frames`。它从两条
绿色细框定位网格，检查宽度、对齐及间距，遇到缺框或多组框时拒绝解码，
不混合裁剪帧与完整帧的时序。该路径适用于 grid_version 3 或 4 的当前
渲染器。新增 3 项合成测试覆盖平移、低曝光、顶部厚色条、缺框、歧义框、
错误间距、错位和空画面，网格测试共 26 项通过。当前捕获的完整帧回放
得到 130 帧相同的 SIGABRT 页面及 133 帧 pid=1、前缀 ini 的页面。
低票数冲突仍可能来自画面切换和曝光，不能据此断言发生了额外异常。

本轮没有执行持久刷写，没有改动 Android 核心分区。运行中的 USB 实时日志
仍未实现，当前主流程是结束临时启动、回到 Android、只读回收并分析日志。

### 日志优先与自动格子回退

主机证据选择器 `scripts/peridot_evidence.py` 在新日志通过基线比较及解析后，
直接采用持久日志，不自动运行摄像头解码。摄像头完整帧仍保存以供补充分析。
日志回收失败、未更新或归属验证失败时，才自动运行格子回退。

如果存在数字编号的 `full*.jpg`，且 `entry.json` 指明 grid_version 为 3 或 4，
回退优先从完整画面的绿色细框定位网格。该进程失败后再单独运行原裁剪解码。
两个路径分别保存报告和执行状态，不混合帧投票。完整画面报告为
`grid-report-full-frames.txt`，裁剪报告为 `grid-report-crop.txt`，
`evidence.json` 保存每次尝试。进程退出状态不等于故障内容已获独立验证。

离线回放 `20261222-024833-5dd97b9b90` 的 525 张完整帧，自动选中完整画面
路径，得到 130 帧相同的 namespace=2、code=6 页面。两组各 3 帧的冲突
继续保留为低票数结果，不能认定为额外故障。记录位于
`out/logs/evidence-full-frame-replay.txt`。
主机回归共 130 项，通过 129 项，缺少 C 编译器的 1 项跳过，记录位于
`out/logs/host-log-grid-fallback-current.log`。该次修改和回放没有联系手机，
没有更改内核或重新临时启动。

源码检查发现，当前致命错误探针会直接跳入关中断的格子循环，绕过正常
panic 格式化和已有的 `boot_log_panic_flush()`。因此持久日志虽已验证可以
回读，最后的完整退出原因仍可能缺失，依赖内核线程的复位也会受影响。
本次仅完善主机回退选择，没有修改该内核终止路径。独立 CPU1 看门狗
仍需保留，不能因日志可用而假定最终 panic 提交和准时自动恢复已经解决。

### 关键进程退出时先保存日志

对同时启用持久日志和进度格子的临时镜像，关键进程退出探针沿用 XNU 的
原始格式串和 Darwin arm64 栈参数，在预分配的 panic 文本区格式化退出原因，
然后单次调用 `boot_log_panic_flush()`，最后进入现有格子循环。无退出原因和
带退出原因的两种参数布局都在封装时校验。UFS 写入仍走现有专用日志窗口，
失败时不重发含糊的命令。其他 panic 入口和独立 CPU1 看门狗保持原样。

回读报告从同一次启动的消息缓冲中提取终止文本，只有对应日志头状态为 5
才将其显示为已提交的 panic 日志。历史启动的常规快照仍按原规则解析。

临时测试镜像摘要为
`5689b6ba84fe8dd9585989095c21bb59d3f1d0805321ba0fe4cf1ab988958846`，
封装记录见 `out/logs/repack-critical-exit-log.log`。从成品 boot 镜像重新提取 FAT 内核，
核对镜像、载荷和内核摘要，并确认关键退出分支经过格式化、日志提交后进入
原格子入口，且加载器交接槽完好。检查记录见
`out/logs/check-packed-critical-exit-log.txt`。

历史有效日志的离线符号化位于 `out/logs/launchd-last-committed-symbolication.txt`。
结合匹配的 24A446 启动程序反汇编，确认末次快照中 PID 1 正在通过
`posix_spawnp` 启动 `launchd_cache_loader`。该采样发生在故障前，无法由此确定
最终 SIGABRT 的触发断言。`backboardd` 和 `SpringBoard` 仍未观察到。

首次尝试运行新镜像时，Windows 枚举了 bootloader，首条 `getvar:product`
在 IN 端点返回 `EPIPE`。主机按 AGENTS.md 停止，没有发送下载或 boot，
没有再次请求该接口。具体记录见 peridot-fastboot.md。最终日志写入和
自动复位时间仍待真机验证。

### 2026-12-22 独立 init 信号日志与本轮封装

`CONFIG_XNU_PERIDOT_INIT_SIGNAL_LOG=y` 单独控制 initproc 的致命信号日志，
不依赖完整 BootProgress。记录信号、退出命名空间、错误码、用户 PC、LR、
SP 和已有的退出说明，读取正式 saved-state accessor，不改变信号处理或
授权结果。增量构建增加模式记录，开关变化时使 `kern_sig.o` 和链接输出失效，
避免复用缺少日志的旧对象。

此前直接开启完整 BootProgress 的尝试因缺少其构建脚本而失败。另一次增加
Native UFS 开关的尝试使 SourceStorage 和 UFS 两个 archive 重复链接同一批
对象，也已撤回。当前保持 SourceStorage 路径，未启用完整 BootProgress。

新 fileset 内核摘要为
`3260d3fab7233410e89d8f9e73fcbeb7cab1f966c7da6cd023d157a7e56605ba`，
匹配 native 摘要为
`c428224ef4f01c64284e26d319459748f7385fcecfe302b7ec4b8868b7121bd3`。
专用临时镜像摘要为
`2e88d68113a29c3c065e2dceb3001a2579c5666ae42809581761c12332c13283`，
大小 98,734,080 字节。它保留 UFS 只读 OS、RAM Data、持久日志、格子和
独立 CPU1 看门狗。封装日志为 `out/logs/repack-init-signal-independent.log`。
从最终 Android boot 镜像提取 FAT 和内核，核对两个载荷摘要，并确认成品
包含 `[peridot-init-signal]` 格式串。

主机回归共 136 项，135 项通过，1 项因缺少主机 C 编译器跳过，记录为
`out/logs/host-init-signal-current.log`。新增测试覆盖独立开关传递、补丁只观察
init 信号，以及切换开关时的增量构建失效和同模式复用。

真机尝试目录为 `out/captures/20261222-050706-2e88d68113`。USB 枚举
存在，但首条 `getvar:product` 在 bulk OUT 写入阶段约 5 秒超时。没有收到
`OKAYperidot`，没有下载镜像，也没有发送 boot。按 stale-fastboot 规则停止，
没有重试或切换 SDK 客户端。摄像头补拍和自动曝光补拍均过暗，无法辨认
手机画面，不能据此判断屏幕或内核运行状态。

本轮只完成离线构建、封装和主机检查。新信号日志、最终 panic 提交、自动
复位和可用 iOS 桌面仍待真机验证。内核仍为 `loadable=false`、
`runtime_qualified=false`，镜像仍为 `flash_supported=false`。

### 离线整理 launchd 启动任务

报告工具增加 `launchd_boot_tasks`，从同次持久日志中按原始消息顺序整理
`Doing boot task`、`Finished boot task`、显式跳过和可选任务缺失。每条保留
消息所在行号、原始事件时钟和消息正文。同一行交织的事件分别处理，重复启动
重新标为 started，不把前一次完成套用到后一次。消息缓冲截断或未出现完成
记录时，报告只标记最后观察到的状态，不判为失败，也不把事件时钟换算成
BootLog 头部的秒数。

以历史有效捕获 `20261222-024833-5dd97b9b90` 的启动前基线验证归属后，
重新生成 `out/logs/launchd-boot-tasks-history.json`。该日志有 29 项任务，
`fixup-mobile-tmp` 有明确完成记录，`restore-datapartition` 明确为可选任务
缺失，`dirs_cleaner-usr` 明确跳过。其余 26 项只有启动等记录，没有完成
记录。最后观察到启动的是 `launchd_cache_loader`。没有捕获到明确的
`Boot task failed`、init 信号或最终 panic 文本，因此仍不能把
`exclaves-boot` 或最后一项任务确定为本次 SIGABRT 的根因。

新增回归覆盖任务状态、交织行、重复启动、其他 subsystem、截断消息及
文本和 JSON 报告输出。此项改动只影响主机报告，不改变测试内核或任何
授权策略，也没有在已停滞的 fastboot 接口上重发命令。

## 开发复现

在已准备的 WSL 环境和设备仓库中完成 `bash scripts/build-peridot-wsl.sh` 后运行 `unshare -Ur -m ~/.cache/peridot27/ns python3 scripts/build-peridot-entry.py`。设备树含每次生成的随机种子，重建后需重新核对摘要。原 80 MiB payload 的 fileset 诊断镜像仍不可用于真机。
