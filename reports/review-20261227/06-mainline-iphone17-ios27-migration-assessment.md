# 06 — peridot 迁移到「上游主线 + iPhone 17 (V57AP) iOS 27.0.1」可行性与方案评估

- 评估日期：2026-12-28（UTC+8）
- 范围：只读审查主仓 `F:\other_project\UniXNU`、设备仓 `F:\other_project\UniXNU-peridot`、同芯片仓 `F:\other_project\UniXNU-sm8635-common`，以及本轮浅克隆到 `F:\other_project\_refs\` 的 fuxi/nuwa 参考仓；未运行构建、测试、真机、fastboot、adb。
- 承接：`00-综合审查报告.md`、`01-cpu-scheduling.md` ~ `05-upstream-comparison-solutions.md`。

## 0. 引用约定（仓库简称 → 实际路径 / commit）

| 简称 | 路径 | 说明 |
| --- | --- | --- |
| `UniXNU@68def62` | `F:\other_project\UniXNU` | peridot/ios27 当前 HEAD（2026-12-28 11:39），工作树 0 项未提交 |
| `upstream/main@fed8ee0` | 同上 `upstream/main` | 本地已 fetch 的最新上游（2026-12-27 21:16）；12-28 fetch 失败，见 §6 |
| `XnuPrelink@0ac4483` | `kits/XnuPrelink` 子模块（两侧 gitlink 同为 `0ac4483`） | 已内置 `fileset-24A446-v57ap-symbols.json` |
| `UniXNU-peridot@04847e0` | `F:\other_project\UniXNU-peridot` | 设备仓 `main`（2026-12-28 11:50），工作树干净 |
| `sm8635-common@54435c9` | `F:\other_project\UniXNU-sm8635-common` | 设备仓 feeds 的本地 sibling（2026-12-27 14:14） |
| `fuxi-mrioosts@6e24512` | `F:\other_project\_refs\fuxi-mrioosts`（Mrioosts/UniXNU-fuxi） | 2026-12-25，最完整的 V57AP 设备仓 |
| `fuxi-kerfand@5449614` | `F:\other_project\_refs\fuxi-kerfand`（Kerfand/UniXNU-fuxi） | 2026-12-27，最新的一份 V57AP 设备仓 |
| `fuxi-hanzi123-bilp@7ad2052` | `F:\other_project\_refs\fuxi-hanzi123-bilp`（hanzi123-bilp/unixnu-fuxi） | 2026-12-13，较早的 V57AP 设备仓 |
| `fuxi-mpcnature@9c81160` / `fuxi-ljhhkx529@0645bfd` / `fuxi-chipppppppps@33d132c` | `_refs` 同目录 | 均未切到 V57AP（分别用 `ipados-27.0.1-24A446` / `ipados-17.7.11-21H461`），仅作对照 |

## 1. 结论与推荐路径（先给结论）

### 1.1 一句话结论

- **可行，且主线化收益明确、成本低；V57AP 换 donor 可行但不是当前「卡顿/DPU/单核」问题的杠杆，建议作为第二步独立里程碑，而不是与主线化同时做。**
- **推荐路径：先主线化（保留 D17AP donor）+ 再换 donor（V57AP）**。两步各自可验证、可回滚，且第二步所需的大部分 V57AP profile/ABI 素材已在 fuxi 系 3 个活跃仓里可以对照复用。
- **不建议**：① 直接把 `peridot/ios27` merge 进 `upstream/main`；② 先换 V57AP donor 再主线化；③ 留在 `peridot/ios27` 长期不迁移（该分支已经与上游 10 个提交、5 个驱动子模块版本分叉）。

### 1.2 为什么推荐「先主线化、再换 donor」

1. **冲突面积实测很小**：`peridot/ios27` 相对 `upstream/main` 为 20 ahead / 10 behind，merge-base `4a9aab7`（12-25），整体 diff 为 **69 files, +6880 / −267**；把「本地 69 个改动文件」与「上游 10 个提交触达的 297 个文件」求交，**只有 4 个文件重叠**：`.gitmodules`、`drivers/ArmCpu`、`drivers/GopFramebuffer`、`profiles/arch/arm64e/patches/xnu/series`（见 §3.1）。其中 3 个是子模块指针，1 个是补丁序列文件，且两份改动落在不同 hunk，冲突几乎机械可解。
2. **主线已经吸收了 peridot 依赖的通用补丁**：PR #435（`4a9aab7`）已在 `upstream/main@fed8ee0` 内，上游化了 8 个通用 arm64e 补丁（`host-vm-stats-count-ratelimit`、`jetsam-thread-wake-guard`、`kqueue-wl-discover-only`、`memwired-booter-size-accounting`、`prelinked-corecrypto-start`、`rootvnode-union-refcount`、`shared-region-size`、`swapin-io-priority`）；PR #450（`e1a0c0b`）上游化了 `vm-apple-protect-decrypt-err.patch`、`csops-entitlements-teamid.patch` 并升级 7 个驱动子模块。留在旧分支等于持续丢掉这些收敛。
3. **上游驱动领先**：本地驱动子模块落后于 `upstream/main`（ArmCpu `3c8744f`、GopFramebuffer `526b52c`、Adreno740、NativeMetal 等，详见 05 报告）；05 报告已确认上游 ArmCpu 近期只新增了默认开关（#15/#16）与 runaway IRQ 保护，但仍是主线唯一的持续维护来源。先主线化才能用上这些修复，且主线化与是否换 donor 无关。
4. **换 donor 解决不了硬件根因**：SM8635 的 43-bit TTBR0、SGI 不到 GIC 的 IPI 方案、PMGR 无实现、DPU/UBWC4 直出、单核/CPU 拷贝帧缓冲卡顿，都属于 SoC/驱动问题（见 01–05 报告）。V57AP 只改变「用户态身份 + 若干 kext ABI 地址」，不会让 Adreno 735 的 GPU/DPU 更好用。
5. **但换 donor 有真实收益，且时机成熟**：V57AP 生态（`fuxi-mrioosts`、`fuxi-kerfand`、`fuxi-hanzi123-bilp` 三家）已跑通 iPhone 17（iPhone18,3 / 1206x2622@3x）用户态，profile、ABI fixture 提取方法、`IOUserClient2022` 规避、AMFI GOT 绑定、SpringBoard 文本修补等经验可以对照复用；而 V57AP 的 prelink 符号 fixture 甚至已经进了**上游** `kits/XnuPrelink`（`fileset-24A446-v57ap-symbols.json`，`XnuPrelink@0ac4483`）。

### 1.3 「是否值得做」的分层判断

| 问题 | 判断 | 依据 |
| --- | --- | --- |
| 先主线化（保留 D17AP）是否值得 | **值得，建议立即做** | 重叠仅 4 文件；可清掉 `.gitmodules` 的 `sypw233` 镜像分叉与未上游化的 20 个提交；22 个本地补丁里大半是 SM8635/43-bit/诊断，属于设备或 SoC，和 donor 无关 |
| 换 V57AP donor 是否值得 | **有条件值得（可作为 M2 里程碑）** | 收益：与 fuxi 生态同一 donor、iPhone 17 UI/全屏身份、可复用其 ABI fixture 与补丁经验；代价：6 类 ABI fixture 全部重提/重绑、D17AP 硬编码（`early_security_init`、PMGR 实例大小、slide=0 断言、VA base `0xfffffff0`）全部重做、V57AP 自身仍有 `IOUserClient2022`、AMFI GOT、SpringBoard 文本修补等新坑 |
| 换 D94AP（iPhone17,2）是否值得 | **不建议** | D94AP 只在 `nuwa-lifengfeng05-code` 一家保留，且主线文档自述其 USB fixture 与 D94AP profile kernelcache 不一致（donor mismatch），且它是 SM8550 的 iPhone17,2，不是「iPhone 17 标准版」 |
| 留在 `peridot/ios27` 不动 | **不建议** | 每过一天与 `upstream/main` 漂移加大；驱动子模块分叉已存在（`sypw233` 镜像 vs `UniXNU` 官方仓） |

## 2. 起点复核

### 2.1 两仓实际状态（与用户给定摘要有差异）

| 项 | 用户给定 | 本次实测（2026-12-28） |
| --- | --- | --- |
| UniXNU 分支/HEAD | peridot/ios27，10 项未提交 | peridot/ios27，**HEAD `68def62`**（12-28 11:39），**0 项未提交** |
| UniXNU-peridot | 40 项未提交 | `main`，**HEAD `04847e0`**（12-28 11:50），**0 项未提交** |
| 相对 upstream/main | 20 ahead / 10 behind，merge-base `4a9aab7` | 一致：20 ahead / 10 behind，merge-base `4a9aab7` |
| `git diff upstream/main...HEAD` | 69 files, +6880/−267 | 一致（69 files, +6880/−267） |
| upstream/main | — | `fed8ee0`（12-27 21:16）；**12-28 两次 `git fetch upstream origin` 均失败（Connection reset / 443 连不上），未能确认 12-28 是否有新提交** |

主仓在用户给定摘要之后新增了两笔 12-28 提交：`25e8917 docs(review): record 60Hz refresh and display bootarg alias build`、`9f85b39 chore(drivers): bump GopFramebuffer for display aliases and 60Hz refresh`（以及 `68def62 chore(submodules): point peridot-pinned forks to sypw233 mirrors`）。这些提交让 `drivers/GopFramebuffer` 的本地指针和 `.gitmodules` 与上游的差异进一步扩大，是 §3.1 冲突面里唯一需要人工决策的部分。

### 2.2 上游 10 个新提交（`4a9aab7..upstream/main`）

- `ccd2dc1` test(macos): skip arm64 host-execution tests on non-arm64 hosts
- `ef97191` docs(readme): add Discord community badge
- `191a210` fix(ci): raise Node heap limit for sync-devices build
- `1938361` docs: refresh device records
- `e1a0c0b` feat(xnu-12377,drivers,ipsw): upstream generic patches, 128-job IPSW support, and driver submodule bumps (#450)
- `988d8af` fix(submodules): point drivers/NativeIOA2Audio to UniXNU/NativeIOA2Audio.git (#451)
- `1fdfbc5` docs: refresh device records
- `afbbc2c` chore(submodules): bump Adreno740, GopFramebuffer, and NativeMetal
- `e839161` Merge pull request #457 from zus12873/chore/bump-adreno-gop-nativemetal-p1p5
- `fed8ee0` docs: replace homepage migration banner with official project notice

其中 `e1a0c0b`（#450）向 `profiles/arch/arm64e/patches/xnu/series` 末尾追加了 `vm-apple-protect-decrypt-err.patch` 与 `csops-entitlements-teamid.patch`（`upstream/main@fed8ee0`），这是主线化时必须处理的一条逻辑冲突：`peridot/ios27` 的 `profiles/os/ios-27.0.1-24A446/patches/xnu/series:12` 已经通过 `ipados-27.0.1-24A446/patches/xnu-12377/vm-apple-protect-decrypt-err.patch` 引入同一补丁（见 §3.1）。

### 2.3 上游 `profiles/os` 现状：没有 iOS 27 profile

`upstream/main@fed8ee0` 的 `profiles/os` 只有 `ipados-17.7.11-21H461`、`ipados-26.5.2-23F84`、`ipados-27.0.1-24A446`、`macos-27.3-26C5035r`；**没有 `ios-27.0.1-24A446` 或 `ios-27.0.1-24A446-v57ap`**。iOS 27 profile 目前只存在于：
- `peridot/ios27` 分支自带的 `profiles/os/ios-27.0.1-24A446`（D17AP，由本地提交 `c4fa069` 引入）；
- 各 fuxi 设备仓的 `os-profiles/ios-27.0.1-24A446-v57ap/`（设备仓持有，CI 通过符号链接 `UniXNU/profiles/os/ios-27.0.1-24A446-v57ap → ../../../UniXNU-fuxi/os-profiles/...` 挂入，见 `docs/zh/devices/fuxi-mrioosts.md:56`）。

因此「主线 + iPhone 17 iOS 27」在现状下包含两个必须自己补的缺口：**iOS 27 profile 目录（D17AP 或 V57AP）不在上游**；**V57AP 的 ABI fixture 与 fuxi 脚本也不在主线仓**。

### 2.4 V57AP 的 prelink 符号 fixture 已在上游

- `upstream/main@fed8ee0` 与 `UniXNU@68def62` 的 `kits/XnuPrelink` gitlink 都是 `0ac4483`；该版本在 `kits/XnuPrelink/fixtures/` 下已带 `fileset-24A446-v57ap-symbols.json`（170850 B，`fileset-24A446-symbols.json` 为 92788 B，`fileset-23F84-symbols.json`、`fileset-26C5035r-symbols.json` 也在）。
- 该 fixture 顶部字段：`kernel_uuid = a5a62616-fa9c-337e-9c97-41bb2d427c63`，`reference_kernelcache_sha256 = 38e6d9fa5f789b8228f4617ef4c6d2a3fd8ab564abdc9b62920f1db53fc1780a`（即主线 `ipados-27.0.1-24A446` 的 iPad17,3 kernelcache），包含 `functions[162]`、`data[69]`、`sites[1]`；其中多条记录标注 `review_run: fuxi-v57ap-*`（`kits/XnuPrelink@0ac4483 — fixtures/fileset-24A446-v57ap-symbols.json:1916-1989`）。
- 主线 `emit_prelink.py` 已支持 `--early-security-init`、`--fileset-reference`、`--fileset-map`、`--allow-missing`、`--page-size`（`XnuPrelink@0ac4483 — emit_prelink.py:311-322`），**但不支持** fuxi profile 里的 `reviewed_fixture` / `reviewed_fixture_check` / `build_release_reference_lto` 字段（见 §3.2 风险）。

### 2.5 参考仓克隆结果

| 目录 | 仓库 | HEAD | 状态 |
| --- | --- | --- | --- |
| `_refs/fuxi-mrioosts` | https://github.com/Mrioosts/UniXNU-fuxi | `6e24512`（12-25） | 克隆成功 |
| `_refs/fuxi-kerfand` | https://github.com/Kerfand/UniXNU-fuxi | `5449614`（12-27） | 克隆成功 |
| `_refs/fuxi-hanzi123-bilp` | https://github.com/hanzi123-bilp/unixnu-fuxi | `7ad2052`（12-13） | 克隆成功 |
| `_refs/fuxi-mpcnature` | https://github.com/mpcnature/unixnu-fuxi | `9c81160`（12-11） | 克隆成功；用 `ipados-27.0.1-24A446`，非 V57AP |
| `_refs/fuxi-ljhhkx529` | https://github.com/ljhhkx529/unixnu-fuxi | `0645bfd`（11-26） | 克隆成功；用 `ipados-17.7.11-21H461` |
| `_refs/fuxi-chipppppppps` | https://github.com/chipppppppps/unixnu-fuxi | `33d132c`（11-08） | 克隆成功；用 `ipados-17.7.11-21H461` |
| `_refs/nuwa-lifengfeng05` | https://github.com/lifengfeng05-code/UniXNU-nuwa | — | **克隆失败：`repository not found`（404）**；D94AP 证据只能引用主线文档 `docs/zh/devices/nuwa-lifengfeng05-code.md` |

## 3. 「主线 iPhone 17 iOS 27」口径确认

### 3.1 三种 donor 对照（V57AP 为主口径，D94AP 为对照）

| 字段 | D17AP（现 peridot profile） | **V57AP（推荐口径）** | D94AP（nuwa 对照） |
| --- | --- | --- | --- |
| 设备 | iPhone14,5（iPhone 13） | **iPhone18,3（iPhone 17，USB 名 V57AP）** | iPhone17,2（iPhone 17 Pro？按文档写法） |
| device_class | `d17ap` | **`v57ap`** | `d94ap` |
| chip_id / board_id | 33040 / 10 | **33104 / 8** | 未在已克隆仓中独立核实（仅主线文档转述） |
| IPSW | `iPhone14,5_27.0.1_24A446_Restore.ipsw`（`90c4b7bf-…`） | **`iPhone18,3_27.0.1_24A446_Restore.ipsw`（`052dd27b-a831-4746-b00a-2e6a7f5a5586`）** | 同 24A446 共享 IPSW 家族，profile 由 `unixnu-patches/0001-ios-27.0.1-24A446-iphone17-2.patch` 引入 |
| kernelcache sha | `d99b7719ad4b367db264a7682806aecaf6e0621c6761d07325a58337319d4238` | **`349c4692a6a85df0d396681f28d2d48dc04b95c6d60df0f94d84501e3d0c57e3`** | `fa07057b…` |
| slide | `-0x1000000` | **`-0x1000000`** | `0x0`（nuwa 文档） |
| 页面/VA 基址特征 | 4 KiB page，VA 前缀 `0xfffffff0…`（slide 0 采集） | 4 KiB page，VA 前缀 `0xfffffe00…`，`collection_slide = 0x1f000000000` | 未核实 |
| 主线文档自述问题 | — | — | USB fixture 声明 kernelcache `38e6d9fa…`，与 D94AP profile `fa07057b…` 不一致（donor mismatch，`docs/zh/devices/nuwa-lifengfeng05-code.md:63`） |
| 证据行号 | `UniXNU@68def62 — profiles/os/ios-27.0.1-24A446/profile.toml:17-24,37-38` | `fuxi-mrioosts@6e24512 — os-profiles/ios-27.0.1-24A446-v57ap/profile.toml:14-21,38-39`；`fuxi-kerfand@5449614 — 同文件:14-21,35-36` | `docs/zh/devices/nuwa-lifengfeng05-code.md:63-70,386-409` |

**结论：」主线 iPhone 17 iOS 27」= V57AP（iPhone18,3）**；设备侧使用 `os_profile = "ios-27.0.1-24A446-v57ap"`（`fuxi-mrioosts@6e24512 — board.toml:8`、`fuxi-kerfand@5449614 — board.toml:8`、`fuxi-hanzi123-bilp@7ad2052 — board.toml:8`）。D94AP 仅有一家、且被文档记录 donor mismatch，不作为迁移目标。

### 3.2 V57AP profile 在三个 fuxi 设备仓中的形态并不统一（迁移时必须先冻结一份）

| 字段 | `fuxi-mrioosts@6e24512`（12-25） | `fuxi-kerfand@5449614`（12-27） | `fuxi-hanzi123-bilp@7ad2052`（12-13） |
| --- | --- | --- | --- |
| prelink `extra_args` | `["--allow-missing"]`，另有 `build_release_reference_lto = true`（`:31-32`） | `["--fileset-reference", "build/xnu/fileset-reference/mach.release.bcm2837.unstripped.noctf", "--allow-missing"]`（`:31`） | `["--allow-missing"]` + `build_release_reference_lto`（`:31`） |
| `reviewed_fixture` | `.github/fuxi/fileset-fuxi-24A446-symbols.json`（`:35`） | 无 | 同 mrioosts（`:35`） |
| `regression_policy` | `scripts/policies/ios-27.0.1-24A446-v57ap/prelink-regression.json`（`:33`） | 同（`:32`） | 无 |
| `roots` | 32 项，止于 `com.apple.iokit.IOHIDFamily`（`:40`） | 46 项，含 USB 系 kext 与 4 个 `!` 排除根（`:37`） | 32 项（`:40`） |
| `artwork-device-subtype` | **2622**（`:71`，1206x2622@3x） | **2436**（`:68`，仍有 Classic Mode letterbox 意图） | 未在 profile 内，board 另设 |
| `early_security_init` | **无** | **无** | 无 |
| ADT 额外属性 | `acoustic-id=8023`、haptics、camera（`:77-102`） | 有 | 有部分 |

**对 peridot 的含义**：
1. `build_release_reference_lto` / `reviewed_fixture` / `reviewed_fixture_check` 这 3 个键**主线 `scripts/unixnu/kernel.py` 不读取**（只读 `spec['extra_args']`、`spec['regression_policy']`，`UniXNU@68def62 — scripts/unixnu/kernel.py:487-528`；在 HEAD 与 upstream 全仓 grep 均 0 命中）。**如果直接照抄 mrioosts/hanzi 的 profile，V57AP 的 fileset 参考核不会被传入，`--fileset-reference` 缺失会导致 prelink 走不同的代码路径**。应照抄 **kerfand 的 `extra_args` 形状**，它与 peridot 现行 D17AP profile 完全同构（`UniXNU@68def62 — profiles/os/ios-27.0.1-24A446/profile.toml:44`）。
2. `regression_policy` 是主线支持的键（`kernel.py:517-528` 会校验 `kernelcache_sha256` 并跑 `check_prelink_regressions`）；若把 V57AP profile 放进主线仓，就必须同时新增 `scripts/policies/ios-27.0.1-24A446-v57ap/prelink-regression.json`（`scripts/policies/` 以 `device:` 前缀或树内相对路径解析，`kernel.py:517-524`），否则会报错。
3. 3 个仓对 `roots`、`extra_args`、`artwork-device-subtype` 的取舍各不相同 → **V57AP profile 不能「拿来即用」，必须按 peridot 的 4K 页/无 USB/无音频/无相机现状裁剪并冻结一份**（裁剪点见 §4.2、§4.4）。

## 4. 迁移影响面逐项对比

### 4.1 代码基线（peridot/ios27 ↔ upstream/main）

| 维度 | peridot 现状 | 主线/目标 | 需要改什么 / 风险 |
| --- | --- | --- | --- |
| 拓扑 | 20 ahead / 10 behind，merge-base `4a9aab7`（12-25）；分支内曾有一次 `a566132 Merge upstream/main` | `upstream/main@fed8ee0` | 推荐从 `upstream/main` 开新分支（如 `peridot/ios27-mainline`），按主题 cherry-pick/rebase，不直接 merge 整条旧分支（已含 4 个 `docs(review):` 提交与报告目录，噪音大） |
| 本地 20 提交构成 | 见 §3.1 之外清单：`c4fa069` iOS27 profile+共享补丁；`b8b26fd/6d60120/86ef21a` PAC 多核；`b95218b` pairing pin+sig log；`5b749c7` prelink RELEASE→DEV；`c83e1f7` AGXMetalG14 addon+wildcard sandbox；`d97693c` no-display-grid/ADT seed/boot;`9c280a2` GPU addon mount；`1b25ab9/8d9e769/e3dd433/25e8917` 文档；`10915db/956a008` 内核边界；`8d9e769` 等 | — | 文档/报告类可直接丢弃或延后；内核类按主题 cherry-pick |
| **文件交集** | `.gitmodules`、`drivers/ArmCpu`、`drivers/GopFramebuffer`、`profiles/arch/arm64e/patches/xnu/series`（仅 4 个；其余 65 个本地改动文件上游未触达） | 上游在同 4 文件上也改（`.gitmodules` 改 NativeIOA2Audio 源；ArmCpu→`3c8744f`；GopFramebuffer→`526b52c`；arch series 末尾+2 行） | ① `.gitmodules`：本地把 ArmCpu/GopFramebuffer/RamBlock 指向 `sypw233` 镜像，上游保留 `UniXNU` 官方仓 → 需要决策：主线化后统一回 `UniXNU` 官方源（推荐），或把镜像仓同步上游后保留；② `drivers/ArmCpu` 本地 `026a955`（sypw233）vs 上游 `3c8744f`；`drivers/GopFramebuffer` 本地 `02af01e`（12-28 bump）vs 上游 `526b52c` → **需先 diff 本地 fork 与上游是否包含彼此的提交**，如果 `sypw233` fork 只是旧基线+peridot 补丁，应把 peridot 补丁重基到 `3c8744f`/`526b52c` 之上；③ arch series：本地加 3 行 43-bit（`:23-25`，见下） |
| PR #435 / #450 与本地通用补丁 | 本地 `c4fa069`/`d97693c` 等带了一批通用补丁（`darwin26-*`、`window-memory-excluded-ranges`、`native-pac-*`、`peridot-*` 共 8 改 + 13 加，`patches/xnu-12377/`） | #435（`4a9aab7`）已上游化 8 个通用补丁；#450（`e1a0c0b`）上游化 `vm-apple-protect-decrypt-err` 与 `csops-entitlements-teamid` 并加入 arch series 末尾 | **逻辑重复风险**：`peridot/ios27` 的 `profiles/os/ios-27.0.1-24A446/patches/xnu/series:12` 仍引用 `ipados-27.0.1-24A446/patches/xnu-12377/vm-apple-protect-decrypt-err.patch`，而 rebase 后 arch series 已含同一补丁 → 会重复 apply，必须删掉 profile series 里这一行（或改用上游 patch 路径并确认无重复） |
| 43-bit 补丁位置 | 3 个 43-bit 补丁放在**共享** `profiles/arch/arm64e/patches/xnu/series:23-25`（`native-pac-user-43bit.patch`、`peridot-set-tcr-43bit.patch`、`native-pac-shared-region.patch`） | 补丁内容本身用 `#if defined(PERIDOT_USER_VA_43BIT)` 开关隔离（`patches/xnu-12377/peridot-set-tcr-43bit.patch:8,18`、`native-pac-user-43bit.patch:7`），但该 define 落在设备仓 `configs/peridot_defconfig` | 虽已编译期隔离，但放进 **arch 共享** 序列会把 SM8635 专属改动暴露给所有 arm64e profile；主线化时应下沉到 `sm8635-common@54435c9 — patches/xnu-12377/series`（目前只有 `sm8635-platform-power.patch`、`sm8635-smp-secondary.patch` 两条，`:1-2`） |
| `scripts/unixnu/*` 设备耦合 | 本地改了 7 个 unixnu 脚本（+~300 行）：`kernel.py:494-503` 硬编码 `/home/sypw/.cache/peridot27/...` 与 `/mnt/f/other_project/UniXNU-peridot/scripts/ensure-pairing-pin.py` 的 pairing pin 钩子；`payload.py:253-274` 的 `peridot_timer` 与 4 个 `PERIDOT_*_GRID_HOLD` 环境变量；`patches.py:35-38` `ctx.name == 'peridot'` 才挂 `scripts/linux/peridot-signed-null.patch` / `peridot-iig.patch` | 主线是通用管线 | 主线化时必须把这些改成「设备仓字段/配置驱动」而不是用户名路径与 `ctx.name` 特判，否则在别人机器/CI 上会断；建议把 pairing-pin 钩子做成 `board.toml` 的 `[kernel]` 选项默认关闭 |
| `tests/` | 本地新增/改了 `scripts/unixnu/test_boot_template.py`、`test_kernel.py`、`test_payload.py`、`tests/build/test_optin_device_hooks.py` | 上游无（`4a9aab7..fed8ee0` 只改 `tests/macos/*`） | 随脚本一起 rebase 即可 |
| `scripts/linux/prepare-xnu.py`、`peridot-iig.patch`、`peridot-signed-null.patch` | 本地新增 | 上游无 | 保留在设备/主线分支均可；属 Linux 宿主构建修复 |

