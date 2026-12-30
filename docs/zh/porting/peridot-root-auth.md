# peridot 的 iOS 27 根卷认证输入

> 下列文件名和摘要对应早期 D17AP 镜像。当前 V57AP 配置在[设备 board.toml](https://github.com/sypw233/UniXNU-peridot/blob/donor/v57ap/board.toml)的 `os_overrides."ios-27.0.1-24A446-v57ap"` 下。其 SystemVolume 输入为 `Firmware/043-70219-666.dmg.aea.root_hash`，208 字节 payload 的 SHA-256 为 `7e382d9ae6a4ceb4cf20826ec33e1a2ec3863ef30df2c7c9d25792de6cf2a2d4`。请按所选配置核对输入。

## 已确认的输入

`/chosen/system-volume-auth-blob` 使用官方 iOS 27.0.1 `24A446` IPSW 中 `SystemVolume` 对应的成员
`Firmware/043-69323-664.dmg.aea.root_hash`。该文件是 229 字节的 IM4P 容器，ADT 传递的是解包后的 208 字节 payload。

当前项目内的 payload 文件是

`out/ipsw/24A446/OS.root_hash.payload`

其 SHA-256 是

`aee231007968443effb4018000499430ecb1bba9a3f88cf7de6848ccbca5b148`

payload 头部为 `02 00 00 00 00 00 00 00 01 00 00 00 20 00 00 00`，长度必须保持 208 字节。

`SystemOS` 的对应输入来自 `Firmware/043-70208-711.dmg.aea.root_hash`，项目保存为 `SystemOS.root_hash.payload`。它不能替代 `system-volume-auth-blob`，两者绑定的卷不同。

## ADT 规则

`board.toml` 的 `[adt.chosen.bytes]` 只保存经过来源记录和 SHA-256 固定的 root-hash payload。payload 生成阶段会检查长度、Apple root-hash payload 头部和固定 SHA-256，检查失败时停止构建。

`[adt.chosen.manifest-properties.bytes]` 中的 `BNCH` 只补齐 AppleImage4 的结构性输入。它不表示设备 nonce，也不表示签名或个性化认证已经完成。

没有从官方 manifest、设备树或真机持久日志确认之前，不得注入 `root-snapshot-name`、`boot-nonce`、`apfs-preboot-uuid` 或静态 `boot-manifest-hash`。owner boot-manifest 路径负责在满足真实认证条件后发布它自己的结果。

## 认证边界

root-hash payload 进入 ADT 只证明输入来源和格式正确。它不能单独证明 sealed-system manifest 已经传递、个性化 IM4M 已经验证、OS 或 SystemOS 已经挂载，也不能作为进入桌面的证据。

真机结果必须以持久 `unixnu` BootLog 的可归属记录为主，并继续检查 OS 和 SystemOS 的卷发布、root authentication、`launchd`、`backboardd`、`SpringBoard` 以及持续桌面画面。
