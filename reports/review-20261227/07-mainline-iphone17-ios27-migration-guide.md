# 07 — peridot「主线化 → iPhone 17 (V57AP) iOS 27」迁移操作手册（Runbook）

> 文档日期：2026-12-28（Asia/Shanghai）。
> 承接：`reports/review-20261227/06-mainline-iphone17-ios27-migration-assessment.md`（评估报告）。
> 定位：**可执行操作手册**。所有路径、字段、脚本名、行号均已按当前实际仓库核对；**以当前 HEAD 为准，执行前请用 §1.6 的 grep 命令重新核对行号**（06 报告写于 `68def62/04847e0`，其行号已漂移，例如 `profiles/os/ios-27.0.1-24A446/patches/xnu/series` 中 `vm-apple-protect-decrypt-err.patch` 已从 06 记录的第 12 行漂到第 14 行）。
> 本手册**只读描述**迁移步骤；编写时未改动源码/配置、未构建、未上机、未运行 fastboot/adb。

**引用缩写（全文通用，均为本轮实测 commit）**

| 缩写 | 仓库 @ commit | 说明 |
| --- | --- | --- |
| `MAIN` | `UniXNU@b0547c4`（`peridot/ios27`，2026-12-28 12:31:35 +0800） | 当前主仓工作树 `F:\other_project\UniXNU` |
| `UP` | `upstream/main@fed8ee0`（2026-12-27 21:16:16 +0800） | 当前 `upstream/main` |
| `DEV` | `UniXNU-peridot@ba893bc`（`main`，2026-12-28 12:29） | 设备仓 `F:\other_project\UniXNU-peridot` |
| `SOC` | `UniXNU-sm8635-common@54435c9`（`main`，工作树干净） | 芯片公共仓 `F:\other_project\UniXNU-sm8635-common` |
| `M27` | `fuxi-mrioosts@6e24512`（2026-12-25，浅克隆） | 最完整的 fuxi V57AP 参考仓 |
| `KERFAND` | `fuxi-kerfand@5449614`（2026-12-27，浅克隆） | 第二个 fuxi V57AP 参考仓（`extra_args` 形状以此为骨架） |
| `HANZI` | `fuxi-hanzi123-bilp@7ad2052`（2026-12-13，浅克隆） | 较早 fuxi 参考仓（与 M27 同为 LTO + reviewed_fixture 形状） |