### 4.2 OS profile（D17AP 现状 → V57AP 目标 → 需改/风险）

| 字段 | D17AP 现状（`UniXNU@68def62 — profiles/os/ios-27.0.1-24A446/profile.toml`） | V57AP 目标（`fuxi-mrioosts@6e24512` / `fuxi-kerfand@5449614`） | 需改 / 风险 |
| --- | --- | --- | --- |
| `name` | `ios-27.0.1-24A446`（`:2`） | `ios-27.0.1-24A446-v57ap`（mrioosts `:3`） | 改；放在 `profiles/os/` 还是设备仓 `os-profiles/` 需选型（见 §5 P2 的两个选项） |
| IPSW url | `…/90c4b7bf-…/iPhone14,5_27.0.1_24A446_Restore.ipsw`（`:17`） | `…/052dd27b-a831-4746-b00a-2e6a7f5a5586/iPhone18,3_27.0.1_24A446_Restore.ipsw`（mrioosts `:14`） | 改 |
| product / device_class / chip_id / board_id | iPhone14,5 / d17ap / 33040 / 10（`:18-23`） | iPhone18,3 / v57ap / 33104 / 8（mrioosts `:15-20`） | 改；设备仓 `board.toml` 的 `[payload.adt] chip_id`/`board_id`/`board-id` 需同步（peridot 现为 `0x8110`，`UniXNU-peridot@04847e0 — board.toml:259`；fuxi 为 `"8150"`，mrioosts `:105`） |
| `ipsw.sha256` | `043-69323-664` / `043-70208-711` trustcache + `DeviceTree.d17ap.im4p`（`:28-30`） | `043-70219-666` / `043-69319-711` trustcache + `DeviceTree.v57ap.im4p`（mrioosts `:26-27`） | 改；**同时 `scripts/policies/ios-27.0.1-24A446`（peridot `board.toml:89` 的 `--policy-dir`）里的 D17AP manifest/trusted-key 也要换成 V57AP**（参照 nuwa 文档 `:241-243` 的做法） |
| `kernelcache_sha256` | `d99b7719…`（`:37`） | `349c4692…`（mrioosts `:39`、kerfand `:36`） | 改；所有 ABI fixture 的 `kernelcache_sha256` 校验都会随之失败（见 §4.3） |
| `slide` | `-0x1000000`（`:38`） | `-0x1000000`（mrioosts `:38`） | 不变 |
| `early_security_init` | `com.apple.driver.AppleMobileFileIntegrity=0xfffffff008e98cac`（`:40`） | **V57AP 三份 profile 均无此键** | **删**；D17AP 靠此 AMFI wrapper 入口，V57AP 改由 prelink 期 `sites` 绑定 AMFI `PAGE_SHIFT_CONST` GOT 槽（`0xfffffe000812db68`）到 `_unixnu_kernel_stack_shift`(15)，见 `docs/zh/devices/fuxi-mrioosts.md:64` 与 `kits/XnuPrelink@0ac4483 — fixtures/fileset-24A446-v57ap-symbols.json` 的 `sites[1]` |
| `extra_args` | `["--fileset-reference", "build/xnu/fileset-reference/mach.release.bcm2837.unstripped.noctf", "--allow-missing"]`（`:44`） | kerfand `:31` 同形；mrioosts/hanzi 只有 `--allow-missing` + 非标准键 `build_release_reference_lto` | **用 kerfand 形状**（主线 `kernel.py:489-492` 只透传 `extra_args`） |
| `roots`（kext 列表） | 31 项，含 `com.apple.iokit.IOHIDFamily`、`com.apple.iokit.IOHIDEventDriver`（`:45`） | mrioosts 32 项（无 IOHIDEventDriver）；kerfand 46 项含 USB 系与 `!` 排除 | 以 peridot 现有 31 项为底，核对 V57AP fileset 中每个 kext 是否存在、是否需要补 `IOHIDEventDriver`/`AppleKeyStoreState` 等（**未确认**，见 §6） |
| `regression_policy` | 无 | V57AP 有（kerfand `:32`） | 主线支持但要求文件存在且 sha 匹配（`kernel.py:517-528`）；要么新建 V57AP policy，要么删该键（建议新建，用于锁住 prelink 回归） |
| `adt.root` / `adt.chosen` | `iPhone14,5 / D17 / D17AP`；`amfi-only-platform-code = 1`；`crypto-hash-method = sha2-384`（`:53-70`） | `iPhone18,3 / V57 / V57AP`；V57AP DeviceTree 的 `crypto-hash-method` 为 **9 字节 NUL 结尾 sha2-384**，ADT `amfi-only-platform-code` 原生为 0 而 profile 需要显式给 1（`docs/zh/devices/fuxi-mrioosts.md:50-51`） | 改 root 字符串；确认主线对 `crypto-hash-method` 的编码（D17AP profile 已写 sha2-384，fuxi 报告曾出空串 panic，需验证生成出的 ADT 字节） |
| `[root]` 卷身份 | `os_image_sha256 02ed5df0…` / `os_volume_uuid B08D232D…` / `systemos 6e346deb…` / `0EC65A97…`（`:123-126`） | `os_image_sha256 5f4750d9…` / `os_volume_uuid A2237493…` / `systemos fc8357f0…` / `1FF48D03…`（mrioosts `:154-157`） | 改；peridot `board.toml:263` 的 `root_match_volume_uuid` 也要同步 |
| peridot 特有：`system-volume-auth-blob` | 208 字节，来源 `Firmware/043-69323-664.dmg.aea.root_hash`（`UniXNU-peridot@04847e0 — board.toml:114-119,191-192`） | V57AP 对应 trustcache 为 `043-70219-666`（mrioosts `:26`），blob 是否存在/可提取 **未确认** | 必须从 V57AP IPSW 重新核对；若文件编号/字节不同，需更新 sha 与 blob |
| profile 所在位置 | 主仓 `profiles/os/ios-27.0.1-24A446`（`c4fa069`） | fuxi 惯例：设备仓 `os-profiles/ios-27.0.1-24A446-v57ap` + 主仓/CI 符号链接（`docs/zh/devices/fuxi-mrioosts.md:56`） | 两选一：A) 跟 peridot 现状，直接进主仓 `profiles/os/`（提交进核心仓，需被上游接受）；B) 跟 fuxi，profile 放设备仓、CI 建链接（不改上游目录树，推荐） |

