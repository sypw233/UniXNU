# Redmi Turbo 3 的 iOS 27 适配记录

本页记录 `peridot`（SM8635，Redmi Turbo 3 / POCO F6）上 iOS 27.0.1（24A446）的早期本地构建结果。目标内核使用 `arm64e`，系统 ABI 和显示 ABI 参考 D17AP。UEFI 和设备树仍使用 peridot 固件输入。

> **状态说明（2026-12-30）**：本页是早期基于 D17AP ABI 的 peridot 适配记录，保留作历史数据。当前主线 `peridot/ios27-mainline` 已迁移到 `ios-27.0.1-24A446-v57ap`（V57AP `iPhone18,3` donor profile、原生 16 KiB 页表）；当前实现与真机基线见设备仓库 `sypw233/UniXNU-peridot` 的 `donor/v57ap` 分支及其 `porting.toml`。

2026-12-28 的基线记录了 7 核和 8 核运行、滑动解锁和主屏交互。2026-12-29 的 V57AP M0 轮次 `20261229-151304-3731f750b8` 在 281 秒内记录了 141 个 BootLog 槽位，`launchd`、`backboardd` 和 `SpringBoard` 存活，DPU 零拷贝翻页 4,948 次，GPU 提交 4,965 个 IB，该轮未记录 GPU 挂死或 fault。两轮结果按各自镜像归属，详见[设备记录](https://github.com/sypw233/UniXNU-peridot/blob/donor/v57ap/porting.toml)。

## 早期 D17AP 结果

本机已创建独立 `unixnu` 分区并部署 24A446 系统卷。初版 `c48fb3ced5c6` 内核集合有 468 个不同的桩目标。当前尚未验证 iOS 根卷挂载、launchd 或 SpringBoard。下方早期分区地址仅描述变更前的设备。

### 24A446 根卷诊断

这台设备上的 `unixnu` 对应 `sda32`，Android 的 `userdata` 对应 `sda31`。构建使用已写入并校验的 OS、SystemOS 及对应的 vroot 策略。设备名和分区号仅适用于本机。运行时使用独立的 1 GiB 易失 APFS Data，重启即丢弃本轮写入。不要将 Data 种子写入 Android 分区。

`scripts/peridot-data-seed.py` 从解包后的 OS 镜像 `043-69323-664.dmg` 读取 `/private/var`，省略 `staged_system_apps`，在隔离的 Linux 虚拟机中生成 Data。此次回读核对了 238 个条目，卷 UUID 为 `CB57576B-CA86-4AE9-960C-88E4849B7B9A`。打包后的 DBRDISK1 文件 SHA-256 为 `20539044d8b972f8a1afd83a3a885d01a434a9860218cfb483e561d73660666a`。重建时应同步核对配置与实际卷 UUID。

在已配置的 WSL 环境中执行以下命令。生成的 `peridot-xnu-entry-ram-only.img` 含 18 秒 CPU1 复位计时器，仅用于 `fastboot boot`。每次测试按对应的 `entry.json` 和同一版内核解析网格，进度标记记录调用前的位置。

```sh
bash scripts/build-peridot-media.sh --ufs-root --data-ramdisk out/artifacts/data/peridot-24A446.dbr
```

| 镜像 SHA-256 前缀 | 真机记录 | 结论 |
| --- | --- | --- |
| `ed4384ff98` | `PERIDOT_DATA_UUID_READY` 连续 11 帧 | OS、SystemOS 和 RAM Data 已按 UUID 找到，Data 的 IOMedia 父链及 BSD 设备检查通过。此探针不挂载根卷。 |
| `f78f5dca1b` | `PERIDOT_EPSS_TABLE` 连续 16 帧 | 固件中的频率表与 Android 调频策略不同。PeridotPower 只读硬件 LUT、使能状态及 CPU 掩码。 |
| `c34901aad2` | 到达 `IOKitInitializeTime` 前，随后 AMFI 返回地址 `0xfffffff008e92c58` 连续 15 帧 | `sheng_pmgr_run` 已返回。ApplePMGRNub 与单核 PeridotPower 注册完成。 |
| `81d7ecf63f` | APFS 返回地址 `0xfffffff009fd6bbc` 连续 11 帧 | 进入 `IOService::copyMatchingService` 调用点。其 `kIONotifyOnce` 参数为 1，前一函数 `getMatchingServices` 的对应参数为 0。 |
| `0fbda99440` | APFS 返回地址 `0xfffffff009fb19e4` 连续 11 帧 | 已进入缓冲区读取路径。`buf_valid` 查询 `B_DONE` 和 `B_DELWRI`。 |

### 24A446 电源管理模块

`bash scripts/build-peridot-media.sh --pmgr-check` 在双 UUID 就绪后，通过 XNU `OSKextLoadKextWithIdentifier` 加载 `com.apple.driver.ApplePMGR`。输出目录以 `-ufs-media-pmgr` 结尾。该模式不选择 BSD 根卷，不创建或发布电源服务。`PERIDOT_PMGR_CLASSES_READY` 只证明加载调用成功、元类存在、对象大小及直接父类吻合。其余标记区分加载失败、类缺失、大小错误和父类错误。诊断通过预定的 panic 显示结果，CPU1 计时复位。

`python tests/peridot/check_pmgr_abi.py` 使用原版类注册点、虚表第 7 号槽的 `getMetaClass` 和带符号原生内核检查以下布局。槽号从零开始。不能沿用 iOS 17 参考工程里 `0x4b8a8` 字节和 340 槽的声明。

| 类型 | 直接父类 | 实例字节数 | 虚表槽数 |
|---|---|---:|---:|
| ApplePMGRBase | IOPMGR | `0x88` | 301 |
| ApplePMGR | ApplePMGRBase | `0x738d8` | 439 |
| ApplePMGRNub | IOService | `0x740` | 168 |

此次合并 36 个绑定，涵盖时钟、拓扑、中断、调度、电源通知、映射读写、IOReporter、类析构及原生权限查询。ApplePMGR 的未解析桩从 31 降至 0，文件集从 361 降至 325。两个中断包装入口按相同的尾跳转行为绑定。`ml_set_reset_time` 在本机原生配置下没有硬件连续时钟写入，不能据此认定休眠唤醒正常。尚需板级电源服务、根挂载与可写 Data 卷。

临时镜像 `7ce0087bb7`，内核 `942bbf36f43b`，采集目录 `out/captures/20261219-143411-7ce0087bb7`。第 20 至 30 帧均为 `0xfffffff00aadc724`，对应 `PERIDOT_PMGR_CLASSES_READY`。66.4 秒后 Android B 槽完成启动，电池 24.1°C。`--ufs-root` 打包仍因缺少 `_sheng_pmgr_run` 被拒绝，记录见 `out/logs/pmgr-root-build.log`。

按[电源驱动文档](power.md)核对 Android 设备树与实际策略，执行 `python scripts/peridot-power-resources.py --serial <设备序列号>` 可复核 `tests/peridot/power-resources.json`。EPSS 的三个调频域分别覆盖 CPU 0–2、3–6、7，对应 `0x17d91000`、`0x17d92000`、`0x17d93000`。E/P 类别不能替代调频域索引。IRQ 保留 DTS 原始三元组。RPMh `apps_rsc` 的三个 drv 窗口归应用控制器，不能据此推断 XNU 具有写权限。未修改频率、稳压器或电源投票。

### 2026-12-19 真机分区及部署

OrangeFox R12.0 已解密 Data。关闭 MTP 并正常卸载两个绑定挂载后，F2FS 从 59,512,827 块缩至 53,220,859 块。主、备 GPT 均已回读，重启 Recovery 后 `partition.py verify` 验证通过。Android B 槽完成启动，`/data` 显示 203 GiB，ADB 可用。主机保留 `out/peridot-24g-live/` 中的分区变更计划、变更前后 GPT 及执行日志。不要单独回写旧 GPT。

| 分区 | 设备 | 起止 LBA（4096 字节） |
| --- | --- | --- |
| Android userdata | sda31 | 2437120–55658239 |
| unixnu | sda32 | 55658240–61949695 |

`scripts/peridot-volume-test.py` 默认只检查本地镜像。首次部署时另行核对实际 GPT 和 24 GiB 独立分区，按 256 MiB 分块写入并核对回读 SHA-256，最后提交首 MiB。已写入 15,647,899,648 字节，含 OS、SystemOS 和两份 vroot 策略。系统卷是裸 APFS，容器头偏移 32 为 NXSB。不得对 Android userdata 执行根卷写入。

`--ufs-windows` 检查容器几何信息，`--ufs-media` 请求发布块设备。`--ufs-root` 还需要与 24A446 配套的 PMGR 组件，原生根卷打包检查会拒绝缺失该组件的构建。不能直接沿用参考脚本内固定的 iOS 17 地址。

### 2026-12-19 UFS 媒体诊断

| 临时镜像 SHA-256 前缀 | 棋盘格（均为 14 帧） | 结论 |
| --- | --- | --- |
| `4443cfab5a` | `0xfffffff00aad8d14` | 探针 11 读到两个预期大小的 NXSB 和两份策略对象名 |
| `6e719d5181` | `0xfffffff00aad8adc` | 探针 12 的 `startRoot` 返回失败 |
| `9d3e2c5d03` | `0xfffffff00aad9458` | 细分探针 12 定位到 `W0 policy table object read` |

部署的 OS.vroot 和 SystemOS.vroot 各含 544 字节头及签名，随后分别为 74,317,824 和 46,972,928 字节的哈希表。旧驱动严格要求对象长度等于裸表长度，因而在第一次读表之前返回失败。`scripts/peridot_policy.h` 兼容两种布局，完整对象必须先匹配已认证的启动策略头。表仍交给 `vr_open` 验证。无需重写磁盘。

修复后 `4c838b8202` 到达 `IOKitBSDInit` 调用前，随后 12 帧显示 `0xfffffff009bd9814`。IOStorageFamily 调用的 `IOSimpleLockAlloc` 在该版仍为占位函数。`startRoot` 已完成两卷准备并安排异步发布，尚无对应卷 UUID 的 IOMedia 就绪证据。Android 自动恢复到 B 槽。

| 后续临时镜像 | 稳定返回地址 | IOStorageFamily 调用的未映射接口 |
| --- | --- | --- |
| `c8b41bd5ae` | `0xfffffff009be3284` | `IOBufferMemoryDescriptor::withCapacity` |
| `3fd5d0fa6d` | `0xfffffff009be4d8c` | `IOService::isInactive` |
| `61b7c916ba` | `0xfffffff009bda8a4` | `IOPerfControlClient::copyWorkContext` |
| `adbd70322d` | `0xfffffff009be033c` | `clock_get_uptime` |
| `dde8c3b852` | `0xfffffff009bdc314` | `io_rate_update` |

各 12 帧，均回到 Android B 槽。`61b7c916ba` 在稳定画面前拍到了 `_IOFindBSDRoot` 调用前的标记。`bash scripts/build-peridot-media.sh` 可在配置好的 WSL 中重新生成媒体探针、核对四个锁接口和 94 个虚方法，不会连接设备。媒体探针没有指定根卷，CPU1 定时复位，不能持久刷写。

每次重新链接后，使用 `python scripts/peridot-media-sites.py out/current-native.macho out/artifacts/driver-fileset/kernel/peridot-ios27-kernel.macho` 生成该版地址表（需要 Capstone）。按内核 SHA-256 配对，旧地址不能用于新镜像。仅当固件输入没有变化时，可把已测试 FD 的 SHA-256 小写值传给 `PERIDOT_REUSE_FD_SHA256` 复用它。

### 2026-12-19 复测与批量链接

恢复 Android 后，双卷探针 `4443cfab5a` 和 `a689c16ba2` 各有 14 帧 `PERIDOT_APFS_PAIR_OK`。媒体探针 `03ea2535d4` 复测取得 12 帧一致地址。黑屏未复现，原因仍未确定。双卷准备和异步发布已执行，尚未确认两个 IOMedia UUID 都出现或已挂载根卷。

| 临时镜像 SHA-256 前缀 | 桩目标总数 | APFS 或 IOStorageFamily 使用 | 多帧一致的返回地址 | 调用目标 |
| --- | ---: | ---: | --- | --- |
| `03ea2535d4` | 455 | 194 | `0xfffffff009fe83fc` | `_uuid_clear` |
| `f117b2eea6` | 422 | 162 | `0xfffffff009fe75f8` | 设置 Physical Block Size 的字典方法 |
| `28f81dd94e` | 415 | 155 | `0xfffffff00a0af85c` | `_microuptime` |
| `31109520f7` | 407 | 147 | `0xfffffff00a0a9798` | `__get_commpage_priv_address`，APFS 选择 CRC32C 实现 |
| `5498ae318b` | 391 | 132 | `0xfffffff00a0aa918` | `_fs_buffer_cache_gc_register`，APFS 注册缓冲区回收回调 |
| `43b837d024` | 375 | 116 | `0xfffffff00a0af510` | `_zfree`，13 帧一致，约 67 秒后回到 Android B 槽 |
| `b0a845fb66` | 361 | 102 | `0xfffffff00aadc62c` | `PERIDOT_MEDIA_BOTH_UUID_READY`，两个签名 UUID 和父设备遍历均完成 |

`5498ae318b` 由 fastboot 临时启动，约 67 秒后回到 Android B 槽。全局 Block 数据绑定在原版 91 处和原生 86 处核对了 isa、标志和布局。回调注册、注销及分页接口的中间版本 `468bdfb542` 仅做离线链接，未发送给手机。

`b0a845fb66` 是首次通过双卷发布条件的真机测试。发布线程报告两个 signed volume UUID 已在相应 NativeUfs 窗口的 I/O Registry 父链中出现，两个窗口的服务均已启动。它仍是 `fastboot boot` 临时镜像，约 67 秒后回到 Android B 槽，尚未进入 BSD 根挂载或 SpringBoard。

使用 `python scripts/peridot-storage-report.py --return-pc 0xfffffff00a0aa918` 查看该调用者内当前仍为桩的直接导入。这里按返回地址减 4 定位 BL，再将同一函数内的 B 和 BL 经 `__auth_stubs` 和 fixup 解析。报告中的 `references` 是链接器记录的引用数，`storage_branch_count` 是扫描到的静态分支数，均不能代表运行频率。报告为空也不能排除虚表、间接调用或下层函数的缺失接口。`python tests/peridot/check_storage_sites.py` 验证五个已知分支和调用者边界。

在仓库根目录运行 `python scripts/peridot-storage-report.py`，加 `--all-clients` 可列出全部模块。按目标地址去重。顺序提示只用于查找，两侧函数数量相同仍可能错配。短函数比对仅去除开头的 BTI c，最多比较 512 字节。相同机器码也可能访问不同结构体。核对调用者、参数、字段与 XNU 源码后再批量固定，运行 `bash scripts/build-peridot-media.sh` 检查绑定和虚表。该命令不访问手机。

加入 `--adjacent` 可合并同一驱动内一层直接调用者和被调用者。以 `--return-pc 0xfffffff00a0af510 --adjacent` 为例，函数内两个分支指向 `_zfree`，上层调用者还使用 `_task_update_physical_writes`。这两项与 cnode、锁及 VFS 接口一起处理，中间镜像 `725ae9c7a0` 未发送给手机。

例如 `0xfffffff00a71bfdc` 的顺序提示为 `_tsleep1`，实际将 `w1=0`、`w2=0` 传给 `_thread_wakeup_prim`。下一函数 `0xfffffff00a71bfec` 将 `w1` 改为 1。根据 `sched_prim.h` 和 `kern_synch.c`，两者分别对应 `_wakeup` 和 `_wakeup_one`。链接测试同时核对两个调用的选择参数。

### 2026-12-19 黑屏记录

`03ea2535d4` 链接 `io_rate_update` 并将探针 12 的媒体报告轮询上限从 20 秒调至 6 秒，未改变发布线程的 UUID 等待条件。内核 `4b15746165e4` 仍有 455 个桩目标，`loadable=false`。Fastboot 返回 OKAY，首帧可见 FASTBOOT，之后未得到稳定棋盘格，120 秒内未恢复 ADB。CPU1 计时器在 XNU 入口才启动，无法确认本轮是否执行到该处。不要从黑屏推断驱动调用成功，不要连续重试该镜像。恢复 Android 后先核对 B 槽、启动原因及独立分区状态，再用已知能复位的入口探针隔离引导阶段。

## 早期构建记录

- XNU RELEASE arm64e 内核已编译，fileset 候选、80 MiB payload 和 Android v0 fastboot 启动镜像均已生成。
- `tests/peridot/check_board.py` 验证了设备树、八个 CPU affinity、CPU cluster 类型、SM8635 UFS compatible、IPSW 组件哈希和 initrd 地址往返。
- 实际打包的 ADT 包含 D17AP、chip-id `0x8110` 和仅用于本地打包测试的 seed。payload 没有 UFS 根挂载策略或 trust cache。
- `kern_credential.o` 的生成反汇编包含 `PACDA` 和 `AUTDA`。这是 Linux 使用 arm64e 交叉工具链的结果，尚未由 Apple Clang 或真机验证。

**这个镜像目前不能用于真机启动或刷写。** `kernel.json` 标记 `mapping_complete=false`、`loadable=false`，28 个 kext 仍有未映射函数，29 个模块有回退桩。镜像往返和文件哈希检查只验证封装结构。尚未验证内核启动、显示、触控、UFS、根卷或 iOS 用户态。

已用 D17AP 的 OS 和 SystemOS 卷标识及摘要替换 iPad 占位值。开发用签名策略已在主机验证两个卷的全部 4096 字节块。独立内核和带驱动的内核集合均已重新链接。真实设备上的挂载、信任链和用户态仍待验证。

带驱动的实验构建使用 88 MiB 载荷。`driver-fileset/bootimg/peridot-ios27-diagnostics.img` 为 94,539,776 字节，SHA-256 为 `7a0b31b3eb91fba4c5f041beedeb8d6c67cc772eca43c5b7d5747c7907a157f0`。此版本只做主机分析。`kernel/peridot-ios27-kernel.unresolved.csv` 将 650 个未映射引用归并到 133 个不同目标，另列 920 个指向诊断桩的不同目标。Image4、AppleImage4 和 AMFI 合计依赖其中 18 个未映射目标与 163 个桩目标。三者必须在进入信任缓存初始化前提供真实实现。

在仓库根目录运行 `python scripts/build-peridot-root.py` 可用本地 `out/ipsw/24A446` 解密卷和 `out/d17-policies` 完整清单打包离线镜像。测试机 sda31 的逻辑块为 4096 字节，起止 LBA 为 2437120 和 61949946。不要将这一布局套用在其他手机上。`out/artifacts/host-only/userdata/userdata-root.img` 仅供主机分析，写入 userdata 会破坏 Android 数据分区。

### 临时启动观察

`inputs validated; exiting boot services` 是 DarwinBoot 交接前的提示。菜单留在帧缓冲区时，末行无法代表内核进度。原 ADT 只包含 `phandle`，而 XNU 的 `AddPHandle` 通过 `AAPL,phandle` 登记中断控制器。现在保留两个属性，测试检查 UFS 的 `interrupt-parent` 能解析到同一个控制器。

| 临时启动检查点 | 主机耗时减 Android uptime | 观察 |
| --- | ---: | --- |
| 副核 18 秒自测，主核备用 35 秒 | 35.37 秒 | 副核复位基线 |
| 修复前 `IODeviceTreeAlloc` 返回 | 35.35 秒 | 超时复位 |
| 修复后 `InitIOKit` 返回 | 20.68 秒 | 与主核延时 3 秒一致 |
| 修复后 `PE_init_iokit` 返回 | 20.64 秒 | 与主核延时 3 秒一致 |
| `vm_commpage_init` 返回 | 20.71 秒 | 重编 D17AP 策略，带原始信任缓存 |
| `trust_cache_runtime_init` 返回 | 35.34 秒 | 超时复位 |
| `trust_cache_runtime_init` 的第一处 panic 调用前 | 17.75 秒 | 与立即复位一致 |

最后一项针对 SHA-256 为 `cdfd9db548cc563c0c3c0955f74c4013e784ff8246fdc20f6498df956ef26d6c` 的独立内核。反汇编的 `0xfffffff0078cba38` 对应 `bsd/kern/kern_trustcache.c` 第 592 行的 `image4 interface not available`。计时是间接证据。检查点只会重启，不会跳过错误继续执行。独立内核没有预链接 Image4 和 AMFI 扩展。两份 IPSW 缓存不能代替扩展注册的接口。

在已准备的 WSL 环境运行 `bash scripts/build-peridot-wsl.sh` 保留独立内核。随后运行 `unshare -Ur -m ~/.cache/peridot27/ns python3 scripts/build-peridot-entry.py --timer --cpu-init 3 --checkpoint vm_commpage_init --ipsw-trust`。`--timer` 使用测试机 PSCI CPU_ON 启动 MPIDR 为 `0x100` 的副核，主核等待帧缓冲区应答再进入 XNU。仅供早期单核测试，无法保证在固件或整机停滞时复位。测试时让菜单自动倒计时。

`PERIDOT_DRIVER_FILESET=1 bash scripts/build-peridot-wsl.sh` 单独尝试使用带板级驱动的 DEVELOPMENT 内核作为预链接目标，RELEASE 内核只提供匹配参考。目标需要 `LC_DYLD_CHAINED_FIXUPS` 和 `LC_SEGMENT_SPLIT_INFO`，不能直接作为独立入口测试镜像。输出在 `out/artifacts/driver-fileset`，须检查该目录自己的预链接报告。不要刷写诊断产物。

## 产物

所有生成文件位于被 Git 忽略的 `out/artifacts/`。

| 文件 | 内容 |
| --- | --- |
| `out/artifacts/kernel/peridot-ios27-kernel.macho` | arm64e MH_FILESET 候选内核 |
| `out/artifacts/kernel/peridot-ios27-kernel.json` | 映射完整性和可加载状态报告 |
| `out/artifacts/kernel/peridot-ios27-kernel.map.json` | 原始 kernelcache 到本地内核的配对结果 |
| `out/artifacts/reference/release-reference.macho` | 带符号的 RELEASE 比较内核 |
| `out/artifacts/payload/peridot-ios27-payload.img` | 80 MiB FAT 诊断 payload |
| `out/artifacts/firmware-only/SILICIUM_UEFI.fd` | 已编译的 peridot UEFI 固件卷 |
| `out/artifacts/bootimg/peridot-ios27-diagnostics.img` | BootShim、UEFI、DTB 和诊断 payload 的 Android v0 镜像 |
| `out/artifacts/bootimg/boot.json` | 启动镜像头字段和 SHA-256 摘要 |

启动镜像大小为 86,151,168 字节。镜像标记 `hardware_tested=false`。payload 默认用 `50455249444f5427` 作为临时测试 seed，它不是手机身份值。

## WSL 构建

构建使用 WSL2 Linux、隔离在 `$HOME/.cache/peridot27` 的预备环境，以及 Linux 原生文件系统中的源码快照。需要已准备好的 `ns`、LLVM 18 主机依赖、UniXNU 专用 LLVM/ld64 工具链、Mu-Silicium 固件源码、依赖 feeds 和 `out/ipsw/24A446` 输入。构建入口会将当前仓库的板级文件、脚本、补丁和匹配器同步到快照，再执行 kernel、payload 和 bootimg 步骤。

```sh
bash scripts/build-peridot-wsl.sh
```

工具链来自 UniXNU Linux toolchain release `tc-24.04-b6dbb345d9f6236d`，下载包 SHA-256 为 `264133cfdc07dae3edb7c429e2750e560f516858a61d9ec8ee4d1d652985fd04`。构建仍然依赖 Apple/XNU 专用二进制工具链，且 Linux 兼容层是实验性的。Docker Desktop 当前可用的 Linux 容器不提供 macOS 或 Xcode，因此这次没有 macOS 编译验证。

脚本把日志写入 `out/logs/`，镜像与内核写入 `out/artifacts/`。完整的真机 bring-up 需先解决 kernelcache 函数和数据映射，验证内核签名与 PAC 行为，再提供经过核验的 peridot root、信任链和真实硬件启动日志。

另见 [独立的原生 XNU 入口测试](./peridot-entry.md)。该镜像只用于临时启动验证，执行到 MMU 启用后请求复位。

## 2026-12-18 首次真机记录

Redmi Turbo 3（24069RA21C），Android 17 OS4.0.3.0.XNPCNXM，B 槽。Fastboot 确认 peridot、已解锁、非 userspace，最大下载量 805306368 字节。测试前已在主机单独保存并校验两个槽位的 boot、init_boot、vendor_boot、dtbo、vbmeta、vbmeta_system、recovery。不要将设备备份提交到版本库。

- 临时启动镜像 SHA-256 为 `13a318f272e34ec4459167eab711125371d6f247fcb9af1656f40775c72b6cf4`。只执行一次 `fastboot boot`，发送及启动请求均返回 OKAY。
- 实机照片可见 UniXNU 菜单及绿、蓝、紫红三条色带，确认已进入原生 XNU，执行到写入 SCTLR_EL1 前。屏幕保留菜单背景。
- 从主机测试脚本开始计时，约 44 秒后 ADB 可见，约 60 秒时 `sys.boot_completed=1` 且槽位仍为 B。随后 ADB 离线，Windows 仍显示 Redmi Turbo 3 文件传输设备。
- 仅凭照片与 USB 时间线无法排除其他复位原因。尚未独立确认 MMU 后的定时复位或 arm_init。该结果仅适用于本次原生入口探针，不适用于 fileset 镜像。

## 2026-12-18 原生 XNU 的 arm_init 对照测试

在已准备的 WSL 环境中运行 `unshare -Ur -m ~/.cache/peridot27/ns python3 scripts/build-peridot-entry.py --cpu-init 3`，再将参数改为 `16`。输出分别在 `out/artifacts/cpu-init-3s/` 和 `out/artifacts/cpu-init-16s/`，只供临时启动。原入口镜像保持独立。

两版从 FAT 回读的 DEVELOPMENT 内核均在 `_arm_init` 的 `0xfffffff007c3f8f8` 跳转到 `0xfffffff007547620`，调用 `_cpu_data_init`（`0xfffffff00753786c`），返回后计时，并请求 PSCI 复位。对应计数为 57,600,000 和 307,200,000。沿用原有三条色带，没有增加 MMU 后绘制。

| 延时 | ADB 首次响应 | Android 启动完成 | 当时 Android uptime | 主机耗时减 uptime |
| --- | --- | --- | --- | --- |
| 3 s | 38.97 s | 53.84 s | 30.19 s | 23.65 s |
| 16 s | 52.62 s | 66.54 s | 29.80 s | 36.74 s |

主机从 Fastboot 检查前计时，差值还包含下载、固件、菜单和重启开销。两轮相差 13.09 秒，强烈支持两次均已通过 MMU 开启并执行到 `_cpu_data_init` 返回。此为间接计时证据，每版各一次，尚未验证后续 `_PE_init_platform`、多核启动或 iOS 用户态。两次均返回 B 槽 Android，ADB 可用，测试后复核 14 个启动相关分区 SHA-256 均与备份一致。原始日志在本地 `out/logs/cpu-3s.log` 和 `out/logs/cpu-16s.log`。

## 2026-12-19 安全扩展和页表诊断

D17AP 24A446 的符号记录保存在 `kits/XnuPrelink/fixtures/fileset-d17ap-24A446-symbols.json`。本轮新增 25 条记录，每项绑定原始代码散列。相同原生地址可能有多个名称，例如 `_IORWLockRead` 和 `_lck_rw_lock_shared`。

| 真机观测 | 对照结果 |
| --- | --- |
| `0xfffffff008c1a438` → `0xfffffff008c18418` | AppleImage4 从随机数及释放回调走到 mutex gate |
| `0xfffffff009f63664` → `0xfffffff009f6379c` → `0xfffffff009f897e4` | Sandbox 从互斥锁初始化走到字符串启动参数和内核映射页掩码查询 |
| `0xfffffff00aaf4340` | `_panic_with_thread_kernel_state` 中的返回地址，需要另取保存的 PC |
| `0xfffffff00a1eafd4` | 15 帧一致。共享读锁被自动匹配成 `_lck_rw_lock_exclusive_b`，触发 `!lock->lck_rw_can_sleep`。按读者计数操作修正为共享读锁 |
| `0xfffffff00a3f1d94` | 17 帧一致。`arm_vm_init.c:1107` 发现活动映射上的连续页提示发生变化。采用 `refer/muyu/board.27.toml` 的 `use_contiguous_hint=0` |

`unmappedPanic` 只供临时诊断。CPU1 负责 18 秒复位。发生异常时画面以 4 列 8 行展示低 32 位，每行 4 位，白为 1，左上为最高位。用 `python scripts/peridot_grid.py <单次采集目录>` 解读 `grid*.jpg`。至少 3 帧一致且占有效帧 80% 才给出地址。一般 panic 和未映射调用给出 LR，需检查前一条指令。线程状态异常给出保存的 PC，直接检查该指令。原生地址需按该镜像 `entry.json` 的 `native_exec_layout` 还原，再对照同一构建的带符号内核。保留的扩展代码使用原地址。

### 复位时间与 IOKit

同一内核 `773b0143b76cb43278e743ae2419415d36ec294025100ad17f777c7b97e9fcb3` 使用 `use_contiguous_hint=0 cpus=1`。以下时间为从发送镜像开始到 Android 返回的耗时减去 Android uptime，包含下载和固件开销。

| 检查点 | 时间 | 观测 |
| --- | --- | --- |
| `machine_lockdown` 返回后 | 22.96 秒 | 与主核 3 秒复位一致 |
| `IOKitBSDInit` 返回后 | 37.65 秒 | 与副核 18 秒超时一致，未证实到达 |
| 异常捕获 | 37.70 秒 | 18 帧为 `0xfffffff00a933d3c`，对应原生 `IOService::_Dispatch` 的 `0xfffffff007a7fd3c` |

`IOService::setPlatform` 创建系统状态通知服务。旧构建的 `StateNotificationItemCreate_Impl` 使用 `0xa2a5` 签名，处理函数类型使用 `0xbcad` 认证。Linux 构建改为有明确类型的无捕获 lambda，保留 IIG 的 `Invoke` 消息校验。`IOFindBSDRoot` 探针在调用前立即复位，只验证抵达根设备查找入口，不能证明已读取或挂载系统卷。

### AppleARMPlatform 与 CoreAnalytics

以下均为临时启动，使用同一份带符号原生内核 `779ea5ac3daec8f48fe1f73b16d66cce88313cec276683f6c585fd394046866a`。网格地址是诊断线索，未证明根卷挂载或用户空间启动。

| 镜像 SHA-256 前缀 | 一致帧 | 地址 | 对照结果 |
| --- | --- | --- | --- |
| `6e61c65ded` | 18 | `0xfffffff0094997bc` | CoreAnalyticsFamily 调用 IOWorkLoop::workLoop 后的返回地址 |
| `ee449f4451` | 17 | `0xfffffff0082e2b04` | AppleARMPlatform 调用 IOCPU 基类构造函数后的返回地址 |
| `0e6e98a26b` | 18 | `0xfffffff00a94e1f0` | IORegistryEntry::init 中虚调用的返回地址，槽位 `0x108` 加上表头 `0x10`，签名 `0x82eb`，对应 IOCPU::getProperty |

在仓库根目录用同一构建的未剥离内核和映射表复核已绑定的虚函数。

```sh
python tests/peridot/check_virtual_methods.py out/ipsw/24A446/kernelcache.decompressed out/current-native.macho out/artifacts/driver-fileset/kernel/peridot-ios27-kernel.map.json
```

### SM8635 CPU 注册与 BSD 进度

- 参考 muyu 的 `board.27.toml` 和 `IPADOS27-MIGRATION.md` 第 6.31 至 6.37 节。限时 fileset 负载使用 `native_cpu_owner`，把唯一的 AppleARMCPU 匹配值由 `cpu` 改为 `xpu`。`ArmCpu` 由内核内置的 IOKit personality 匹配启动核。原始 fileset 保持不变。
- `f2119534f0` 在 `ArmCpu::start` 调用 `drainPending()` 返回后复位，耗时 22.94 秒。`3fad4a4d69` 在 `bsd_init` 中 `kauth_init` 返回后复位，耗时 22.98 秒。均采用单核启动参数。
- `unmappedPanic` 增加 `--progress-grid` 后，每个被追踪的调用前显示其返回地址。原始调用仍执行。异常覆盖进度显示。具体标记保存在该轮 `entry.json` 的 `progress_sites`。摄像头采集使用最后连续至少三张可解码的同值画面。单个标记不能证明该调用已返回。
- `b7de7f93ca` 最后 16 帧指向 `IOKitInitializeTime`。限时 fileset 将等待 IORTC 的上限由 30 秒改为 1 秒，仍调用 `clock_initialize_calendar()`。`4833bf156b` 随后触发 `ml_unsafe_kernel_text` 初始化断言。SM8635 没有 Apple CTRR，故按实际情况在 ADT `/chosen` 写入 32 位零值。`da277bfb14` 此后 14 帧一致指向 AppleFSCompressionTypeZlib 的 `register_decmpfs_decompressor` 调用。

### 根设备查找与 UFS 探针

`d731327b15` 的进度网格在 `0xfffffff00a6f5940` 保持 14 帧。独立镜像 `76c391c1b8` 在 `bsd_init` 调用 `IOFindBSDRoot` 之前复位，耗时 21.07 秒。两次均未选定根卷。`bc6017c3de` 的寄存器探针在原生存储策略校验之后到达 `NativeUfs::inspect`。15 帧均解码为 `0x087c3d00`，表示控制器可读、已启用、HCI 4.0、HCS 低字节 0x0f。该数值是状态编码，不是 PC。

在 WSL 已配置环境中，基础进度探针可用以下命令生成。只在 `--progress-grid` 模式下附加可选参数 `--ufs-inspect`、`--ufs-layout` 或 `--ufs-windows`，三者互斥，输出位于独立目录。

```sh
unshare -Ur -m ~/.cache/peridot27/ns python3 scripts/build-peridot-entry.py \
  --fileset --timer --ipsw-trust --cpu-init 3 --checkpoint unmappedPanic --progress-grid
```

- `--ufs-inspect` 读取时钟和控制器状态，结果由 `scripts/peridot_grid.py` 解码。
- `--ufs-layout` 使用 `native-ufs-probe=10`，会临时接管请求队列并尝试读取 GPT 和 userdata 首块，不写磁盘。三种探针均使用编译时配对的 OS 和 SystemOS 签名头。探针在报告状态后由 CPU1 复位。
- 原始 `6a1ff68715` 在 SMMU 规划时停止，后续专用诊断 `a4668f23d1` 记录 15 帧 `0x086bd604`，该构建的错误字符串页内偏移 `0xbd6` 对应 `conflicting UFS stream mapping`。对照同机型 WaLymT 的 `drivers/ShengUfs`，按现存固件映射检查 SID 0x60。不要使用旧探针 9 复用固件请求队列内存。
- 这台手机在 Android 下报告 `userdata` 位于 `sda31`，逻辑块 4096 字节，LBA `0x253000..0x3b147fa`。磁盘尾部仅余 20480 字节，包含备份 GPT 区域。没有 `unixnu` 分区。不可使用参考机型的分区末尾或将主机镜像覆盖到 `userdata`。现有 Android 文件系统空间不能直接作为 XNU 的块设备。

### 分区变更前的独立根分区测试

1. `ad6f2e81de` 使用探针 10，连续 14 帧报告 `0x086ac100`。两端 LBA 匹配，清单状态 1 表示没有 SHNGROOT 标识，卷数为零。探针 10 只用于检查此机原始 Android 布局。
2. `--ufs-windows` 使用探针 11。`5244ed3705` 连续 14 帧报告 `0xfffffff00aad8a38`，对应 `NativeUfs.cpp` 的 `NATIVE_UFS root windows: %s` 错误分支。网格不包含具体错误字符串。独立读取的主、备 GPT 校验一致，只有 31 个已占用分区项，缺少 `unixnu`。两次临时启动均出现 fastboot 状态读取错误，实际执行由画面和重启记录核对。手机均回到 Android B 槽。
3. 构建生成的 `PeridotLayout.h` 复用上游 GPT 和清单解析器。探针 11 和正常根设备发布只查找 `unixnu`，缺失时不回退到 Android。`tests/peridot/root_partition.cpp` 依次读取原始主 GPT、离线模拟主 GPT、主机镜像首块。使用 `scripts/dual_sys/gpt.py` 在内存中模拟 24 GiB 分区，测试确认原布局拒绝、模拟布局识别 OS、SystemOS 及两份 vroot、损坏清单拒绝。真机分区未改变。
4. 本机 `/data` 为 dm-default-key 上的 F2FS。按[双系统分区文档](dual-system-partition.md)，实际缩容需要能解密 Data 的兼容 recovery 和支持缩容的内核。核心启动分区备份无法还原 F2FS。还需要与 `CONFIG_XNU_OWNER_DATA_VOLUME_UUID` 匹配的可写 APFS Data 种子。不要把主机镜像写到 Android userdata。
## 独立根卷和临时 Data 的真机记录

上述无 `unixnu` 的记录属于改分区前的阶段。目前这台测试机已存在单独的 `unixnu` 根卷，Android 解析到 `/dev/block/sda32`。此路径只适用于本机。测试使用只读 UFS 根卷和 RAM Data，`fastboot boot` 加载镜像，CPU1 在 18 秒后请求复位。更换镜像时以 `entry.json` 和现场捕获目录中的摘要为准。

Peridot 默认启用 UFS 根卷绑定审计，并要求 Apple 根卷认证失败时终止启动。
验证 24A446 根卷时，应确认原始签名的系统卷认证资料对应实际引导的 APFS 快照，并以 APFS 根哈希认证的运行时结果为准。

| 镜像摘要前缀 | 最后稳定网格 | 调用点 |
| --- | --- | --- |
| `52aaa72d3a` | `0xfffffff0088930dc`（6 帧） | AppleFSCompressionTypeZlib 调用 `VNOP_GETXATTR` |
| `e97bab4bb3` | `0xfffffff008ea8108`（7 帧） | AMFI 调用 `memchr` |
| `c39f1b01f0` | `0xfffffff008e8f948`（7 帧） | AMFI 调用带长度的信任缓存查询 |
| `0780ddcc9c` | `0xfffffff00a00bc50`（7 帧） | APFS 查询进程 VFS I/O 策略位 `0x8000` |

这四次均自动返回 Android B 槽。上述地址都是调用返回地址，前一条指令为 `bl`。这些位置说明执行经过了对应代码，不能据此认定签名验证已经成功或 `launchd` 已开始运行。

### 24A446 内核导入修正

`1584cb096a` 的真机画面连续 1,283 帧显示 `___lck_mtx_owned_panic`，回到 Android 后读出的 BootLog 与启动前一致。检查 D17AP 原始函数、原生符号和 fileset 的认证导入，确认了三处错绑。

| D17AP 函数地址 | 正确实现 | 可核对的行为 |
| --- | --- | --- |
| `0xfffffff00a206b38` | `IOLockUnlock` | 比较当前线程所有权并清零锁的 owner。旧映射调用 `IOLockTryLock`，会尝试取得锁。 |
| `0xfffffff00a749d98` | `vsnprintf` | 四参数格式化入口建立缓冲区上下文，调用 `__doprnt` 并写入字符串终止符。 |
| `0xfffffff00a8cf9a8` | `IOService::CoreAnalyticsSendEvent` | 发送 IIG 定义的 `0xedf64411b90d31ca` 消息。旧映射进入 Peridot 的 PMGR 板级初始化。 |

`tests/peridot/check_pmgr_abi.py` 校验三个 ApplePMGR 导入及其他保留扩展中的同源导入，逐项比较实际目标和原始认证字段。解锁错绑可以解释画面上的互斥锁异常，仍需用修正后的镜像复测确认。