其余参考仓：`fuxi-mpcnature@9c81160`、`fuxi-ljhhkx529@0645bfd`、`fuxi-chipppppppps@33d132c`（均在 `F:\other_project\_refs\`，浅克隆，只读）。`nuwa-lifengfeng05-code` 未克隆（`clone-iphone17.log` 记录 404），D94AP 仅用 `MAIN` 文档对照。

---

## 0. 快速索引（TL;DR）

- **推荐路径 A**：先主线化（保留 D17AP，新分支 `peridot/ios27-mainline`），门禁通过后再决定是否换 V57AP donor（新分支 `donor/v57ap`）。**不推荐**先换 donor（B）或整树 merge（C）。
- **当前基线**：`MAIN` 相对 `UP` 为 **21 ahead / 10 behind**（merge-base `4a9aab7`，diff `69 files changed, 6890 insertions(+), 267 deletions(-)`）；工作树只多一个未跟踪的 06 报告（本 07 写完后是第二个）；`DEV` 工作树干净。
- **冲突面只有 4 个文件**：`.gitmodules`、`drivers/ArmCpu`、`drivers/GopFramebuffer`、`profiles/arch/arm64e/patches/xnu/series`；其余 20 个本地提交的主题改动与 `UP` 的 10 个提交互不重叠，可逐条 `cherry-pick`。
- **主线化必做的 5 件事**：① 丢弃 06 文档/报告类提交与旧 merge 提交；② arch series 保持 `UP` 版本，把 43-bit 三补丁下沉 `SOC`；③ 删除 peridot profile series 第 14 行（`UP` 已把 `vm-apple-protect-decrypt-err.patch` 移入根 `patches/xnu-12377/` 并由 arch series 应用）；④ `scripts/unixnu` 三处 peridot 硬编码改为 opt-in（`kernel.py:494-503`、`payload.py:253-275`、`patches.py:35-38`）；⑤ 子模块：`ArmCpu` 把 `026a955` rebase 到 `UP` 的 `3c8744f`，`GopFramebuffer` 放弃主仓 fork pin（设备仓 `drivers/GopFramebuffer` 快照已覆盖主仓子模块），`RamBlock` 保留 `d35966b`。
- **V57AP 只换 OS profile，不换硬件**：profile 放设备仓 `os-profiles/ios-27.0.1-24A446-v57ap/`（主线 `profiles.py:57-61` 原生支持），板级差异写 `board.toml [os_overrides."ios-27.0.1-24A446-v57ap"]`。
- **不要照抄 M27 的 `build_release_reference_lto` / `reviewed_fixture_check` / `reviewed_fixture`**：`MAIN` 与 `kits/XnuPrelink` 全文 grep 0 命中，主线不读这些键（本轮实测）。
- **V57AP ABI 与 D17AP 的地址空间完全不同**：D17AP fixture 在 `0xfffffff0…`（slide 0），V57AP 在 `0xfffffe00…`（`collection_slide=0x1f000000000`）；所有硬编码 `0xfffffff000000000` 的脚本、fixture、断言都要按 profile 参数化。

---

## 1. 文档说明

### 1.1 目标

1. 把 `peridot/ios27` 的 21 个本地提交以最小、可复核的粒度迁到 `upstream/main` 之上，产出 **D17AP 仍可构建/可上机** 的 `peridot/ios27-mainline`（阶段 M1）。
2. 在主线化后的树上，以 **iPhone 17（V57AP，iPhone18,3，chip_id 33104，board_id 8）** 为 donor 建立 V57AP OS profile（M2）、替换 ABI fixture 与显示/GPU 绑定（M3）、完成用户态/配对/板级回归（M4）。
3. 全程保持 `peridot/ios27` 与 `DEV@ba893bc` 原样可回滚；每个阶段可独立回滚。

### 1.2 范围

- 仓库：`MAIN`（`UniXNU`）、`DEV`（`UniXNU-peridot`）、`SOC`（`UniXNU-sm8635-common`，只接收 43-bit 补丁下沉）。
- 内容：分支/tag 与基线冻结、20 个有效本地提交的取舍与冲突处理、`scripts/unixnu` 去硬编码、V57AP profile 与 policies、ABI fixture/显示/GPU 脚本绑定、`board.toml` 的 `os_overrides`、配对 pin 重生成、上机验证流程与失败排查、回滚、B1–B11 验证清单。

### 1.3 非目标（明确不做）

- **不修复卡顿、DPU/显示链路、GPU、CPU 单核/调度根因**（那是 01–05 报告的领域任务）。
- 不改 `DEV/package/*` 的硬件驱动逻辑（ArmCpu/PeridotPower/GpuPowerProbe/LegacyDisplaySupport27 的算法本体），只做 donor/ABI 绑定参数化。
- 不刷机、不改 `super`/`userdata`/`vbmeta`/任何持久分区；不提交 Apple IPSW/固件/镜像。
- 不做 D94AP（`nuwa-lifengfeng05-code`）迁移；只保留对照结论。

### 1.4 术语

| 术语 | 含义（结合本项目） |
| --- | --- |
| donor | 提供 iOS 27 OS 用户态、文件集/prelink 布局与 ABI 的 Apple 设备；D17AP（iPhone 14,5 / iPhone 13）、V57AP（iPhone18,3 / iPhone 17）、D94AP（文档写作 iPhone17,2 / nuwa） |
| OS profile | `profiles/os/<name>/` 或设备仓 `os-profiles/<name>/`，定义 IPSW、kernelcache 固定哈希、slide、prelink 参数、roots、ADT 身份 |
| fileset / prelink | 主线把 `DEVELOPMENT` 内核与 fileset kernelcache 做符号/布局配对（XnuPrelink），生成可加载的 `kernel.macho` |
| ABI fixture | 从 donor kernelcache 抽取的类布局 JSON（IOAcceleratorES 168 槽、legacy-display、hid-device 等），脚本据此生成 opaque 存储与 vtable |
| pairing pin | `helpers/pairing-pin/aligned-kernel.map.json`，把 fileset 里的函数地址映射到 native 内核；native 布局变化会让 pin 失效 |
| `text_fixups` | `/chosen/text-fixups`：对 OS 卷内已签名但只读的文本按（文件名,偏移,原值,新值）做换值；schema 2 由 `devicetree.py` 写入 |
| `os_overrides` | `board.toml` 中 `[os_overrides."<profile>"]` 表，仅对该 OS profile 合并在板级之上（`profiles.py:72-83`） |
| `device:` 前缀 | 路径解析到设备仓（profile `regression_policy` 与 archive 命令均支持） |
| SM8635 / Adreno 735 | peridot 的 SoC（Poco F6 / Redmi Turbo 3）；GPU 为 gen7_11_0（与 Adreno 740 共用 A7XX GMU 家族） |

### 1.5 基线快照（2026-12-28 实测）

| 项 | 值 |
| --- | --- |
| `MAIN` 分支/HEAD | `peridot/ios27` @ `b0547c4`（`docs: record PID1 fcntl/spawn diagnostics and rebuilt entry`） |
| `MAIN` 工作树 | 仅 `?? reports/review-20261227/06-mainline-iphone17-ios27-migration-assessment.md`（07 写入后新增一项） |
| `MAIN` 相对上游 | `git rev-list --left-right --count upstream/main...HEAD` = `10 21`；merge-base `4a9aab7`；`git diff --stat upstream/main...HEAD` = `69 files changed, 6890 insertions(+), 267 deletions(-)` |
| `UP` | `fed8ee0`（2026-12-27 21:16:16 +0800）；`profiles/os/` 仅有 `ipados-17.7.11-21H461`、`ipados-26.5.2-23F84`、`ipados-27.0.1-24A446`、`macos-27.3-26C5035r`，**无 `ios-27.0.1-24A446`** |
| `DEV` | `main` @ `ba893bc`，工作树干净（`git status --short` 空） |
| `SOC` | `main` @ `54435c9`，工作树干净；`patches/xnu-12377/series` 当前仅 1 项 `bcm2837-43bit-va.patch` |
| `kits/XnuPrelink` | `MAIN` 与 `UP` 均指向 `0ac4483`；工作树 `fixtures/` 有 `fileset-24A446-v57ap-symbols.json`（`MAIN@b0547c4 — kits/XnuPrelink/fixtures/fileset-24A446-v57ap-symbols.json:3326-3332`，`sites[0] site=0xfffffe000812db68 → _unixnu_kernel_stack_shift`） |
| 参考仓 | 见文首缩写表；均位于 `F:\other_project\_refs\` |
| 12-28 upstream fetch | 之前两次 `git fetch` 失败，未确认 12-28 上游是否有新提交（B1）；执行 Phase 0 时重新拉取 |

**D17AP profile 当前关键值**（`MAIN@b0547c4 — profiles/os/ios-27.0.1-24A446/profile.toml`）：

- `:17` IPSW URL；`:18` product `iPhone14,5`；`:21` device_class `d17ap`；`:22` chip_id `33040`；`:23` board_id `10`；`:24` fetch 4 项；`:37` kernelcache `d99b7719…`；`:38` slide `-0x1000000`；`:40` `early_security_init = "com.apple.driver.AppleMobileFileIntegrity=0xfffffff008e98cac"`；`:44` `extra_args = ["--fileset-reference", "build/xnu/fileset-reference/...noctf", "--allow-missing"]`；`:45` roots 32 项（含 `com.apple.iokit.IOHIDEventDriver`，不含 `AppleKeyStoreState` 同名 root）；`:53-55` ADT root `iPhone14,5/D17/D17AP`；`:62` `crypto-hash-method = "sha2-384"`；`:70` `amfi-only-platform-code = 1`；`:123-126` root 卷 SHA/UUID（`os_volume_uuid=B08D232D-F181-419C-A87D-CE38D6352193`、`systemos_volume_uuid=0EC65A97-…`）。

**fuxi 参考仓中与 V57AP 直接可用的材料**：

- `M27@6e24512 — os-profiles/ios-27.0.1-24A446-v57ap/profile.toml:1-157`（完整 profile；但 `:31` `build_release_reference_lto`、`:34-35` `reviewed_fixture_check/reviewed_fixture` 是 fuxi 私有键，**不要抄**）。
- `KERFAND@5449614 — os-profiles/ios-27.0.1-24A446-v57ap/profile.toml:18-40`（`extra_args` 含 `--fileset-reference`，形状与主线一致）。
- `M27@6e24512 — scripts/data/ioaccelerator-base-abi-24A446-v57ap.json`、`scripts/legacy-display-24A446-v57ap.json`、`scripts/hid-device-24A446-v57ap.json`、`scripts/hid-event-service-24A446-v57ap.json`、`scripts/usb-xdci-24A446-v57ap.json`、`scripts/usb-xhci-24A446-v57ap.json`。
- `M27@6e24512 — scripts/policies/ios-27.0.1-24A446-v57ap/`（`OS/`、`SystemOS/` 的 `manifest.header.bin`、`trusted-key.bin`、`verification.json` 与 `prelink-regression.json`）。
- `M27@6e24512 — board.toml:109-131`（text_fixups）、`:181-241`（kernel_args）、`:299-322`（ADT product 与圆角）。

### 1.6 行号漂移与重新定位（每次动手前先跑）

PowerShell（`pwsh`/Windows PowerShell 5.1 通用；**不要在本手册的 PowerShell 片段里用 `&&`**）：

```powershell
$MAIN = 'F:\other_project\UniXNU'
$DEV  = 'F:\other_project\UniXNU-peridot'
# 例：重新核对 profile 字段
Select-String -Path "$MAIN\profiles\os\ios-27.0.1-24A446\profile.toml" -Pattern '^(name|url|product|device_class|chip_id|board_id|slide|early_security_init|extra_args|roots|kernelcache_sha256|regression_policy)\s*='
# 例：重新核对主线硬编码
Select-String -Path "$MAIN\scripts\unixnu\kernel.py","$MAIN\scripts\unixnu\payload.py","$MAIN\scripts\unixnu\patches.py" -Pattern 'peridot|PERIDOT|geniext|pairing-pin'
# 例：重新核对设备仓脚本中的 D17AP 绑定
Select-String -Path "$DEV\scripts\build-gop-legacy-display.py","$DEV\scripts\build-adreno740-accelerator.py","$DEV\scripts\peridot_shared_cache.py" -Pattern 'd17ap|D17AP|0xfffffff|KERNEL_ADDRESS_MIN'
```

WSL/bash（在 `/mnt/f/other_project/UniXNU` 下）：

```bash
git grep -n 'PERIDOT_USER_VA_43BIT\|pairing-pin\|fileset-24A446-v57ap-symbols' HEAD -- scripts profiles kits/XnuPrelink/fixtures
git -C /mnt/f/other_project/UniXNU log -1 --format='%h %ci %s' && git -C /mnt/f/other_project/UniXNU-peridot log -1 --format='%h %ci %s'
```

### 1.7 前置条件

| 项 | 要求 / 检查命令 | 依据 |
| --- | --- | --- |
| Git | `git --version`；`$MAIN`、`$DEV`、`$SOC` 均可访问；远端 `upstream`、`origin` 已配置 | 本轮 `git -C $MAIN remote -v` 可用 |
| 磁盘备份 | 至少预留可容纳三仓 + WSL 构建树的空间；Phase 0 创建 tag/bundle | — |
| Python | 3.13（主线 CI 使用；`macos.yml:130` 以 `python3 -m unittest discover -s scripts/unixnu -p 'test_*.py' -v` 跑测试） | `MAIN@b0547c4 — .github/workflows/macos.yml:116-120,130` |
| WSL 构建树 | WSL Ubuntu；纯核心 port 树 `/home/sypw/.cache/peridot27/port`；设备仓经 `-D /mnt/f/other_project/UniXNU-peridot` 传入；辅助脚本放 `/home/sypw/.cache/peridot27/helpers/`；命令经 `unshare -Ur -m /home/sypw/.cache/peridot27/ns` 运行 | `DEV@ba893bc — docs/device-tests/incremental-build-boundaries.md:7-13` |
| UEFI 仓 | `..\Mu-Silicium`（`package.sh --uefi ../Mu-Silicium`） | `DEV@ba893bc — docs/upstreaming.md:97-104` |
| IPSW | 官方 `24A446` 两个 IPSW：D17AP（现有 `out/ipsw/24A446/`）与 V57AP（`https://updates.cdn-apple.com/2026FallFCS/052dd27b-a831-4746-b00a-2e6a7f5a5586/iPhone18,3_27.0.1_24A446_Restore.ipsw`） | `M27@6e24512 — os-profiles/ios-27.0.1-24A446-v57ap/profile.toml:14` |
| 数据 ramdisk | `--data-ramdisk .local-inputs/data/peridot-24A446.dbr`（helpers 的 payload 构建要求） | `DEV@ba893bc — docs/device-tests/incremental-build-boundaries.md:11` |
| 真机 | peridot 串号 `cbaedb69`；摄像头可选 `scripts/peridot-gridcam-hd.py` | `DEV@ba893bc — docs/debugging-playbook.md:8-9` |

### 1.8 安全边界（强制，摘自设备仓 `AGENTS.md` 与 playbook）

- **只做临时 `fastboot boot`**：严禁 `fastboot flash`，不改 `super`、`userdata`、`vbmeta` 或任何持久启动分区（`DEV@ba893bc — docs/debugging-playbook.md:7`）。
- **唯一真机入口**：`scripts/peridot-timed-test.py`，工作目录必须是 `UniXNU-peridot` 根目录；`peridot_fastboot.py` 是底层模块（`Session.check_product(expected='peridot')` 发 `getvar:product` 并要求精确 `OKAYperidot`，`DEV@ba893bc — scripts/peridot_fastboot.py:102,146-148`），`peridot-timed-test.py` 导入它（`DEV@ba893bc — scripts/peridot-timed-test.py:12`）。
- 不得把 `Too many links` 当镜像被接受；只认官方 `system-volume-auth-blob`（208 字节）；**禁止发明** `root-snapshot-name` / `boot-nonce` / `apfs-preboot-uuid` / `boot-manifest-hash`（`DEV@ba893bc — AGENTS.md`；`MAIN@b0547c4 — docs/zh/porting/peridot-root-auth.md:20-26`）。
- 真机结果以持久 BootLog 主证据为准；摄像头帧不得与 BootLog 投票合并（`DEV@ba893bc — docs/debugging-playbook.md:9-13`）。
- 不提交 Apple IPSW/镜像/固件到任何仓库。
- 恢复流程：先停 fastboot 客户端，再停 ADB/诊断；不要盲目循环 Hub 口（`DEV@ba893bc — scripts/recover-peridot-fastboot.ps1`、`AGENTS.md`）。

### 1.9 构建入口（当前真实流程与禁止项）

- **禁止** `scripts/build-peridot-wsl.sh` 旧流程：它把设备仓覆盖进 port 根并 `-D .`，破坏 format 2 核心/设备分层（`DEV@ba893bc — docs/device-tests/incremental-build-boundaries.md:8`；该页 `:7-13` 规定固定入口）。
- **正式/CI 路径**（`unixnu release` 驱动 `package.sh` 的 deps/preflight/patches/build/pack/verify，`DEV@ba893bc — scripts/package.sh:4,10`；验证命令见 `DEV@ba893bc — docs/upstreaming.md:97-104`）：

```powershell
# PowerShell：在 MAIN 根目录（正式构建入口在设备仓，但 status/porting 校验在 MAIN）
$MAIN = 'F:\other_project\UniXNU'; $DEV = 'F:\other_project\UniXNU-peridot'
git -C $MAIN ls-files scripts/package.sh | Out-Null
# WSL 中（在 /mnt/f/other_project/UniXNU 目录）：
```

```bash
# bash (WSL)，来自 docs/upstreaming.md:97-104
cd /mnt/f/other_project/UniXNU
./unixnu defconfig peridot_defconfig -D ../UniXNU-peridot
./unixnu fetch -D ../UniXNU-peridot
./unixnu status --json -D ../UniXNU-peridot
./unixnu tree -D ../UniXNU-peridot
python3 scripts/porting-record.py check --device ../UniXNU-peridot
scripts/package.sh --check --os ios-27.0.1-24A446
scripts/package.sh --os ios-27.0.1-24A446 --page-size 4k --gpu-backend m2v --uefi ../Mu-Silicium
```
  注：`scripts/porting-record.py` 在 `MAIN`（不是在 `DEV`），子命令 `check --device`（`MAIN@b0547c4 — scripts/porting-record.py:258-262`）。
- **开发迭代路径**（无改动一轮约 100 s；`unixnu tree` + `unixnu kernel` 等，`DEV@ba893bc — docs/device-tests/incremental-build-boundaries.md:15-40`）：helpers `peridot-tree-kernel.sh`（tree+kernel）、`build-payload-diag.sh`（payload，需 `--data-ramdisk .local-inputs/data/peridot-24A446.dbr`）、`build-bootimg-diag.sh`（payload+bootimg），经 `unshare -Ur -m /home/sypw/.cache/peridot27/ns` 运行。
- **源码同步铁律**：修改 `UniXNU` 或 `UniXNU-peridot` 后，必须同步到 WSL 缓存树 `/home/sypw/.cache/peridot27/port/` 与 `/home/sypw/.cache/peridot27/helpers/aligned-pack/entry-root/pack/`；复杂 WSL 命令写成 `.sh`/`.py` 再 `wsl -e bash /mnt/...`（`DEV@ba893bc — docs/debugging-playbook.md:31-32`）。
- **构建门禁**（`DEV@ba893bc — docs/device-tests/incremental-build-boundaries.md:63-66`）：

```bash
python3 scripts/peridot_build_gate.py <kernel.macho> <kernel.json>
python3 scripts/peridot_build_gate.py <kernel.macho> <kernel.json> --allow-unqualified
```

- 补充：`unixnu tree` 会把 `MAIN/scripts`、`SOC/scripts`、`DEV/scripts` 递归复制进 `<tree>/scripts`（后者覆盖前者），并在 `<tree>/drivers|kits` 链接模块（`MAIN@b0547c4 — scripts/unixnu/tree.py:3-6,30-43,85-92`）；设备仓自带 `drivers/GopFramebuffer`、`drivers/Adreno740`、`drivers/AdrenoMetal`、`drivers/DarwinBoot` 快照，优先级高于主线子模块（`MAIN@b0547c4 — scripts/unixnu/feeds.py:150,181-185`、`scripts/unixnu/components.py:69`）。

---

## 2. 迁移总览

### 2.1 阶段流程图

```mermaid
flowchart LR
  M0["M0 冻结基线<br/>tag + bundle + 记录哈希"] --> M1["M1 主线化（保留 D17AP）<br/>peridot/ios27-mainline"]
  M1 --> G1{"M1 门禁<br/>主机测试 + unixnu tree +<br/>D17AP prelink/构建通过"}
  G1 -- 否 --> RB1["回滚到 tag"]
  G1 -- 是 --> M2["M2 V57AP profile<br/>device:os-profiles + policies"]
  M2 --> G2{"M2 门禁<br/>ipsw fetch + prelink 试跑 +<br/>段余量/policy 校验"}
  G2 -- 否 --> RB2["删除 profile/恢复 D17AP<br/>（board.toml 切回）"]
  G2 -- 是 --> M3["M3 ABI fixture/显示/GPU<br/>IOAccelerator/legacy/HID/PMGR"]
  M3 --> G3{"M3 门禁<br/>ABI 校验 + 构建门禁 +<br/>首次临时启动"}
  G3 -- 否 --> RB3["回退 fixture/board 改动<br/>保留 M1/M2"]
  G3 -- 是 --> M4["M4 用户态/配对/板级回归<br/>pairing pin + ADT + 上机"]
  M4 --> DONE["交付：可回滚的 V57AP donor 实验线"]
```

### 2.2 分支与 tag 模型

| 仓库 | 冻结 tag（Phase 0 创建） | 新工作分支 | 保留策略 |
| --- | --- | --- | --- |
| `MAIN` | `peridot-d17ap-baseline-20261228` → `b0547c4`；另建 `upstream-fed8ee0-20261228` 指向 `UP`（可选） | `peridot/ios27-mainline`（从 `UP`） | `peridot/ios27` 不再接收主线化改动（只作 D17AP 对照/回滚）；06/07 报告留在原分支工作树/独立 docs 提交 |
| `DEV` | `peridot-device-baseline-20261228` → `ba893bc` | `donor/v57ap`（从 `ba893bc`） | `main` 保持可用；V57AP 改动优先通过 `os-profiles/` + `os_overrides` 叠加 |
| `SOC` | `sm8635-baseline-20261228` → `54435c9` | `xnu-43bit` | 只下沉 43-bit 相关 3 个补丁；不改其他 |

规则：**不 merge 旧 `peridot/ios27` 整树**（会带回 reports 与旧 merge 提交）；对 `peridot/ios27` 的任何修复都用 `git cherry-pick <sha>` 定向搬运；每个阶段结束在对应分支打 `m1-mainline-done-YYYYMMDD` 等轻量 tag。

### 2.3 各阶段输入/输出/门禁/回滚一览表

| 阶段 | 目的 | 输入 | 输出（提交/产物） | 门禁（可验证） | 工时估计 | 风险等级 | 独立回滚 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **M0 冻结** | 可回滚起点 | 两仓工作树 | tag、bundle、`out/ipsw`/entry 哈希记录、子模块 fork 差异记录 | tag 存在、`git status` 仅已知未跟踪文件、bundle `git bundle verify` 通过 | 0.5 人日 | 低 | 是（删除 tag/分支即可） |
| **M1 主线化（D17AP）** | 20 个有效提交迁到 `UP`，D17AP 可构建 | `UP@fed8ee0` + `peridot/ios27` 提交 | `peridot/ios27-mainline` 分支（约 15–17 个 cherry-pick/整理提交）+ `SOC` 43-bit 分支提交 | 主机 unittest/`porting-record check`/`unixnu tree`/`unixnu status`/D17AP `unixnu kernel` 通过（不要求上机） | 2–4 人日 | 中 | 是（当前分支未上线） |
| **M2 V57AP profile** | 建立 V57AP OS profile 与 policies | V57AP IPSW、M27/KERFAND profile、policy | `DEV/os-profiles/ios-27.0.1-24A446-v57ap/`、`MAIN/scripts/policies/ios-27.0.1-24A446-v57ap/`、`board.toml` os_overrides | `ipsw fetch` 哈希匹配、prelink 试跑产出 `kernel.json`、B4/B5 记录、`porting-record check` 通过 | 2–3 人日 | 中高（B4/B5 未知） | 是（profile 与 override 删除即回 D17AP） |
| **M3 ABI/显示/GPU** | 换 V57AP fixture 与脚本参数化 | M27 fixtures、V57AP 符号/类布局 | fixture 副本、脚本改动、`text_fixups`、bootargs 清理 | ABI 校验脚本通过、`peridot_build_gate.py` 通过、首次临时启动无 ABI panic | 3–6 人日 | 高（B4/B6/B7） | 部分（需按文件回退 fixture/board） |
| **M4 用户态/配对/板级回归** | 桌面闭环验证 | M3 镜像、真机 | pairing pin 新版本、ADT/identity 修正、上机记录 | 持久 BootLog 到桌面/图标/壁纸，无已知 panic | 3–5 人日 + 上机轮次 | 高 | 是（回 D17AP 分支/tag） |

总工时：**约 10.5–18.5 人日**（不含硬件不可控停顿与真机复现轮次）。

---

## 3. Phase 0 — 冻结基线（M0）

**预计工时 0.5 人日｜风险：低｜可独立回滚：是**

### 3.1 精确命令（PowerShell，兼容 5.1/7）

```powershell
$MAIN = 'F:\other_project\UniXNU'
$DEV  = 'F:\other_project\UniXNU-peridot'
$SOC  = 'F:\other_project\UniXNU-sm8635-common'
$BK   = 'F:\other_project\_refs\baseline-backup-20261228'
New-Item -ItemType Directory -Force -Path $BK | Out-Null

# 1) 记录当前状态（任何未提交改动都不要丢）
git -C $MAIN status --short | Tee-Object -FilePath "$BK\main-status.txt"
git -C $DEV  status --short | Tee-Object -FilePath "$BK\dev-status.txt"
git -C $SOC  status --short | Tee-Object -FilePath "$BK\soc-status.txt"
git -C $MAIN rev-parse HEAD upstream/main | Tee-Object -FilePath "$BK\main-heads.txt"
git -C $MAIN log -1 --format='%h %ci %s' upstream/main | Tee-Object -FilePath "$BK\upstream-head.txt"

# 2) 冻结 tag（轻量、本地，不推送）
git -C $MAIN tag peridot-d17ap-baseline-20261228 b0547c4
git -C $MAIN tag upstream-fed8ee0-20261228 upstream/main
git -C $DEV  tag peridot-device-baseline-20261228 ba893bc
git -C $SOC  tag sm8635-baseline-20261228 54435c9

# 3) bundle 备份（只读快照，不动工作树）
git -C $MAIN bundle create "$BK\UniXNU-peridot-ios27-20261228.bundle" peridot/ios27
git -C $MAIN bundle verify "$BK\UniXNU-peridot-ios27-20261228.bundle"
git -C $DEV  bundle create "$BK\UniXNU-peridot-device-20261228.bundle" main
# 注：仅包含已提交对象；06/07 是未跟踪文件，须用文件复制另行备份
Copy-Item "$MAIN\reports\review-20261227\*.md" $BK -Force

# 4) 记录现有构建产物哈希（选择最近成功轮次目录）
Get-ChildItem "$DEV\out\artifacts\driver-fileset" -Directory | Sort-Object LastWriteTime -Descending | Select-Object -First 5 Name,LastWriteTime | Format-Table -AutoSize
# 对选定目录中的镜像与 entry.json 记录哈希（把 <DIR> 替换成上一步输出的目录名）
Get-ChildItem "$DEV\out\artifacts\driver-fileset\<DIR>" -File | Where-Object { $_.Name -match 'entry\.json$|\.img$' } | ForEach-Object { Get-FileHash $_.FullName -Algorithm SHA256 } | Format-Table Hash,Path | Out-File "$BK\artifacts-hash.txt"

# 5) 确认 upstream 是否有新提交（12-28 之前 fetch 失败过）
git -C $MAIN fetch upstream origin 2>&1 | Tee-Object -FilePath "$BK\fetch-20261228.log"
git -C $MAIN log --oneline --decorate -12 upstream/main | Tee-Object -Append -FilePath "$BK\fetch-20261228.log"
# 若 fetch 仍失败，用 ls-remote 只读探测：
git -C $MAIN ls-remote upstream refs/heads/main 2>&1 | Tee-Object -Append -FilePath "$BK\fetch-20261228.log"
```

> 若 `fetch` 成功且 `upstream/main` 前进：**在 M1 新分支上从新的 `upstream/main` 出发**，并重跑 `git -C $MAIN diff --stat upstream/main...peridot/ios27` 记录新的交集文件清单（下面 §4.2 的“4 个重叠文件”以新 diff 为准）。

### 3.2 核对 sypw233 fork 与官方子模块包含关系（B9，本轮已首测）

```powershell
# 主仓 gitlink 与上游对照
git -C $MAIN submodule status drivers/ArmCpu drivers/GopFramebuffer drivers/RamBlock drivers/Adreno740
git -C $MAIN ls-tree HEAD drivers/ArmCpu drivers/GopFramebuffer drivers/RamBlock drivers/NativeIOA2Audio drivers/Adreno740
git -C $MAIN ls-tree upstream/main drivers/ArmCpu drivers/GopFramebuffer drivers/RamBlock drivers/NativeIOA2Audio drivers/Adreno740

# 子模块内做左右差异（把 <UPSTREAM_SHA> 与 <FORK_SHA> 替换为上面 ls-tree 的输出）
git -C "$MAIN\drivers\ArmCpu"          log --oneline --left-right <UPSTREAM_ARMCPU_SHA>...<FORK_ARMCPU_SHA>
git -C "$MAIN\drivers\GopFramebuffer"  log --oneline --left-right <UPSTREAM_GOP_SHA>...<FORK_GOP_SHA>
git -C "$MAIN\drivers\RamBlock"        log --oneline --left-right <UPSTREAM_RAM_SHA>...<FORK_RAM_SHA>
git -C "$MAIN\drivers\ArmCpu" merge-base <UPSTREAM_ARMCPU_SHA> <FORK_ARMCPU_SHA>
git -C "$MAIN\drivers\GopFramebuffer" merge-base <UPSTREAM_GOP_SHA> <FORK_GOP_SHA>
```

**本轮实测结果（2026-12-28，可直接作为 M0 记录基线）**：

| 子模块 | 主仓 gitlink（HEAD） | `UP` gitlink | fork 独有提交 | 上游独有提交 | merge-base |
| --- | --- | --- | --- | --- | --- |
| `drivers/ArmCpu` | `026a9550cf5d9c7ccd494eb7b38a1e76b7ef9728` | `3c8744fc103254033712706f8c45d31d4e386a72` | `026a955`（`feat(smp): clean CPU data for secondary cores and add SPI GIC diagnostics`，`ArmCpu.cpp` +49/−3） | `cec5600`（默认开 `smp=1`/ipi 默认值 #15）、`3c8744f`（IRQ storm 防护 #16） | `13a27d44b1693cfe9073af6ab6264f8a307eccf7` |
| `drivers/GopFramebuffer` | `02af01e6e006a95795f37dffb5fe5361cf8defa0` | `526b52c107b3ed530683c0ae14dde0e400f4d24b` | `133c815`、`02af01e`（`NativeLegacyDisplay.cpp` +123/−19 共 2 提交） | `3d84569`、`3ff6eb4`、`379eaa8`、`94af491`、`0e2a917`、`526b52c`（合并提交） | `c24022f03d812b2d7637825fe3e91896d6bba100` |
| `drivers/RamBlock` | `d35966b1d71d37230da3d45397a3d464768ba1b3` | `847e7207056bd9d2b93543b43cc272fdf6ebf57d` | `d35966b`（1 提交） | 0（`847e720` 是 `d35966b` 的祖先） | `847e720` |
| `drivers/Adreno740` | `0bd6c5e4528833401bd635224862c3f111587866` | `9bf9160945029173f2c64a688f8caed8d74927c5` | 未比较（无本地 fork remote 记录） | — | — |
| `kits/XnuPrelink` | `0ac4483f0ae82dda136c6fb831e43ddeb7924c30` | 同左 | 0 | 0 | `0ac4483` |

补充（本轮实测）：

- `git -C $MAIN diff upstream/main...HEAD -- .gitmodules` 只改了 3 条 URL（`ArmCpu`、`GopFramebuffer`、`RamBlock` 从 `UniXNU/*` 改为 `sypw233/*`）。
- 设备仓自带 `drivers/GopFramebuffer` 快照（`DEV@ba893bc — drivers/GopFramebuffer/NativeLegacyDisplay.cpp:400-408,456,1255,2134`）已包含 fork 的 `sheng-` 别名与 60Hz 逻辑，且设备仓优先级高于主线子模块（`MAIN@b0547c4 — scripts/unixnu/feeds.py:150,181-185`、`components.py:69`）。
- 设备仓 `feeds.toml` 只对 `sm8635`（`local = "../UniXNU-sm8635-common"`，`DEV@ba893bc — feeds.toml:19-22`）与 `ShengUfs` 做了显式 source，其余快照在注释里列明（`feeds.toml:5-13`）。

### 3.3 M0 验收清单

- [ ] 四个 tag 存在：`git -C $MAIN tag -l 'peridot-d17ap-baseline-20261228'`、`git -C $DEV tag -l`、`git -C $SOC tag -l`。
- [ ] `UniXNU-peridot-ios27-20261228.bundle` 通过 `git bundle verify`；06/07 报告已复制到 `$BK`。
- [ ] `$BK\artifacts-hash.txt` 已记录桌面轮当前成功镜像 SHA。
- [ ] `$BK\fetch-20261228.log` 已记录 `upstream/main` 是否前进；若前进，记录新的 merge-base 与重叠文件清单。
- [ ] 记录子模块左右差异（§3.2 表）到 `$BK\submodule-left-right.txt`。

---

## 4. Phase 1 — 主线化（M1，保留 D17AP）

**预计工时 2–4 人日｜风险：中｜可独立回滚：是**

### 4.1 本地 21 个提交分组与处理建议

本地提交列表（`git -C $MAIN log --oneline upstream/main..peridot/ios27`，按时间升序编号）：

| # | 提交 | 主题 | 处理建议 | 说明 / 冲突面 |
| --- | --- | --- | --- | --- |
| 1 | `c4fa069` | iOS 27 profile + 共享 XNU 补丁 + CLI hooks（44 文件 +3831/−27） | **cherry-pick，冲突解决后改写** | 唯一大提交。冲突：`profiles/arch/arm64e/patches/xnu/series`（保留 `UP` 版）；删除 profile series 第 14 行；将 3 个 43-bit 补丁移出主仓（先复制进 `SOC`，见 §4.4） |
| 2 | `8084890` | WSL 复用 bundled toolchain shims（`scripts/linux/prepare-xnu.py` + `scripts/unixnu/kernel.py:52 +133` + tests） | cherry-pick | 与 `UP` 10 提交不重叠；保留 |
| 3 | `b9ce261` | 接受 Mu-Silicium FD 尺寸 ARM64 shim 头（bootimg + test） | cherry-pick | 保留（UEFI 侧仍用 Mu-Silicium） |
| 4 | `b8b26fd` | PAC key init 跨 CPU 一致 | cherry-pick | 依次搬运；三个 PAC 提交可压成一个（`git rebase -i`/手动 squash），也可保留独立 |
| 5 | `6d60120` | PAC key init 布局中性（保持 pairing pin 有效） | cherry-pick | 同上 |
| 6 | `86ef21a` | PAC keys 保持 reset 状态 | cherry-pick | 同上 |
| 7 | `a566132` | Merge upstream/main into peridot/ios27（旧 merge） | **跳过** | 合并提交，其上游侧已在 `UP` 历史里；`peridot/ios27-mainline` 直接基于 `UP` |
| 8 | `1b25ab9` | docs(review) 05 报告 | **跳过** | 仅 `reports/review-20261227/05-*.md`；保留在冻结分支 |
| 9 | `e3dd433` | docs(review) 01–05 报告 | **跳过** | 同上 |
| 10 | `8d9e769` | docs(review) 05 更新 | **跳过** | 同上 |
| 11 | `25e8917` | docs(review) 05 更新 | **跳过** | 同上 |
| 12 | `b0547c4` | docs(review) 05 更新 | **跳过** | 同上；若确需把报告带进主线，另建独立 docs PR，不随迁移分支 |
| 13 | `952b18b` | menu phantom-key guard + pairing pin in prelink + signal log patches（含 `kernel.py` +13 硬编码、`build-fileset-release-reference.py` +835/−175） | cherry-pick | `kernel.py` 新增的 `/home/sypw/...` 与 `/mnt/f/other_project/UniXNU-peridot/scripts/ensure-pairing-pin.py` 需在紧接着的“去硬编码”提交中改为配置驱动 |
| 14 | `9c280a2` | GPU addon 挂载 peridot OS xpc launchd cache（`zzy-native-gpu-addon-mount.patch`） | cherry-pick | 补丁为 peridot 专用，保留 |
| 15 | `d97693c` | no-display-grid、ADT seed、XNU boot/workloop 修复（devicetree.py +12、payload.py +2、arch workloop、peridot patches） | cherry-pick | devicetree/payload 的 +12/+2 后续按“配置键”整理，建议保留为通用能力（`no_display_grid`、`adt_seed`） |
| 16 | `5b749c7` | profile：prelink DEVELOPMENT 内核避免 RELEASE TrustCache panic（profile.toml 1 行） | cherry-pick | 注意：`UP@fed8ee0` 的 ipados-27 profile 默认还是用 `DEVELOPMENT` kernel 字段吗？以 `UP` 的同名字段为准，只保留 peridot 需要的差异；本行为在 `MAIN` 当前 profile 中生效 |
| 17 | `956a008` | excluded memory ranges、SM8635 platform kit、大稀疏卷（components.toml、3 个 gitlink、patches、profile series +1、build-arm-driver.py） | cherry-pick，**gitlink 冲突需手工解** | 冲突：`drivers/ArmCpu`、`drivers/GopFramebuffer` gitlink（与 `UP` 不同）；profile series 新增 `window-memory-excluded-ranges.patch` 一行可能紧邻被删的第 14 行，按最终列表手工落位 |
| 18 | `c83e1f7` | AGXMetalG14 addon fallback + 通配 GPU sandbox grant（2 个补丁 + series +2） | cherry-pick | 补丁保留；series 行放末尾；若与前一步冲突，直接追加到 profile series 末尾 |
| 19 | `9f85b39` | bump GopFramebuffer（主仓 gitlink 1 行） | **丢弃** | 设备仓 `drivers/GopFramebuffer` 快照已覆盖主线子模块（§3.2）；主线保持 `UP` 的 `526b52c` 或最终统一版本，不再引入 fork pin |
| 20 | `10915db` | 限制命令行长度、拒绝 RELEASE 进入 prelink（kernel.py +20、payload.py +19、pipeline.py +6、tests） | cherry-pick | 保留（后续可上游 PR）；会与 `payload.py` 其他改动有少量上下文耦合，按序搬运 |
| 21 | `68def62` | `.gitmodules` 指向 sypw233 镜像（3 条 URL） | **丢弃** | 主线保留官方 `.gitmodules`；fork 差异用子模块 PR 或设备仓 `local.toml`/快照解决（§4.6） |

> 说明：表中第 1 项以后顺序按实际时间重排；`952b18b` 等顺序请以 `git log --reverse --oneline upstream/main..peridot/ios27` 输出为准。本文的“跳过列表”为：`a566132`、`1b25ab9`、`e3dd433`、`8d9e769`、`25e8917`、`b0547c4`、`9f85b39`、`68def62`（共 8 个），其余 13 个进入主线分支（`c4fa069` 会被拆解改写）。

### 4.2 4 个重叠文件的处理命令与 diff 检查

重叠文件（本轮 `git diff --name-only upstream/main...HEAD` 与 `git diff --name-only upstream/main..HEAD` 的交集）：

```powershell
# 重叠文件检查模板
$overlap = git -C $MAIN diff --name-only upstream/main...HEAD | Where-Object { (git -C $MAIN diff --name-only upstream/main..HEAD) -contains $_ }
$overlap
```

本轮实际交集为：

1. **`.gitmodules`**——本地 `68def62` 改了 3 条 URL。主线**丢弃** `68def62`，保持 `UP` 版（官方 URL）。
2. **`drivers/ArmCpu`**（gitlink）——本地 `026a955` vs `UP` `3c8744f`。处理：在 `F:\other_project\UniXNU\drivers\ArmCpu` 内把 `026a955` rebase/cherry-pick 到 `3c8744f` 之上，推 fork，然后在主分支把 gitlink bump 到新提交（见 §4.6）。
3. **`drivers/GopFramebuffer`**（gitlink）——本地 `02af01e` vs `UP` `526b52c`。处理：主线**不**跟 fork pin；`956a008`/`9f85b39` 对 gitlink 的改动解析为 `UP` 的 `526b52c`；peridot 运行期需要的 60Hz/`sheng-` 逻辑由 `DEV/drivers/GopFramebuffer` 快照提供（`DEV@ba893bc — drivers/GopFramebuffer/NativeLegacyDisplay.cpp:400-408`）。若后续要让主线普通（非 peridot）构建也带这些提交，再把 fork 2 个提交 rebase 到 `526b52c` 后 PR 到 `UniXNU/GopFramebuffer`。
4. **`profiles/arch/arm64e/patches/xnu/series`**——本地在 `:23-25` 追加 3 个 43-bit 补丁；`UP` 在末尾追加 `vm-apple-protect-decrypt-err.patch`、`csops-entitlements-teamid.patch`（PR #450）。处理：冲突时**取 `UP` 版**（`git checkout --ours`，cherry-pick 中 `ours` 即当前所在的主线分支），并把 43-bit 补丁下沉 `SOC`。

`UP` 的 arch series 末尾（本轮 `git show upstream/main:profiles/arch/arm64e/patches/xnu/series` 实测）已含：

```text
patches/xnu-12377/vm-apple-protect-decrypt-err.patch
patches/xnu-12377/csops-entitlements-teamid.patch
```

而 `UP` 树中 `profiles/os/ipados-27.0.1-24A446/patches/xnu-12377/` 只剩 `ios-auth-compat-addon-mount.patch`（`vm-apple-protect-decrypt-err.patch` 被移到根 `patches/xnu-12377/`，对象仍是 `81a585ee…`）。因此 peridot profile 的 series 第 14 行（`../../../ipados-27.0.1-24A446/patches/xnu-12377/vm-apple-protect-decrypt-err.patch`）在主线会触发 `patch missing`（`MAIN@b0547c4 — scripts/unixnu/patches.py:30-31`），**必须删除该行**。

### 4.3 新分支与逐条搬运命令

```powershell
$MAIN = 'F:\other_project\UniXNU'
# 1) 建主线分支（工作树里未跟踪的 06/07 不影响 switch）
git -C $MAIN switch -c peridot/ios27-mainline upstream/main

# 2) 先做 §4.4 的 SOC 下沉（把下面 3 个补丁从 peridot/ios27 导出到临时目录）
$SMOKE = 'F:\other_project\_refs\baseline-backup-20261228\43bit-patches'
New-Item -ItemType Directory -Force -Path $SMOKE | Out-Null
git -C $MAIN show peridot/ios27:patches/xnu-12377/native-pac-user-43bit.patch      | Set-Content -Encoding utf8 "$SMOKE\native-pac-user-43bit.patch"
git -C $MAIN show peridot/ios27:patches/xnu-12377/peridot-set-tcr-43bit.patch     | Set-Content -Encoding utf8 "$SMOKE\peridot-set-tcr-43bit.patch"
git -C $MAIN show peridot/ios27:patches/xnu-12377/native-pac-shared-region.patch  | Set-Content -Encoding utf8 "$SMOKE\native-pac-shared-region.patch"

# 3) 逐条 cherry-pick（跳过列表见 §4.1）
git -C $MAIN cherry-pick c4fa069
#    → 预期冲突：profiles/arch/arm64e/patches/xnu/series
#    → 保留主线版本：git -C $MAIN checkout --ours profiles/arch/arm64e/patches/xnu/series
#    → 删除 3 个 43-bit 补丁与 profile series 第 14 行：
#      git -C $MAIN rm patches/xnu-12377/native-pac-user-43bit.patch patches/xnu-12377/peridot-set-tcr-43bit.patch patches/xnu-12377/native-pac-shared-region.patch
#      编辑 profiles/os/ios-27.0.1-24A446/patches/xnu/series：删掉含 ipados-27.0.1-24A446/.../vm-apple-protect-decrypt-err.patch 的那一行
git -C $MAIN add -A
git -C $MAIN cherry-pick --continue
```

之后按时间顺序（用 `git log --reverse --format='%h %s' upstream/main..peridot/ios27` 确认）执行：

```powershell
foreach ($c in @('8084890','b9ce261','b8b26fd','6d60120','86ef21a','952b18b','9c280a2','d97693c','5b749c7','956a008','c83e1f7','10915db')) {
  git -C $MAIN cherry-pick $c
  if ($LASTEXITCODE -ne 0) { Write-Host "STOP at $c：手工解决冲突后再 git cherry-pick --continue"; break }
}
# 建议：在 '952b18b' 之后、'956a008' 之前，先做 §4.5 的去硬编码提交与 §4.4 的 SOC 补丁已在 SOC 分支里；gitlink 冲突在 '956a008' 手工解（见 §4.6）
```

每次冲突后检查命令：

```powershell
git -C $MAIN status --short
git -C $MAIN diff --stat
git -C $MAIN diff --cached --stat
git -C $MAIN diff -- profiles/arch/arm64e/patches/xnu/series profiles/os/ios-27.0.1-24A446/patches/xnu/series .gitmodules
```

### 4.4 43-bit 补丁下沉 `UniXNU-sm8635-common`

事实依据：3 个补丁在 `MAIN` 的 arch 共享 series（`MAIN@b0547c4 — profiles/arch/arm64e/patches/xnu/series:23-25`：`native-pac-shared-region.patch`、`native-pac-user-43bit.patch`、`peridot-set-tcr-43bit.patch`）；其中 `native-pac-user-43bit.patch:176` 把开关定义为 `#if defined(BCM2837) && HAS_NATIVE_PAC && !__ARM_16K_PG__`，即对所有以 BCM2837 为目标的 XNU 生效，会影响 V57AP 等其他 profile。设备仓的补丁顺序为 `arch → soc → os → device`（`DEV@ba893bc — board.toml:96`），`SOC` 的 `patches/xnu-12377/series` 目前仅 1 项。

步骤（在 `SOC` 仓操作）：

```bash
# bash (WSL) 或 Git Bash；在 /mnt/f/other_project/UniXNU-sm8635-common
cd /mnt/f/other_project/UniXNU-sm8635-common
git switch -c xnu-43bit
cp /mnt/f/other_project/_refs/baseline-backup-20261228/43bit-patches/*.patch patches/xnu-12377/
# 追加到 series（保持补丁顺序：shared-region → user-43bit → set-tcr-43bit）
printf '%s\n' native-pac-shared-region.patch native-pac-user-43bit.patch peridot-set-tcr-43bit.patch >> patches/xnu-12377/series
git add patches/xnu-12377 && git -c user.name="<you>" -c user.email="<you@example>" commit -m "xnu: move peridot 43-bit user VA patches from arch series to SM8635"
git show --stat --oneline HEAD
```

注意：

- 复制时用 `git show peridot/ios27:path` 导出的文本在 Windows 上可能变成 CRLF；进 `SOC` 前用 `git diff --check` 或 `dos2unix` 检查，确保与 `MAIN` 原对象一致（可用 `git hash-object` 对比）。
- 下沉后，`MAIN` 的 `patches/xnu-12377/` 中这 3 个文件不再存在；`MAIN` 上任何其他 profile（ipados/macos）不再受它们影响。D17AP 仍通过 `DEV board.toml:96` 的 `soc:patches/xnu-12377/series` 得到这些补丁。
- 若 `SOC` 已有 `bcm2837-43bit-va.patch` 与新 3 个补丁顺序敏感，先用 `git apply --check` 在本地 dry-run（只读检查，不编译）：
  ```bash
  git -C /mnt/f/other_project/UniXNU-sm8635-common show xnu-43bit:patches/xnu-12377/series | nl -ba
  ```
- 该改动应同步推送 `SOC` 远端（若需要设备仓 CI 拉取）；本手册只给本地命令，不代推。

### 4.5 `scripts/unixnu` 三处硬编码解耦（具体改法）

| 文件/位置（`MAIN@b0547c4`） | 现状 | 建议改法（配置键/行为） |
| --- | --- | --- |
| `scripts/unixnu/kernel.py:494-503` | 无条件探测 `/home/sypw/.cache/peridot27/helpers/pairing-pin/ensure-pairing-pin.py`，回退 `/mnt/f/other_project/UniXNU-peridot/scripts/ensure-pairing-pin.py`，并总是带 `--allow-mismatch` 运行 | 改为 opt-in 配置：profile 或 `[kernel.prelink]` 增加 `pairing_pin_script = "device:scripts/ensure-pairing-pin.py"`（或环境变量 `UNIXNU_PAIRING_PIN_SCRIPT`）；未配置则不执行；不要把 `/home/sypw`、`/mnt/f` 写进通用 CLI。保留 `--allow-mismatch` 仅当 profile 显式声明 `pairing_pin_allow_mismatch = true` |
| `scripts/unixnu/kernel.py:517-528` + `profiles.py:72-83` | `regression_policy` 解析：`device:` 前缀直接相对设备仓；否则先 `ctx.tree` 再 `ctx.device`；还硬校验 `policy['kernelcache_sha256'] == sha256_file(cache)` | 无需改主逻辑；**V57AP profile 建议写** `device:os-profiles/ios-27.0.1-24A446-v57ap/prelink-regression.json`（或 `scripts/policies/...` 由 tree 复制后解析），并保证 policy JSON 的 `kernelcache_sha256` 等于 V57AP 的 `349c4692…` |
| `scripts/unixnu/payload.py:253-261`（`peridot_timer`） | 读取 `spec.get('peridot_timer')` / watchdog 字段并传 `--peridot-timer` 给 `patch-xnu-entry-probe.py` | 属于设备诊断钩子，保留但用 `board.toml [payload]` 的 `timer_profile = "peridot"` 或保留 `peridot_timer` 键并文档化；**不要**在通用路径里默认值 |
| `scripts/unixnu/payload.py:268-275` | 直接读环境变量 `PERIDOT_MAC_NOTIFY_GRID`、`PERIDOT_MAC_NOTIFY_GRID_HOLD`、`PERIDOT_AMFI_VTABLE_GRID_HOLD`、`PERIDOT_AMFI_GETTER_GRID_HOLD` | 保留兼容，但建议统一为 `UNIXNU_PROBE_ENV` 或 `payload.probe_env`；至少加注释并纳入主机测试；切换 V57AP 时确保这些 env 均为空（除非调试需要） |
| `scripts/unixnu/patches.py:35-38` | `platform.system() == 'Linux' and ctx.name == 'peridot' and os.name == 'ios-27.0.1-24A446'` 时追加 `scripts/linux/peridot-signed-null.patch` 与 `scripts/linux/peridot-iig.patch` | 改为 profile/board 声明：在 `board.toml`（或 profile）加 `kernel.linux_patches = ["scripts/linux/peridot-signed-null.patch", "scripts/linux/peridot-iig.patch"]`，由 `patches.py` 读取；这样 `ctx.name == 'peridot'` 不再出现在通用 CLI 中，也便于给 `donor/v57ap` 显式启用 |
| `scripts/unixnu/patches.py:25-34` | series 路径解析：`component:` / `<profile_roots>:` 前缀，否则相对 series 目录；缺失/重复即报错 | 不需要改；但需知道 `os:` 前缀仅对 `ctx.profile_roots['os']` 生效（`profiles.py:65-66,88-103`）——若 V57AP profile 在 `DEV/os-profiles/`，`ctx.profile_roots['os']` 会自动指向它（`profiles.py:57-61`） |
| `scripts/unixnu/kernel.py:483-492` | 组装 `emit_prelink.py` 命令：`--root`、`--early-security-init`、`extra_args`、自动 `--page-size` | 无需改；注意 `extra_args` 里的 `--fileset-reference` 路径是相对于 `ctx.tree`（`build/xnu/fileset-reference/...`） |
| `scripts/unixnu/payload.py:163-167` | 校验 `system-volume-auth-blob` 的 SHA256 必须等于 `board.toml` 的 `system_volume_auth_sha256` | 无需改；V57AP 必须同时更新 blob 与 pin（见 §5.5/B7） |
| `DEV/scripts/ensure-pairing-pin.py:24-25` | 硬编码 `PIN_DIR=/home/sypw/.cache/peridot27/helpers/pairing-pin`、`HELPER_MAP=/home/sypw/.cache/peridot27/helpers/aligned-kernel.map.json` | 增加 `--pin-dir` / `--helper-map`（或 env），默认保持旧值兼容；配合 `kernel.py` 的配置键使用 |

同时把相关主机测试纳入 `scripts/unixnu/test_*.py`，例如：配置 `linux_patches` 时在 Linux+peridot profile 生效、未配置时不生效；`pairing_pin_script` 未配置时 `kernel.py` 不调用外部脚本。

### 4.6 子模块与 `.gitmodules` 处理

1. **ArmCpu**（必须保留 peridot SMP/SPI 改动）：

```bash
# bash (WSL)，在 /mnt/f/other_project/UniXNU/drivers/ArmCpu
cd /mnt/f/other_project/UniXNU/drivers/ArmCpu
git fetch origin 2>/dev/null || true
git fetch fork 2>/dev/null || true
git switch -c peridot/ios27-mainline 3c8744fc103254033712706f8c45d31d4e386a72 2>/dev/null || git checkout 3c8744fc103254033712706f8c45d31d4e386a72
git cherry-pick 026a9550cf5d9c7ccd494eb7b38a1e76b7ef9728
# 解决冲突（ArmCpu.cpp）后：
git show --stat HEAD
# 推送到 sypw233 fork（需要已有权限）：
# git push fork HEAD:refs/heads/peridot/ios27-mainline
git rev-parse HEAD
```

2. **主线 gitlink 处理**（在 `MAIN` 的 `peridot/ios27-mainline` 分支）：

   - `956a008` 产生 `drivers/ArmCpu` 冲突时，把 index 里的 gitlink 设为上一步的新 commit：
     ```bash
     git -C /mnt/f/other_project/UniXNU update-index --cacheinfo 160000,<NEW_ARMCPU_SHA>,drivers/ArmCpu
     git -C /mnt/f/other_project/UniXNU add drivers/ArmCpu
     ```
   - `drivers/GopFramebuffer` 冲突：取 `UP` 的 `526b52c`（或主线最终选择的官方 commit）：
     ```bash
     git -C /mnt/f/other_project/UniXNU checkout --ours drivers/GopFramebuffer
     git -C /mnt/f/other_project/UniXNU add drivers/GopFramebuffer
     ```
   - `drivers/RamBlock`：`UP` 的 `847e720` 是本地 `d35966b` 祖先，保留 `d35966b`；如上游前进，同样在子模块内 rebase `d35966b` 后 bump。
   - `.gitmodules`：保持 `UP` 版本（官方 URL）。若需要本地构建使用 fork 提交但不想改 `.gitmodules`，用设备仓 **`local.toml`**（`gitignored`，`MAIN@b0547c4 — scripts/unixnu/feeds.py:80-87`）或直接依赖设备仓 `drivers/` 快照覆盖。
   - 如果 `ArmCpu` 的 peridot 提交无法及时进官方仓、CI 又必须干净：把 `ArmCpu` rebase 后的源码作为设备仓快照 `DEV/drivers/ArmCpu/` 提交（设备仓优先于主线子模块，`feeds.py:150`），主线保持官方 `3c8744f` gitlink。两条路线二选一，不要同时保留互相矛盾的 gitlink 与 `.gitmodules` 改动。

3. **不要**在 `peridot/ios27-mainline` 上执行 `git merge peridot/ios27` 或 reset 旧分支；需要单个设备文档改动时 `git cherry-pick`。

### 4.7 主机测试与静态检查（无需 WSL 硬件）

```powershell
$MAIN = 'F:\other_project\UniXNU'; $DEV = 'F:\other_project\UniXNU-peridot'
# 1) 单元测试（脚本新设的 unittest 风格；Linux/CI 与 Windows 均可跑）
Push-Location $MAIN
python -m unittest scripts.unixnu.test_kernel scripts.unixnu.test_payload scripts.unixnu.test_boot_template -v
python -m unittest scripts.unixnu.test_ipsw scripts.unixnu.test_udif scripts.unixnu.test_vendor_boot -v
python -m unittest discover -s tests -p 'test_*.py' -v
Pop-Location

# 2) 设备仓单元测试（schema 2 board/ADT 解析等，均为 unittest）
Push-Location $DEV
python -m unittest discover -s tests\peridot -p 'test_*.py' -v
# 可选静态检查脚本（依设备仓脚本名）：
python tests\peridot\check_board.py --help
python tests\peridot\check_pmgr_abi.py --help
Pop-Location

# 3) porting record（在 MAIN 根目录运行，指向设备仓）
python "$MAIN\scripts\porting-record.py" check --device "$DEV"

# 4) 关键系列文件“无缺失/无重复”静态检查（无需构建）
#    （可用 Python 直接调用主仓 patches.plan 需要 ctx；更简单的方式是在 WSL 下跑 unixnu status --json 后检查 patch 列表，见 M1 门禁）
```

WSL 侧 M1 静态检查（不编译内核，只准备树/打印最终配置）：

```bash
# bash (WSL)：在 /mnt/f/other_project/UniXNU
cd /mnt/f/other_project/UniXNU
git switch peridot/ios27-mainline
./unixnu defconfig peridot_defconfig -D ../UniXNU-peridot
./unixnu fetch -D ../UniXNU-peridot
./unixnu status --json -D ../UniXNU-peridot > /tmp/status-m1.json
./unixnu tree -D ../UniXNU-peridot
# 查看最终 patch 顺序与 profile 解析
python3 - <<'PY'
import json
s=json.load(open('/tmp/status-m1.json'))
print(json.dumps({k:s.get(k) for k in ('device','os_profile','patches','profile_files')}, ensure_ascii=False, indent=2)[:8000])
PY
python3 scripts/porting-record.py check --device ../UniXNU-peridot
```

> 注：上面 heredoc 是给 WSL 内 `bash` 用的；按 playbook 建议，复杂逻辑请落成 `.sh` 再 `wsl -e bash /mnt/...`（`DEV@ba893bc — docs/debugging-playbook.md:31`）。`unixnu status --json` 的字段名以实际输出为准，不要依赖上面过滤键的固定名称。

### 4.8 M1 验收清单

- [ ] `peridot/ios27-mainline` 不包含 `06/07` 报告文件、`a566132` 旧 merge 提交、`.gitmodules` 的 sypw233 改动。
- [ ] `git -C $MAIN log --oneline upstream/main..HEAD` 仅含预期提交；`git -C $MAIN diff upstream/main...HEAD --stat` 行数显著小于旧分支的 69 文件/6890 行（旧分支的 reports 与重复补丁已不在）。
- [ ] `profiles/arch/arm64e/patches/xnu/series` 与 `UP` 完全一致（`git diff upstream/main -- profiles/arch/arm64e/patches/xnu/series` 为空）。
- [ ] `profiles/os/ios-27.0.1-24A446/patches/xnu/series` 中没有 `ipados-27.0.1-24A446/patches/xnu-12377/vm-apple-protect-decrypt-err.patch` 行（否则 `patches.py:30-31` 报 patch missing）。
- [ ] `SOC` 的 `patches/xnu-12377/series` 含 43-bit 三补丁；`ls /mnt/f/other_project/UniXNU/patches/xnu-12377/ | grep 43bit` 无结果（或只剩注释/历史说明）。
- [ ] `git -C $MAIN grep -n 'PERIDOT_USER_VA_43BIT' HEAD -- ':!reports/*'` 仅出现在 `SOC` 的补丁文件中（主仓不再有）。
- [ ] `scripts/unixnu/{kernel,payload,patches}.py` 对 `peridot`、`/home/sypw`、`/mnt/f` 的引用全部经配置键/环境变量（`git -C $MAIN grep -n 'peridot\|/home/sypw\|/mnt/f' HEAD -- scripts/unixnu` 只剩注释/测试）。
- [ ] 主机 `python -m unittest ...` 全部通过（含新增测试）。
- [ ] `python scripts/porting-record.py check --device ../UniXNU-peridot` 返回 0。
- [ ] WSL：`./unixnu tree -D ../UniXNU-peridot` 成功，tree 中 `scripts/policies/ios-27.0.1-24A446` 存在；`./unixnu kernel -D ../UniXNU-peridot` 针对 D17AP 能走到 prelink 并产出候选 `kernel.macho`（若因旧 pairing pin 报错，先按 §4.9 处理，不把 pin 问题算作 M1 失败）。
- [ ] D17AP 的 `board.toml` 尚未改（os_profile 仍 `ios-27.0.1-24A446`）。

### 4.9 M1 常见卡点（已知，来自现有文档）

- **pairing pin 失效导致 ApplePMGR 被 stub**：修改 `DEV/package/PeridotPower.cpp` 会改变 native kernel 布局（pin 的 `native_sha256` 失效），`unixnu kernel` 的 prelink 步骤拒绝安装 pin，后续 entry 构建报 `Root requires a ...` 类错误（`DEV@ba893bc — docs/device-tests/native-metal-v2-addon.md:700`）。处理：按 `DEV@ba893bc — docs/debugging-playbook.md:33-36` 做 pairing-pin rebase（Pass 1 生成新 `kernel.map.json` → 更新 `inputs.native_sha256` 与 `reference_sha256` → 写回 pin → Pass 2 校验 unresolved 0/stubbed ~92）。
- **`build-fileset-release-reference.py` 被本地大量改写**（`952b18b` +835/−175），若与 `UP` 后续提交冲突，保留 peridot 的“命令行边界/拒绝 RELEASE”行为（`10915db`），并把通用部分整理成独立提交便于上游 PR。
- **旧 WSL port 树是脏的**：在 M2 之前不要直接覆盖 `/home/sypw/.cache/peridot27/port`；先 `cp -a` 备份（WSL 命令，执行者自行确认空间）：
  ```bash
  # bash (WSL)
  test -d /home/sypw/.cache/peridot27/port && cp -a /home/sypw/.cache/peridot27/port /home/sypw/.cache/peridot27/port-d17ap-baseline-20261228
  ```

---

## 5. Phase 2 — V57AP OS profile（M2）

**预计工时 2–3 人日｜风险：中高（段余量/PMGR size/roots 未知）｜可独立回滚：是**

### 5.1 profile 选址（方案与结论）

- 主线 `resolve_os`/`load` **已原生支持设备仓 `os-profiles/`**：先在 `ctx.root/profiles/os/<name>` 找，不存在则回退 `ctx.device/os-profiles/<name>`（`MAIN@b0547c4 — scripts/unixnu/profiles.py:23-29,57-61`）；`SOC/DEV/ARCH` 三层合并仍按 `profiles.py:65-71`。
- **推荐**：把 V57AP profile 放在 **`DEV/os-profiles/ios-27.0.1-24A446-v57ap/`**（设备仓已有 `feeds.toml`、`board.toml`，且不污染主线 `profiles/os/`；与 fuxi 参考仓的 `os-profiles/` 惯例一致，`M27@6e24512`、`KERFAND@5449614` 均如此）。
- 备选：放 `MAIN/profiles/os/ios-27.0.1-24A446-v57ap/`（便于未来上游 PR，但主线目前无 iOS profile，且会与设备仓 `os_overrides` 耦合更紧）。**不推荐**把 V57AP 写进现有 `ios-27.0.1-24A446` profile（会破坏 D17AP 对照）。
- policies 放 `MAIN/scripts/policies/ios-27.0.1-24A446-v57ap/`（由 `tree.py:30-43,85-92` 复制进构建树），或放 `DEV/scripts/policies/ios-27.0.1-24A446-v57ap/`（设备仓后复制，覆盖主线）；**只放一处**，推荐放 `MAIN`（与现有 `MAIN/scripts/policies/ios-27.0.1-24A446/` 并列，`ls MAIN/scripts/policies` 可见）。
- profile 目录名建议 `ios-27.0.1-24A446-v57ap`（与 `--os` 解析的前缀匹配逻辑 `profiles.py:30-39` 兼容）。

### 5.2 `profile.toml` 字段映射表（D17AP → V57AP）

来源：D17AP 现值来自 `MAIN@b0547c4 — profiles/os/ios-27.0.1-24A446/profile.toml`；V57AP 值来自 `M27@6e24512 — os-profiles/ios-27.0.1-24A446-v57ap/profile.toml`（并标出 `KERFAND@5449614` 差异）。

| 字段 | D17AP 现值（MAIN@b0547c4，行号） | V57AP 目标值（M27@6e24512，行号） | 说明 / 来源 |
| --- | --- | --- | --- |
| `[os] name` | `"ios-27.0.1-24A446"`（`:2`） | `"ios-27.0.1-24A446-v57ap"`（`:3`） | 新目录名必须一致 |
| `arch/darwin/xnu_version/xnu_revision/driverkit_tag/trustcache_tag/ios_version` | 与 `UP` ipados-27 相同 | 同 `M27 :4-10`（`arm64e`、`25.5.0`、`12377.121.6`、`ac9718fb…`、`xnu-12377.121.6`、`xnu-8796.101.5`、`27.0`） | 同 build 24A446，应与 D17AP 一致；以 `UP` 的 ipados-27 profile 为母本核对 |
| `abi` | 未列（默认空） | `[]`（`:11`） | 保持空 |
| `[ipsw] url` | `:17` | `https://updates.cdn-apple.com/2026FallFCS/052dd27b-a831-4746-b00a-2e6a7f5a5586/iPhone18,3_27.0.1_24A446_Restore.ipsw`（`:14`） | 官方 V57AP IPSW |
| `product` | `iPhone14,5`（`:18`） | `iPhone18,3`（`:15`） | — |
| `version/build` | `27.0.1` / `24A446`（`:19-20`） | 同（`:16-17`） | 同 build，注意与 D17AP 的差异只来自 donor 型号而非 OS 版本 |
| `device_class` | `d17ap`（`:21`） | `v57ap`（`:18`） | — |
| `chip_id` | `33040`（`:22`） | `33104`（`:19`） | 来自 V57AP IPSW/ADT |
| `board_id` | `10`（`:23`） | `8`（`:20`） | 同上 |
| `fetch` | `["KernelCache","DeviceTree","StaticTrustCache","Cryptex1,SystemTrustCache"]`（`:24`） | 同（`:21`） | — |
| `[ipsw.sha256]` | D17AP 成员哈希（`:28-30` 等） | `kernelcache.release.v57=594bb83a…`、`DeviceTree.v57ap.im4p=f529f752…`、`043-70219-666.dmg.aea.trustcache=92f465a4…`、`043-69319-711.dmg.aea.trustcache=1bb552ef…`（`:24-27`） | 必须用实际 IPSW 校验（profile 里 pin 了就会由 ipsw.py 校验） |
| `[kernel.prelink] tool` | `kits/XnuPrelink/emit_prelink.py` | 同（`:36`） | — |
| `kernel` | `build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837.unstripped.noctf` | 同（`:37`） | 与 `UP` ipados 27 的 kernel 字段形状一致 |
| `slide` | `-0x1000000`（`:38`） | `-0x1000000`（`:38`） | 注意 V57AP fixture 的 `collection_slide=0x1f000000000` 是 XnuPrelink 内部映射，不是 profile slide |
| `kernelcache_sha256` | `d99b7719…`（`:37`） | `349c4692a6a85df0d396681f28d2d48dc04b95c6d60df0f94d84501e3d0c57e3`（`:39`） | 换 donor 的核心锚点；错误会直接 fail fast |
| `early_security_init` | `"com.apple.driver.AppleMobileFileIntegrity=0xfffffff008e98cac"`（`:40`） | **需从 V57AP fileset 重新定位 AMFI wrapper/符号**（M27 profile 未设 `early_security_init`；见 §5.3 注释与 B6） | 不能沿用 D17AP 地址；先看 `kits/XnuPrelink/fixtures/fileset-24A446-v57ap-symbols.json` 的 `early_security`/AMFI 相关 site（`fileset-24A446-v57ap-symbols.json:3326-3331` 给出 `0xfffffe000812db68 → _unixnu_kernel_stack_shift`），再决定是否设置 |
| `extra_args` | `["--fileset-reference", "build/xnu/fileset-reference/...noctf", "--allow-missing"]`（`:44`） | **以 KERFAND 形状为准**：`["--fileset-reference", "build/xnu/fileset-reference/mach.release.bcm2837.unstripped.noctf", "--allow-missing"]`（`KERFAND@5449614 — profile.toml:31`；M27 的 `:32` 只有 `--allow-missing`） | 主线 `kernel.py:489-492` 会追加 `--page-size`；不要抄 M27 的 `build_release_reference_lto`、`reviewed_fixture*`（主线 0 引用） |
| `regression_policy` | 未在 D17AP profile 中设置？以当前文件为准（`UP` ipados profile 在 `:34` 有） | `scripts/policies/ios-27.0.1-24A446-v57ap/prelink-regression.json`（M27 `:33`） | 若 profile 在 `DEV` 且 policy 放 `MAIN`，`kernel.py:517-528` 会先找 `ctx.tree/scripts/policies/...`（tree 会复制 `MAIN/scripts`），可用；更显式用 `device:os-profiles/.../prelink-regression.json` |
| `roots` | 32 项（`:45`，含 `IOHIDEventDriver`，不含 `AppleKeyStoreState`） | 先以 **KERFAND 46 项 + `!` 排除**（`KERFAND@5449614 — profile.toml:37`：含 `IOHIDEventDriver`、USB 栈与 4 个 `!` 排除）或 M27 32 项（`M27@6e24512 — profile.toml:40`）为候选，按 B6 实测裁剪 | `!` 语法已被 XnuPrelink 支持（`MAIN@b0547c4 — kits/XnuPrelink/fileset_emit.py:69-80,140-153`）；`policies` 与 fileset 实际可用性需实测 |
| `[adt.root]` | `model=iPhone14,5`、`target-type=D17`、`compatible=D17AP`（`:53-55`） | `model=iPhone18,3`、`target-type=V57`、`target-sub-type=V57AP`；`compatible=["V57AP","iPhone18,3","AppleARM"]`（M27 `:42-48`） | `target-sub-type` 与 `strings` 形状主线 `devicetree.py` 是否接受：`devicetree.py:338-341` 的 platform 节点按 typing 解析，`[adt.root.strings]` 是标准 TOML 类型；执行前先 `unixnu status` 或 `check_board.py` 验证 |
| `[adt.chosen.string]` | `osenvironment=main`、`crypto-hash-method=sha2-384`（`:61-62`） | 同（M27 `:50-52`） | M27 注意：`crypto-hash-method` 是 NUL 结尾 9 字节，不要多写/少写 |
| `[adt.chosen.u32]` | `board-id=10`、`security-domain=1`、`amfi-only-platform-code=1` 等（`:64-70`） | `board-id=8`、`security-domain=1`、`amfi-only-platform-code=1`、其余 production/security 字段同 M27 `:54-62` | `board-id` 必须等于 `[ipsw] board_id=8` |
| `[adt.product]` | `model="xiaomi,peridot"`、`artwork-display-gamut="sRGB"`、`thin-bezel=1`（`:126-131`） | M27 `:64-75` 给出 `iPhone 17/V57AP` 的 `unique-model/product-name/artwork-device-subtype=2622`（KERFAND 为 2436）、`product-id`、以及 `:77-102` 的 acoustic/haptics/camera 字段 | **peridot 是否要保留 `model="xiaomi,peridot"` + `thin-bezel=1` 见 §7.2 方案**；先不要覆盖 `artwork-device-subtype`（最小闭环方案 1） |
| `[payload.adt]`（在 `board.toml` 不是 profile） | 见 §5.5 | 见 §5.5 | chip_id/root uuid/unique_chip_id 属于板级 |
| `[root]` | `os_volume_uuid=B08D232D-…`、`os_image_sha256=02ed5df0…`、`systemos_volume_uuid=0EC65A97-…`、`systemos_image_sha256=6e346deb…`（`:123-126`） | `os_volume_uuid=A2237493-68A2-454A-BC51-E8F295BE13DF`、`os_image_sha256=5f4750d9…`、`systemos_volume_uuid=1FF48D03-…`、`systemos_image_sha256=fc8357f0…`（M27 `:153-157`） | 与 `board.toml` 的 `root_match_volume_uuid` 必须一致，否则 OS 引导失败 |
| `[userdata]` | 已有 | M27 `:150-151`：`windows=[{name="OS",component="OS"},{name="SystemOS",component="Cryptex1,SystemOS",optional=true}]` | 若 `MAIN` 的 ipados-27 profile 已有同段，沿用 |

### 5.3 V57AP profile 骨架（可直接作为起点；仅引用主线认识的键）

```toml
# DEV/os-profiles/ios-27.0.1-24A446-v57ap/profile.toml
# 基于 KERFAND@5449614 — os-profiles/ios-27.0.1-24A446-v57ap/profile.toml 的 extra_args/regression 形状
# 与 M27@6e24512 — profile.toml 的 V57AP 身份/ADT/IPSW 值；不要加入 build_release_reference_lto / reviewed_fixture*
[os]
name = "ios-27.0.1-24A446-v57ap"
arch = "arm64e"
darwin = "25.5.0"
xnu_version = "12377.121.6"
xnu_revision = "ac9718fb1af618d5ce8678d0dc6e8a58f252216f"
driverkit_tag = "xnu-12377.121.6"
trustcache_tag = "xnu-8796.101.5"
ios_version = "27.0"
abi = []

[ipsw]
url = "https://updates.cdn-apple.com/2026FallFCS/052dd27b-a831-4746-b00a-2e6a7f5a5586/iPhone18,3_27.0.1_24A446_Restore.ipsw"
product = "iPhone18,3"
version = "27.0.1"
build = "24A446"
device_class = "v57ap"
chip_id = 33104
board_id = 8
fetch = ["KernelCache", "DeviceTree", "StaticTrustCache", "Cryptex1,SystemTrustCache"]

[ipsw.sha256]
"kernelcache.release.v57" = "594bb83a240f165b2f7494e442287c4957ac60b45034588cbffaf8bc7b88ae8f"
"DeviceTree.v57ap.im4p" = "f529f7521bd67e05a49020840cd725e2eac00af83db60bdf2dacc86f6ba58007"
"043-70219-666.dmg.aea.trustcache" = "92f465a48f4d4a6988bc984ffeb44f55c9f8233cb4292230ded002787fb7b88b"
"043-69319-711.dmg.aea.trustcache" = "1bb552ef361fb5f0613da65a9a069cfbd19b61edd59b26a18f2a6d6c3897e0e4"

[kernel.prelink]
tool = "kits/XnuPrelink/emit_prelink.py"
kernel = "build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837.unstripped.noctf"
slide = "-0x1000000"
kernelcache_sha256 = "349c4692a6a85df0d396681f28d2d48dc04b95c6d60df0f94d84501e3d0c57e3"
extra_args = ["--fileset-reference", "build/xnu/fileset-reference/mach.release.bcm2837.unstripped.noctf", "--allow-missing"]
regression_policy = "scripts/policies/ios-27.0.1-24A446-v57ap/prelink-regression.json"
# 候选 roots 先取 KERFAND:37（46 项，含 4 个 ! 排除），后续按 B6 实测裁剪：
# roots = [ ... ]  # 见 §5.4 裁剪流程

[adt.root.string]
model = "iPhone18,3"
target-type = "V57"
target-sub-type = "V57AP"

[adt.root.strings]
compatible = ["V57AP", "iPhone18,3", "AppleARM"]

[adt.chosen.string]
osenvironment = "main"
crypto-hash-method = "sha2-384"

[adt.chosen.u32]
security-domain = 1
"certificate-production-status" = 0
"effective-production-status-ap" = 0
"certificate-security-mode" = 1
"effective-security-mode-sep" = 1
"amfi-only-platform-code" = 1
"board-id" = 8

[root]
os_volume_uuid = "A2237493-68A2-454A-BC51-E8F295BE13DF"
os_image_sha256 = "5f4750d97cb86cd21ab8b0243948edc7ce350bb95b01992c87b3ca0e0b2130c1"
systemos_volume_uuid = "1FF48D03-2062-45C0-BBAE-8E5634756B19"
systemos_image_sha256 = "fc8357f0a5f9a93bca173712e803fcc915216196a61464059cf0f8c8f2beadb0"

# 注意：
# 1) [adt.product] 不在此处照抄 M27 的 iPhone 17 值；peridot 保留 xiaomi,peridot（见 §7.2）。
# 2) early_security_init 暂不写；待 V57AP symbols/AMFI 实测后决定（见 §7.2/B6）。
# 3) [userdata] 若主线 ipados-27 profile 有则照抄（M27:150-151）。
```

### 5.4 policies 与 roots 裁剪流程

1. 复制 policies（从参考仓只读复制）：

```powershell
$MAIN='F:\other_project\UniXNU'; $REF='F:\other_project\_refs\fuxi-mrioosts'
New-Item -ItemType Directory -Force -Path "$MAIN\scripts\policies\ios-27.0.1-24A446-v57ap" | Out-Null
Copy-Item "$REF\scripts\policies\ios-27.0.1-24A446-v57ap\*" "$MAIN\scripts\policies\ios-27.0.1-24A446-v57ap" -Recurse -Force
Get-ChildItem "$MAIN\scripts\policies\ios-27.0.1-24A446-v57ap" -Recurse -File | Select-Object FullName,Length
```

   - 检查 `prelink-regression.json` 的 `kernelcache_sha256` 是否等于 V57AP `349c4692…`（`kernel.py:526-527` 强制校验）；若不等于（有的仓可能仍指向其它 build），必须用新 kernelcache 的实际哈希更新并重跑 prelink。
   - 核对 B7：`OS/trusted-key.bin`、`SystemOS/manifest.header.bin` 等是否与 V57AP IPSW 匹配；fuxi 参考仓中未出现 `system-volume-auth-blob`，该项仍需从 V57AP IPSW 的 `SystemVolume` `root_hash` 提取（见 §9.2 B7）。

2. roots 裁剪（三步）：

   - 初值：`KERFAND@5449614 — profile.toml:37` 的 46 项（含 USB/HID 栈和 `!com.apple.driver.AppleOnboardSerial`、`!com.apple.driver.AppleSMC`、`!com.apple.iokit.IOAccessoryManager`、`!com.apple.iokit.IOSerialFamily`）。
   - 用首次 prelink 日志看 `fileset` 中缺失/未使用 root：
     - 在 WSL 构建树检查 `prelink.log`（`ctx.logs`）中与 roots/`--root` 有关行，以及 `kernel.json` 里的 `roots`/`skipped` 字段（以实际输出字段名为准）。
     - 若某 root 在 V57AP fileset 不存在，XnuPrelink 会报错或跳过（具体行为见 `kits/XnuPrelink`；先看 `emit_prelink.py --help`/日志）。
   - 以 peridot 当前功能集合（自有 HID `ShengHidInput` + `IOHIDFamily`/`IOHIDEventDriver` 是否需要、`AppleKeyStoreState` 是否可用）逐项关掉不用的 root；**不要**为了减少报错改回 D17AP 的 32 项（其中 `IOHIDEventDriver` 是存在的，B6 实测见 §9.2）。

3. `board.toml` 需改字段清单（推荐全部放 `os_overrides`，不破坏 D17AP）：

```toml
# DEV/board.toml 末尾追加（示意，值以 §5.2 与实测为准）
[os_overrides."ios-27.0.1-24A446-v57ap"]
# 仅切换 arch 选择/profile 级的值，板级不变
[os_overrides."ios-27.0.1-24A446-v57ap".payload.adt]
chip_id = "8150"                                  # V57AP；M27:105
root_match_volume_uuid = "A2237493-68A2-454A-BC51-E8F295BE13DF"  # M27:106
# 注：unique_chip_id="required"、owned_memory_size、owned_memory_excluded_ranges 等 peridot 硬件项保留在顶层 [payload.adt]，不覆盖

[os_overrides."ios-27.0.1-24A446-v57ap".adt.chosen.bytes]
# 用 V57AP IPSW 的 SystemVolume root_hash 208B payload（替换 D17AP 的 043-69323-664）；见 B7

[os_overrides."ios-27.0.1-24A446-v57ap".payload]
# 从 kernel_args 列表里删掉 D17AP 专属项（如 offline-mobile-graphics-client=1），按 §6.3 处理
```

同时把顶层 `board.toml:16` 从 `os_profile = "ios-27.0.1-24A446"` 切到 `"ios-27.0.1-24A446-v57ap"`（最小改动；回滚只需改回），并更新：

| `board.toml` 字段（`DEV@ba893bc`） | 当前值 | V57AP 需改 | 依据/说明 |
| --- | --- | --- | --- |
| `:16 os_profile` | `ios-27.0.1-24A446` | `ios-27.0.1-24A446-v57ap` | 回滚开关 |
| `:89` archive 参数 | `--policy-dir scripts/policies/ios-27.0.1-24A446` | `--policy-dir scripts/policies/ios-27.0.1-24A446-v57ap` | `SCRIPT` 在 tree 内运行（`kernel.py:256-264`）；tree 会复制 `MAIN/scripts/policies`（`tree.py:30-43`） |
| `:259 chip_id` | `"0x8110"` | `"8150"`（V57AP chip_id；M27:105 用十进制字符串/hex 以 `devicetree.py:359-364` 的 `int(str,16)` 为准，`"8150"` 是十六进制形参） | `payload.adt.chip_id` 与 profile `[ipsw] chip_id=33104` 不要混：前者是 ADT 里的 `chip-id`（见 `devicetree.py:361`） |
| `:263 root_match_volume_uuid` | `B08D232D-…` | `A2237493-68A2-454A-BC51-E8F295BE13DF` | 与 V57AP `[root] os_volume_uuid` 一致 |
| `:114-119 system-volume-auth-blob` + `:191 system_volume_auth_sha256` | D17AP 208B + `aee23100…` | V57AP 208B + 新 SHA | 由 `payload.py:163-167`、`devicetree.py:413-420` 校验 |
| `:210 "offline-mobile-graphics-client=1"` | 有 | **删除**（V57AP 改为走 `offline-mobile-graphics-load=1`；`M27@6e24512 — board.toml:181-241` 无 `-client`，主线文档 `fuxi-mrioosts.md:63-66` 明确“去掉 `offline-mobile-graphics-client=1`”） | 见 §6.3 |
| `:240 "sheng-pmgr=2"` 等 `sheng-*` | 有 | 保留（peridot 自有驱动参数） | V57AP 不改变 peridot 驱动 |
| kernel_args 里 `peridot-cpufreq=2`、`sheng-autoreset=415`、`sheng-dpu-scanout=2` 等 | 见 `:195-256` | 保留；总长仍受 `payload.py` 1000B 上限（`10915db`） | 增加/删除 V57AP 参数时同步做字节预算检查 |

### 5.5 首次 prelink 试跑与段余量记录（B4/B5）

执行前确认：M1 分支切好；`DEV` 的 `os_profile` 已切到 V57AP；`MAIN/scripts/policies/ios-27.0.1-24A446-v57ap/prelink-regression.json` 的 `kernelcache_sha256` 与 profile 一致（否则 `kernel.py:526-527` 直接拒绝）。

```bash
# bash (WSL)：在 MAIN 新分支（如 /home/sypw/.cache/peridot27/port 已同步到 peridot/ios27-mainline）
cd /mnt/f/other_project/UniXNU
./unixnu defconfig peridot_defconfig -D ../UniXNU-peridot
./unixnu fetch -D ../UniXNU-peridot
./unixnu status --json -D ../UniXNU-peridot > /tmp/status-v57ap.json
# 构建 tree + kernel（首次会重新生成 fileset-reference / XNU，需数分钟）
./unixnu tree -D ../UniXNU-peridot
./unixnu kernel -D ../UniXNU-peridot 2>&1 | tee /tmp/kernel-v57ap.log
```

- 如果采用旧 helpers 流程（仅作对照）：`helpers/peridot-tree-kernel.sh` 内部即 `unixnu tree` + `unixnu kernel`（`DEV@ba893bc — docs/device-tests/incremental-build-boundaries.md:10`），必须在 `unshare -Ur -m /home/sypw/.cache/peridot27/ns` 中运行（`:13`）。
- 产物与日志路径在 `out/<device>/<os_profile>/<config>/`（`MAIN@b0547c4 — docs/zh/porting/packaging.md:89`）；prelink 产出 `kernel.macho` + `kernel.json`（`MAIN@b0547c4 — scripts/unixnu/kernel.py:505-544` 的名称规则；构建门禁 `peridot_build_gate.py <kernel.macho> <kernel.json>`）。
- **段余量记录（B5）**：打开生成的 `kernel.json`，记录（JSON 键名以实际文件为准，常见为 sections/totals/headroom 类字段）：
  ```powershell
  $j = Get-Content '<path-to-kernel.json>' -Raw | ConvertFrom-Json
  $j.PSObject.Properties.Name
  $j | ConvertTo-Json -Depth 4 | Select-Object -First 200
  ```
  与 nuwa 文档记录的 `__DATA_CONST` 141 KiB / `__TEXT` 383 KiB 及“aston 压缩”做法对照（`MAIN@b0547c4 — docs/zh/devices/nuwa-lifengfeng05-code.md:294,386-393,409`）；把 V57AP 的 `__TEXT`/`__DATA_CONST`/`__LINKEDIT` 实际值记入迁移记录。若 `--fileset-reference` + LTO 参考核导致 `__DATA_CONST` 压力，优先按 nuwa 文档顺序：减 roots/去掉不必要 `extra_args` → 再用 aston/压缩（主线补丁是否已含需看 `patches/xnu-12377` 列表，B5 未确认）。
- **B4 PMGR class size（V57AP）**：用 `M27@6e24512 — scripts/check-fuxi-pmgr-layout.py`（只读提取脚本，参数 `image`/`--core`/`--reference`，见其 `:90-130`）对 V57AP kernelcache 运行；由于 `--reference` 需要一个含 `parent->getClassSize() != 0x...` 形式断言的 C++ 参考文件，而 peridot 的 `PeridotPower.cpp` 是硬编码 `0x738d8`（`DEV@ba893bc — package/PeridotPower.cpp:19,39,42`）：
  ```powershell
  $M27='F:\other_project\_refs\fuxi-mrioosts'
  $ref="$M27\scripts\check-fuxi-pmgr-layout.py"
  # 1) 先写一个仅含两行 getClassSize 断言的临时参考文件（值随意，脚本会打印 image_class_bytes 实际值）
  @'
  // tmp: only shape matters for extracting image class sizes
  if (parent->getClassSize() != 0x738d8) return false;
  if (nubMeta->getClassSize() != 0x0) return false;
  '@ | Set-Content "$env:TEMP\v57ap-pmgr-ref.cpp"
  python $ref '<path-to-V57AP-fileset-kernelcache>' --core 'F:\other_project\UniXNU' --reference "$env:TEMP\v57ap-pmgr-ref.cpp"
  ```
  记录 `image_class_bytes` 的 `ApplePMGR`/`ApplePMGRNub` 实际值；若与 D17AP `0x738d8` 不同，则 M3 必须改 `PeridotPower.cpp:19,42` 的 `0x738d8` 与 `static_assert` 文案，并按 `DEV/scripts/build-peridot-power.py` 重新编译 `PeridotPower.cpp`。**在未实测前不要把 0x738d8 当成 V57AP 可用**。

### 5.6 M2 验收清单

- [ ] `unixnu status --json -D ../UniXNU-peridot` 显示的 `os_profile` 为 `ios-27.0.1-24A446-v57ap`，profile 文件来自 `DEV/os-profiles/...`（可在 status 里查 profile 路径或直接看 `profiles.py:57-61` 行为）。
- [ ] V57AP IPSW 已获取，4 个 `[ipsw.sha256]` 成员校验通过（`ipsw.py:308-314`）。
- [ ] `scripts/policies/ios-27.0.1-24A446-v57ap/prelink-regression.json` 存在且 `kernelcache_sha256 == 349c4692…`。
- [ ] 首次 `unixnu kernel` 完成 prelink；`kernel.macho`/`kernel.json` 存在；记录 B4 的 PMGR size 与 B5 的段余量到迁移记录。
- [ ] `roots` 列表与 V57AP fileset 匹配（无 missing root 报错）。
- [ ] `python scripts/porting-record.py check --device ../UniXNU-peridot` 仍通过（若设备仓 profile 改动触发 porting-record 检查，按提示更新记录）。
- [ ] 回滚演练：把 `board.toml:16` 改回 `ios-27.0.1-24A446`，`unixnu status` 仍解析到 D17AP（不重建）。

---

## 6. Phase 3 — ABI fixture / 显示 / GPU 绑定（M3）

**预计工时 3–6 人日｜风险：高（ABI 地址空间整体切换）｜可独立回滚：部分（按文件回退）**

### 6.1 新增/替换 fixture 清单

| fixture | D17AP 现状（`DEV@ba893bc`） | V57AP 来源（`M27@6e24512` / `KERFAND`） | 关键字段差异 |
| --- | --- | --- | --- |
| IOAcceleratorES 168 槽 | `DEV/scripts/ioaccelerator-base-abi-d17ap-24A446.json`：`instance_bytes=136`、`virtual_entries=168`、`metadata_overrides=[0,1,7]`、`metaclass=0xfffffff00af02018`、别名 `0xfffffff009950cf0`/`0xfffffff009950d28`、`D2=0xfffffff009950d60`、`getMetaClass=0xfffffff009950dd0` | `M27/scripts/data/ioaccelerator-base-abi-24A446-v57ap.json`：同 `136/168/[0,1,7]`，但 `metaclass=0xfffffe000b976c78`、别名 `0xfffffe000a04bc50`/`0xfffffe000a04bc88`、`D2=0xfffffe000a04bcc0`、`getMetaClass=0xfffffe000a04bd30`、`collection_slide=0x1f000000000` | **不能只改 slide**：metaclass/D2/getMetaClass/别名全是新地址；`instance_bytes` 与槽数相同（168/136）是复用结构的唯一理由 |
| legacy display | `DEV/scripts/legacy-display-d17ap-24A446.json`：vtable `0xfffffff008023970`、`instance_size=0x1dd8`、`slots=13`、`collection_slide=0x0`、`kernelcache=d99b7719…` | `M27/scripts/legacy-display-24A446-v57ap.json`：vtable `0xfffffe0008333ee0`、`collection_slide=0x1f000000000`、`family_text=0xfffffe000a174f30`/`0xfffffe000a198160`、`pure_target=0xfffffe000b43aad8`、`instance_size=0x1dd8`、`slots=13` | 同 instance size/槽数；vtable/文本/纯目标全变 |
| HID device | `DEV/scripts/hid-device-24A446-d17ap.json`：207 槽、`instance_size=0xd0`、`C2/D2/gMetaClass` 为 `0xfffffff0…` | `M27/scripts/hid-device-24A446-v57ap.json`：207 槽、`instance_size=0xd0`、`C2/D2/gMetaClass` 为 `0xfffffe…` | 槽数相同；C2/D2/gMetaClass 需换 |
| HID event service | 目前由 peridot 侧? 若 `build-…` 使用 | `M27/scripts/hid-event-service-24A446-v57ap.json`（219 槽、`0xc8`） | 若 peridot HID 脚本需要，按 V57AP 值替换 |
| USB XDCI/XHCI | — | `M27/scripts/usb-xdci-24A446-v57ap.json`（280 槽、`0x2650`）、`usb-xhci-24A446-v57ap.json`（323 槽、`0xf88`） | 仅在启用 USB 栈时使用 |
| PMGR class size | `PeridotPower.cpp:19,42` 硬编码 `0x738d8` | 由 §5.5 的 `check-fuxi-pmgr-layout.py` 提取（B4） | 结果不同则必须改 `PeridotPower.cpp` 并重建 power archive |
| fileset symbols | `DEV/kits/XnuPrelink/fixtures/fileset-d17ap-24A446-symbols.json` | `MAIN/kits/XnuPrelink/fixtures/fileset-24A446-v57ap-symbols.json`（已存在，170850 B，`reference_kernelcache_sha256=38e6d9fa…`、`kernel_uuid=a5a62616-fa9c-337e-9c97-41bb2d427c63`、functions 162 / data 69 / sites 1）；`DEV` 里同名文件是 CRLF 版本（174183 B，内容字段相同） | 无需新增；XnuPrelink 自动扫描 `fixtures/fileset-*-symbols.json`（`MAIN@b0547c4 — kits/XnuPrelink/fileset_match.py:23,330`、`fileset_emit.py:673`） |

补充：`MAIN` 上游已有 `MP` 相关参考 `profiles/os/ipados-27.0.1-24A446/abi/original-classes.json`（`UP@fed8ee0`），但不是 V57AP 的；不要拿它替代 V57AP fixture。参考仓其他已移植项目（`fuxi-hanzi123-bilp` 等）的 fixture 组织方式与本表一致：`scripts/` 下 V57AP 独立 JSON + `scripts/data/` 下的 accelerator ABI JSON，per donor/build 分文件（`M27`）。

### 6.2 每个需改脚本的精确位置与改法

| 文件（`DEV@ba893bc`） | 当前行/行为 | 改法（建议参数化，不硬编码新 donor 地址） |
| --- | --- | --- |
| `scripts/build-gop-legacy-display.py` | `:20` `ABI_PATH = ... legacy-display-d17ap-24A446.json`；`:21-24` `collection_slide` 必须 `== 0`，否则 `SystemExit('The segmented D17AP fileset retains original kext addresses')`；`:120` 生成的注释写死 D17AP；`:273` `offset = va - 0xfffffff000000000`；`:344` `hid_abi_path = ... hid-device-24A446-d17ap.json`；`:346` 解析 `slots`；`:348` 注释写死 d17ap；`:421-424` 绑定 IOHIDDevice `C2/D2/gMetaClass` | ① 从 profile/env 读取 donor（例如 `V57AP_DONOR=1` 或 `board.toml` 的 `[gpu]`/`[payload]` 键）；② `ABI_PATH` 改为 `legacy-display-24A446-v57ap.json`（不要改原文件名以免回滚混淆）；③ **删除/放宽 `:22-24` 的 slide==0 断言**，改为按 fixture 的 `collection_slide` 计算基址：V57AP 为 `0x1f000000000`，VA 基址应为 `0xfffffe0000000000`（`0xfffffe0008333ee0` 等）；`offset = va - base`；④ HID 路径改为 `hid-device-24A446-v57ap.json`；⑤ 注释字符串用变量生成 |
| `scripts/build-adreno740-accelerator.py` | `:38-51`：`FILESET` 时优先 `board_recorded = scripts/ioaccelerator-base-abi-d17ap-24A446.json`，否则 `scripts/data/ioaccelerator-base-abi-24A446.json`；`:45` 把 board_recorded 复制到 `plan_path`；`:52-56` 无 plan 报错 | 增加 donor 选择：V57AP 时 `board_recorded = scripts/data/ioaccelerator-base-abi-24A446-v57ap.json`（可直接复用 `M27` 的该文件）；或给 `board.toml [gpu]` 加 `ioaccelerator_abi = "device:scripts/data/ioaccelerator-base-abi-24A446-v57ap.json"` 并让脚本读取；不要在 D17AP 与 V57AP 间按文件名猜 |
| `scripts/build-gop-legacy-display.py` 内 hid C2/D2/gMetaClass 绑定 | `:421-424` | 随 `hid_abi` 变量走；无额外改动 |
| `scripts/peridot_shared_cache.py` | `:35-39` `KERNEL_ADDRESS_MIN = 0xFFFFFFF000000000`（注释说当前 XNU 镜像在 `0xfffffff0...`）；`:99`、`:552` 用其判断 kernel 地址 | V57AP 的 kernel 地址在 `0xfffffe00...`，必须改为按 profile/共享缓存头计算（如读 `shared_region_start`/`max_slide` 或传入 `--kernel-address-min`）；**不能**把常量直接改成 `0xfffffe0000000000`，否则 D17AP 回滚路径又坏。建议抽成函数参数并给单测 |
| `scripts/build-peridot-entry.py`（旧 helper 路径） | `:94,96,167,251,477,539` 文案/断言绑定 D17AP trust caches、`D17AP root policy bundle`、`D17AP OS policy root UUID`；`:620` 固定两个 D17AP trustcache 成员；`:661` 固定 `trust_cache_sha256='b8f336d4…'`；`:477,539,645` 等 D17AP 字符串 | 先改文案为 donor 变量；`--ipsw-trust` 的两个成员改为由 profile/V57AP 提供（V57AP 为 `043-70219-666` + `043-69319-711`）；trust bundle SHA 改为从输入计算/由参数给；`--ufs-root` 的 root UUID 从 `board.toml`/profile 读取 |
| `scripts/peridot-timed-test.py` | `:338-343` data ramdisk SHA 白名单；`:345` `data_volume_uuid == "CB57576B-CA86-4AE9-960C-88E4849B7B9A"`；`:349-351` `official_trust_sha256`；`:361-368` `j["root_match_volume_uuid"] == "B08D232D-…"` | 上机前把 `:362` 的 root UUID 改为 V57AP 或**从 `board.toml` 读取期望值**（推荐，避免每换 donor 改测试脚本）；data ramdisk/volume UUID 若 V57AP 仍复用 peridot data seed 则保留 peridot 值（并确认 `data-persist` 语义）；trust SHA 按 V57AP 两个官方 trustcache 计算 |
| `scripts/pack-icon-service-xpc.py` | `:25-26` 固定 D17AP trustcache 成员名；`:82` 断言“保留两个 pinned D17AP modules” | 成员名/断言改为从 profile 或参数读取；否则 V57AP 的 owner trust bundle 无法通过 |
| `scripts/pack-native-metal-addon.py` | `:23-24` 固定 D17AP trustcache；`:118` `expected both pinned D17AP trust modules` | 同上 |
| `scripts/peridot-data-seed.py` | `:176` `expected the 24A446 D17AP OS volume` | 若 V57AP 换 OS 卷（`os_image_sha256=5f4750d9…`、`A2237493…`），seed 检查需按 profile 读取；否则保留 D17AP seed 只用于 D17AP |
| `scripts/peridot-startup.py` | `:77` `Expected matching unslid D17AP inputs` | 仅诊断脚本；换 V57AP 时改文案或按 fixture 地址空间参数化 |
| `scripts/build-peridot-root.py` | `:15` 硬编码 `('OS','043-69323-664'), ('SystemOS','043-70208-711')` | 仅离线解包检查；V57AP 时改成员号（V57AP 的 SystemVolume/SystemOS 成员号需从 IPSW 清单确认，B7） |
| `scripts/build-sheng-source-storage.py` | `:530-551` `--policy-dir` 解析；`:687` 注释称 D17AP 24A446 windows 为 raw APFS；`board.toml:89` 传 D17AP policy 目录 | 只需 `board.toml:89` 的 `--policy-dir` 换 V57AP 目录；脚本逻辑（root policies 打包）通用 |
| `scripts/make-peridot-adt.py`（旧 schema/旧 helper 路径） | `:38` `import d22ap_identity`；`:205-207` identity/product/buttons 来自 d22ap；`:284-288` 画布 1220x2712 | **schema 2 正常路径不经过本脚本**（`devicetree.py` 直接生成 ADT）；仅当仍用 `build-peridot-entry.py` 旧 helper 时需改。若保留旧路径，建议不再扩写，统一收口到 schema 2 |
| `package/PeridotPower.cpp` | `:19` `storage[0x738d8 - sizeof(IOPMGR)]`；`:39` D17AP 注释；`:42` `static_assert(sizeof(PeridotPower)==0x738d8, "D17AP PMGR instance size")` | 若 B4 实测 V57AP `ApplePMGR`/`ApplePMGRNub` 实例大小不同：改 `0x738d8` 为新值并改文案；否则保留（**不能**假设 V57AP 相同） |
| `package/BootLog.c` | `:719` 断言 `height==2712 && width==1220 && depth==32 && stride==4880` | 若保留 peridot 物理面板 1220x2712，则**不改**；若切 iPhone 17 面板/几何（见 §7.2），同步改 stride/尺寸 |
| `drivers/ShengHidInput/NativeHidInput.cpp` | `:98-99` `kEdgeX=48*65536/1220, kEdgeY=200*65536/2712`（依赖面板分辨率） | 保留 1220x2712 则不改；若用 1206x2622 或 1179x2556，应按新分辨率重算边缘像素或改比例归一化（`x<kEdgeX` 归一化到 65536） |

### 6.3 bootargs 与 probe guard 清理（V57AP）

- **删除 `offline-mobile-graphics-client=1`**（`DEV board.toml:210`）：M27 的 V57AP 板级 `kernel_args` 只有 `offline-mobile-graphics-load=1`（`M27@6e24512 — board.toml:205`），没有 `-client`；主线文档 `fuxi-mrioosts.md:63-66` 记录 fuxi 移植中已去掉该参数。
- **保留** `offline-mobile-graphics-load=1`、`vsync=60`、`touch-hid=1`、`offline-key-events=1`、`aks=1`、`aks-sls=3`、`gpu-addon=1` 等 peridot 仍需要的参数；删除时用 `os_overrides` 的 `kernel_args` 列表整体替换（`profiles.py:9-16` 数组合并是替换），**不要**只写 `remove` 数组（`remove` 是点分键，不是数组元素）。
- **IOUserClient2022 probe guard**：`fuxi` 参考仓的 `scripts/fuxi-adreno-sandbox.patch` 包含 “IOUserClient2022 probe guard”（`MAIN@b0547c4 — docs/zh/devices/fuxi-mrioosts.md:820`）；peridot 的 `zzw-native-adreno-sandbox-grant.patch` 已有通配 sandbox grant（`c83e1f7`），换 V57AP 后先以 V57AP 对照 `fuxi` 文档 `:820` 确认是否也需要 guard；如需要，按 fuxi 补丁移植到 `DEV/patches/xnu/series` 对应的 peridot 补丁里，**不要直接套 D17AP 的行号/UUID**（补丁行号依赖 V57AP kernelcache 文本）。
- 每次改 kernel_args 后用 `payload.py`/`build-peridot-entry.py` 的 1000B 检查（`10915db` 已把超限变成构建期报错；`DEV@ba893bc — docs/device-tests/native-metal-v2-addon.md:698` 记录过 1014B 超限教训）。

### 6.4 `text_fixups` / SpringBoard 文本修补（board.toml 示例）

主线 schema 2 支持把 `text_fixups` 写进 `board.toml` 的 `[payload]`，**两处都会校验生效**：`devicetree.py:406-410` 按 `[A-Za-z0-9_.-]{1,63},<hex offset>,<hex orig>,<hex new>` 校验并写 `/chosen/text-fixups`；`payload.py:322-326` 用同一正则再次校验，并把每条以 `--text-fixup` 传给 payload-adt 构建脚本。示例（放在 `[os_overrides."ios-27.0.1-24A446-v57ap".payload]` 下）——**以下偏移是 fuxi 的，不能直接用于 peridot，必须按 V57AP kernelcache/SpringBoard 实测替换**：

```toml
# 仅为形状示例，来自 M27@6e24512 — board.toml:109-131（dyld_shared_cache/image offset 文本修补）
[os_overrides."ios-27.0.1-24A446-v57ap".payload]
text_fixups = [
  # 例如 SpringBoard 的 CASecureIndicatorLayerInvalidName 文本修补；格式：<file>,<offset>,<original>,<replacement>
  # "SpringBoard,<hex-offset>,<hex-orig>,<hex-new>",
]
```

依据：

- fuxi-mrioosts 的格式为 `"<file>,<offset>,<orig>,<new>"`（`M27@6e24512 — board.toml:109-131`，首条 `dyld_shared_cache_arm64e.01,416f058,21020054,11000014`、`4c8e65c,17010037,08000014`、`4702038,c0120034,96000014`、`4c191dc,40030037,00130037`）。
- 主线 fuxi 文档说明 V57AP 的 `CASecureIndicatorLayerInvalidName` 用 text fixup 文本替换（`MAIN@b0547c4 — docs/zh/devices/fuxi-mrioosts.md:62-66`）；AMFI GOT 修补同样通过 `text_fixups`/fixture site（`fileset-24A446-v57ap-symbols.json:3326-3332` 的 AMFI GOT `0xfffffe000812db68` → `_unixnu_kernel_stack_shift`）。
- **不要**把 fuxi 的 offset 当作 peridot 的 offset：peridot 使用不同的 dyld shared cache（或不同的 SpringBoard 版本）时必须重新定位；未定位前宁可先不加 fixup，并在首次上机日志中按 §7.5 排查 `CASecureIndicatorLayerInvalidName`。

AMFI GOT site 示例（说明站点值）：

```json
// MAIN/kits/XnuPrelink/fixtures/fileset-24A446-v57ap-symbols.json:3326-3331（已存在）
"sites": [
  { "site": "0xfffffe000812db68", "native_symbol": "_unixnu_kernel_stack_shift",
    "evidence": "V57AP 24A446 AppleMobileFileIntegrity's only GOT slot for PAGE_SHIFT_CONST ..." }
]
```

### 6.5 M3 验收（含 ABI 校验命令）

```powershell
$MAIN='F:\other_project\UniXNU'; $DEV='F:\other_project\UniXNU-peridot'
# 1) fixture 文件存在与哈希记录
Get-ChildItem "$DEV\scripts" -Filter '*v57ap*.json',$null | Select-Object Name,Length
Get-ChildItem "$DEV\scripts\data" -Filter '*v57ap*.json',$null | Select-Object Name,Length

# 2) 设备仓既有 ABI/布局检查脚本（参数以 --help 为准；只读、无需设备）
Push-Location $DEV
python tests\peridot\check_board.py --help
python tests\peridot\check_pmgr_abi.py --help
python tests\peridot\check_virtual_methods.py --help
python tests\peridot\check_storage_sites.py --help
Pop-Location

# 3) 构建产物门禁（WSL 构建后执行，路径为示例目录，按实际输出替换）
# python3 scripts/peridot_build_gate.py <kernel.macho> <kernel.json>
# python3 scripts/peridot_build_gate.py <kernel.macho> <kernel.json> --allow-unqualified
# 4) 主机测试与端到端 ABI 生成的最小脚本调用（在 WSL 树）：
#   python3 scripts/build-gop-legacy-display.py ...  （由 unixnu kernel 的 archive 步骤自动调用）
#   python3 scripts/build-adreno740-accelerator.py ...（同上）
```

M3 验收清单：

- [ ] `legacy-display-24A446-v57ap.json`、`hid-device-24A446-v57ap.json`、`ioaccelerator-base-abi-24A446-v57ap.json` 已入库（或放 `DEV/scripts/data/` 并通过配置引用）；旧 D17AP JSON 保留不删（回滚用）。
- [ ] `build-gop-legacy-display.py` 不再断言 `slide==0`，V57AP 下 `offset` 使用 `0xfffffe0000000000` 基址；D17AP 下仍用 `0xfffffff000000000`（通过参数选择）。
- [ ] `peridot_shared_cache.py` 的 kernel 地址判断按 donor/slide 参数化，D17AP/V57AP 各有单测或快速断言。
- [ ] `board.toml` V57AP override 的 `kernel_args` 无 `offline-mobile-graphics-client=1`；长度 < 1000B。
- [ ] `PeridotPower.cpp` 的 PMGR size 已按 B4 实测（或明确记录“沿用 0x738d8，待上机验证”）。
- [ ] `text_fixups` 非空时通过 `devicetree.py:406-409` 的格式校验；空则不加。
- [ ] V57AP 构建产物通过 `peridot_build_gate.py`（严格模式或明确仅诊断的 `--allow-unqualified`）。
- [ ] 首次临时启动（按 §7.4）不出现 `AMFI No PMGR`、`OSEntitlements.cpp:863`、`IOUserClient.cpp:6640` 等 panic（见 §7.5）。

---

## 7. Phase 4 — 用户态 / 配对 / 板级回归（M4）

**预计工时 3–5 人日 + 上机轮次｜风险：高｜可独立回滚：是（回退到 D17AP 分支/tag）**

### 7.1 pairing pin 重生成步骤

依据：`DEV@ba893bc — docs/debugging-playbook.md:33-36`；`ensure-pairing-pin.py:24-25,47,56-61`；`MAIN@b0547c4 — scripts/unixnu/kernel.py:494-503`。

1. 备份旧 pin（在 WSL）：

```bash
# bash (WSL)
PIN=/home/sypw/.cache/peridot27/helpers/pairing-pin
cp -a "$PIN/aligned-kernel.map.json" "$PIN/aligned-kernel.map.json.bak-d17ap-20261228" 2>/dev/null || true
cp -a /home/sypw/.cache/peridot27/helpers/aligned-kernel.map.json /home/sypw/.cache/peridot27/helpers/aligned-kernel.map.json.bak-d17ap-20261228 2>/dev/null || true
```

2. 重建 V57AP native 内核（任何 `PeridotPower.cpp`/layout 改动都会让 pin 失效；`native-metal-v2-addon.md:700`）后，按 playbook 做 Pass 1 `unixnu prelink` 生成新的 `kernel.map.json`。
3. 用旧 pin（同 `DEVELOPMENT` flavor）为基底跑 `ensure-pairing-pin.py`（它由 `kernel.py` 自动调用；也可手动执行以查看 `--check-only`）：

```bash
# bash (WSL)，在构建树内（路径按实际 tree）
cd /mnt/f/other_project/UniXNU-peridot
python3 scripts/ensure-pairing-pin.py \
  --native   <new-native-kernel-elf> \
  --kernelcache <V57AP-fileset-kernelcache> \
  --work-map <tree>/build/xnu/.../kernel.map.json \
  --allow-mismatch
# 只检查不安装：
python3 scripts/ensure-pairing-pin.py --native <new-native> --kernelcache <v57ap-kc> --work-map <map> --check-only
```

4. 按 playbook §3 的规则：pin 独有 key 由 `llvm-nm-18` 在新 native 里唯一解析；**同时更新 `inputs.native_sha256` 与 `reference_sha256`**（漏更新 `reference_sha256` 会导致 `emit_prelink.py` 丢弃缓存 map 并退回约 427 stubbed）；写回 `aligned-kernel.map.json`、`kernel/kernel.map.json` 与 artifact map 后跑 Pass 2，验收 `unresolved closure references: 0; stubbed functions: ~92`（`DEV@ba893bc — docs/debugging-playbook.md:35-36`）。
5. 若 V57AP donor 导致 pin 映射大量失效（不是 8 字节平移可修），则属于 **B8 高风险项**：需重生成整张 pin（可能需从 V57AP 的 native/fileset 对照重建），预计增加 1–2 人日；遇到此情况优先回滚到 D17AP 主线分支，另立任务。

### 7.2 ADT identity 与显示几何三方案

| 方案 | ADT identity / product | 显示几何 | 需要改什么 | 风险/适用 |
| --- | --- | --- | --- | --- |
| **1. 最小闭环（推荐先做）**：不设 `artwork-device-subtype` | 保留 `model="xiaomi,peridot"`、`thin-bezel=1`（`DEV board.toml:128,131`）；profile 只提供 V57AP 的 `root/chosen`（`board-id=8`、`security-domain=1`、`amfi-only-platform-code=1`） | 保持 peridot 物理 1220x2712（`BootLog.c:719`、`NativeHidInput.cpp:98-99` 不变） | `os_overrides` 不覆盖 `adt.product`；不改 `make-peridot-adt.py`（schema 2 不经过它） | 先验证内核/AMFI/prelink/ABI 能否走到用户态；UI 缩放可能不正确，属预期 |
| **2. 启用 V57AP 子类型 + 保持 peridot 面板** | `adt.product` 加 `artwork-device-subtype=2622`（M27 `:71`，KERFAND 为 2436）等 iPhone 17 值 | 保持 1220x2712，但 SpringBoard 可能按 iPhone 17 逻辑点（402x874? 以实测为准）缩放；可加 `display-corner-radius`（M27 `:315-322` `1800000001000000`） | `os_overrides.adt.product`；可能需要 `text_fixups` 或 GFX 缩放配置；`BootLog.c`/`NativeHidInput.cpp` 暂不改 | 若 UI 缩放/圆角正常，可作为中期方案；需检查触摸坐标系与面板方向（1220x2712 与 1206x2622 的比例差极小但非零） |
| **3. 完全按 V57AP 面板几何（1206x2622 或 iPhone 17 面板）** | 同方案 2，或 `model` 改 `iPhone18,3`（不推荐：会触发 MobileGestalt/机型判断与 peridot 硬件 DT 不符） | 改 `BootLog.c:719` 的 `height/width/stride`（按真实 stride 实测）、`NativeHidInput.cpp:98-99` 的边缘像素、`make-peridot-adt.py:287-288`（仅旧 helper）；显示面板本身的物理分辨率不可能通过软件改变——**本项目建议保持 peridot 物理面板 1220x2712，不采用本方案** | 多个 C/C++ 断言与常量；回归风险最高 | 仅当明确要把 donor 显示几何当唯一真值时考虑；否则不做（列入 §10.5 暂缓清单） |

推荐：**M4 先用方案 1 跑通内核→AMFI→prelink→用户态启动链**；只有确认用户态需要 iPhone 17 子类型才能继续时再切方案 2；方案 3 暂缓。

### 7.3 触摸 / HID / BootLog / 图标缓存回归项

- **触摸与 HID**：`board.toml:207 "peridot-touch=4"`、`:208 "touch-hid=1"`、`:251 "offline-key-events=1"` 保留；`drivers/ShengHidInput/NativeHidInput.cpp:98-99,139` 依赖 1220x2712 的边缘像素；`hid-device-24A446-v57ap.json` 的 `C2/D2/gMetaClass` 换新后，检查 `IORegistry`/BootLog 中 `IOHIDDevice` 构造是否成功（若 panic 见 §7.5）。
- **BootLog 假设**：`DEV board.toml:213-216`（`sheng-log=1`、`sheng-diag=1`、`sheng-diag-full=1`、`log-display=1`、`log-gpu=1`）是 peridot 板级诊断参数，不随 donor 变；`BootLog.c:719` 的 2712x1220/4880 断言在方案 1/2 下保持。上机轮次仍按 peridot 串号 `cbaedb69`、`--camera scripts\peridot-gridcam-hd.py --persistent-report` 与自动复位参数（`docs/debugging-playbook.md:8-9,132-138`）。
- **图标缓存**：`pack-icon-service-xpc.py:25-26,82` 的 D17AP trustcache 成员/断言要改成 V57AP（§6.2）；图标缓存生成依赖的 `out/.../root-policies.bin` 来自 V57AP policy 目录（`board.toml:89,182`）；首轮关注用户态是否出现 `CASecureIndicatorLayerInvalidName` 文本修补缺失（§7.5）。
- **配对/认证**：`board.toml:114-119` 的 `system-volume-auth-blob` 与 `:191` SHA 必须换成 V57AP（B7）；`board.toml:121-124` 的 `BNCH` 结构占位可保留（`peridot-root-auth.md:24-26` 明确它不表示真实 nonce）；**不得**注入未确认的 `root-snapshot-name`/`boot-nonce`/`apfs-preboot-uuid`/`boot-manifest-hash`。
- **`unique_chip_id`**：`board.toml:260` `"required"` 保留（`devicetree.py:359-366` 强制传入 `--unique-chip-id`）；构建命令需提供真实 seed（见 `build-peridot-entry.py --unique-chip-id` / `devicetree.py` 文档）。

### 7.4 上机验证流程（真实命令，不编造）

> 原则：只做 `fastboot boot` 临时启动；通过 `scripts/peridot-timed-test.py`（工作目录 `F:\other_project\UniXNU-peridot`）；先 `--archive-only` 校验本地元数据/SHA，再真机。

1. **构建/打包**（WSL，迭代路径；正式路径用 `scripts/package.sh`，见 §1.9）：

```bash
# bash (WSL)，按 docs/device-tests/incremental-build-boundaries.md:7-13
# 工具链与树：/home/sypw/.cache/peridot27/port（或新副本），设备仓 -D /mnt/f/other_project/UniXNU-peridot
# 旧 helper 入口（示例，路径需按实际环境替换；来自 docs/device-tests/native-metal-v2-addon.md:97-111）：
python3 pack/build-peridot-entry.py \
  --fileset --allow-unqualified-fileset --timer --ipsw-trust \
  --gpu-addon "$repo/out/native-metal-build/gpuaddon.bin" \
  --owner-trust-cache "$repo/out/native-metal-build/owner-trust.bundle" \
  --cpu-init 3 --checkpoint unmappedPanic \
  --progress-grid --lock-grid --ufs-root \
  --sheng-log --sheng-diag --sheng-autoreset 300 \
  --watchdog-idle 420 --watchdog-max 600 --watchdog-grace 8 \
  --data-ramdisk "$cache/helpers/aligned-pack/old-EFI__UniXNU__Payloads__scratch-data.img" \
  --artifact-label metal-wd420
```

   - 注意该示例的 `build-peridot-entry.py` 是旧 helper 路径，仍带 D17AP 相关断言（§6.2）；schema 2 主线应优先走 `unixnu payload`/`bootimg`（`incremental-build-boundaries.md:11-12` 的 helpers）并在 `board.toml` 里传 V57AP 的 `payload.adt`/trust/policy；`$repo`/`$cache` 是文档中的环境变量，按本机实际路径替换，不要照抄字面值。
   - 先做 `--archive-only` 校验（`docs/device-tests/native-metal-v2-addon.md:115-116`）：

```powershell
# PowerShell：在 DEV 根目录（peridot-timed-test.py 要求工作目录正确，docs/debugging-playbook.md:8）
Set-Location F:\other_project\UniXNU-peridot
python scripts\peridot-timed-test.py --serial cbaedb69 `
  --boot <IMAGE_SHA256> `
  --artifact-dir out\artifacts\driver-fileset\<ARTIFACT_DIR> `
  --archive-only
```

   - `peridot-timed-test.py` 参数定义来自 `DEV@ba893bc — scripts/peridot-timed-test.py:16-58`（`--serial`、`--boot`、`--artifact-dir`、`--archive-only`、`--camera`、`--leave-fastboot`、`--persistent-report`、`--host-deadline-seconds`）。

2. **真机临时启动轮次**（确认 live-session 后；`peridot_fastboot.py:146-148` 的 `check_product` 必须返回精确 `OKAYperidot`）：

```powershell
Set-Location F:\other_project\UniXNU-peridot
# 短诊断轮（自动复位参数来自 playbook:134，但 timed-test 本身不接 --timer 等参数；复位参数应已写入镜像/entry.json）
python scripts\peridot-timed-test.py --serial cbaedb69 `
  --boot <IMAGE_SHA256> `
  --artifact-dir out\artifacts\driver-fileset\<ARTIFACT_DIR> `
  --camera scripts\peridot-gridcam-hd.py --persistent-report
# 需要把设备留在 fastboot：追加 --leave-fastboot
```

   - 提醒：`docs/debugging-playbook.md:134-136` 的 `--timer --watchdog-idle ... --sheng-autoreset ... --kernel-arg cpumask=0xfd` 是**构建脚本**（`build-peridot-entry.py`/旧 helper）的参数，不是 `peridot-timed-test.py` 的参数；不要把两者混用。timer 轮必须带 `cpumask=0xfd`（`playbook:138`）。
   - 摄像头可选；串号 `cbaedb69`；持久 BootLog 为主证据（`playbook:9,11-13`）。

3. **日志回收/排错**（设备仓已有脚本；参数以 `--help` 为准）：

```powershell
Set-Location F:\other_project\UniXNU-peridot
python scripts\pull-peridot-log.py --help
python scripts\peridot-set-boot-args.py --help
# 恢复 fastboot/避免挂在 fastboot（仅在设备卡在 fastboot 时）：
powershell -ExecutionPolicy Bypass -File scripts\recover-peridot-fastboot.ps1 -Serial cbaedb69 -TimeoutSeconds 90
```

   - `pull-peridot-log.py` 与 `peridot-set-boot-args.py` 的参数定义未在本轮逐项核实，首次使用先看 `--help`；恢复脚本参数来自其 `param()` 块（`DEV@ba893bc — scripts/recover-peridot-fastboot.ps1:1-4`：`-Serial`（或 `$env:PERIDOT_SERIAL`）、`-TimeoutSeconds`，默认 90），脚本用受限 `getvar product` 判断 `adb`/`fastbootd`/`bootloader`/`stale-fastboot`（同文件 `:67-79`）。

### 7.5 失败排查对照表（已知 panic / 症状）

| 现象 | 原因 | 处置 | 证据 |
| --- | --- | --- | --- |
| `OSEntitlements.cpp:863` AMFI GOT panic（V57AP） | AMFI 的 GOT slot 指向 `PAGE_SHIFT_CONST`，未按 V57AP fixture 打 site | 用 V57AP `fileset-24A446-v57ap-symbols.json:3326-3332` 的 `site=0xfffffe000812db68 → _unixnu_kernel_stack_shift`；确认 prelink 使用 V57AP fixture（不是 D17AP）并重建 | `MAIN@b0547c4 — kits/XnuPrelink/fixtures/fileset-24A446-v57ap-symbols.json:3326-3332`；`docs/zh/devices/fuxi-mrioosts.md:62-66` |
| `IOUserClient.cpp:6640` panic（V57AP） | `IOGPUFamily`/`IGPUProxy` 的 IOUserClient 类/ABI 未换 V57AP fixture；或 `offline-mobile-graphics-client=1` 仍触发走 D17AP 客户端路径 | 检查 `build-adreno740-accelerator.py` 是否加载了 `ioaccelerator-base-abi-24A446-v57ap.json`；删除 `board.toml:210` 的 `-client=1`；核对 `text_fixups` 是否含 fuxi 文档的 SpringBoard/IGPU 修补 | 现象名来自 `docs/zh/devices/fuxi-mrioosts.md` 的已知记录（06 报告 §失败排查） |
| `AMFI No PMGR` panic | prelink 后 `ApplePMGR` 被 stub（pairing pin 未匹配 native 布局），或 PMGR class size 变化导致 `PeridotPower.cpp` 实例大小断言/布局不匹配 | 重跑 pairing pin（§7.1）；按 §5.5 重新提取 V57AP PMGR class size 并改 `PeridotPower.cpp:19,42`；确认 `PeridotPower` 仍注册到 PMGR | `MAIN@b0547c4 — docs/zh/devices/fuxi-mrioosts.md:329`；`DEV — docs/device-tests/native-metal-v2-addon.md:700` |
| `CASecureIndicatorLayerInvalidName`（用户态 SpringBoard 日志/崩溃） | 缺少与 V57AP OS 匹配的 SpringBoard/文本替换（text fixup） | 用 `text_fixups` 做文本替换（§6.4），偏移按 V57AP 实测；若无对应偏移，先确认是否为 D17AP 的旧 fixup 被误用 | `MAIN@b0547c4 — docs/zh/devices/fuxi-mrioosts.md:62-66`、`docs/zh/devices/fuxi-mrioosts.md:145` |
| prelink 段余量不足 / `__DATA_CONST` 溢出（或 ast on 压缩后仍不足） | V57AP 的 `__TEXT`/`__DATA_CONST` 余量与 D17AP 不同；roots/extra_args 过多 | 读 `kernel.json` 段余量（§5.5）；先减少 roots/去掉 `extra_args` 非必要项，再考虑压缩；对照 nuwa `141 KiB vs 383 KiB` 的记录 | `MAIN@b0547c4 — docs/zh/devices/nuwa-lifengfeng05-code.md:294,386-393,409` |
| prelink 回归失败（policy 拒绝） | `kernelcache_sha256` 不等于 V57AP，或 `kernel.json` 触发 policy 的回归否定 | 校验 policy JSON 的 `kernelcache_sha256==349c4692…`；看 `kernel.py:517-528` 抛出的具体字段；用 `prelink-regression.json` 的 allow/deny 条目逐项对照 `kernel.json`（不要绕过 policy） | `MAIN@b0547c4 — scripts/unixnu/kernel.py:517-528` |
| 构建报 `patch missing` / `patch appears twice` | profile series 仍指向已删除的 ipados `vm-apple-protect-decrypt-err.patch`；或 43-bit 补丁同时在 arch 与 soc series | 删掉 profile series 第 14 行（§4.2）；确认 43-bit 只在 `SOC` 系列；`git grep -n 'PERIDOT_USER_VA_43BIT'` 检查 | `MAIN@b0547c4 — scripts/unixnu/patches.py:25-34` |
| 真机停在 fastboot/无 BootLog | `getvar:product` 不是 `OKAYperidot`（不是 peridot live-session）；或设备未从 fastboot 退出 | 只用 `peridot_fastboot.py` 探针；按 `AGENTS.md` 恢复顺序（先停 fastboot 客户端，再停 ADB/诊断，不要盲目循环 Hub 口）；不要把 `Too many links` 当成功 | `DEV@ba893bc — scripts/peridot_fastboot.py:102,146-148`；`AGENTS.md` |

### 7.6 M4 验收清单

- [ ] pairing pin 已针对 V57AP native/fileset 重建并通过 Pass 2（`unresolved closure references: 0; stubbed functions: ~92` 或记录新的基线并解释差异）。
- [ ] `board.toml` V57AP override 生效：`os_profile`、`payload.adt.chip_id=8150`、`root_match_volume_uuid=A2237493-…`、`system-volume-auth-blob` 与 SHA 一致。
- [ ] 首次临时启动能进入持久 BootLog；A 文件/`sheng-log` 写入正常（非 `A files=-1` 的 addon 挂载失败）；无 §7.5 中任一 panic。
- [ ] 屏幕显示/触摸/Home 手势（`NativeHidInput.cpp:98-99`）按方案 1 的工作假设验证；若切方案 2，记录子类型/圆角/缩放结果。
- [ ] 图标缓存/桌面（SpringBoard）能出现首屏；如出现 `CASecureIndicatorLayerInvalidName`，已按 §6.4 处理或标记为已知阻塞。
- [ ] 摄像头轮次与 BootLog 记录均归档到 `out/artifacts/...` 对应目录；回滚方案（切回 `ios-27.0.1-24A446`）已验证可解析。
- [ ] 所有改动（fixture/脚本/board/DEV profile）均已提交到 `donor/v57ap`/`peridot/ios27-mainline` 并打 tag；工作树无未提交改动（报告文件除外）。

---

## 8. 回滚手册

### 8.1 每阶段回滚命令（PowerShell）

```powershell
$MAIN='F:\other_project\UniXNU'; $DEV='F:\other_project\UniXNU-peridot'; $SOC='F:\other_project\UniXNU-sm8635-common'

# 通用：先看当前分支与状态，再决定回滚粒度
git -C $MAIN status --short
git -C $MAIN branch --show-current

# 回滚 M1（放弃主线分支改动，保留冻结的原分支）
git -C $MAIN switch peridot/ios27          # 回到冻结基线工作树
# 或强制把新分支拉回起点（会丢新分支提交，确认 tag 已存在再执行）
# git -C $MAIN branch -f peridot/ios27-mainline upstream/main

# 回滚 M2（profile/override 级，不动源码）
# 1) 把 DEV board.toml:16 的 os_profile 改回 "ios-27.0.1-24A446"
# 2) 删除/暂存 DEV/os-profiles/ios-27.0.1-24A446-v57ap 与 MAIN/scripts/policies/ios-27.0.1-24A446-v57ap
# 3) 重建树/配置：unixnu defconfig peridot_defconfig -D ../UniXNU-peridot ; unixnu status --json -D ../UniXNU-peridot | Select-String os_profile
git -C $DEV status --short

# 回滚 M3（按文件收回到 M2 状态；fixture/脚本改动以 commit 粒度 revert 或 checkout <m2-tag> -- <file>）
# 例：
# git -C $DEV checkout <m2-tag> -- board.toml scripts/build-gop-legacy-display.py scripts/build-adreno740-accelerator.py scripts/peridot_shared_cache.py
# git -C $MAIN checkout <m2-tag> -- scripts/unixnu/kernel.py

# 回滚 M4（真机/配对回退到 D17AP 可上机路径）
# 1) 把 DEV board.toml 的 os_profile 改回 ios-27.0.1-24A446；还原 pairing pin 备份：
#    cp -a /home/sypw/.cache/peridot27/helpers/pairing-pin/aligned-kernel.map.json.bak-d17ap-20261228 \
#          /home/sypw/.cache/peridot27/helpers/pairing-pin/aligned-kernel.map.json  (WSL)
# 2) 回滚到 tag：
#    git -C $MAIN switch peridot/ios27        # 或 checkout peridot-d17ap-baseline-20261228
#    git -C $DEV  checkout peridot-device-baseline-20261228 -- board.toml scripts
# 3) 同步 WSL 树后重建 D17AP 镜像（按既有 D17AP 流程）
```

### 8.2 回滚后需恢复的文件/配置清单

- `DEV/board.toml`：`os_profile`、`adt.chosen.bytes.system-volume-auth-blob` + `system_volume_auth_sha256`、`payload.adt.chip_id`、`root_match_volume_uuid`、`[kernel] archives` 里的 `--policy-dir`、`payload.kernel_args`（恢复 `offline-mobile-graphics-client=1`）。
- `MAIN/profiles/os/ios-27.0.1-24A446/patches/xnu/series`（若 M1 中临时改过）、`MAIN/scripts/policies/...`（V57AP 目录可保留在分支但不要被 D17AP 引用）。
- `DEV/scripts/*.py` 中被改的 donor 常量（§6.2 列表）；`DEV/scripts/data/*v57ap*.json` 可保留作回滚资产。
- WSL：`/home/sypw/.cache/peridot27/port`（从 `port-d17ap-baseline-20261228` 恢复）、`helpers/pairing-pin`（从备份恢复）、`helpers/aligned-pack/entry-root/board.toml`（是 `DEV` 的副本，改过要同步回去，`native-metal-v2-addon.md:701`）。
- 真机：若临时启动失败，按 `AGENTS.md`/`docs/debugging-playbook.md` 恢复 Android 启动，不执行任何 flash。
- 分支/tag 保留：`peridot-d17ap-baseline-20261228`、`peridot-device-baseline-20261228`、`sm8635-baseline-20261228`、`upstream-fed8ee0-20261228` 永久保留；`peridot/ios27` 永久保留；`peridot/ios27-mainline`、`donor/v57ap` 在 M4 验收前不删除（回滚资产）。

---

## 9. 风险登记与未确认项（B1–B11）

### 9.1 风险登记表

| ID | 风险 | 概率 | 影响 | 触发点 | 缓解/检测 | 负责人/阶段 |
| --- | --- | --- | --- | --- | --- | --- |
| R1 | `upstream/main` 在 12-28 后新增 iOS 27 profile/补丁，导致 4 个重叠文件变化 | 中 | 中 | M0 fetch | 重新 `git diff --name-only`；按新交集重跑 §4.2；优先采用上游实现（如上游已加 iOS 27 profile，则直接改造它而非自建） | M0→M1 |
| R2 | V57AP 的 `ApplePMGR`/`ApplePMGRNub` 实例大小 ≠ `0x738d8` | 中 | 高 | M2/M3 | 按 §5.5 B4 提取；改 `PeridotPower.cpp:19,42` 并重建 | M2 |
| R3 | V57AP prelink 段余量不足 / `__DATA_CONST` 溢出 | 中 | 高 | M2 首次 prelink | 记录 `kernel.json` 段余量；按 nuwa 文档减 roots/压缩 | M2 |
| R4 | pairing pin 大规模失效（不是简单 8 字节平移） | 中 | 高 | M3/M4 | 先保留 D17AP 主线；按 §7.1 重建，若无法自动 rebase 则标记阻塞并回滚 | M4 |
| R5 | V57AP 用户态/AMFI/IOGPU ABI 仍需要额外 fixture（本清单外） | 高 | 中 | M3 首次启动 | 看 panic；对照 M27/KERFAND 的 fixture 列表补；不要硬编码地址 | M3 |
| R6 | `system-volume-auth-blob` 未替换或 SHA 不符 | 中 | 高 | M2 构建 | `payload.py:163-167` 会在构建期拒绝；B7 实测后再进 M3 | M2 |
| R7 | `ArmCpu`/`GopFramebuffer` 子模块 fork 提交与上游冲突/无法 push | 中 | 中 | M1 | 按 §4.6；Gop 用设备仓快照，ArmCpu 走 PR 或设备仓快照 | M1 |
| R8 | `report` 文件（06/07）未跟踪，切换分支/清理时丢失 | 低 | 低 | M0/M1 | 已复制到 `$BK`；报告保留原分支工作树 | M0 |
| R9 | 真机进入错误 fastboot/变砖风险 | 低 | 高 | M4 | 严格 `fastboot boot` + `getvar:product==peridot`；不 flash；恢复脚本 | M4 |

### 9.2 未确认项（B1–B11）可执行验证命令/勾选项

> 说明：B1–B11 来自 06 §9；本手册把每一项落成可执行命令。命令中 `<...>` 需替换实际值；`$MAIN/$DEV/$SOC/$REF` 等变量在对应会话中先定义。

**B1 — 12-28 上游是否有新提交（此前 fetch 两次失败）**

```powershell
git -C F:\other_project\UniXNU fetch upstream origin 2>&1 | Tee-Object "$ENV:TEMP\fetch-b1.log"
git -C F:\other_project\UniXNU log --oneline fed8ee0..upstream/main
git -C F:\other_project\UniXNU log --stat --oneline fed8ee0..upstream/main | Select-Object -First 80
# 失败时只读探测：
git -C F:\other_project\UniXNU ls-remote upstream refs/heads/main
git -C F:\other_project\UniXNU ls-remote upstream 'refs/pull/*/head' | Select-Object -Last 20
```
- [ ] 已确认 `upstream/main` 当前 SHA；若有新增提交，记录了是否触及 `profiles/arch/arm64e/patches/xnu/series`、`.gitmodules`、`drivers/ArmCpu`、`drivers/GopFramebuffer`、`scripts/unixnu/*`。

**B2 — upstream 是否有 iOS 27 profile 正式分支/PR**

```bash
# WSL/bash（或 PowerShell 改成对应 git ls-remote）
git ls-remote https://github.com/UniXNU/UniXNU.git 'refs/heads/*' | grep -iE 'ios|27|v57|iphone' || true
git ls-remote https://github.com/UniXNU/UniXNU.git 'refs/pull/*/head' | wc -l
# 已装 gh 时：
gh pr list -R UniXNU/UniXNU --state all --search 'ios-27 OR ios 27 OR iPhone 17 OR v57' --limit 30
```
- [ ] 已查 `UP/profiles/os`（当前无 `ios-27*`）；若有新分支/PR，记录是否可直接 rebase 到它并丢弃我们自建的 `ios-27.0.1-24A446` profile。

**B3 — nuwa-lifengfeng05-code（D94AP）仓库 404**

```powershell
git ls-remote https://github.com/lifengfeng05-code/UniXNU-nuwa 2>&1 | Tee-Object "$ENV:TEMP\nuwa-lsremote.log"
Get-Content F:\other_project\_refs\clone-iphone17.log -ErrorAction SilentlyContinue
```
- [ ] 仍 404（或已可访问并已浅克隆到 `_refs`）；未克隆时只用 `MAIN/docs/zh/devices/nuwa-lifengfeng05-code.md` 作 D94AP 对照（`:63,70,241-243,294,386-393,409`）。

**B4 — V57AP `ApplePMGR`/`ApplePMGRNub` class size 未提取**

```powershell
$M27='F:\other_project\_refs\fuxi-mrioosts'
Get-Content "$M27\scripts\check-fuxi-pmgr-layout.py" | Select-String -Pattern 'add_argument|--core|--reference|def main' | Select-Object -First 12
# 实际运行见 §5.5（需 V57AP fileset kernelcache 与临时 reference 文件）
```
- [ ] 已记录 `check-fuxi-pmgr-layout.py` 输出的 `image_class_bytes` 两项值；若 ≠ `0x738d8`，已列修改 `PeridotPower.cpp` 的任务。
- [ ] 若该脚本与 V57AP kernelcache 不兼容（如只支持 24A446 iPad），已记录报错并改用等价离线解析（不得猜测）。

**B5 — V57AP prelink 段余量未知**

```powershell
# 首次 prelink 成功后（WSL 构建树 out/<device>/<os_profile>/<config>/.../kernel.json）
Get-ChildItem -Recurse -Filter 'kernel.json' F:\other_project\UniXNU\out | Sort-Object LastWriteTime -Descending | Select-Object -First 5 FullName,Length
$j = Get-Content '<上述选定的 kernel.json>' -Raw | ConvertFrom-Json
$j.PSObject.Properties.Name
# 把 __TEXT/__DATA_CONST/__LINKEDIT 等实际字段与 nuwa 文档 141 KiB/383 KiB 记录对比
```
- [ ] `kernel.json` 已生成且记录段余量；与 policy 自动检查通过（`kernel.py:517-528`）。

**B6 — V57AP fileset 是否有 `IOHIDEventDriver`/`AppleKeyStoreState` 等 roots**

```powershell
$PROF='F:\other_project\_refs\fuxi-mrioosts\os-profiles\ios-27.0.1-24A446-v57ap\profile.toml'
$l=(Get-Content $PROF)[39]    # M27 roots 行（行号用 §1.6 复核）
foreach ($k in @('IOHIDEventDriver','IOHIDFamily','AppleKeyStoreState','AppleMobileFileIntegrity','IOGPUFamily','IOMobileGraphicsFamily','ApplePMGR','AppleARMPlatform')) { "{0}: {1}" -f $k, ($l -match $k) }
# kerfand 对照：roots 在 profile 第 37 行并含 ! 排除项
```
- [ ] 已核对：M27 roots（32 项）含 `IOHIDFamily`、`IOGPUFamily`、`AppleMobileFileIntegrity`、`ApplePMGR`、`AppleARMPlatform`，**不含** `IOHIDEventDriver` 与 `AppleKeyStoreState`；KERFAND roots（46 项，含 `!` 排除）**含** `IOHIDEventDriver`，不含 `AppleKeyStoreState`。
- [ ] 已用 peridot 的首次 V57AP prelink 日志确认最终 roots 在 fileset 中存在（无 missing）；如需要 `AppleKeyStoreState`（peridot keystore），检查 V57AP fileset 是否含对应 kext 并按 `XnuPrelink` roots 规则加入或改用 V57AP 实际存在的 kext 名。

**B7 — V57AP policies 与 `system-volume-auth-blob`**

```powershell
# 1) 参考 policies 已复制后核对：
Get-ChildItem F:\other_project\UniXNU\scripts\policies\ios-27.0.1-24A446-v57ap -Recurse -File | Select-Object FullName,Length
(Get-Content F:\other_project\UniXNU\scripts\policies\ios-27.0.1-24A446-v57ap\prelink-regression.json -Raw | ConvertFrom-Json).kernelcache_sha256
# 2) 需从 V57AP IPSW 找到 SystemVolume 的 root_hash 成员（成员号以 ipsw/解包清单为准）
#    参考 D17AP 的文档记录方式：MAIN/docs/zh/porting/peridot-root-auth.md:5-18（Firmware/043-69323-664.dmg.aea.root_hash → 208B payload）
#    可用 ipsw 工具/现有 ipsw.py 缓存目录 out/ipsw/24A446/ 查看 V57AP 成员名（不猜测成员号）
Get-ChildItem F:\other_project\UniXNU\out\ipsw\24A446 -ErrorAction SilentlyContinue | Select-Object Name,Length
```
- [ ] `prelink-regression.json` 的 `kernelcache_sha256` 等于 V57AP `349c4692…`。
- [ ] 已确认 V57AP `SystemVolume` 的 `*.root_hash` 成员号并解出 208B payload，更新 `board.toml` 的 `system-volume-auth-blob` 与 `system_volume_auth_sha256`；`SystemOS` 对应成员单独记录（`peridot-root-auth.md:18` 提醒两者不可互替）。
- [ ] 若 fuxi 参考仓无 `system-volume-auth-blob`（M27/KERFAND 均 grep 未命中），说明该值需自建，已标记为 M2 阻塞项直到实测。

**B8 — pairing pin 重生成**

```bash
# WSL：先确认 pin 目录内容与时间
ls -l /home/sypw/.cache/peridot27/helpers/pairing-pin/ /home/sypw/.cache/peridot27/helpers/aligned-kernel.map.json
# 备份后按 §7.1 运行 ensure-pairing-pin.py（手动可加 --check-only）
python3 /mnt/f/other_project/UniXNU-peridot/scripts/ensure-pairing-pin.py --help
```
- [ ] 旧 pin 已备份；`--check-only` 在 V57AP 上给出明确结论；Pass 2 达到 `unresolved closure references: 0`（stubbed 数与基线对比并记录）。

**B9 — sypw233 镜像 vs 官方子模块提交差异（本轮已首测）**

```powershell
# 命令模板见 §3.2；本轮结果：
# ArmCpu: fork 1 commit (026a955) vs upstream 2 commits (cec5600, 3c8744f); merge-base 13a27d4
# GopFramebuffer: fork 2 commits (133c815, 02af01e) vs upstream 6 commits (3d84569..526b52c); merge-base c24022f
# RamBlock: upstream 847e720 是本地 d35966b 的祖先（fork +1）
# 另核对设备仓快照：
git -C F:\other_project\UniXNU status --short drivers
git -C F:\other_project\UniXNU-peridot ls-files drivers/GopFramebuffer | Select-Object -First 3
```
- [ ] 已确认 `GopFramebuffer` 的主仓 gitlink 是否真的被设备仓快照覆盖（`feeds.py:150`；可在 `unixnu status --json` 的模块来源列表中核对 origin=local/device）；若未被覆盖，按 §4.6 改为 rebase fork 后 pin 或设备仓快照。
- [ ] `ArmCpu` 新 fork commit（rebase 后）已记录 SHA；`RamBlock` 保持 `d35966b`。

**B10 — 硬件限制（SoC/面板/触摸/传感器）**

- [ ] 在 M3/M4 上机前记录 peridot 硬件不可变项：SM8635（8 核）、Adreno 735、面板 1220x2712（`BootLog.c:719`）、触摸边缘像素（`NativeHidInput.cpp:98-99`）、PMGR 实例大小（B4）。任何与 donor（iPhone 17）不一致的项只能参数化/适配，不能通过改 ADT 名字解决。

**B11 — roots 的 `!` 排除语法主线是否支持（本轮已解：支持）**

```powershell
$MAIN='F:\other_project\UniXNU'
Select-String -Path "$MAIN\kits\XnuPrelink\fileset_emit.py" -Pattern "startswith\('!'\)|root\[0\]|dropped|required" | Select-Object -First 12
Select-String -Path "$MAIN\scripts\unixnu\kernel.py" -Pattern "for root in spec.get\('roots'" -Context 0,2
```
- [ ] 结论已确认：`fileset_emit.py:69-80` 解析 `root[0] == '!'`（排除且要求匹配），`:140-153` 对 `IOPersonalities`/`OSBundleLibraries` 做剔除；`kernel.py:485-486` 按原样传 `--root`。因此可直接采用 KERFAND 的 `!` 排除写法。
- [ ] 若 `MAIN` 在 M0 fetch 后有更新：重新执行上面的 grep 确认语法未变。

---

## 10. 附录

### 10.1 总文件变更清单（带复选框）

**`MAIN` on `peridot/ios27-mainline`**

- [ ] `profiles/arch/arm64e/patches/xnu/series`：保持 `UP` 版（不含 43-bit 三补丁）
- [ ] `patches/xnu-12377/{native-pac-shared-region,native-pac-user-43bit,peridot-set-tcr-43bit}.patch`：从主仓移出（迁到 `SOC`）
- [ ] `profiles/os/ios-27.0.1-24A446/patches/xnu/series`：删除第 14 行 `vm-apple-protect-decrypt-err.patch`（`UP` 已由 arch series 应用）
- [ ] `scripts/unixnu/kernel.py`：pairing-pin 外部脚本 opt-in（`494-503` 一带）
- [ ] `scripts/unixnu/payload.py`：`PERIDOT_*` 探针环境变量整理/文档化（`253-275`）；确认 `text_fixups` 两处校验一致（`devicetree.py:406-410` 与 `payload.py:322-326`）
- [ ] `scripts/unixnu/patches.py`：Linux peridot 专用补丁改由 board/profile 声明（`35-38`）
- [ ] `scripts/unixnu/test_*.py`：为以上改动补主机测试
- [ ] `scripts/policies/ios-27.0.1-24A446-v57ap/**`：从 `M27@6e24512` 复制（或放 `DEV/scripts/policies`）
- [ ] （可选）`profiles/os/ios-27.0.1-24A446-v57ap/**`：若选主线存放 profile 而非设备仓
- [ ] `reports/review-20261227/06-*.md`、`07-*.md`：保留在原 `peridot/ios27` 工作树/分支，不随 `peridot/ios27-mainline` 提交

**`SOC` on `xnu-43bit`**

- [ ] `patches/xnu-12377/{native-pac-shared-region,native-pac-user-43bit,peridot-set-tcr-43bit}.patch`
- [ ] `patches/xnu-12377/series`：追加上述 3 项（在 `bcm2837-43bit-va.patch` 之后/按 apply 顺序核对）

**`DEV` on `donor/v57ap`**

- [ ] `os-profiles/ios-27.0.1-24A446-v57ap/profile.toml`（新增；骨架见 §5.3）
- [ ] `scripts/legacy-display-24A446-v57ap.json`（新增，来自 M27）
- [ ] `scripts/hid-device-24A446-v57ap.json`（新增，来自 M27）
- [ ] `scripts/hid-event-service-24A446-v57ap.json`（按需）
- [ ] `scripts/data/ioaccelerator-base-abi-24A446-v57ap.json`（新增，来自 M27）
- [ ] `scripts/usb-xdci-24A446-v57ap.json` / `scripts/usb-xhci-24A446-v57ap.json`（按需）
- [ ] `board.toml`：`os_profile`（`16`）、`--policy-dir`（`89`）、`[os_overrides."ios-27.0.1-24A446-v57ap"]`（`payload.adt.chip_id`、`root_match_volume_uuid`、`adt.chosen.bytes`、`payload.kernel_args`/`text_fixups`）、`system-volume-auth-blob`/`system_volume_auth_sha256`（若不在 override 内改顶层）
- [ ] `scripts/build-gop-legacy-display.py`：ABI 路径/donor、slide 断言、VA 基址、HID fixture 路径（`20-24,120,273,344-348,421-424`）
- [ ] `scripts/build-adreno740-accelerator.py`：V57AP accelerator ABI 路径（`38-56`）
- [ ] `scripts/peridot_shared_cache.py`：kernel 地址下界参数化（`35-39,99,552`）
- [ ] `scripts/pack-icon-service-xpc.py`、`scripts/pack-native-metal-addon.py`：trustcache 成员/断言（`25-26,82`；`23-24,118`）
- [ ] `scripts/peridot-timed-test.py`：root UUID/trust 期望值参数化（`338-368`）
- [ ] `scripts/build-peridot-entry.py`：D17AP 文案/信任成员/root UUID（`94,96,167,251,477,539,620,661`）
- [ ] `scripts/ensure-pairing-pin.py`：pin dir 可配置（`24-25,56-61`）
- [ ] `scripts/peridot-data-seed.py`、`scripts/peridot-startup.py`、`scripts/build-peridot-root.py`：D17AP 断言/成员号（按需，仅旧 helper/诊断路径）
- [ ] `package/PeridotPower.cpp`：若 B4 不同则改 `0x738d8`（`19,39,42`）
- [ ] `package/BootLog.c`、`drivers/ShengHidInput/NativeHidInput.cpp`：方案 1/2 下不改；方案 3 需改（`719`；`98-99,139`）
- [ ] `tests/peridot/*`：更新/新增 V57AP board/ABI 单测（`check_board.py` 的 D17AP 文案也需泛化）

### 10.2 命令速查表

| 目的 | PowerShell / WSL 命令 |
| --- | --- |
| 查两仓 HEAD | `git -C F:\other_project\UniXNU log -1 --oneline` ; `git -C F:\other_project\UniXNU-peridot log -1 --oneline` |
| 查 ahead/behind | `git -C F:\other_project\UniXNU rev-list --left-right --count upstream/main...HEAD` |
| 查本地提交 | `git -C F:\other_project\UniXNU log --oneline --reverse upstream/main..peridot/ios27` |
| 查重叠文件 | `git -C F:\other_project\UniXNU diff --name-only upstream/main...HEAD` 和 `git -C F:\other_project\UniXNU diff --name-only upstream/main..HEAD` |
| 建主线分支 | `git -C F:\other_project\UniXNU switch -c peridot/ios27-mainline upstream/main` |
| cherry-pick | `git -C F:\other_project\UniXNU cherry-pick <sha>` |
| 冲突取主线版 | `git -C F:\other_project\UniXNU checkout --ours <file>` |
| 子模块差异 | `git -C F:\other_project\UniXNU\drivers\ArmCpu log --oneline --left-right <up>...<fork>` |
| 主机测试 | `python -m unittest ...`（在 `MAIN`/`DEV` 根目录） |
| porting 检查 | `python F:\other_project\UniXNU\scripts\porting-record.py check --device F:\other_project\UniXNU-peridot` |
| WSL 配置树 | `cd /mnt/f/other_project/UniXNU && ./unixnu defconfig peridot_defconfig -D ../UniXNU-peridot && ./unixnu fetch -D ../UniXNU-peridot && ./unixnu status --json -D ../UniXNU-peridot && ./unixnu tree -D ../UniXNU-peridot` |
| 正式打包 | `scripts/package.sh --check --os <profile> && scripts/package.sh --os <profile> --page-size 4k --gpu-backend m2v --uefi ../Mu-Silicium` |
| 构建门禁 | `python3 scripts/peridot_build_gate.py <kernel.macho> <kernel.json> [--allow-unqualified]` |
| 归档校验 | `python scripts\peridot-timed-test.py --serial cbaedb69 --boot <sha> --artifact-dir <dir> --archive-only` |
| 真机临时启动 | `python scripts\peridot-timed-test.py --serial cbaedb69 --boot <sha> --artifact-dir <dir> [--camera scripts\peridot-gridcam-hd.py --persistent-report] [--leave-fastboot]` |

### 10.3 参考仓库与关键证据索引（repo@commit — 文件:行号）

- `MAIN@b0547c4 — profiles/os/ios-27.0.1-24A446/profile.toml:17-45,53-70,123-126`（D17AP profile 全字段）
- `MAIN@b0547c4 — profiles/os/ios-27.0.1-24A446/patches/xnu/series:14`（`vm-apple-protect-decrypt-err.patch` 在 peridot profile 的重复入口）
- `MAIN@b0547c4 — profiles/arch/arm64e/patches/xnu/series:23-25`（43-bit 三补丁在 arch 共享 series）
- `MAIN@b0547c4 — patches/xnu-12377/native-pac-user-43bit.patch:176`（`#if defined(BCM2837) && HAS_NATIVE_PAC && !__ARM_16K_PG__`）
- `MAIN@b0547c4 — scripts/unixnu/profiles.py:9-16,23-29,57-83`（merge/device os-profiles fallback/os_overrides/remove）
- `MAIN@b0547c4 — scripts/unixnu/devicetree.py:338,406-420,425-487`（schema 2 ADT、text-fixups、auth blob、product/buttons）
- `MAIN@b0547c4 — scripts/unixnu/kernel.py:483-492,494-503,505-544,517-528`（prelink 命令、pairing pin 硬编码、regression_policy/device:）
- `MAIN@b0547c4 — scripts/unixnu/payload.py:24-27,65,163-167,253-275,283-284,322-326`（`MAX_COMMAND_LINE=1000` 校验、auth blob 校验、peridot timer/grid env、probe 调用、text_fixups 校验）
- `MAIN@b0547c4 — scripts/unixnu/patches.py:25-38`（series 解析与 Linux peridot 补丁）
- `MAIN@b0547c4 — scripts/unixnu/tree.py:3-6,30-43,85-92`；`scripts/unixnu/feeds.py:60-87,150,181-185`；`scripts/unixnu/components.py:69`（脚本复制、local.toml、设备快照优先级）
- `MAIN@b0547c4 — scripts/build-fileset-release-reference.py:23-29`（`--lto`）
- `MAIN@b0547c4 — kits/XnuPrelink/fileset_emit.py:69-80,140-153`（`!` 排除语法）；`fileset_match.py:23,330`、`fileset_emit.py:673`（fixture 自动扫描）
- `MAIN@b0547c4 — kits/XnuPrelink/fixtures/fileset-24A446-v57ap-symbols.json:3326-3332`（V57AP AMFI GOT site）
- `MAIN@b0547c4 — docs/zh/devices/fuxi-mrioosts.md:50-56,62-66,145,329,820`（ADT/hash/AMFI/symlink、去 client=1、SpringBoard fixup、No PMGR、probe guard）
- `MAIN@b0547c4 — docs/zh/devices/nuwa-lifengfeng05-code.md:63,70,241-243,294,386-393,409`（donor mismatch、aston/段余量、root/policies）
- `MAIN@b0547c4 — docs/zh/porting/peridot-root-auth.md:5-18,20-26`（auth blob 来源与禁止注入）
- `MAIN@b0547c4 — docs/zh/porting/packaging.md:63-89`（`os_overrides`、输出路径）；`docs/zh/porting/device-repository.md:133-150`
- `DEV@ba893bc — board.toml:7-16,29-30,77-96,107-143,168,173-192,195-265`（soc/os_profile/GPU/archives/config/patch_series/ADT/payload/kernel_args/payload.adt）
- `DEV@ba893bc — feeds.toml:5-22`（sm8635 local source、组件快照清单）
- `DEV@ba893bc — scripts/build-gop-legacy-display.py:20-24,120,273,344-348,421-424`
- `DEV@ba893bc — scripts/build-adreno740-accelerator.py:38-56`
- `DEV@ba893bc — scripts/peridot_shared_cache.py:35-39,99,552`
- `DEV@ba893bc — scripts/make-peridot-adt.py:19-38,205-207,255,284-288`
- `DEV@ba893bc — scripts/build-sheng-source-storage.py:530-551,687`
- `DEV@ba893bc — package/PeridotPower.cpp:19,39,42`；`package/BootLog.c:72,719`；`drivers/ShengHidInput/NativeHidInput.cpp:98-99,139`
- `DEV@ba893bc — scripts/build-peridot-entry.py:94,96,167,251,477,539,620,661`
- `DEV@ba893bc — scripts/pack-icon-service-xpc.py:25-26,82`；`scripts/pack-native-metal-addon.py:23-24,118`；`scripts/peridot-data-seed.py:176`；`scripts/peridot-startup.py:77`；`scripts/build-peridot-root.py:15`
- `DEV@ba893bc — scripts/peridot_fastboot.py:31-38,102,146-152,162-169`（`live_devices`/Session/`check_product`）；`scripts/recover-peridot-fastboot.ps1:1-4,67-79`（`param()` 与 `Get-Transport`）
- `DEV@ba893bc — scripts/peridot-timed-test.py:16-58,338-347,349-368`（参数、data seed/trust/root UUID 期望）
- `DEV@ba893bc — scripts/ensure-pairing-pin.py:24-25,47,56-61`
- `DEV@ba893bc — docs/debugging-playbook.md:7-13,29-36,40-42,132-138`（安全、同步、pairing pin、无人值守参数）
- `DEV@ba893bc — docs/device-tests/incremental-build-boundaries.md:7-13,15-40,46-53,63-66`（固定入口/耗时/重建边界/构建门禁）
- `DEV@ba893bc — docs/device-tests/native-metal-v2-addon.md:97-116,698-702`（entry 构建示例、命令行超限、PMGR/pin 坑、entry-root 副本）
- `DEV@ba893bc — docs/upstreaming.md:38,86,92-106`（合并后验证、package.sh 边界）
- `M27@6e24512 — os-profiles/ios-27.0.1-24A446-v57ap/profile.toml:1-157`；`scripts/data/ioaccelerator-base-abi-24A446-v57ap.json`；`scripts/legacy-display-24A446-v57ap.json`；`scripts/hid-device-24A446-v57ap.json`；`scripts/hid-event-service-24A446-v57ap.json`；`scripts/usb-xdci-24A446-v57ap.json`；`scripts/usb-xhci-24A446-v57ap.json`；`scripts/policies/ios-27.0.1-24A446-v57ap/`；`board.toml:8,109-131,181-241,287,299-322`
- `KERFAND@5449614 — os-profiles/ios-27.0.1-24A446-v57ap/profile.toml:18-40,68,151`（`extra_args` 形状、46 roots + `!` 排除、subtype 2436）；`board.toml:8,201`（仍保留 `offline-mobile-graphics-client=1`，**不要照抄**）
- `HANZI@7ad2052 — os-profiles/ios-27.0.1-24A446-v57ap/profile.toml:31,34-35,38-40`（同为 fuxi LTO + reviewed_fixture 形状）

### 10.4 术语表（补充）

| 术语 | 解释 |
| --- | --- |
| ADT | Apple Device Tree（`/device-tree`）；iOS 用户态读它拿到 `board-id`、`chip-id`、`product`、`artwork-device-subtype` 等 |
| `BNCH` | AppleImage4 读取的 `manifest-properties` 结构性字段；peridot 只填 0 占位，不表示 nonce |
| `slide` | prelink 时 kernelcache 的 KASLR/布局滑移；D17AP profile 用 `-0x1000000`，fileset 的固定地址空间在 V57AP 表现为 `0xfffffe00…` |
| `empty-nvram-proxy` / `owned_memory_excluded_ranges` | peridot ADT 中给 DarwinBoot/XNU 的 DRAM 窗口与排除表（`board.toml:261-262`；`devicetree.py:367-375`） |
| `!root` | roots 列表中的排除项（XnuPrelink `fileset_emit.py:69-80`） |
| `policy` | `scripts/policies/<profile>/` 下的 OS/SystemOS manifest/trusted-key + `prelink-regression.json` |
| `sheng-*` | peridot/SM8635 专用内核参数前缀（`board.toml:213-255`；GopFramebuffer 也支持 `sheng-` 别名） |

### 10.5 可选“暂缓/不做”清单

- 不建议做：**直接 merge `peridot/ios27` 到主线**；**先换 donor 再主线化**；**照抄 M27 的 `build_release_reference_lto`/`reviewed_fixture_check`/`reviewed_fixture`**（主线不认识）；**把 fuxi 的 `text_fixups` 偏移直接套到 peridot/SpringBoard**；**修改 `BootLog.c`/`NativeHidInput.cpp` 去适配 iPhone 17 面板几何**（除非明确切方案 3）；**在主线继续保留 `.gitmodules` 的 sypw233 镜像 URL**（除非走设备仓快照/`local.toml`）。
- 可暂缓：`gpu-scanout-scale`（fuxi 设备仓 grep 0 命中；主线仅 nuwa/asteroids 文档提到，`MAIN@b0547c4 — docs/zh/devices/nuwa-lifengfeng05-code.md:393`；等 V57AP 上机确有扫描缩放问题再引入）；`USB XDCI/XHCI` 栈 roots 与 fixture（先最小闭环）；D94AP（nuwa）对照迁移；`artwork-device-subtype=2622`/圆角（等方案 1 完成后再评估）；`build-peridot-entry.py` 旧 helper 的完整重构（主线 schema 2 能替代的步骤优先迁走，旧脚本只维持到 M4 结束）。

---

## 11. 2026-12-29 V57AP 真机落地实战增补（已验证闭环）

本节记录 2026-12-29 在实机 `cbaedb69`（Poco F6 / SM8635）上完成 **V57AP (`ios-27.0.1-24A446-v57ap`, 原生 16 KiB 页)** 全链路跑通的所有实际修复、验证断言与标准化构建/测试流程，可直接作为复现与后续维护的权威操作手册。

### 11.1 统一工作区路径

三仓库已统一迁至 `F:\other_project\UniXNU-Group\`（WSL 路径 `/mnt/f/other_project/UniXNU-Group/`）：
- `MAIN` = `UniXNU`（`peridot/ios27-mainline @ a18bafb`）
- `SOC` = `UniXNU-sm8635-common`（`xnu-43bit @ 7885231`）
- `DEV` = `UniXNU-peridot`（`donor/v57ap @ 054f8b4+`）
- WSL 构建缓存：`C=/home/sypw/.cache/peridot27`，输出 `OUT=$C/port/out`

### 11.2 实机踩坑与 6 项必做修复（均已合入并验证）

1. **修复 `corecrypto` FIPS POST `-6072`（`_pmap_in_ppl` 误映射）**
   - **现象**：V57AP `com.apple.kec.corecrypto` 启动时触发 `FIPS Kernel POST Failed (-6072)`（Test #6 `fipspost_post_rsa_sig` 返回 `-72`）。
   - **根因**：`fileset-24A446-v57ap-symbols.json` 将 `0xfffffe000ad4477c` 误映射为 `_on_device_corefile_enabled`（在 DEVELOPMENT 内核返回 1），导致 corecrypto 误判处于 PPL。
   - **修复**：在 `UniXNU` 与 `UniXNU-peridot` 的 `kits/XnuPrelink/fixtures/fileset-24A446-v57ap-symbols.json` 中将其改为 `_pmap_in_ppl`。
   - **产物断言**：检查 `kernel.macho` 中 `__auth_got[0xfffffff008445160]` 指向目标的前两条指令必须为 `52800000 d65f03c0`（`mov w0, #0; ret`）。

2. **修复 `AppleAPFSUserClient` PAC 校验失败（`__ZTV12IOUserClient` `+16` 偏移）**
   - **现象**：`apfs_boot_util` 挂载阶段调用 `IOServiceOpen` 打开 `AppleAPFSContainer` 卡死或触发 PAC 异常。
   - **根因**：V57AP 符号表中 `__ZTV12IOUserClient` 缺少 C++ vtable `+16` 地址点偏移（指向 RTTI/offset-to-top 而非虚函数表入口）。
   - **修复**：在双仓 `fileset-24A446-v57ap-symbols.json` 修正 `__ZTV12IOUserClient` 为 `+16` 偏移地址并重新执行 `emit_prelink.py`。
   - **产物断言**：检查 `kernel.macho` 中 `__auth_got[0xfffffff008438918]` 指向的目标 `ztv_target` 满足 `ztv_target + 1376` 处指针的 PAC diversifier 为 `0xbde5`。

3. **原生 16 KiB 页内核构建与必备补丁**
   - `UniXNU-peridot/patches/xnu/series` 需保留：
     - `peridot-v57ap-vm-fault-text-fixup.patch`（让 cs-bypass 路径在 `vm_fault` 中应用 `/chosen/text-fixups`）
     - `peridot-v57ap-16k-bootstrap-l0.patch`（补齐 16 KiB 构建下 `ArmCpu` 弱引用的 `bootstrap_l0` 符号）
   - **必须移除临时诊断补丁**：`peridot-iouc-open-trace.patch`、`peridot-iouc-newuserclient-trace.patch`、`peridot-iouc-inittask-trace.patch` 仅用于定位 `IOServiceOpen` 卡点，正式构建必须从 `series` 中移除，否则会刷爆 128 KiB `msgbuf` 并拖慢启动。
   - **16 KiB 内核构建命令（WSL）**：
     ```bash
     MAIN=/mnt/f/other_project/UniXNU-Group/UniXNU
     DEV=/mnt/f/other_project/UniXNU-Group/UniXNU-peridot
     C=/home/sypw/.cache/peridot27
     OUT=$C/port/out
     export UNIXNU_UEFI=$C/fw/Mu-Silicium UNIXNU_TOOLCHAIN=$C/unixnu-linux \
            UNIXNU_KERNELCACHE=$OUT/ipsw/24A446/kernelcache.decompressed \
            UNIXNU_DTB=$C/fw/Mu-Silicium/Resources/DTBs/peridot.dtb JOBS=8
     export PATH="$MAIN/scripts/linux:$C/host/usr/bin:$C/host/usr/sbin:$PATH"
     export LD_LIBRARY_PATH="$C/host/usr/lib/x86_64-linux-gnu:$C/host/usr/lib/llvm-18/lib:$C/unixnu-linux/CommandLineTools/usr/libdispatch/lib"
     export UNIXNU_XCRUN=$MAIN/scripts/linux/xcrun UNIXNU_PLUTIL=$MAIN/scripts/linux/plutil UNIXNU_CODESIGN=$MAIN/scripts/linux/codesign
     cd "$MAIN"
     unshare -Ur -m "$C/ns" python3 "$MAIN/unixnu" kernel --os ios-27.0.1-24A446-v57ap -D "$DEV" --out "$OUT" -j 8
     ```
   - 编完后将 `$OUT/peridot/ios-27.0.1-24A446-v57ap/peridot/kernel/kernel.{macho,json,map.json}` 同步到 `$DEV/out/artifacts/driver-fileset/kernel/peridot-ios27-kernel.{macho,json,map.json}`。

4. **V57AP 专属 GPU Addon 与 Owner Trust Cache（严禁混入 D17AP 文件）**
   - 基础 GPU Addon（`out/native-metal-build-v57ap/gpuaddon.bin`）仅包含 6 个纯净 ARM64e 文件：`NativeAdrenoMetalV2.publish`、`NativeAdrenoShaderCacheWorker` 及 `NativeAdrenoMetalV2.bundle/{Info.plist, NativeAdrenoMetalV2, _CodeSignature/CodeResources, gpu-build.json}`。
   - Owner Trust Cache 必须基于 V57AP 官方两份 trustcache（`043-70219-666.dmg.aea.trustcache`、`043-69319-711.dmg.aea.trustcache`）追加 owner CDHash（`764f27ea4b94b96b8a9bf9915424047039931d75`、`a4a243706d7deff80bad4db2fbdb047143c20000`）。

5. **修复 `iconservicesagent` 反复 `ReportCrash`（V57AP 原版 `launchd.plist` 软渲染重签）**
   - **现象**：未覆写 `/System/Library/xpc/launchd.plist` 时，`iconservicesagent` 频繁打开 Metal 崩溃，416s 内触发 172 次 `ReportCrash`（`X3 ... B172 Report`）。
   - **原版文件提取**：无需重下 9 GB IPSW，可直接用 `pyfsapfs` 只读打开实机 `/dev/block/sda32` 偏移 `0x100000`（`Rave24A446.V57OS` 卷，参见 `extract_v57ap_xpc.py`），提取 `/System/Library/xpc/launchd.plist`（2,481,717 字节）与 `launchd.plist.sig`（19,693 字节）到 `$C/xpc-v57ap/`。
   - **构建与打包命令（WSL）**：
     ```bash
     export PATH="$MAIN/scripts/linux:$C/host/usr/bin:$C/host/usr/sbin:$PATH"
     python3 "$DEV/scripts/build-icon-service-cache.py" \
       --core "$MAIN" --device "$DEV" \
       --source "$C/xpc-v57ap/launchd.plist" \
       --signature "$C/xpc-v57ap/launchd.plist.sig" \
       --output "$C/xpc-v57ap-built"

     python3 "$DEV/scripts/pack-icon-service-xpc.py" \
       --addon "$DEV/out/native-metal-build-v57ap/gpuaddon.bin" \
       --owner-trust "$DEV/out/native-metal-build-v57ap/owner-trust.bundle" \
       --xpc-dir "$C/xpc-v57ap-built" \
       --ipsw-dir "$DEV/out/ipsw/24A446" \
       --status "$C/helpers/status-v57ap.json" \
       --output-dir "$DEV/out/native-metal-build-v57ap-icons"
     ```
   - 产出 `out/native-metal-build-v57ap-icons/{gpuaddon.bin, owner-trust.bundle}`（8 个文件，新增 CDHash `bbbe6371ce35e15fb51e088e1c544be9f84a5afd`）。

6. **打包最终 V57AP 启动镜像（示例：`v57ap-clean-320s`）**
   ```bash
   cd "$DEV"
   unshare -Ur -m "$C/ns" python3 "$DEV/scripts/build-peridot-entry.py" \
     --status "$C/helpers/status-v57ap.json" \
     --fileset --allow-unqualified-fileset \
     --timer --watchdog-idle 350 --watchdog-max 380 --watchdog-grace 8 \
     --ipsw-trust --owner-trust-cache "$DEV/out/native-metal-build-v57ap-icons/owner-trust.bundle" \
     --gpu-addon "$DEV/out/native-metal-build-v57ap-icons/gpuaddon.bin" \
     --no-ui-focus2 \
     --cpu-init 3 --checkpoint unmappedPanic --progress-grid --ufs-root \
     --sheng-log --sheng-diag --sheng-autoreset 320 --sheng-diag-export 280 \
     --trace-role3 apfs_boot_util --trace-role4 "" \
     --kernel-arg cpumask=0xfd \
     --data-ramdisk "$C/helpers/aligned-pack/scratch-data-skip-setup.img" \
     --artifact-label v57ap-clean-320s
   ```

### 11.3 真机测试规范（防过曝 & 防桌面闪窗）

1. **严禁持久化刷写**：仅通过 `scripts/peridot-timed-test.py` 执行临时 `fastboot boot`，绝不对 `boot`/`super`/`userdata`/`vbmeta` 执行 `fastboot flash`。
2. **手动低曝光防糊屏**：暗环境下 `PERIDOT_CAMERA_EXPOSURE=auto` 会将曝光拉长至 `-3.0`（1/8s）导致屏幕泛光糊成一团（高光在 `~125` 削顶，锐度仅 `5.1`）。实测设置 **`PERIDOT_CAMERA_EXPOSURE=-5`** 时零削顶且画面明亮锐利（`>=124: 0.0%`，锐度 `lap=97.2`）。
3. **Windows 后台无弹窗规范**：后台启动 `peridot-timed-test.py` 时，**严禁使用 `DETACHED_PROCESS`**（否则其轮询 `adb.exe`/`fastboot.exe` 时系统会反复闪终端黑框）。应使用 `pythonw.exe` 搭配 `CREATE_NO_WINDOW (0x08000000)` 并对内部 `subprocess.Popen` 注入 `CREATE_NO_WINDOW`（参见 `runner_clean_320s_silent.py` / `launch_clean_320s_silent.py`）。

### 11.4 最终实机验收基线（2026-12-29 实测通过）

- **纯净 16 KiB `kernel.macho` SHA-256**：`b12e99fdf5f1d7bfae3c2a897c495d7bf73422efe5ca2aac0e4f1603adec00a5`
- **V57AP Icons `gpuaddon.bin` SHA-256**：`20633cc8b9d925b6e639b065d7291695e2cc3ce57be5d6df7016fd1a19fefd25`（8 entries）
- **V57AP Icons `owner-trust.bundle` SHA-256**：`e511229b758391478c5ee015c010a2497caac3ef507da54e05d7dfa260b7ed2b`（3 modules，3 owner CDHashes）
- **最终验证镜像 `v57ap-clean-320s` SHA-256**：`87a8f876ded746a2e6534799aab8dae484d89f11163935865cbbee8a6140ff59`
- **实机持久化 `BootLog` 验收证据**（`out\captures\20261229-120205-87a8f876de\persistent\untagged-1ce97906\latest.txt`，`t=281s`）：
  - `UF reads=500323 failures=0 log_sync=1822/0/0`
  - `A files=8 wr=8 same=0 fail=0 err=0 mount=3/2 mount2=1/2 mount3=1/2 mount4=5/0 mount5=0/0`
  - `X3 L e0/0 p0/0/0  b37/0 B36 Widget`（`ReportCrash` 归零）
  - `X6 M a3.2/1.2 k0 s5/0 r1 o4/0/0 n4 d00:0/287`（Metal 客户端 0 拒绝、0 崩溃关闭）
  - `val=2387/2387/0`，`prepare calls=3831 failures=0 vsync hz=60`
  - `STKB p49`（`backboardd`）与 `STKS p30`（`SpringBoard`）均存活空闲等待事件

---

*文档结束（2026-12-29 实机闭环修订版）。执行时如遇与文中行号/字段不符：以 §1.6 的 grep 输出与真实 `git log`/`unixnu status --json` 为准。*