### 4.3 内核 / kext ABI 与 prelink

| 项 | D17AP 现状（peridot） | V57AP 目标（fuxi-mrioosts） | 差异 / 需改 |
| --- | --- | --- | --- |
| `IOAcceleratorES` 基类 ABI | `scripts/ioaccelerator-base-abi-d17ap-24A446.json:4-11`：`metaclass 0xfffffff00af02018`、`instance_bytes 136`、`virtual_entries 168`、`metadata_overrides [0,1,7]`、构造别名 `0xfffffff009950cf0/0xfffffff009950d28`、析构 `0xfffffff009950d60`、`get_meta_class 0xfffffff009950dd0` | `scripts/data/ioaccelerator-base-abi-24A446-v57ap.json`：`metaclass 0xfffffe000b976c78`、`instance_bytes 136`、`virtual_entries 168`、`metadata_overrides [0,1,7]`、构造别名 `0xfffffe000a04bc50/0xfffffe000a04bc88`、析构 `0xfffffe000a04bcc0`、`get_meta_class 0xfffffe000a04bd30` | 结构相同（168 槽 / 136 B / overrides 相同）→ **只需换 fixture JSON 与地址**；`build-adreno740-accelerator.py:40-42` 的 fixture 路径常量需支持 prof/ABI 选择 |
| `IOMobileFramebufferLegacy` | `scripts/legacy-display-d17ap-24A446.json:1-12`：`vtable 0xfffffff008023970`、`instance_size 0x1dd8`、`slots 13`、`collection_slide 0x0` | `scripts/legacy-display-24A446-v57ap.json:1-12`：`vtable 0xfffffe0008333ee0`、`instance_size 0x1dd8`、`slots 13`、`collection_slide 0x1f000000000` | 结构相同，地址/slide/VA 基址全变；**peridot 的 `scripts/build-gop-legacy-display.py:22-24` 断言 `collection_slide == 0`（"The segmented D17AP fileset retains original kext addresses"），`:273` 与 `:437` 用 `0xfffffff000000000` 做 VA→offset 基址** → 必须改成按 fixture 的 `collection_slide`/VA 前缀计算 |
| `IOHIDDevice` | `scripts/hid-device-24A446-d17ap.json`：207 槽、`instance_size 208`、`kernelcache_sha256 d99b7719…`（`build-gop-legacy-display.py:343-348` 绑定） | `scripts/hid-device-24A446-v57ap.json`：207 槽、`instance_size 0xd0`；另有 `hid-event-service-24A446-v57ap.json` 219 槽 | 槽数一致、`instance_size` 不同 → 换 fixture；V57AP 是否要 `IOHIDEventService` 的 219 槽绑定待评估（fuxi 有该文件，peridot 当前不需要） |
| `ApplePMGR` / `PeridotPower` | `package/PeridotPower.cpp:39-42` `static_assert(sizeof(PeridotPower) == 0x738d8, "D17AP PMGR instance size")`；8 个 panic 桩 | fuxi 用 `scripts/check-fuxi-pmgr-layout.py` 从 V57AP `ApplePMGR`/`ApplePMGRNub` `__mod_init_func` 反解 class size；V57AP 实例大小未在本轮提取 | **最硬的一处 donor 绑定**：必须重新提取 V57AP ApplePMGR/ApplePMGRNub 的 class size 并更新 `static_assert` 与结构体；V57AP 的 APPLE PMGR 服务在 fuxi 上还会在 ConfigurationSettings.cpp:392 触发「AMFI: No PMGR?」panic（`docs/zh/devices/fuxi-mrioosts.md:329`），peridot 现有的 `sheng-pmgr=2` 注册 nub 路径需要重写为与 V57AP AMFI 交互 |
| V57AP `IOMobileFramebufferUserClient` | peridot `board.toml:210` 带 `offline-mobile-graphics-client=1` | V57AP 该 user client 继承 `IOUserClient2022`，legacy externalMethod probe 会在 `IOUserClient.cpp:6640` panic（`docs/zh/devices/fuxi-mrioosts.md:63`）；fuxi 的解法是去掉 `-v` 与 `offline-mobile-graphics-client=1`，并在 `patches/xnu/fuxi-adreno-sandbox.patch` 里加 `IOUserClient2022 probe guard`（`:820`） | **必须删 bootarg 或移植 guard**；peridot 的 `zzw-native-adreno-sandbox-grant.patch` 也要对照上游/ fuxi 版本检查 |
| `early_security_init` / AMFI | profile `:40` | V57AP 无；靠 prelink `sites` 绑定 AMFI GOT `0xfffffe000812db68`（fuxi 若缺此绑定会 panic `OSEntitlements.cpp:863`，`docs/zh/devices/fuxi-mrioosts.md:64`） | 换 profile 时**同时**换 prelink 绑定；主线 XnuPrelink fixture 已带该 `sites[1]`（需核对 peridot 的 xnu 源码编译产物哈希/偏移是否仍匹配） |
| SpringBoard/QuartzCore 文本修补 | peridot 有 `scripts/peridot_shared_cache.py`（D17AP VA 范围 `0xfffffff0…`，`:37-39`）、`scripts/peridot-media-sites.py`、`scripts/patch-icon-service-cache-cpu.py` | V57AP 需 `CASecureIndicatorLayerInvalidName` 单点修补 `21020054 → 11000014`（`docs/zh/devices/fuxi-mrioosts.md:66`）；nuwa D94AP 需 `QuartzCore per-dyld-shared-cache` sites 与 `gpu-scanout-scale`（`docs/zh/devices/nuwa-lifengfeng05-code.md:393`） | peridot 现有 shared-cache 修补机制的地址/VA 假定全为 D17AP；换 donor 后需按 V57AP `dyld_shared_cache_arm64e` 重新定位修补点；建议把修补点表做成 per-profile JSON |
| prelink 段布局与余量 | peridot 采用 `--fileset-reference` + `--allow-missing` 在 bring-up 期；D17AP 是否吃紧未在本轮量化 | D94AP 上 `__DATA_CONST` 仅剩 141 KiB 余量、`__TEXT` 383 KiB，被迫加 `aston-iouserserver-compact-dispatch.patch`（−160 KiB `__DATA_CONST`）与 1 元素强覆盖（−72 KiB）（`docs/zh/devices/nuwa-lifengfeng05-code.md:70,294,387,409`） | **V57AP 的段余量未确认**；peridot 自己的 kext/archives 体量（`board.toml:78-94` 12 个 archive）与 V57AP 的文件集匹配后是否会超段，需要一次 prelink 试跑来量 |
| xnu 补丁集 | peridot 改 8 个、加 13 个（`peridot-*`、`darwin26-*`、`native-pac-*`、`window-memory-excluded-ranges`、`peridot-fileset-assert-text` 等） | V57AP 三份 profile **没有**额外的 xnu 补丁 series（fuxi 的 xnu 补丁在设备仓 `patches/xnu/`） | peridot 的 xnu 补丁多数是 SM8635/4K/PA/诊断，**与 donor 无关，可原样保留**；只有依赖 D17AP 文件集结构/符号的（`peridot-fileset-assert-text.patch` 断言 `__TEXT`、`peridot-kext-registration-lock-order.patch`、`zzz-boot-progress` 等）需按 V57AP fileset 重测 |

