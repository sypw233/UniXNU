# peridot GPU 路线参考：Redmi K90 的直接 Metal 驱动

本文记录 Redmi K90 的 HackiOS 项目在 Adreno GPU 上直接实现 Metal 兼容路径的公开成果，供 peridot 后续图形栈适配参考。该实现属于另一款设备、另一代系统和另一代 Adreno，不能直接视为 peridot 的可运行组件。

## 参考仓库

| 仓库 | 内容 |
| --- | --- |
| [iola1999/hackios-redmi-k90-annibale](https://github.com/iola1999/hackios-redmi-k90-annibale) | 设备移植、文档、测试工具和版本组合 |
| [iola1999/hackios-xnu-kernel](https://github.com/iola1999/hackios-xnu-kernel) | XNU、loader、Metal 驱动和 Adreno 内核驱动，分支 `k90-port` |
| [iola1999/hackios-xnu-userland](https://github.com/iola1999/hackios-xnu-userland) | Metal 用户态、AIR/Mesa 编译器、图形工具和用户态适配，分支 `k90-port` |

参考设备与系统：

```text
设备       Redmi K90（annibale）
SoC        Qualcomm SM8750
GPU        Adreno 830
系统       iOS 26.6.2（23G90）
```

## 已确认的架构

该项目实现了直接面向 Adreno 的 Metal 兼容路径：

```text
Metal 应用
  → AnnibaleMetal 用户态驱动
  → AIR 转 NIR
  → Mesa ir3/freedreno 生成 Adreno ISA
  → annibaledrm / AnnibaleGPU 内核提交
  → Adreno 830
```

公开文档中出现了以下组件和产物：

- `AnnibaleMetalDevice`
- `libannibaleair.dylib`
- `air2nir`
- Mesa `ir3` 和 `freedreno`
- `annibaledrm`
- `AnnibaleGPU`

这说明公开项目已经验证了 Metal 兼容驱动、着色器转换和 Adreno 命令提交的完整直连路线。此前关于“没有成熟公开 Metal-on-Adreno 实现”的判断范围过窄，应以此仓库的公开结果为准。

## 性能实测

仓库 README 记录，Redmi K90 在 iOS 26.6.2 上可运行王者荣耀，并达到 120 fps。其他界面记录包括：

| 场景 | 记录结果 |
| --- | ---: |
| 桌面翻页 | 约 103 至 112 fps |
| App 资源库滚动 | 约 115 fps |
| 照片墙纸下通知栏下拉 | 约 112 fps |
| 控制中心下拉 | 约 77 fps |
| 王者荣耀 | 部分场景可达 120 fps |

关键排查记录位于：

```text
docs/analysis/2026-12-08-rca-g37-honor-of-kings-rendering.md
```

修复前，游戏在训练营不同位置的帧率差异很大。部分位置约 30 fps，另一位置可达 120 fps，移动时约 40 fps，暂停后可恢复到 120 fps。分段计时确认游戏和 GPU 并非主要瓶颈，真正耗时来自内核在写合并 framebuffer 上原地读取、修改和写回灵动岛遮罩，单次上屏可达 35 至 37 ms。

将灵动岛遮罩改在普通内存行缓冲中完成，再一次性写入面板缓冲区后，河道和全图恢复到 120 fps。修复后的典型数据为：

```text
游戏每秒提交命令缓冲  91 至 122
GPU 每帧执行          约 2.0 ms
内核上屏每帧耗时      4.4 至 5.4 ms
```

## 性能边界

120 fps 是场景相关结果，不能解释为所有对局和所有地图都稳定达到 120 fps。同一份记录还显示：

- 场景元素较多时为 34 至 49 fps
- 元素较少时约 60 fps
- 高刷场景可达 119 至 120 fps
- 地形贴图、岩壁、PVRTC 纹理和部分角色材质仍出现过渲染异常
- 长时间对局曾因 GPU 缓冲区句柄和引用计数问题耗尽资源
- 修复阶段 GPU 频率曾长期停留在最低档，持续性能还依赖后续调频和温控策略

后续文档还记录了 120 Hz 手势基线，以及直接 Metal 路径在桌面、通知栏、控制中心和资源库中的帧率分布。其价值在于证明直接 Metal-to-Adreno 路径可以获得接近高刷面板能力的性能，同时仍需要逐项处理纹理格式、内存分配、缓存复用、同步和显示路径。

## 与当前 Metal 到 Vulkan 路线的比较

当前 UniXNU 常用路径为：

```text
Metal 应用
  → AdrenoMetal
  → Vulkan
  → Mesa Turnip
  → NativeAdreno
  → Adreno
```

Redmi K90 的直接路径减少了 Vulkan 运行时和通用 API 对象层，并把 Metal 前端接入 AIR、NIR 和 Adreno 编译器后端。它仍需要转换 Metal 语义和着色器，不能直接执行 Apple GPU 机器码。

直接路径的潜在收益包括：

- 减少 Metal 到 Vulkan 的对象映射和 CPU 编码开销
- 降低命令提交、资源绑定和 fence 管理的延迟
- 减少因格式差异产生的临时纹理和缓冲区复制
- 更容易针对系统合成器和高频 Metal 路径优化

主要工程成本包括：

- 实现 Metal API、命令编码、资源、管线、同步和错误语义
- 将 Metal 着色器、AIR 和管线状态降低到 NIR 或 Adreno ISA
- 处理 Adreno 的 UBWC、tiling、缓存一致性和内存布局
- 覆盖 Apple 系统框架依赖的私有 Metal 行为
- 为不同 Adreno 世代补齐内核和编译器支持

## 对 peridot 的可复用方向

peridot 使用 SM8635 和 Adreno 735。Redmi K90 使用 SM8750 和 Adreno 830，两者在内核寄存器、SMMU、GPU 固件、Adreno 世代和 XNU 适配层上都有差异。可以复用方法和部分开源编译器基础设施，不能直接复制整套二进制。

建议按以下顺序推进：

1. 继续保留现有 Metal 到 Vulkan 到 Turnip 路径，优先完成 peridot 的 GPU、显示、SMMU、缓存一致性和帧同步。
2. 从 Redmi K90 的文档中复用诊断方法，包括逐管线标签、GPU 命令与 fence 计数、缩略图、性能悬浮窗和写合并 framebuffer 分段计时。
3. 为 CoreAnimation 和系统桌面常用的 Metal 子集建立快速路径，减少不必要的通用桥接开销。
4. 评估将 `AIR` 到 `NIR` 和 Mesa `ir3` 代码生成接入 Adreno 735 的可行性。
5. 在已有桥接路径稳定后，再开发直接 Metal-to-Adreno 后端，并保留复杂功能回退路径。

当前最值得借鉴的两项经验是：

- 写合并 framebuffer 的原地回读可能造成远高于 GPU 计算的帧耗时，优化显示路径能直接恢复高帧率。
- 直接 Metal 驱动能够达到高帧率，但需要把着色器、资源生命周期、纹理格式、GPU 虚拟地址和调频策略作为一个整体验证。

## 证据来源

- [Redmi K90 HackiOS 仓库](https://github.com/iola1999/hackios-redmi-k90-annibale)
- [王者荣耀渲染与帧率排查](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/main/docs/analysis/2026-12-08-rca-g37-honor-of-kings-rendering.md)
- [120 Hz 手势实测基线](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/main/docs/analysis/2026-12-09-ui-gestures-120hz-baseline.md)
- [温控策略与 120 Hz 复测](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/main/docs/analysis/2026-12-15-thermal-policy-and-geekbench7.md)
- [帧缓冲性能悬浮窗](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/main/docs/analysis/2026-12-19-framebuffer-performance-overlay.md)
- [渲染运行时记录](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/main/docs/analysis/2026-11-12-rendering-runtime.md)
