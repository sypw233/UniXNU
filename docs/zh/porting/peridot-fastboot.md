# Redmi Turbo 3 的 Fastboot 连续查询与临时启动

> 以下为 2026 年 12 月的复现记录。脚本和测试现由[设备仓库](https://github.com/sypw233/UniXNU-peridot/blob/donor/v57ap/AGENTS.md)维护，相关相对路径以该仓库为准。当前会话和证据判断遵循设备仓库的规则。

本记录适用于 `peridot`、Windows WinUSB 和本仓库的限时 RAM 测试。设备必须已有匹配的专用 `unixnu` 根卷、可恢复的 Android 启动链和已解锁的引导加载程序。没有安装、切槽或写入启动分区的步骤。

## 复现和修复结果

在 Windows 上使用 Platform-Tools 36.0.0 时，`fastboot devices` 偶尔仍能列出序列号，但后续命令报 `Too many links`、`no link` 或 `Status read failed`。同一设备早期的 `out/logs/bit8.log` 已留下四个变量连续成功的记录。2026 年 12 月 20 日又在同一 USB 地址、同一上游端口上取得以下结果。

| 本地证据目录 | 观测 |
| --- | --- |
| `out/captures/20261220-233824-f53581e893` | 第一条 `getvar:product` 的 OUT 成功，IN 返回 `EPIPE`。单独检查端点时 IN 和 OUT 的状态均为 0，未重发命令就从 IN 读到待收的 `OKAYperidot`。首次失败记录在 `fastboot.log`，补读来自随后独立的只读检查。 |
| `out/captures/20261220-233857-f53581e893` | 连接未变，使用一个已认领的接口连续完成 5 条查询。第二条 `is-userspace` 首次 IN 报 `EPIPE`，同一接口等 50 毫秒后只补读一次，收到 `OKAYno`。随后 `current-slot=b`、`unlocked=yes`、`max-download-size=805306368`。 |
| 同次 `fastboot.log` 和 `grid*.jpg` | 98,734,080 字节下载耗时 2.383 秒，收到 `OKAY`。`boot` 命令写入一次，最终回执丢失，记为 `unconfirmed`。相机独立记录到 XNU 共享区和 `init` 异常。183.75 秒后通过 ADB 观察到 Android `_b`。 |

上述记录排除了固定的“一次查询上限”。已复现的问题是请求写入完成后，主机读响应偶发失败，响应还可能停留在设备上。如果这时重发命令，下一次请求和旧响应可能错配。单纯把 4096 字节读取改成端点包长 512 字节仍出现过 `EPIPE`，补读才恢复了本次会话。现有证据还不能把底层电气或控制器故障归因于某个集线器、驱动或手机固件。过去 OUT 也超时的情况没有被这项修复覆盖。

[AOSP 的 Windows USB 传输实现](https://android.googlesource.com/platform/system/core/+/refs/heads/main/fastboot/usb_windows.cpp)会将 `GetLastError()` 赋给 `errno`。在本机，数值 31 和 121 用 `strerror` 显示为 `Too many links` 和 `no link`，对应的 Win32 含义分别是 `ERROR_GEN_FAILURE` 和 `ERROR_SEM_TIMEOUT`。这些文字不能用来推断连接数限制。参见 [Microsoft 系统错误代码](https://learn.microsoft.com/windows/win32/debug/system-error-codes--0-499-)。

2026 年 12 月 21 日又复现了更彻底的端点停滞。设备仍以 `18d1:d00d` 枚举，`fastboot devices` 能列出 `<serial>`，但 `fastboot getvar current-slot` 立即返回 `Write to device failed (Too many links)`。直接检查 PyUSB 设备可见以下现象：设备描述符和配置描述符正常，接口为 `255/66/3`，两个批量端点为 `0x01/0x81`，包长 512；但字符串描述符请求返回 `[Errno 32] Pipe error`，批量 OUT 写 `getvar:product` 超时，`get_langids()` 也返回 Pipe error。结束残留的 `adb fork-server` 进程后现象不变，因此不是本机客户端占用。这些表现说明设备侧 fastboot bulk/control 处理已经停滞，主机不能靠重试恢复；`fastboot devices` 此时只能证明 USB 枚举存在，不能证明可以提交镜像。

同一设备在 USB 描述符完全失败时，Windows 可能显示两个 `VID_0000&PID_0002` 的未知设备。2026 年 12 月 21 日的设备树记录将其中一个定位到 `USB\VID_214B&PID_7250\6&287affc&0&1` 的 `Port_#0001.Hub_#0005`，另一个定位到 `USB\VID_05E3&PID_0610\6&109510f2&0&2` 的 `Port_#0003.Hub_#0004`。安装日志显示同一上游路径此前曾出现 `USB\VID_343C&PID_0000`，并在手机正常枚举时出现 `USB\VID_2717&PID_4EE0\<serial>` 和 `USB\VID_18D1&PID_D00D\<serial>`。因此这两个未知节点按 peridot 手机的描述符失败处理，不按普通外设处理。`CM_PROB_FAILED_POST_START` 表示 Windows 不能读取设备描述符，驱动层没有可发送 fastboot 命令的端点。

`scripts/recover-peridot-fastboot.ps1` 会优先识别 `VID_0000&PID_0002`、`VID_343C&PID_0000` 和已知 peridot phantom 节点，执行一次 `pnputil /scan-devices` 后停止轮询。扫描仍返回 `Access is denied` 或节点继续存在时，脚本返回 5。此状态不能通过 `adb`、标准 fastboot 或 fastbootd 软件命令恢复，需要先让手机或其 USB 上游 Hub 重新枚举。

旧版 `scripts/peridot-timed-test.py` 在等待 USB 时反复执行活性查询。读响应失败后，下轮轮询有可能重发 `getvar:product`。正式连接还会再次查询产品。现在等待阶段只按 VID/PID 枚举。`scripts/peridot_fastboot.py` 在正式连接中认领标准接口，发送一次 `getvar:product`，完整读到 `OKAYperidot` 后在同一会话中继续验证。早期实验曾在 `EPIPE` 后补读待收响应。当前按 `AGENTS.md` 执行，首次管道错误、短写、超时或错误响应都会立即停止并记为 `stale-fastboot`，不补读也不重发。测试中如需接管返回的 bootloader，必须先观察到原接口消失，再对重新枚举的接口握手一次。

设备出现这种停滞时，主机侧无法保证通过 USB 请求复位。先停止所有 fastboot 客户端，再长按电源键约 15 秒强制关机。重新进入 Android 后可执行 `adb reboot bootloader`，或按需通过 `fastbootd` 进入 bootloader。正式测试自带活性探测。仅排查设备连接时，可以单独运行一次以下活性探测。空列表表示当前没有通过握手的接口，应保存失败现场并停止向该接口发命令。

```powershell
python -c "import sys; sys.path.insert(0,'scripts'); import peridot_fastboot as f; print([(d.bus,d.address,d.port_numbers) for d in f.devices()])"
python -m pytest -q tests/peridot/test_fastboot.py
```

## 关键进程退出日志镜像的首次握手失败

`out/captures/20261222-032435-5689b6ba84/` 记录了从 Android 成功回读旧日志，
再通过 ADB 请求进入 bootloader。USB 枚举成功，Windows 仍将
`USBVID_18D1&PID_D00D<serial>` 报告为 OK。接口 0 的 OUT 端点完成首条
`getvar:product`，IN 端点 `0x81` 随即返回 `EPIPE`。

主机将会话标为 `stale-fastboot`，未收到 `OKAYperidot`，未发送第二个命令、
下载或 boot。现场照片过暗，无法判断屏幕内容。故障发生在测试内核运行前。
`fastboot.log` 和 `fastboot-stale.json` 保留命令、端点和恢复路径。
当前没有证据表明设备已回到 Android。按 AGENTS.md 停止真机测试，等待手机
强制关机后恢复 Android，再从新会话确认活性。

## 2026 年 12 月 21 日的启动后卡死

`out/captures/20261221-200643-b7b627c8e9/fastboot.log` 记录了下载和 `boot` 均收到 `OKAY`。同目录两张照片相隔约 28 秒，手机始终显示 UniXNU 色条。后续靠手动重启返回 Android，回读的日志窗口与启动前一致。

封装脚本将关键进程退出探针写进了 MMU 阶段探针的区域，后续写入覆盖了这段代码。搬移探针时还复用了以旧地址汇编的相对分支。现已改用独立空间，按最终地址重新汇编，校验跳转目标和各探针预留区。修正后镜像 `574a5d47d7…` 已核对 SHA-256。`out/captures/20261221-201939-574a5d47d7-preflight/` 只有预检记录，修正后镜像当时未下载。主机回归通过后仍需一次可恢复的临时启动，才能确认该故障是否消失。

后续 `out/captures/20261221-205242-574a5d47d7/` 在同一会话内通过了五条 `getvar`，并在发送 `download:05e29000` 后拒绝 `DATA` 回执。此时没有发送镜像数据和 `boot`。现场照片显示手机仍在 Fastboot，主机没有重试。失败时的回执字节没有保存，因此尚不能确认其实际格式。主机已恢复对 `DATA` 长度字段末尾 NUL 填充的兼容，仍逐字比较八位十六进制长度，记录原始长度字段。`OKAYperidot` 仍要求完全匹配。

手动重启后，`out/captures/20261221-205945-574a5d47d7/fastboot.log` 记录了真实回执 `DATA05e29000\x00`。按 `DATA` 的格式处理末尾 NUL 后，98,734,080 字节的下载收到 `OKAY`。`boot` 的 USB 回执丢失，摄像头拍到该轮的 UniXNU 启动画面。这个结果验证了下载握手的修复，内核启动进度和自动复位仍需结合该轮现场及 BootLog 判断。

该轮停在 MMU 开启前的色条，测试开始约 474 秒后观察到 Android `_b`，回读的 BootLog 和启动前逐字节一致。提取当轮镜像中的内核后，发现 `XNULDRST` 加载器交接记录的尾部运行时字段被 SIGABRT 探针占用。修复后探针仅能使用交接记录之后、下一页之前的填充区，封装完成前会校验 32 字节记录。新镜像 `0ce531e3b3…` 的交接记录已从成品重新提取并核对。

`0ce531e3b3…` 与对照镜像 `c04934fce4…` 使用逐字节相同的内核载荷。对照镜像替换为历史捕获 `577ee69fd5…` 使用的 BootShim、UEFI 和 DTB 组合，组合摘要均为 `ee0601421d3e…`。两轮分别在约 475 和 476 秒回到 Android `_b`。两轮相机均只确认到 MMU 开启前绘制的色条，BootLog 窗口均未更新。交接槽修复和固件替换都没有解除所见停滞，尚需区分 MMU 开启本身与其后第一段代码。

后续两个镜像使用同一份 fileset，分别在 `SCTLR_EL1` 和同步屏障之后、以及 `_arm_init` 的首条指令之后触发主动复位。实际镜像的探针指令、入口分支、交接槽和 SHA-256 均已核对。`out/captures/20261221-213234-e201ca6567/` 在约 49 秒恢复 Android `_b`，`out/captures/20261221-213731-63ea2481a6/` 在约 48 秒恢复。相机也拍到两轮的 Redmi 重启画面。两次均早于 420 秒的兜底看门狗，确认 CPU 已开启 MMU 并进入 `_arm_init`。这两版是主动中止的诊断镜像。普通镜像的停滞仍需从 `_arm_init` 内部继续定位。

`out/captures/20261221-214202-c7eb95195d/` 将同一主动复位探针放在 `_arm_init` 调用 `_PE_init_platform` 之前，约 48 秒恢复 Android `_b`。因此旧色条无法用于精确定位当前内核的停止位置。另外确认屏幕诊断误用了原生符号文件里的 `_vinfo` 地址 `0xfffffff007d12bc8`。实际 fileset 的 `_vinfo` 是 `0xfffffff00acf2bc8`。现已改用 fileset 符号生成诊断代码。

校正 `_vinfo` 的镜像 `1584cb096a…` 首次测试时，手机显示 FASTBOOT，Windows 却报告 USB 描述符请求失败。`out/captures/20261221-223904-1584cb096a/` 中没有 `getvar`、下载或 `boot` 请求。手动重启后的 `out/captures/20261221-224208-1584cb096a/` 成功完成握手和下载。`boot` 回执丢失，摄像头随即拍到 UniXNU，连续 1,283 帧解出 `___lck_mtx_owned_panic`。约 475 秒后主机观察到 Android `_b`。启动前后的专用 `unixnu` 日志窗口完全相同，这一轮的内核停点依据为画面和镜像符号。

## 2026 年 12 月 22 日的 ABI 修正镜像回归

`out/captures/20261222-004010-13027a9f72/` 使用镜像
`13027a9f727feedcfece8812a112ec1c0b97031e4e0dfb5fef1ab9e594a93e2b`，
其 fileset 输入摘要为
`31f8a76ea3ee00ed017ccf2ad80193b553a338a581bc7500382ea24e07e7b443`。
五条查询、98,734,080 字节下载和 `boot` 均收到有效回执，摄像头确认进入
UniXNU。测试主机未发送后续重启命令，约 553.22 秒后 ADB 确认 Android
`_b` 启动完成，Android uptime 为 32.48 秒。画面也记录到 Redmi 启动画面。
这个结果确认设备重新启动并返回 Android，但不能证明复位原因或预定
360 秒 BootLog 复位、420 秒 CPU1 空闲复位的实际计时符合预期。

启动前后日志窗口摘要均为
`af4f57cca300676bd80bb5ab3d17290b7fadfaa9cf3d43b60d4125b73296e4b1`，
BootLog 启动 ID 均为 `4390296357`。读取器成功工作，日志属于历史启动。
`persistent-report.txt` 已明确排除这份旧日志，不能据此声称本轮已运行
launchd 或修复了互斥锁故障。

本轮画面出现长时间静止，自动曝光使白色网格产生明显光晕，原解码器没有
得到可靠停点。暂停继续提交真机镜像，先处理取证问题及离线诊断。恢复
Android 后对同一摄像头测试 `-4`、`-6`、`-8`、`-10` 曝光，驱动均接受
设置。`-6` 的 Android 屏幕照片显示文字和屏幕边界明显改善，`-8` 已过暗。
这些照片位于 `out/camera-exposure-current/`。这只验证了 Android 画面，
仍需后续诊断页面确认网格识别效果。

`scripts/peridot-gridcam-hd.py` 默认请求手动曝光 `-6`，可通过
`PERIDOT_CAMERA_EXPOSURE` 指定数值或 `auto`。`camera.json` 同时保存请求值、
设置是否被接受及驱动回读值，避免把请求成功等同于画质合格。
`PERIDOT_SCREEN_CORNERS` 仍可覆盖取景四角，完整帧继续保留。

## 持久日志优先，屏幕格子回退

测试脚本现在优先分析返回 Android 后回读的持久日志。这是重启后读取，
当前没有实现运行中的 iOS 通过 USB 实时输出日志。格子探针、摄像头原始帧
和手动回放入口继续保留。

- 启动前保存日志基线，返回后比较设备、窗口位置、窗口摘要和启动 ID，
  并解析报告。通过后使用 `persistent-report.txt` 作为主要诊断报告，
  不再自动解码格子。
- 日志没有变化、缺少基线、启动 ID 无法确认、读取或解析失败时，
  自动回退到摄像头格子，并保存 `grid-report.txt`。
- 设备未在主机期限内恢复，或者恢复连接失败时，也先保存证据选择和
  尝试格子回放，然后停止测试。此路径不能保证主机能复位失去响应的手机。
- 每轮 `evidence.json` 保存主要分析来源、日志状态、回退原因和格子
  解码进程结果。格子进程完成只说明分析执行完毕，具体是否可靠须看报告。
- 未开启摄像头且没有可归属日志时，来源记为 `none`，不会伪造诊断结果。

本次仅修改主机端取证与分析流程，没有更改镜像或重新启动手机。最近的
`13027a9f72` 测试仍然只有历史持久日志，日志写入未更新的问题尚未修复。
不能将流程调整描述为持久写入器已经恢复，也没有新的 iOS 桌面启动证据。

### 后续核对与当前限制

后续镜像 `873d206f8f…` 的记录保存在
`out/captures/20261222-014619-873d206f8f/`。该轮在主机 420 秒期限内
没有确认返回 Android 或 bootloader，未取得启动后的持久日志。
`evidence.json` 因此选择格子回退。低曝光解码修正后的回放记录为
`grid-report-replay.txt`，包含五帧一致的地址候选。候选仍需符号和调用
现场核对，不能代替完整日志或作为成功启动证据。按再次卡死即暂停的
约定，暂停新的真机测试，先离线修复取证和恢复问题。

`SourceStorage.cpp` 已在源码中将 `boot_log_tick(0)` 移到
`start_data_disk(provider)` 之前，以避免 Data 注册阻塞日志线程创建。
但本轮使用的 `out/fast-root.sh` 调用 `out/relink.py`，后者只对既有
native 内核运行预链接，没有重新编译这个 C++ 文件。因此该测试不能
验证上述顺序调整。后续须重编译存储库与 native 内核，并核对成品。

该轮还存在恢复元数据缺陷。镜像报告包含 Gunyah 复位时间，但当前
`BootLog.c` 明确没有武装 Gunyah 看门狗，不能将该字段视为有效恢复保证。
本轮没有验证 CPU1 看门狗能够在此停滞下按时复位。

当前默认流程继续保留格子绘制和完整摄像头帧。只有通过基线比对和
归属检查的新日志才自动成为主要诊断来源，运行中的 USB 实时日志尚未
实现。本次离线回归运行了 103 项主机测试，全部通过，没有提交新镜像
或执行设备重启。主机测试结果不代表真机日志写入或自动复位已修复。

同时修正了 202×275 摄像头校正图的格子采样位置。当前渲染器上下边框
中心相距 1216 屏幕行，单元中心位于上边框中心后 `104 + 144 × 行号`。
解码器现在依据实际绿色边框定位，避免固定像素坐标在下方各行产生偏移。

只读回读已有日志可以独立执行，不需要提交测试镜像。

```powershell
python -u scripts/pull-peridot-log.py --serial <serial> --out out/logs/peridot/manual-read
```

独立回读没有本轮启动前基线时，只能作为待核对日志查看，不能自动归属
到某个镜像。

### 离线修复日志写入器链接

完整重编译后检查 native 成品，发现旧 `_boot_log_tick` 首指令就是
`ret`，实际使用了 `SourceStorage.cpp` 中的 weak 占位函数。存储静态库
虽然包含真正的 `BootLog.o`，但 `configs/peridot_defconfig` 重复定义
`CONFIG_XNU_EXTRA_LD_ARCHIVES`，后面的定义覆盖了存储库的
`-Wl,-force_load` 参数。占位符已经满足引用，链接器没有提取真正实现。

已删除重复定义，保留存储库 force-load。平台电源库继续由
`CONFIG_XNU_SHENG_PMGR` 对应构建流程链接。日志线程创建也已经移到
Data 注册之前，并通过完整重编译更新成品。

本次离线构建退出状态为 0。`check_bootlog_linkage.py` 确认真实
`_boot_log_tick` 位于 `0xfffffff007c38720`，启动路径在
`0xfffffff007c3502c` 调用它，并确认该函数调用日志线程创建接口。
该检查已加入 WSL 构建入口，防止后续再次使用占位日志函数。
新增回归覆盖缺少实现符号、单指令占位、立即返回、没有创建线程、
存储启动未调用日志函数及普通跳转冒充调用等情况。

本次 native 成品 SHA-256 为
`0bea6ecb05b6efbc7b512763e5ccf5469c6c37f959dc01ad054381702d79b1b6`。
fileset 内核 SHA-256 为
`c9784aa70ff0ea08cc32f1a5ece3e2720fe315086f7eefe062078a8fa2b9221b`。
构建记录保存在 `out/logs/rebuild-bootlog-force-load.log`，
113 项主机回归全部通过，记录保存在
`out/logs/host-persistent-primary-tests.log`。

恢复元数据也已经修正。当前实现没有武装 Gunyah 看门狗，新生成报告
明确标为 `sheng_autoreset_gunyah_armed=false`，相关时间为空。主机
观察期限现在覆盖 CPU1 绝对上限、复位宽限及 Android 启动余量。
默认配置按 `900 + 8 + 120 = 1028` 秒计算，避免此前 420 秒观察期限
早于 CPU1 的 900 秒绝对上限。延长观察期限本身不能证明看门狗有效。

后续只读检查曾确认设备已回到 Android，`sys.boot_completed=1`。
未观察到复位瞬间，无法确认它是自动复位还是人为重启。再次回读的日志
窗口仍为历史内容，报告已排除，不能归属到最近的测试镜像。

本次没有提交新的真机启动，没有验证修复后能写出本轮日志或按时自动
复位。内核仍为 `loadable=false`、`runtime_qualified=false`。
后续继续采用持久日志优先、屏幕格子回退，并保留原始摄像头帧。
实时 USB 日志尚未实现，进入可操作 iOS 桌面也尚未验证。

### 2026-12-22 新诊断镜像尝试在首条 OUT 超时

证据目录为 `out/captures/20261222-050706-2e88d68113`。设备枚举为
`18d1:d00d`，bus 2、USB path `(2, 3)`、address 6，标准接口 0，
端点 OUT `01`、IN `81`，packet 512。接口 claim 后只尝试一次
`getvar:product`，bulk OUT 在约 5 秒后返回 `[Errno 10060] Operation timed out`。
日志没有 OUT completed，更没有 IN OKAY。此次失败早于产品确认、下载和
boot，不能归因于新镜像执行，也不能称为“成功一次 getvar 后卡住”。

主机写入 `fastboot-stale.json`，其中 `image_transfer_attempted=false`。
未重发、未使用 SDK fastboot 回退、未请求该接口的软件重启。摄像头原始帧
和自动曝光补拍均过暗，屏幕状态不可判定。后续仍需恢复出一个能完整返回
精确 `OKAYperidot` 的新会话。仅有 USB 枚举不满足恢复条件。

## 2026-12-22 Windows 驱动冲突与软件恢复路径

这次 Windows 现场确认了两个可以同时存在的故障层。驱动匹配异常会改变
设备管理器中的驱动显示，修复驱动后仍可能存在 fastboot bulk 传输停滞。
后续排查必须分别记录这两个层次，不能把一次禁用再启用后的成功当作根因
已经消失。

### 驱动层规律

12 月 22 日约 10:16，ADB 接口先由 vivo `oem56.inf` 接管。该包替换了
共享的 `WinUSBCoInstaller2.dll`，并把 bootloader 节点标为需要重新安装。
随后 Xiaomi `oem6.inf` 接管 bootloader，又把 ADB 节点标为需要重新安装。
这解释了设备管理器在禁用和启用前后显示不同驱动的现象，属于两个接口在
DriverStore 包之间交替匹配。

移除 vivo `oem56.inf` 后，ADB 和 bootloader 都稳定使用 Xiaomi `oem6.inf`、
WinUSB、版本 `16.0.0.0`。本次完整备份位于
`out/captures/20261222-1105-windows-usb-recovery/adb-driver-before-29152`。
这项修复只消除了驱动包竞争，不能单独证明 USB bulk 传输已经恢复。

### 传输层规律

驱动修复后仍能复现 fastboot 停滞。ETW 记录见过 bulk OUT `0x01` 提交后
出现 `USBD_STATUS_XACT_ERROR`，bulk IN `0x81` 单独读取也出现同类错误。
控制请求和端点 `GET_STATUS` 可以正常返回，两个 bulk 端点的 HALT 状态为 0。
因此 `Too many links`、`no link`、`Status read failed`、`ERROR_GEN_FAILURE`、
`ERROR_SEM_TIMEOUT` 和 `EPIPE` 在 peridot 现场都按 USB 传输失败处理，不能
按连接数量或设备已经接受镜像解释。

12 月 20 日曾出现延迟响应。主机在第一次读失败后，约 50 毫秒后从同一
接口读到了已经发出的响应。12 月 22 日又出现 OUT 和 IN 双向事务错误，
补读和管道复位均不能恢复。旧记录中的补读只描述当时观察到的延迟响应，
不构成当前正式测试的恢复策略。正式规则仍然是第一次响应不明确就停止
当前会话，不补读，不重发。

### 已验证的 Windows 软件恢复顺序

按以下顺序恢复，步骤之间不要插入 fastboot 轮询或重复命令。

1. 停止所有 `fastboot` 客户端、ADB server 和可能持有 USB 句柄的诊断进程。
2. 读取设备实例 ID、父集线器、端口、控制器、当前驱动包和 `ConfigFlags`。
   `ConfigFlags=1` 表示该 PnP 节点仍处于禁用或残留状态，必须先通过提权的
   Configuration Manager 清除，再等待重新枚举。
3. 对确认过的父集线器精确端口执行一次 `IOCTL_USB_HUB_CYCLE_PORT`。
   不要对未知端口进行循环，也不要在一次循环失败后持续轮询。
4. 等待旧实例消失和新实例出现，确认设备仍在预期的父集线器和端口，驱动
   仍为 Xiaomi `oem6.inf`，并确认没有遗留的 `VID_0000&PID_0002` 未知节点。
5. 只执行一次 `scripts/peridot_fastboot.py` 的 live-session 产品探针。
   标准接口 claim 成功后发送一次 `getvar:product`，完整消费响应，并且必须
   收到精确的 `OKAYperidot`。这一步失败就把接口记为 `stale-fastboot`。
6. 只有产品探针通过后，才允许发送无写入的 `fastboot reboot` 返回 Android，
   或在同一有效会话中继续执行项目规定的临时 `fastboot boot` 验证。

本次已验证的设备拓扑是设备
`USB\VID_18D1&PID_D00D\<serial>`，父集线器
`USB\VID_05E3&PID_0610\6&109510F2&0&2`，端口 `3`，控制器为 AMD USB 3.10
xHCI。该拓扑用于复盘本次现场，后续必须重新读取，不能假定端口永久不变。

端口循环只让 Windows 软件重新枚举设备，不能保证发生了电气拔插或切断
手机 VBUS。端口循环本身也不能证明 fastboot 已恢复，仍须以新的精确
`OKAYperidot` 探针为准。端口循环未产生新接口时，停止轮询和所有 fastboot
请求，恢复边界是设备真实模式转换或经授权的长按电源键强制关机，再返回
Android 后执行 `adb reboot bootloader`。

本次成功恢复记录在
`out/captures/20261222-1105-windows-usb-recovery/PeridotUsb-Cycle-27988.log`。
记录中的后续只读结果为

```text
fastboot devices
<serial>    fastboot

fastboot -s <serial> getvar product
product: peridot

fastboot -s <serial> reboot
Rebooting OKAY
```

上述 SDK fastboot 输出只能作为这次 Windows 恢复后枚举和返回 Android 的现场
记录。正式临时启动仍必须使用项目的 `scripts/peridot_fastboot.py`，通过精确
`OKAYperidot` 产品探针后才允许下载或 boot。

### 恢复证据要求

每次恢复都要在 capture 目录保存设备实例 ID、父集线器、端口、控制器、驱动
包和版本、`ConfigFlags`、端点地址和 HALT 状态、旧实例消失与新实例出现的
时间、产品探针原始结果和恢复路径。还要明确记录是否尝试过镜像传输。

禁用再启用手机设备只能作为一次 PnP 重新枚举动作记录，不能作为持久修复
结论。不得在 stale-fastboot 接口上重发命令、补读响应、执行 SDK fastboot
回退、反复 reset pipe 或继续下载。继续遵守不执行 `fastboot flash`、不修改
`super`、`userdata`、`vbmeta`、不持久化测试镜像的规则，保留 Android 核心分区
和可恢复启动链。

## 已验证的运行方式

从仓库根目录运行。Windows 环境需要 Python、PyUSB、`libusb-package`、OpenCV、NumPy 和 Android Platform-Tools。镜像摘要应取自刚构建并核对过的那一版。保持 `entry.json`、镜像和 `kernel.macho` 成套。

```powershell
$dir = 'out/artifacts/driver-fileset/unmappedPanic-3s-timer-trust-ufs-root-data'
$entry = Get-Content -LiteralPath "$dir/entry.json" -Raw | ConvertFrom-Json
python -u scripts/peridot-timed-test.py --serial <serial> --boot $entry.image_sha256 --camera scripts/peridot-gridcam-hd.py
```

- 在 Android 中启动时，脚本先核对设备、槽位、根卷位置和安装记录，再进入 bootloader。已有 bootloader 接口时直接核验设备。`fastbootd` 是用户空间模式，`is-userspace=yes` 时拒绝提交镜像。
- Windows 使用 `scripts/peridot_fastboot.py`。一个 USB 句柄完成身份核对、全部查询、下载和一次 `boot`。接口 `18d1:d00d`、序列号、协议、模式、槽位、解锁状态和下载容量均须符合预期。收到 `FAIL` 或短写就停止。旧命令行的 `--usb-session` 仍可使用，底层传输保持相同。
- `acknowledged` 只证明收到 bootloader 的 `OKAY`。`unconfirmed` 表示下载已确认，最后的启动回执没有收到。两种情况都要单独核对屏幕和返回状态。日志写入 `out/captures/时间-摘要前缀/fastboot.log`。用 `python scripts/peridot_grid.py 对应目录` 回放。
- 从 Android 开始测试时，脚本先保存 BootLog，再核对重启后的窗口摘要和启动 ID。命中旧日志时会保留原始回读和原因，停止生成该镜像的进度报告。从 Fastboot 直接开始时缺少 Android 回读基线，后续读出的 BootLog 仍会保存，归属标记为未确认。
- 测试脚本在联系设备前将核对过的镜像、`entry.json` 和未加探针的 fileset 内核存入 `out/artifacts/driver-fileset/boot-inputs/`。镜像和内核分别按完整 SHA-256 保存。每轮的 `boot-inputs.json` 保存对应路径，后续构建覆盖默认输出时仍可复现当轮输入。加 `--archive-only` 可单独执行本地检查和归档。重跑已归档镜像时，`--artifact-dir` 指向归档的 `entry.json` 所在目录，`--source-kernel` 指向 `boot-inputs.json` 中记录的内核路径。
- 不要同时运行其他 fastboot 客户端。OUT 超时、重复 IN 失败或长时间没有枚举时先停止提交。设备仍有响应时可在核实序列号后使用 `fastboot -s <serial> reboot` 返回 Android。完全失去 USB 响应时，主机无法保证复位。可长按电源键约 15 秒强制重启。无需为这项修复重启电脑。
- `scripts/recover-peridot-fastboot.ps1` 是独立的模式切换工具。它通过 ADB 请求 `fastbootd`，再由 `fastbootd` 请求 bootloader。仅在需要转换模式时使用。工具现在按进程实际退出状态判断超时，拒绝 `FAILED`。已失去 bulk 响应的设备无法靠这个工具强制切换。

本次验证覆盖临时启动和主机接收恢复。进入 XNU、返回 Android 和可用 iOS 桌面是三个独立结论。镜像保留复位看门狗，不支持持久刷写。