### 4.4 板级与驱动（peridot 设备仓 + 主线驱动）

| 组件/配置 | peridot 现状（D17AP donor） | 与 donor 绑定程度 | 换 V57AP 后动作 / 风险 |
| --- | --- | --- | --- |
| `board.toml` `os_profile` | `ios-27.0.1-24A446`（`UniXNU-peridot@04847e0 — board.toml:16`） | 配置项 | 改为 `ios-27.0.1-24A446-v57ap`（或设备仓 os-profiles 路径，取决于 §4.2 选址） |
| `board.toml` `[adt.product]` | `model = "xiaomi,peridot"`、`thin-bezel = 1`、`artwork-display-gamut = "sRGB"`（`:126-131`）；`make-peridot-adt.py:287-288` 写 `canvas-width=1220 / canvas-height=2712`；`:284` 注释「iPhone X userland works in 375x812 points」 | **混合**：root 身份现由 `make-peridot-adt.py:206` 的 donor 表（`d22ap_identity.PRODUCT`）注入，不是 D17AP 全量；`artwork-device-subtype` 未设置 | 换 V57AP 后要么沿用 peridot 硬件身份（不设 subtype），要么照 fuxi 设 `artwork-device-subtype = 2622` + `artwork-scale-factor = 3`（`fuxi-mrioosts@6e24512 — board.toml:306-309`）以获得 iPhone 17 全屏；**peridot 面板是 1220x2712，与 V57AP 1206x2622 不同**，设 2622 后需要自己的 scale/letterbox 策略（fuxi 靠 SM8550 DPU 硬件 downscale 1206x2622→1080x2400，`fuxi-mrioosts@6e24512 — board.toml:306-308`；peridot 面板比 2622 还大，只能 upscale 或自定 canvas） |
| `display-corner-radius` | 未设 | V57AP 用 `1800000001000000`（24/1 pt，`fuxi-mrioosts@6e24512 — board.toml:316-322`、`docs/zh/devices/fuxi-mrioosts.md:145`） | 可直接抄（若启用 iPhone 17 身份） |
| V57AP 音频/触觉/相机 ADT 属性 | peridot 未设（无音频/相机） | fuxi 为 VirtualAudio 加了 `acoustic-id=8023`、haptics、camera（`fuxi-mrioosts@6e24512 — profile.toml:77-102`） | 可暂不抄（peridot 尚未做音频/相机），但若非设不可则按需增 |
| `kernel_args` 预算 | `board.toml:195-256`，注释 `:218-219` 明确 1000 字节预算 | `offline-mobile-graphics-client=1`（`:210`）对 V57AP 会 panic（见 §4.3）；`vsync=60`；`sheng-pmgr=2`（`:240`）；`peridot-touch=4`（`:207`）；`sheng-dpu-scanout=2`（`:249`） | 换 V57AP：删 `offline-mobile-graphics-client=1`（和可能的 `offline-mobile-graphics-load=1`），其余 SoC 参数保留；预算重新计算 |
| `payload.adt` | `chip_id 0x8110`、`unique_chip_id = required`、`owned_memory_size 0x180000000`、`root_match_volume_uuid B08D232D…`（`:258-263`）；`system-volume-auth-blob`（`:114-119`） | root uuid / auth blob 跟 donor 绑定，chip_id 是硬件 | 改 root uuid；auth blob 重新核对（见 §4.2） |
| `payload.trust_cache_sha256` / policies | `board.toml:89` `--policy-dir scripts/policies/ios-27.0.1-24A446` | D17AP policy 文件 | 需 V57AP 的 `manifest.header.bin`/`trusted-key.bin`（nuwa 同款做法见 `docs/zh/devices/nuwa-lifengfeng05-code.md:241-243`）；注意同名 `*24A446` 目录会造成 ambiguous lookup |
| `ArmCpu` / `ArmDTPlatform` | `board.toml:232-235` `smp=1 armcpu-spi-ipi=1 armcpu-self-ipi=1 armcpu-edge=1`（SGI 不到 GIC，用软件 SPI IPI）；`native_cpu_owner = true`（`:175`） | **SoC 相关**（SM8635），与 donor 无关；但与驱动版本相关 | 主线化时把 `drivers/ArmCpu` 升到 `3c8744f`（含 #15 默认开 smp/self-ipi/spi-ipi、#16 IRQ 风暴保护）并验证 peridot 的 SPI-IPI 路径；不要抄 fuxi 的 Affinity1 MPIDR mask（SM8550 的事） |
| `GopFramebuffer` / `LegacyDisplaySupport27` | 本地 fork 指针（`sypw233` 镜像 `02af01e`，12-28 新增 60Hz/bootarg-alias） | **混合**：GOP 输出与 legacy display 适配 D17AP 帧缓冲 ABI/分辨率（BootLog 假设 2712x1220 stride 4880，`UniXNU-peridot@04847e0 — package/BootLog.c:719`）；与 V57AP 的 1206x2622 无直接关系 | 保留 peridot 显示链路，只换底层 ABI fixture；**不要抄 fuxi 的 `build-fuxi-legacy-display-27.py`** |
| `GpuPowerProbe` / `PeridotPower` / GPU | Adreno 735（SM8635，`board.toml:28-62`，gen7_11_0，固件 `gen71100_sqe.fw / gen71100_gmu.bin / gen71100_zap.mbn`，UBWC4，13 pwrlevels） | **SoC 相关**（EPSS/PMGR/firmware） | 不抄 fuxi 的 a740 固件（`a740_sqe.fw`、`a740_zap.mbn`、`gmu_gen70200.bin`，`docs/zh/devices/nuwa-lifengfeng05-code.md:374`）；Adreno740 组件内核代码可共享（同为 gen71100/A7XX GMU，`board.toml:23-27` 已有说明） |
| 触控 | `package/TouchProbe.cpp`、`GoodixBerlin.c`、`patches/xnu/device/peridot-touch-probe.patch`、`NativeHidInput.cpp:98-99`（1220x2712 边缘手势像素） | **SoC/硬件相关** | 不抄 fuxi 的 ST FTM5/`FuxiFtsTouch`；只换 `hid-device-24A446-v57ap.json` |
| 43-bit VA / 4K 页补丁 | `peridot-set-tcr-43bit.patch`、`native-pac-user-43bit.patch`、`native-pac-shared-region.patch`（arch series `:23-25`）；`peridot-outside-dram-wc.patch`、`window-memory-excluded-ranges.patch` | **SoC 相关** | 保留，但下沉到 `sm8635-common` 的 soc series；不要与 V57AP 有任何耦合 |

### 4.5 用户态 / 启动链 / 配对

| 项 | peridot 现状 | 换 V57AP 的影响 | 动作 |
| --- | --- | --- | --- |
| pairing pin | 主线 `scripts/unixnu/kernel.py:494-503` 调用 `ensure-pairing-pin.py`（含本机绝对路径）；设备仓 `scripts/ensure-pairing-pin.py`、`scripts/repair-pairing-map.py`、`scripts/map` 类工具 | V57AP 的 kernelcache/kext 哈希全变 → pin 全部失效；且旧 pin 是 D17AP 文件集配对 | 在换 profile 后**首件事**就是重跑 pairing-pin（并去掉主线里的绝对路径硬编码），否则 `peridot-fileset-assert-text.patch` 等会以 pin 不匹配中断 |
| TrustCache / 根哈希 | profile `ipsw.fetch` 取 StaticTrustCache + `Cryptex1,SystemTrustCache`，sha 在 `:28-29`；root 卷哈希 `<:123-126` | 全部换 V57AP | 重新生成 Root/TrustCache 描述；核对 `system_volume_auth_sha256`（`board.toml:191`） |
| BootReset / identity | `package/BootReset.c`、`BootResetCore.h`、`SourceRootBinding.cpp`、`SourceRootPolicies.cpp`；ADT `[adt.buttons] hold/voldown/volup`（`board.toml:136-143`） | buttons 是 peridot 硬件，保留；identity 中若有 D17AP 绑定（`make-peridot-adt.py` 的 donor `PRODUCT` 表、`thin-bezel`、`vmm-present`）需核对 | 保留 peridot 硬件身份；核对 `make-peridot-adt.py:206` 的 donor 表是否需重指 V57AP 或保持 peridot 自己的 `/product` |
| 用户层（display geometry / Classic Mode / MobileGestalt / 第三方 App） | 当前 `canvas 1220x2712`、无 subtype → UIKit 按 iPhone X/未知设备处理 | 换成 iPhone 17 身份（subtype 2622、3x、1206x2622）后，第三方 App 全屏、MobileGestalt 暴露的功能（音频/触觉/相机/DisplayCornerRadius）都会按 V57AP 走；若设备实际面板 1220x2712，需要 scale 或接受 letterbox；且 iPhone 17 用户态依赖 Exclave/SIL 的少数分支要打文本修补（`docs/zh/devices/fuxi-mrioosts.md:66`） | 作为 P4 真机验证项；先做「不设 subtype」的最小切换验证能以最低风险跑通 |
| 用户态启动链 | `scripts/build-peridot-entry.py`、`peridot-startup.py`、`build-peridot-root.py`、`pack-icon-service-xpc.py`、`peridot_shared_cache.py`、`peridot-media-sites.py`（D17AP 地址） | 凡硬编码 D17AP VA/共享缓存范围/图标缓存地址的都需改成 V57AP 的对应地址或表驱动 | 把 D17AP 专属常量抽到 profile/ABI JSON，避免再次全仓硬编码 |

### 4.6 参考仓对比：哪些能直接照抄、哪些不能

