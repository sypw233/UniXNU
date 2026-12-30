# peridot iOS 27.0.1 桌面推进路径

> 本文保留 2026-12-23 的桌面调试计划。后续的 D17AP 交互测试与 V57AP M0 基线分别见[设备记录](https://github.com/sypw233/UniXNU-peridot/blob/donor/v57ap/porting.toml)，这里的待办和路径对应当时的环境。

更新时间：2026-12-23

## 目标

当前唯一优先目标是让 peridot 通过临时 `fastboot boot` 启动到可操作的 iOS 27.0.1（24A446）桌面。

测试期间继续保留 Android B 槽、Android 核心分区和可恢复启动链。只允许临时启动，不执行 `fastboot flash`，不修改 `super`、`userdata`、`vbmeta`，不持久化测试镜像，也不绕过根卷认证或其他安全校验。

## 当前已知阻塞

最近一次有效真机启动的持久 BootLog 显示，SystemCryptex 和 RAM Data 已挂载，`launchd` 运行到 `init-exclavekit` 附近后约 101 秒以 `SIGABRT` 退出，`backboardd` 和 `SpringBoard` 没有启动。

下一轮构建还被 `native-4k-shared-region-slide.patch` 的编译错误阻塞。该补丁在调用 `lck_mtx_init` 时少传了参数，位置在补丁约第 342 行。必须先修复并完成完整内核构建。

## 执行顺序

1. 修复 `lck_mtx_init` 参数错误，重新运行内核构建，保存完整日志和补丁应用结果。
2. 检查 XNU `series`，只保留已经审查且属于当前启动路径的补丁。未验证的实验补丁不加入本轮镜像。
3. 恢复根卷认证失败时的强制停止行为，确认构建配置没有允许认证失败后继续启动的路径。
4. 构建完整临时镜像，并记录镜像哈希、构建配置和补丁列表。
5. 设备在 Android B 槽且 ADB 可用时，先保存持久 BootLog 基线。
6. 使用同一个 live Fastboot 会话 claim 标准接口，发送 `getvar:product`，必须收到精确的 `OKAYperidot`，再执行一次临时 `fastboot boot`。
7. 采集新的持久 BootLog 和摄像头帧，等待入口定义的恢复边界。只使用具有新基线、boot ID 和完整解析检查的日志作为主证据。
8. 根据新日志只处理当前阻塞的第一项，再构建和验证。每一轮只引入能解释当前日志的最小修改。

## 本轮暂存，暂不继续扩展

以下工作保留文件和分析结果，等系统至少推进到 `backboardd` 或 `SpringBoard` 后再处理：

- ARM64 SIMD `LDP/STP` 非对齐访问和用户态对齐异常模拟。
- QEMU ARM64 指令对齐行为对比。
- 用户页映射、外部 DRAM WC 属性和 GPU buffer 生命周期的深入分析。
- GPU addon 挂载、Metal addon 可见性和 launchd job 注入实验。
- 旧镜像 ADT、FAT16 和历史启动参数提取。
- 触摸、Wi-Fi、音频、电池、热管理等桌面之后的设备功能。

这些内容不能阻塞当前的编译、临时启动和 BootLog 闭环。

## 验收条件

只有同时满足以下条件，才能把本轮标记为推进成功：

- 新内核和镜像构建成功，构建日志没有未处理错误。
- Fastboot 会话通过标准接口 claim 和精确 `OKAYperidot` 探针。
- 设备通过临时 `fastboot boot` 启动，没有执行分区刷写。
- 新持久 BootLog 可归属到本轮启动，并显示 `launchd`、`backboardd`、`SpringBoard` 继续推进。
- 画面或日志能够证明进入可操作桌面。
- 根卷认证和其他安全校验仍按项目要求执行。

在满足这些条件之前，不得把“补丁已写入”“日志已采集”或“图形解码完成”称为进入桌面。