| 仓（commit） | 组织方式 | 可直接照抄 | 不能照搬（SM8550 相关） |
| --- | --- | --- | --- |
| `fuxi-mrioosts@6e24512`（12-25） | 设备仓 `os-profiles/ios-27.0.1-24A446-v57ap`（profile+configs+patches/xnu/series）；ABI fixture（`legacy-display`、`hid-device`、`hid-event-service`、`usb-xdci/xhci`、`scripts/data/ioaccelerator-base-abi-24A446-v57ap.json`）；构建脚本 `build-fuxi-legacy-display-27.py`、`build-fuxi-touch-hid-27.py`、`build-fuxi-adreno740-accelerator.py`、`gen-usb-abi-v57ap.py`；`board.toml:300-322` 的 ADT 身份属性；profile `:77-102` 的 audio/haptics/camera | **V57AP profile 字段值、ABI fixture JSON（168 槽 IOAccelerator / 207 槽 HID / legacy display）、AMFI GOT 绑定思路、adreno/gpu bootargs（gpu-power、gpu-metal、fb-gpu、gpu-dcvs、gpu-addon、dpu=2、dpu-scanout=2）、`IOUserClient2022` 规避、SpringBoard 文本修补、`artwork-device-subtype=2622` 与 `display-corner-radius`** | SM8550 的 DTS/DPU VIG0 QSEED4/DSC 1080x2400 面板、WCN7850 Ath12k/QcaBluetooth、QcomDwc3 USB、ST FTS5 触控、ApplePMGR/AOP/EPSS 表、Affinity1 MPIDR mask、a740 固件、fuxi 的 GPU 内存池地址、`fuxi_defconfig` |
| `fuxi-kerfand@5449614`（12-27） | 同上；profile `extra_args` 与 peridot 同形（`--fileset-reference … --allow-missing`，`:31`）；roots 46 项含 USB 与 `!` 排除（`:37`）；subtype 仍 2436（`:68`） | **profile 骨架（extra_args / regression_policy）**、最新的 prelink 回归策略写法、`!` 排除语法（若主线支持需确认，见 §6） | 同上；subtype 取 2622 而非 2436 |
| `fuxi-hanzi123-bilp@7ad2052`（12-13） | 较早形态；`build_release_reference_lto` + `reviewed_fixture`（`:31-35`） | profile 历史字段、roots 32 项基线 | 同上；**不能照抄它的 `build_release_reference_lto`（主线不读）** |
| `fuxi-mpcnature@9c81160` / `ljhhkx529@0645bfd` / `chipppppppps@33d132c` | 分别停在 `ipados-27.0.1-24A446` / `ipados-17.7.11-21H461` | 仅作对照（旧 iOS 17/26 资产） | 不是 V57AP，不用于本轮迁移 |
| `nuwa-lifengfeng05`（未拉到，只能引用主线文档） | D94AP iPhone17,2；`unixnu-patches/0001-ios-27.0.1-24A446-iphone17-2.patch`；41 个 weak fallback；`aston` 压缩补丁；QuartzCore per-dyld-shared-cache 补丁；`gpu-scanout-scale` | 段布局压力的处理范式（`__DATA_CONST` 不够时压缩/放 `__TEXT,__const`）、QuartzCore 按共享缓存打 sites 的方法 | D94AP profile、iPhone17,2 的 ABI；且其 USB fixture 有 donor mismatch（`docs/zh/devices/nuwa-lifengfeng05-code.md:63`） |

### 4.7 peridot（SM8635 / Adreno 735）与 fuxi（SM8550 / Adreno 740）的 GPU/DPU 复用度

- **GPU 内核代码**：可复用。peridot `board.toml:23-27` 明确 Adreno 735 为 `gen7_11_0`、共享 A7XX GMU，沿用 `Adreno740` 组件与 `gen71100_*` 固件；fuxi 的 Adreno 740 也走 `Adreno740`/`AdrenoMetal`（`fuxi-mrioosts@6e24512 — board.toml` / `scripts/build-fuxi-adreno740-accelerator.py`）。两者 `IOAcceleratorES` ABI 形状一致（168 槽 / 136 B）。
- **不可复用**：GPU 电源/DCVS 表（peridot 13 pwrlevels `board.toml:55-58`、`GpuDcvsOpps.h`、`GpuPowerBoard.h`）、GPU 池地址（peridot `gpu_base 0x3d00000` 等 `board.toml:33-44`）、ZAP 固件与签名（peridot `gen71100_zap.mbn` sha 固定 `board.toml:72-74`；fuxi 为 `a740_zap.mbn` 且文档记录过 test-key 签名问题）。
- **DPU**：可复用的是**方法**（`dpu=2 / dpu-scanout=2` 参数形态、ShengUfs 提供 display bank stage-1 窗口、fence 等待、`fb-gpu=1`、`fb-bgra=1`），不是 SM8550 的 DPU 寄存器/时序/面板 DSC 配置。SM8635 的 DPU 后端属 05 报告「未解决」清单，换 donor 不会推进它。

### 4.8 `fuxi-mrioosts@6e24512`（V57AP）关键配置项 → peridot 逐项映射（补充核查）

本节把任务点名要求的「`os-profiles/` + ABI fixture（IOAcceleratorES / IOMobileFramebufferLegacy / prelink / symbols / AMFI / roots / slide）+ patches + board.toml（ADT identity / 显示几何 / gpu-scanout-scale / text_fixups）」逐项落成「能否直接搬」的结论。

| # | 项目 | fuxi-mrioosts（V57AP）证据 | peridot（D17AP）现状证据 | 迁移动作 / 结论 |
| --- | --- | --- | --- | --- |
| 1 | `[payload] text_fixups`（dyld_shared_cache 文本修补） | `fuxi-mrioosts@6e24512 — board.toml:109-131`：4 条 `dyld_shared_cache_arm64e.01,{416f058,4c8e65c,4702038,4c191dc},…`，分别修 SpringBoard `CASecureIndicatorLayerInvalidName`（`:114`）、`UIKeyboardInputModeController isDictationLanguageEnabled:`（`:119`）、`UIDictationController init`（`:126`）、`UIDictationController postNotificationName:`（`:131`）；来源 `docs/zh/devices/fuxi-mrioosts.md:66,92` | peridot `board.toml` **0 条** `text_fixups`；主线管线**已支持**：`UniXNU@68def62 — scripts/unixnu/devicetree.py:406-410`（写入 `/chosen/text-fixups`）与 `scripts/unixnu/payload.py:323-325`（格式校验） | **可直接抄机制，但坐标是 V57AP 24A446 共享缓存专属**。换 V57AP 至少补 `416f058,21020054,11000014`（SpringBoard 必须，否则 Hello 前进不到 SpringBoard）与 2 条 dictation 修补；若 peridot 不做音频/键盘可先只取这 3 条（`:114/:119/:126`），`VirtualAudio` 相关修补（`:134` 起）暂缓 |
| 2 | ADT identity（`board.toml [adt.product]`） | `fuxi-mrioosts@6e24512 — board.toml:299-311`：`model = "V57AP"`、`artwork-display-gamut = "sRGB"`、`thin-bezel = 1`、`artwork-device-subtype = 2622`、`ui-reachability = 1`、`ui-pip = 1` | `UniXNU-peridot@04847e0 — board.toml:126-131`：`model = "xiaomi,peridot"`、`artwork-display-gamut = "sRGB"`、`thin-bezel = 1`；`make-peridot-adt.py:206` 的 `/product` 取自 `d22ap_identity.PRODUCT`；无 subtype / `ui-*` | 两段身份可以叠加：peridot 保留 `xiaomi,peridot` 硬件根；`subtype/ui-reachability/ui-pip` 属「iPhone 17 用户态身份」附加项。主线 `devicetree.py:263-290` 按 `PROPERTY_TYPES = ('string','strings','u32','u64','bytes')` 通用生成 ADT，`[adt.product.u32]` 下的 `ui-reachability`/`ui-pip` 会被原样透传（仅校验属性名 ≤31 字节，`devicetree.py:18`），无需改主线代码 |
| 3 | `display-corner-radius` | `fuxi-mrioosts@6e24512 — board.toml:315-322`：`"display-corner-radius" = "1800000001000000"`（24/1 = 24 pt；注释说明 stock V57AP 62/1 在小米 13 较窄边框上转场露黑角） | peridot 未设 | 若启用 subtype=2622/iPhone 17 观感再抄；peridot 边框比例与 fuxi 不同，需真机目测后在 62/1 与 24/1 间选（不要盲抄） |
| 4 | 显示几何 / `gpu-scanout-scale` | `fuxi-mrioosts@6e24512 — board.toml:306-309` 注释：按真实 V57AP 1206x2622@3x（402x874 pt，subtype 2622）→ SM8550 **DPU VIG0 QSEED4 硬件 downscale 1206x2622 → 1080x2400**；`dpu=2`/`dpu-scanout=2`（`:223-224`）。`gpu-scanout-scale` 不在 mrioosts 设备仓（其 grep 0 命中），只在核心仓/AdrenoMetal 侧；D94AP 的软件替代是 `patches/adrenometal/0002-gpu-scanout-scale.patch` → `scanout_convert_scale + scanout_opaque_scale`（`docs/zh/devices/nuwa-lifengfeng05-code.md:393`） | `UniXNU-peridot@04847e0 — scripts/make-peridot-adt.py:284-288`：canvas `1220x2712`、注释「iPhone X userland works in 375x812 points」；`package/BootLog.c:719` 断言 2712x1220 / stride 4880；`scripts/peridot_grid.py:388` 用 2712 计算；`package/NativeHidInput.cpp:98-99` 按 1220x2712 算边缘手势 | **peridot 面板（1220x2712）比 V57AP（1206x2622）更大**，不能照抄「DPU 硬件 downscale」的前提，三条路：**(a) 不设 subtype、保持 canvas=1220x2712**（最小风险，推荐先走）；**(b) 设 subtype=2622 + 软件 scale**（需 `scanout_convert_scale`/`scanout_opaque_scale` 或 CPU 合成侧 scale，D94AP 方案可借鉴，但 peridot 当前是 CPU 拷贝帧缓冲 / GopFramebuffer，需在 peridot 合成路径实现）；**(c) 等 SM8635 DPU 直出落地后自带缩放**（未落地，见 05 报告） |
| 5 | `IOMobileFramebufferLegacy` ABI | `fuxi-mrioosts@6e24512 — porting.toml:87`：`379 vtable slots、instance_size 0x1dd8、__ZTV 0xfffffe0008333ed0、gMetaClass 0xfffffe000b980eb8、C2 0xfffffe000a186f34、D2 0xfffffe000a186f2c、__TEXT_EXEC 0xfffffe000a174f30…`；fixture `scripts/legacy-display-24A446-v57ap.json:1-12`（vtable `0xfffffe0008333ee0`、`collection_slide 0x1f000000000`、instance_size `0x1dd8`、slots 13） | `UniXNU-peridot@04847e0 — scripts/legacy-display-d17ap-24A446.json:1-12`（vtable `0xfffffff008023970`、`collection_slide 0x0`、instance_size `0x1dd8`、slots 13）；builder 断言 `slide == 0`（`build-gop-legacy-display.py:22-24`）、VA 基址 `0xfffffff000000000`（`:273,437`） | 换 V57AP fixture 即可（形态同构）；porting 的 `__ZTV 0xfffffe0008333ed0` 与 fixture 的 `0xfffffe0008333ee0` 差 `0x10`（`__ZTV` 起点 vs address point 0x10 偏移），移植时以 peridot `check-legacy-display-abi.py` 的校验口径为准，不要混用两套基址 |
| 6 | `IOAcceleratorES` 168 槽 | `fuxi-mrioosts@6e24512 — scripts/data/ioaccelerator-base-abi-24A446-v57ap.json`：`instance_bytes 136`、`virtual_entries 168`、`metadata_overrides [0,1,7]`、metaclass `0xfffffe000b976c78`、构造别名 `0xfffffe000a04bc50/0xfffffe000a04bc88` | `UniXNU-peridot@04847e0 — scripts/ioaccelerator-base-abi-d17ap-24A446.json:4-11`：`instance_bytes 136`、`virtual_entries 168`、`metadata_overrides [0,1,7]`、metaclass `0xfffffff00af02018` | 结构相同，只换地址/fixture 路径（`build-adreno740-accelerator.py:40-42`、`GpuPowerProbe` 读取处） |
| 7 | prelink / symbols / LTO 参考核 | `fuxi-mrioosts@6e24512 — profile.toml:31-35`（`build_release_reference_lto = true`、`reviewed_fixture = .github/fuxi/fileset-fuxi-24A446-symbols.json`）；`porting.toml:171`：带 arm64e RELEASE/LTO 命名参考时 V57AP 未解析目标从 **686（1446 引用）降到 95（123 引用）** | `UniXNU@68def62 — profiles/os/ios-27.0.1-24A446/profile.toml:41-44`：注释明确用 `scripts/build-fileset-release-reference.py --lto` 生成 `fileset-reference/…noctf` 并传 `--fileset-reference … --allow-missing`；脚本已支持 `--lto`（`UniXNU@68def62 — scripts/build-fileset-release-reference.py:24-27`） | **语义等价、形式不同**：fuxi 把「是否建 LTO 参考核」写进 profile 的自定义键（主线 `kernel.py:489-492` 不读），peridot 则用 profile `extra_args` + 构建期 `--lto`。迁移时保留 peridot 现有 `extra_args` 形状（=kerfand 形状）即可，无需引入 `build_release_reference_lto` |
| 8 | AMFI / PMGR | `fuxi-mrioosts@6e24512 — profile.toml:50-51`（`amfi-only-platform-code = 1`；`crypto-hash-method` 9 字节 NUL 结尾，`porting.toml:17`）；`porting.toml:157`：V57AP ApplePMGR/ApplePMGRNub 在 root-wait 前未见实例化、AMFI 30 s 内匹配不到 nub 即 panic | `UniXNU@68def62 — profiles/os/ios-27.0.1-24A446/profile.toml:40` `early_security_init = com.apple.driver.AppleMobileFileIntegrity=0xfffffff008e98cac`、`:62` `crypto-hash-method = sha2-384`、`:70` `amfi-only-platform-code = 1`；`UniXNU-peridot@04847e0 — package/PeridotPower.cpp:39-42` `0x738d8` | 换 V57AP 时：删 `early_security_init`、启用 prelink `sites[1]` 的 AMFI GOT 绑定（`kits/XnuPrelink@0ac4483 — fixtures/fileset-24A446-v57ap-symbols.json`）、重提 PMGR class size；**V57AP 的 AMFI 更依赖 ApplePMGR nub**，`sheng-pmgr=2` 的注册路径要在 V57AP 上重验（`docs/zh/devices/fuxi-mrioosts.md:329` 正是 V57AP 的「AMFI: No PMGR?」） |
| 9 | `roots`（kext 集） | `fuxi-mrioosts@6e24512 — profile.toml:40` 32 项（止于 `IOHIDFamily`，无 `IOHIDEventDriver`）；`fuxi-kerfand@5449614 — profile.toml:37` 46 项（含 USB 系 kext 与 4 个 `!` 排除） | `UniXNU@68def62 — profiles/os/ios-27.0.1-24A446/profile.toml:45` 31 项（含 `IOHIDEventDriver`） | V57AP 侧以 peridot 31 项为底核对 fileset 是否有对应 kext；`IOHIDEventDriver` 是否存在于 V57AP fileset 是 B6 项，需实测 |
| 10 | `kernel_args` 对照 | `fuxi-mrioosts@6e24512 — board.toml:181-239`：与 peridot 共有 `debug=0x14e`、`use_contiguous_hint=0`、`smp=1`、`armcpu-spi-ipi=1`、`armcpu-self-ipi=1`、`armcpu-edge=1`、`native-source-storage=1`、`native-ufs-root=1`、`-apfs_shared_datavolume`、`offline-legacy-*`、`vsync=60`、`aks=1`、`aks-sls=3`、`fb-bgra=1`、`dpu-scanout=2`；fuxi 独有 `gpu-power=9 gpu-owned-coherent=1 gpu-metal=1 fb-gpu=1 dpu=2 gpu-dcvs=1 gpu-addon=1 usb=1 fuxi-touch=4 offline-hid-* buttons=1 backlight=1 wifi=5 thermal=1`；fuxi **没有** `offline-mobile-graphics-client=1` | `UniXNU-peridot@04847e0 — board.toml:195-256`：peridot 独有 `peridot-cpufreq=2`、`sheng-autoreset=415`、`sheng-pmgr=2`、`sheng-gpu-*`（前缀不同）、`peridot-touch=4`、`sheng-disable-watchdogd=1`、`sheng-lite=1`、`sheng-dpu-scanout=2`、**`offline-mobile-graphics-client=1`（`:210`）**、`offline-mobile-graphics-load=1`、`log-display=1`、`log-gpu=1` | 整理为三类：共享保留 / V57AP 必须删除（`offline-mobile-graphics-client=1`，见 §4.3）/ SoC 专属保留（`peridot-*`、`sheng-*`）；并维持 1000 字节预算（`board.toml:218-219`） |
| 11 | patches | `fuxi-mrioosts@6e24512 — patches/xnu/`：`fuxi-ios27-bringup.patch`（51 KB）、`fuxi-adreno-sandbox.patch`（含 `IOUserClient2022 probe guard`，`docs/zh/devices/fuxi-mrioosts.md:820`）、`fuxi-staged-apps-union.patch`、`fuxi-dataprotect-create.patch`、`fuxi-cpu-idle.patch` 等 30+ 条，大多是 SM8550/fuxi 板级 | `UniXNU-peridot@04847e0 — patches/xnu/series`：13 条设备补丁（`peridot-touch-probe`、`loader-return`、`peridot-loader-return-43bit`、`peridot-staged-apps-union`、`peridot-dataprotect-d-compat`、`peridot-wallpaper-ios17-overlay`、`peridot-bootargs-widget-identity` 等） | 只可借鉴 `fuxi-adreno-sandbox.patch` 的 `IOUserClient2022 probe guard` 与 `fuxi-staged-apps-union.patch` 思路；其余 fuxi XNU 补丁是 SM8550/板级/音频/相机/Wi-Fi，不搬 |

**结论（§4.8）**：把 V57AP 搬到 peridot 的「可直接复用包」是：`profile.toml` 字段值（含 `slide -0x1000000`、`349c4692…`、`chip_id 33104/board_id 8`、`adt.root iPhone18,3/V57/V57AP`、`amfi-only-platform-code=1`）、3 个 ABI fixture（`IOAcceleratorES` 168 槽 / `legacy-display` 0x1dd8 / `hid-device` 207 槽）、4 条 `text_fixups`（`board.toml:114-131`，按需裁剪）、ADT 身份附加项（`subtype=2622`、`corner-radius`、`ui-*`）。**不能复用**的是 fuxi 的 `build_release_reference_lto/reviewed_fixture` 键形式、DPU 硬件 downscale 前提、`roots` 的 USB/音频裁剪、以及全部 SM8550 XNU/驱动补丁。`gpu-scanout-scale` 在 fuxi 设备仓里**不存在**（其 grep 0 命中，是 AdrenoMetal/核心仓侧补丁），peridot 若要设 `subtype=2622` 需按 nuwa D94AP 的 `scanout_convert_scale + scanout_opaque_scale` 思路自行在合成路径实现。

## 5. 推荐路径与分阶段路线图

### 5.1 三条候选路径对比

| 路径 | 做法 | 优点 | 缺点/风险 | 结论 |
| --- | --- | --- | --- | --- |
| **A（推荐）** | 先以 `upstream/main` 为基线做主线化（保留 D17AP），验证通过后再开 M2 做 V57AP 换 donor | 每步只动一类变量；D17AP 可立即验证；冲突面积 4 文件 | 总工期最长（两步） | **推荐** |
| B | 先换 V57AP（仍在 peridot/ios27 分支），再主线化 | 一步到位但不可控：同时在旧基线上改 6 类 ABI + 4 处 D17AP 硬编码 | 一旦 prelink/真机出问题无法区分是 donor 还是基线；且 `peridot` 的 `43-bit` 补丁在 arch 共享 series 里会污染旧基线的其他 profile | 不推荐 |
| C | 直接把 `peridot/ios27` merge/rebase 进 `upstream/main` 并一次性换 V57AP | 最快（表面） | 20 个提交、69 文件、报告/文档噪音、submodule 分叉同时涌入；冲突/回滚困难 | 不推荐 |

### 5.2 分阶段路线图（推荐路径 A）

> 工作量按「1 名熟悉本仓的开发者」估，单位：人日；不含硬件上机排队。每阶段均要求「可独立回滚」。

#### Phase 0 — 冻结基线（0.25 人日）
- **步骤**：① 对主仓 `68def62` 与设备仓 `04847e0` 打 tag（如 `peridot-ios27-d17ap-baseline-20261228`）；② 记录当前可用镜像/构建产物哈希作为回归对照；③ 备份 `F:\other_project\_refs\` 已克隆参考仓清单（本报告 §2.5）。
- **验证**：`git status` 两仓干净；tag 可解析。
- **回滚**：无需回滚。

#### Phase 1 — 主线化：以 `upstream/main` 为基线重放 peridot 改动（2–4 人日）
- **改哪些文件/步骤**：
  1. 在 `upstream/main@fed8ee0` 上新开分支 `peridot/ios27-mainline`（不动 `peridot/ios27`）。
  2. 按主题 cherry-pick/rebase peridot 的 20 个提交：内核/4K/PAC/43-bit 相关（`c4fa069`、`b8b26fd`、`6d60120`、`86ef21a`、`b95218b`、`5b749c7`、`c83e1f7`、`d97693c`、`9c280a2`、`10915db`、`956a008`）；丢弃或延后 4 个 `docs(review):` 提交（`1b25ab9`、`8d9e769`、`e3dd433`、`25e8917`）；`68def62`（sypw233 镜像）按下面第 4 条处理。
  3. 解 4 个重叠文件：`.gitmodules`（统一回 `UniXNU` 官方源 vs `sypw233` 镜像需拍板；推荐主线化后统一官方源，peridot 专属补丁提交到官方仓或设备仓）；`drivers/ArmCpu`（把 peridot fork `026a955` 的额外提交重基到上游 `3c8744f`）；`drivers/GopFramebuffer`（本地 `02af01e` 重基到 `526b52c`，或把 60Hz/bootarg-alias 提交推上游后再升级）；`profiles/arch/arm64e/patches/xnu/series`（保留本地 3 行 43-bit？→ 建议把 3 个 43-bit 补丁移到 `sm8635-common` 的 `patches/xnu-12377/series`，arch series 回归干净）。
  4. 删重复：`profiles/os/ios-27.0.1-24A446/patches/xnu/series:12` 的 `vm-apple-protect-decrypt-err.patch`（上游 arch series 已含），并核对 `csops-entitlements-teamid.patch` 是否有本地引用。
  5. 脚本解耦：`scripts/unixnu/kernel.py:494-503` 去掉 `/home/sypw/...` 与 `/mnt/f/...` 绝对路径（改为 `board.toml` 开关/设备仓相对路径）；`payload.py:253-274` 的 `PERIDOT_*` 环境变量与 `peridot_timer` 改为设备字段驱动；`patches.py:35-38` 的 `ctx.name == 'peridot'` 改为 `board.toml` 声明。
  6. 运行仓内主机测试（`scripts/unixnu/test_*.py`、`tests/build/test_optin_device_hooks.py`）。
- **工作量**：2–4 人日（含解决 4 文件冲突、子模块重基、脚本解耦）。
- **风险**：子模块 fork 如果混入了上游没有的修复，重基到 `3c8744f`/`526b52c` 时可能丢功能（先做 `git log 3c8744f..026a955` 之类的核对）；arch series 删除 43-bit 后必须确认 `sm8635-common` 的 soc series 生效顺序（`board.toml:96` 的 `patch_series` 顺序 `arch → soc → os → device`）。
- **回滚**：丢弃新分支，切回 `peridot/ios27`（基线 tag）。
- **验证清单**：`git merge-base --is-ancestor upstream/main HEAD` 为真；`git diff upstream/main...HEAD --stat` 文件数明显收敛且无重复补丁；主机测试全绿；能重建 D17AP prelink（不要求上机）。

#### Phase 2 — 导入并冻结 V57AP OS profile（1–2 人日，+上机/工具迭代 0.5–1 人日）
- **步骤**：
  1. 选址：**推荐跟 fuxi 惯例**——profile 及 fixtures 放 `UniXNU-peridot/os-profiles/ios-27.0.1-24A446-v57ap/`（或设备仓下 `os-profiles/`），主仓不新增目录；备选：进 `UniXNU/profiles/os/ios-27.0.1-24A446-v57ap` 并向上游提 PR（需先确认上游意愿，见 §6）。
  2. 以 `fuxi-kerfand@5449614` 的 `profile.toml` 为骨架（`extra_args` 同形、`:31`），字段替换为 V57AP 真值：`name/ipsw/url/product/device_class/chip_id/board_id/ipsw.sha256/kernelcache_sha256 349c4692…/slide -0x1000000/adt.root/adt.chosen/root`（§4.2 表）。
  3. **删 `early_security_init`**；在 prelink 配置中启用 V57AP 的 `sites` 绑定（对照 `kits/XnuPrelink@0ac4483 — fixtures/fileset-24A446-v57ap-symbols.json` 的 `sites[1]` 与 `docs/zh/devices/fuxi-mrioosts.md:64`）。
  4. `roots` 以 peridot 现有 31 项为底，对照 V57AP fileset 清单裁剪（去掉 V57AP 没有的、补 peridot 需要的 `IOHIDEventDriver`/`AppleKeyStoreState` 等，实测决定）。
  5. 新增 `scripts/policies/ios-27.0.1-24A446-v57ap/prelink-regression.json`（或删 `regression_policy`，建议新增）；同步 V57AP 的 `manifest.header.bin`/`trusted-key.bin` 到 policy dir。
  6. 设备仓 `board.toml`：`os_profile` 改 `ios-27.0.1-24A446-v57ap`；`[payload.adt]` 的 `root_match_volume_uuid` 改 `A2237493-…`；`chip_id`/`board_id`/`board-id`、`system-volume-auth-blob` 与 sha 按 V57AP IPSW 核对。
  7. 跑一次 host prelink（`scripts/unixnu/kernel.py` 路径）并记录段余量（`__DATA_CONST` / `__TEXT`）。
- **工作量**：1–2 人日（profile 字段 + policy + 第一次 prelink 试跑）；若需迭代 `roots`/`sites` 再加 0.5–1 人日。
- **风险**：V57AP fileset 的 kext 可用性/段余量未知（§6）；`crypto-hash-method` 编码（9 字节 NUL 结尾）与 ADT 生成器是否一致需实测；`reviewed_fixture` 类字段若照抄 mrioosts 会被静默忽略或校验失败。
- **回滚**：恢复 `board.toml` 的 `os_profile` 与 `payload.adt` 字段；V57AP profile 目录可保留不删。
- **验证清单**：prelink 成功并产出 candidate；prelink regression policy 校验通过；`--fileset-reference` 确实被传入（看 `prelink.log`）；无重复补丁/无 D17AP 残留地址（grep `0xfffffff0` / `d99b7719`）。

#### Phase 3 — 重建 ABI fixture 与显示/GPU 绑定（3–6 人日）
- **步骤**：
  1. 替换/新增 fixture：`ioaccelerator-base-abi-24A446-v57ap.json`（168 槽/136 B，地址取自 `fuxi-mrioosts@6e24512 — scripts/data/ioaccelerator-base-abi-24A446-v57ap.json`，并以 V57AP kernelcache 二次核验）、`legacy-display-24A446-v57ap.json`（13 槽/0x1dd8/`collection_slide 0x1f000000000`）、`hid-device-24A446-v57ap.json`（207 槽/0xd0；是否补 `hid-event-service` 219 槽待定）、`ApplePMGR`/`ApplePMGRNub` class size（用 fuxi 的 `check-fuxi-pmgr-layout.py` 方法重新提取，更新 `PeridotPower.cpp:42` 的 `static_assert`）。
  2. 改工具硬编码：`UniXNU-peridot/scripts/build-gop-legacy-display.py:20-24`（去掉 `slide == 0` 断言，改成从 fixture 读 `collection_slide`）、`:273`/`:437`（VA→offset 基址从 `0xfffffff000000000` 改为按 V57AP 前缀推导）、`:343-348`（HID fixture 名/profile 选择）；`build-adreno740-accelerator.py:40-42`（fixture 路径/profile 选择）；`peridot_shared_cache.py:37-39`（`0xfffffff0…` 的 VA 范围改为 V57AP `0xfffffe00…` 或表驱动）；`peridot-media-sites.py`、`patch-icon-service-cache-cpu.py` 同样排查。
  3. 文本修补/共享缓存修补：V57AP 的 SpringBoard `CASecureIndicatorLayerInvalidName` 单点修补（`21020054 → 11000014`，`docs/zh/devices/fuxi-mrioosts.md:66`）；若 V57AP 也需要 QuartzCore per-dyld-shared-cache sites，照 nuwa 的 `0001-quartzcore-sites-per-dyld-shared-cache.patch` 思路做成 per-profile JSON。
  4. bootargs：删 `offline-mobile-graphics-client=1`（`board.toml:210`）与 `-v`（若存在），在 XNU 侧加 `IOUserClient2022 probe guard`（对照 fuxi `patches/xnu/fuxi-adreno-sandbox.patch` 的 guard，或复用 peridot `zzw-native-adreno-sandbox-grant.patch` 改造）。
- **工作量**：3–6 人日（主要是 fixture 二次核验 + 工具硬编码改写 + 一次真机试跑）。
- **风险**：V57AP fixture 来自 fuxi 仓，需确认其提取脚本版本与 peridot 的 `check-legacy-display-abi.py`/`check-native-legacy-display.py` 校验器兼容；`__DATA_CONST` 余量不足时可能要引入 nuwa 式压缩补丁。
- **回滚**：所有 fixture/脚本改动放在新分支单独提交；回滚该提交即可，D17AP fixture 原文件保留。
- **验证清单**：`check-legacy-display-abi.py`、`check-native-legacy-display.py` 对 V57AP fixture 通过；prelink 后 grep 无 D17AP 地址（`0xfffffff0`、`0xfffffff008e98cac`、`0xa79ff0` 等）；构建产物中 PMGR `static_assert` 编译通过；真机（如允许）看到 Hello/Setup 屏并进到 SpringBoard。

#### Phase 4 — 用户态/配对/板级回归（3–5 人日）
- **步骤**：
  1. pairing pin 重生成（`ensure-pairing-pin.py` 去掉主线绝对路径后按 V57AP 重跑）；验证 `peridot-fileset-assert-text.patch` 等在 V57AP 上不报 pin 错。
  2. `make-peridot-adt.py:206,284-288` 的 donor `PRODUCT` 表与 `canvas 1220x2712` 决策：先「不设 subtype」跑通最小闭环，再评估是否启用 `artwork-device-subtype=2622` + `artwork-scale-factor=3` + `display-corner-radius`；如需，配套实现 peridot 面板 1220x2712 ↔ 1206x2622 的缩放路径（SM8635 DPU 侧或 CPU 拷贝侧）。
  3. 音频/触觉/相机 ADT 属性：peridot 尚未做音频/相机，暂不引入 `acoustic-id`/haptics/camera 属性（引入会改 MobileGestalt 与用户态行为）。
  4. 检查 13 个 `patch_series` 与设备补丁（`UniXNU-peridot@04847e0 — patches/xnu/series`）在 V57AP 上逐条回归；特别是 `peridot-bootargs-widget-identity.patch`、`peridot-staged-apps-union.patch`、`peridot-wallpaper-ios17-overlay.patch`。
  5. 用户态：Touch/输入（`NativeHidInput.cpp:98-99` 的像素边缘比例是否随 1206x2622 调整）、图标缓存（`patch-icon-service-cache-cpu.py`）、显示分辨率与 GB 级 BootLog 假设（`BootLog.c:719` 的 2712x1220/stride 4880）。
- **工作量**：3–5 人日。
- **风险**：iPhone 17 用户态对 Exclave/SIL、audio/haptics 的依赖会造成额外崩溃（fuxi 已踩过并留下 3–4 处修补）；peridot 显示路径仍为 CPU 拷贝，缩放实现可能拖慢 UI。
- **回滚**：`board.toml` 的 ADT/身份字段按提交回滚；profile 目录保留。
- **验证清单**：真机进 Setup/桌面（如获准）；无 `IOUserClient.cpp:6640` / `OSEntitlements.cpp:863` / `CASecureIndicatorLayerInvalidName` panic；`sheng-log` 关键里程碑齐全；触摸边缘手势有效；显示无花屏/无绿格；三仓测试全绿。

#### Phase 5 —（可选，另立项）DPU/性能优化
- 与 donor 无关，属 01–05 报告与 05 路线图的 P0/P1 项（DPU 直出、DPU 后端、多核 SMP、PMGR/EPSS、GPU 功耗）。**不建议与本迁移捆绑**。

### 5.3 阶段/工作量/风险汇总

| 阶段 | 主要内容 | 工作量（人日） | 风险等级 | 可回滚性 |
| --- | --- | --- | --- | --- |
| P0 冻结 | tag + 备份清单 | 0.25 | 无 | — |
| P1 主线化 | 新分支重放 20 提交、4 文件冲突、子模块重基、脚本解耦、去重复补丁 | 2–4 | 中（子模块 fork 差异） | 高（切回基线分支） |
| P2 V57AP profile | profile 字段 + policy + roots + 首次 prelink | 1–2（+0.5–1 迭代） | 中高（fileset/段余量未知） | 高（恢复 os_profile） |
| P3 ABI/fixture | 4 类 fixture + 工具硬编码 + 文本修补 + bootargs | 3–6 | 高（地址/段布局/AMFI） | 高（独立提交） |
| P4 用户态/板级 | pairing pin、ADT 身份/几何、补丁回归 | 3–5 | 中高（用户态崩溃面） | 中 |
| **合计** | | **约 9.5–18 人日** | | |

## 6. 阻塞项与未确认项（如实标注）

| 编号 | 类型 | 内容 | 影响 | 建议 |
| --- | --- | --- | --- | --- |
| B1 | 未确认（网络） | 2026-12-28 两次 `git fetch upstream origin` 失败（`Recv failure: Connection was reset` / `Failed to connect to github.com port 443 after 21136 ms`）；`upstream/main` 仍为 `fed8ee0`（12-27 21:16） | 无法确认 12-28 上游是否有新提交、是否新增 iOS 27 profile 支持、PR #435/#450 之后是否还有泛化补丁 PR | 网络恢复后重跑 fetch 并 `git log --oneline fed8ee0..upstream/main`；若新增涉及 `profiles/arch/arm64e/patches/xnu/series` / `scripts/unixnu/*`，需重算 §4.1 冲突面 |
| B2 | 未确认（网络/仓库） | upstream 是否有「iOS 27 profile 正式分支/PR」无法查证：本地 refs 只有 `upstream/main` 与 `origin/peridot/ios27`（`d97693c`）；`gh`/GitHub API 不可用 | 无法判断 P2 选址（放进主仓 `profiles/os/` 还是设备仓 `os-profiles/`）哪种更容易被上游接受 | 网络恢复后用 `git ls-remote upstream 'refs/pull/*/head'` 或 GitHub PR 检索确认；默认按 fuxi 惯例（设备仓持有 + 链接）更稳 |
| B3 | 缺失参考仓 | `lifengfeng05-code/UniXNU-nuwa` 克隆返回 `repository not found`（404） | D94AP 的具体 profile/ABI/补丁细节只能引用主线文档转述，未经独立核实 | 需要时可向该仓作者确认是否改名/私有；本轮不影响 V57AP 主路径 |
| B4 | 未确认（硬件/ABI） | V57AP 的 `ApplePMGR` / `ApplePMGRNub` class size 未提取；peridot `PeridotPower.cpp:42` 现写死 D17AP 的 `0x738d8` | PMGR 是 V57AP 换 donor 的硬绑定项，大小不对会直接结构越界/panic | P2/P3 用 `fuxi-mrioosts@6e24512 — scripts/check-fuxi-pmgr-layout.py` 的方法对 V57AP kernelcache 提取；同时评估 V57AP 下 `sheng-pmgr=2` 的 nub 注册是否仍能避开 AMFI「No PMGR?」 |
| B5 | 未确认（布局） | V57AP 下 peridot 的 12 个 kernel archive 与预链接文件的段余量（`__DATA_CONST` / `__TEXT`）未量化；D94AP 曾被迫做 −160 KiB/ −72 KiB 压缩（`docs/zh/devices/nuwa-lifengfeng05-code.md:70,387`） | 可能需要在 P2 之后再引入压缩补丁，推高 P3 工作量 | 在 P2 第一次 prelink 时记录各段余量并纳入验收门槛 |
| B6 | 未确认（kext） | V57AP fileset 中 peridot 需要的 `IOHIDEventDriver`、`AppleKeyStoreState` 等 root kext 是否存在/别名不同未核实（mrioosts profile 32 项不含 `IOHIDEventDriver`） | 可能导致 peridot 触摸 HID 链与 AKS 链路在 V57AP 上找不到绑定对象 | P2 用 V57AP kernelcache 的 fileset 清单核对 peridot 31 项 roots |
| B7 | 未确认（策略/认证） | V57AP 的 `scripts/policies`（`manifest.header.bin`、`trusted-key.bin`、`prelink-regression.json`）与 `system-volume-auth-blob`（peridot 现取 `Firmware/043-69323-664.dmg.aea.root_hash`）对应的 V57AP 文件是否存在/编号是否变化 | 认证/选择根卷失败会阻断 `native-ufs-root` 启动 | P2 从 V57AP IPSW 提取对照；参考 nuwa 文档 `:241-243` 的 policy 提交方式 |
| B8 | 未确认（配对） | V57AP 的 pairing pin 生成/修复流程未实测；peridot 的 `ensure-pairing-pin.py` / `repair-pairing-map.py` 假定 D17AP 文件集结构 | pairing pin 不匹配会让 `peridot-fileset-assert-text.patch` 等中断 | P4 按 V57AP 重跑；先把主线 `kernel.py:494-503` 的绝对路径改成可配置 |
| B9 | 未确认（子模块） | `sypw233` 镜像（ArmCpu `026a955`、GopFramebuffer `02af01e`）与 `UniXNU` 官方（`3c8744f`、`526b52c`）的提交包含关系未逐一比对（本轮未镜像仓源码 diff） | 主线上游化直接改指针可能丢 peridot 驱动补丁（如 60Hz、bootarg alias、SIPI 路径） | P1 第一步比对 `git log --left-right 3c8744f...026a955` / `526b52c...02af01e`，产出需保留的提交清单 |
| B10 | 已知硬件/设计限制（05 报告） | SM8635 无 CTRR、PMGR 核心簇上下电/PSCI SUSPEND/延迟 IPI 无社区实现、DPU/UBWC4 直出未落地、单核与 CPU 拷贝帧缓冲仍是卡顿根因 | 换 V57AP 不会消除这些限制；不要指望换 donor 解决卡顿 | 保持 01–05 报告路线，迁移只解决「基线漂移 + donor 生态」问题 |
| B11 | 未确认（主线能力） | fuxi profile 里的 `reviewed_fixture`、`reviewed_fixture_check`、`build_release_reference_lto` 与 `roots` 的 `!` 排除语法在主线是否被读取/支持未完全确认（本轮 grep 主线 `kernel.py` 无 `reviewed_fixture`/`build_release_reference_lto`；`!` 排除语法未查实） | 照抄 fuxi profile/roots 可能静默丢功能或报未知语法 | P2 落地时只用主线确认支持的字段；`!` 排除若需支持先提上游 PR 或在主线读 profile 处显式校验 |

## 7. 关键证据索引（按主题）

- 仓库状态与拓扑：`F:\other_project\UniXNU` 本地 `git log/status`（`68def62`，0 未提交，20 ahead/10 behind，merge-base `4a9aab7`，69 files +6880/−267）；`F:\other_project\UniXNU-peridot`（`04847e0`，0 未提交）；`git log 4a9aab7..upstream/main`（10 提交，`fed8ee0` 末）。
- 上游通用补丁：`UniXNU@68def62 — patches/xnu-12377/`（#435 的 8 个；#450 的 `vm-apple-protect-decrypt-err.patch`、`csops-entitlements-teamid.patch`）；`upstream/main@fed8ee0 — profiles/arch/arm64e/patches/xnu/series`（末尾 2 行）。
- 本地 profile（D17AP）：`UniXNU@68def62 — profiles/os/ios-27.0.1-24A446/profile.toml:1-126`；`…/patches/xnu/series:1-19`（`:12` 重复补丁）；`profiles/arch/arm64e/patches/xnu/series:23-25`。
- 上游 profile（iPad）：`upstream/main@fed8ee0 — profiles/os/ipados-27.0.1-24A446/profile.toml:2-41`（`kernelcache_sha256 38e6d9fa…`，`:36` `early_security_init`，`:40` `extra_args`）。
- XnuPrelink：`kits/XnuPrelink@0ac4483 — fixtures/fileset-24A446-v57ap-symbols.json`（`reference_kernelcache_sha256 38e6d9fa…`，`functions[162]`/`data[69]`/`sites[1]`）；`kits/XnuPrelink@0ac4483 — emit_prelink.py:311-322`。
- 主线 unixnu 管线：`UniXNU@68def62 — scripts/unixnu/kernel.py:487-528`、`payload.py:253-274`、`patches.py:35-38`。
- 设备仓：`UniXNU-peridot@04847e0 — board.toml:16,28-74,78-96,114-131,136-143,195-256,258-263`、`configs/peridot_defconfig:19-48`、`patches/xnu/series:1-15`、`scripts/build-gop-legacy-display.py:20-24,247-255,273,343-348,437`、`scripts/ioaccelerator-base-abi-d17ap-24A446.json:4-11`、`scripts/legacy-display-d17ap-24A446.json:1-12`、`scripts/hid-device-24A446-d17ap.json`、`package/PeridotPower.cpp:39-42`、`package/BootLog.c:719`、`package/NativeHidInput.cpp:98-99`、`scripts/make-peridot-adt.py:206,284-288`、`scripts/peridot_shared_cache.py:37-39`。
- 同芯片仓：`sm8635-common@54435c9 — patches/xnu-12377/series:1-2`（仅 2 条 SoC 补丁）。
- V57AP 参考：`fuxi-mrioosts@6e24512 — os-profiles/ios-27.0.1-24A446-v57ap/profile.toml:14-21,24-40,42-48,50-62,64-102,104-106,153-157`；`board.toml:8,181-226,300-322`；`scripts/legacy-display-24A446-v57ap.json:1-12`；`scripts/hid-device-24A446-v57ap.json`、`scripts/hid-event-service-24A446-v57ap.json`、`scripts/usb-xdci-24A446-v57ap.json`、`scripts/usb-xhci-24A446-v57ap.json`；`scripts/data/ioaccelerator-base-abi-24A446-v57ap.json`；`scripts/check-fuxi-pmgr-layout.py`。
- `fuxi-kerfand@5449614 — os-profiles/ios-27.0.1-24A446-v57ap/profile.toml:14-21,30-32,35-37,68,151`；`fuxi-hanzi123-bilp@7ad2052 — os-profiles/ios-27.0.1-24A446-v57ap/profile.toml:31-40`。
- V57AP 关键项补充（§4.8）：`fuxi-mrioosts@6e24512 — board.toml:109-131,181-239,299-322`；`porting.toml:17,87,157,171`；`profile.toml:31-40,50-51,71`；`scripts/legacy-display-24A446-v57ap.json:1-12`、`scripts/data/ioaccelerator-base-abi-24A446-v57ap.json`；`UniXNU@68def62 — scripts/unixnu/devicetree.py:18,263-290,406-410`、`payload.py:323-325`、`scripts/build-fileset-release-reference.py:24-27`。
- 主线文档：`UniXNU@68def62 — docs/zh/devices/fuxi-mrioosts.md:50-56,62-66,137,145,329,820`；`docs/zh/devices/nuwa-lifengfeng05-code.md:63,70,241-243,294,386-387,393,409`。
- 前序报告：`reports/review-20261227/00-综合审查报告.md`、`01-cpu-scheduling.md` ~ `05-upstream-comparison-solutions.md`。
- 克隆日志：`F:\other_project\_refs\clone-iphone17.log`（含 `nuwa-lifengfeng05` 404、`fuxi-mrioosts` 重试记录）。

## 8. 最终建议（一句话可执行）

先做 **Phase 1 主线化（保留 D17AP，2–4 人日）**，把 `peridot/ios27` 的 20 个提交重放到 `upstream/main@fed8ee0` 的新分支上并清掉 4 处重叠文件与 43-bit 补丁的 arch 层污染；主线化验证通过后，再按 **Phase 2–4（约 7.5–14 人日）** 以 `fuxi-kerfand` 的 profile 骨架 + `fuxi-mrioosts` 的 V57AP ABI fixture 把 donor 切到 V57AP（iPhone18,3），期间先不设 `artwork-device-subtype` 跑通最小闭环，再决定是否启用 iPhone 17 身份属性。**不要在未主线化前直接换 V57AP，也不要把换 donor 当作解决卡顿/DPU 的手段。**

---

## 9. 2026-12-29 实机迁移落地结果与评估复盘（已闭环）

截至 **2026-12-29**，本评估规划的 **Phase 1（主线化）+ Phase 2–4（切换至 iPhone 17 / V57AP `ios-27.0.1-24A446-v57ap`）已全部在实机 `cbaedb69`（Poco F6 / SM8635）上跑通并完成终极验证**，系统稳定进入 iOS 27.0.1 桌面并以 **锁定 60 FPS** 持续运行。

### 9.1 仓库归拢与最终三仓架构

所有仓库已统一归拢至 `F:\other_project\UniXNU-Group\`，严格保留了我方领先的解耦三仓与核心子系统：
- **主仓库**：`UniXNU`（`peridot/ios27-mainline @ a18bafb`）
- **SoC 仓库**：`UniXNU-sm8635-common`（`xnu-43bit @ 7885231`，映射 `Adreno735` / `Sm8635Platform` / `GpuMemoryPool.cpp`）
- **设备仓库**：`UniXNU-peridot`（`donor/v57ap @ 054f8b4+`，保留直出 `GopFramebuffer` `sheng-dpu-scanout=2, copy=0`、EPSS `peridot-cpufreq=2`、持久化 `BootLog` 与高清网格摄像头诊断链路）

### 9.2 评估预判 vs 实机落地复盘

| 评估项 | 12-28 预判 | 12-29 实机落地结论 |
| --- | --- | --- |
| **路线顺序（先主线化再换 V57AP）** | 强烈推荐两步拆分、独立回滚 | **完全验证正确**。三仓主线化后顺利叠加 `donor/v57ap`，全程零触碰持久 Android 分区，随时可回滚。 |
| **页大小（4 KiB / 43-bit vs 16 KiB）** | 预判先沿用 4K，再按需切 16K | **实机直接切原生 16 KiB 页（`--page-size 16384`）效果极佳**。配合 `peridot-v57ap-16k-bootstrap-l0.patch` 与 `peridot-v57ap-vm-fault-text-fixup.patch`，直接对齐 V57AP 原生 ABI，无 4K 兼容层阻塞。 |
| **`kits/XnuPrelink` V57AP 符号表** | 预判 `fileset-24A446-v57ap-symbols.json` 已就绪可复用 | **实机发现并修复 2 处致命符号缺陷**：① `0xfffffe000ad4477c` 被误标为 `_on_device_corefile_enabled`（在 DEVELOPMENT 内核返回 1 导致 `corecrypto` FIPS POST `-6072` panic），已修正为 `_pmap_in_ppl`；② `__ZTV12IOUserClient` 缺少 `+16` vtable 起始偏移（导致 `AppleAPFSUserClient` PAC 校验失败、`apfs_boot_util` 挂载卡死），已在 `UniXNU` 与 `UniXNU-peridot` 双仓同步修复。 |
| **V57AP 专属 GPU Addon 与 Trust Cache** | 需替换 D17AP trust cache | **实机证实不可混用 D17AP 文件**。合并 V57AP 官方两份 trustcache（`043-70219-666` + `043-69319-711`）与 owner CDHash 生成 `out/native-metal-build-v57ap-icons/{gpuaddon.bin, owner-trust.bundle}` 后，Metal 与 60 FPS 直出一次性打通。 |
| **`iconservicesagent` 崩溃与 `launchd.plist` 覆写** | 需为 V57AP 单独构建 XPC 缓存 | **实机已彻底修复**。直接从实机 `/dev/block/sda32`（`Rave24A446.V57OS`）只读提取 V57AP 原版 `launchd.plist` + `.sig`，经 `build-icon-service-cache.py` 注入 `FORCE_SOFTWARE_RENDERER=1`、`CI_ENABLE_METAL_GPU=0` 并重签后，Stage 4 挂载成功（`mount4=5/0`），`ReportCrash` 从 172 次彻底清零。 |
| **摄像头自动曝光诊断** | 默认 `auto` 曝光 | **实机发现暗环境下 `auto` 会拉到 `-3.0` 导致严重过曝泛光（锐度仅 `5.1`）**；改用手动曝光 `PERIDOT_CAMERA_EXPOSURE=-5` 后彻底零过曝，锐度提升 19 倍至 `97.2`。 |

### 9.3 最终实机验收对比（`cbaedb69`）

| 指标 | 修复前 415s 基线 (`3bb3a1de77`, 含 trace patch, 无 icon fix) | 最终干净 320s 验证 (`87a8f876de`, 无 trace patch + V57AP icon fix) |
| --- | --- | --- |
| **持久化 `BootLog`** | `20261229-111953-3bb3a1de77\persistent\untagged-1cb02f79` (`t=416s`) | `20261229-120205-87a8f876de\persistent\untagged-1ce97906` (`t=281s`) |
| **GPU Addon & XPC 挂载** | `A files=6 wr=6 ... mount4=1/2`（未挂 XPC） | **`A files=8 wr=8 ... mount4=5/0`（V57AP XPC 成功挂载）** |
| **`ReportCrash` / 异常退出** | `X3 ... b210/0 B172 Report`（172 次崩溃） | **`X3 ... b37/0 B36 Widget`（`ReportCrash` 彻底清零）** |
| **Metal 客户端状态 (`X6`)** | `o21/0/16 n21`（16 次因崩溃关闭） | **`o4/0/0 n4`（0 拒绝、0 崩溃关闭）** |
| **总显示帧 (`val`) / 刷新率** | `val=2173/2173/0`（416s），`vsync hz=60` | **`val=2387/2387/0`（281s 即超越前值），`vsync hz=60`** |
| **Scanout 准备 / UFS 存储** | `prepare failures=0`，`UF failures=0` | **`prepare calls=3831 failures=0`，`UF reads=500323 failures=0`** |
| **系统 I/O 负载 (`IO tot open`)** | `271,547`（大量崩溃重试与 trace 刷屏） | **`102,453`（系统 I/O 噪声直降 62%）** |
| **核心用户态守护进程** | `backboardd(49)`、`SpringBoard(30)` 存活空闲 | **`backboardd(49)`、`SpringBoard(30)` 存活空闲，287 进程稳定** |
| **摄像头画质（曝光 / 锐度）** | `auto (-3.0)`，过曝削顶糊屏，`lap=5.1` | **`-5.0` 手动曝光，`>=124: 0.0%`，锐度 `lap=97.2`** |

### 9.4 最终结论更新

**peridot 迁移到「上游主线 + iPhone 17 (V57AP) iOS 27.0.1（原生 16 KiB 页）」已全面完成并通过真机闭环验证。** 当前基线 `v57ap-clean-320s`（`image_sha256: 87a8f876ded746a2e6534799aab8dae484d89f11163935865cbbee8a6140ff59`）已可作为后续外设驱动同步（如 `CheeseMashiro` 的高通总线、USB 串口、背光、电池、Wi-Fi/音频等 Phase 1–5 增量合入）的稳定起点。