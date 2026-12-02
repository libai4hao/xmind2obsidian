# XMind 容器结构与字段映射

本文记录解析器实际读取的字段，以及明确丢弃/降级的内容，便于排查“某节点为什么没出现”。

## 1. 容器识别

`.xmind` 本质是 ZIP。只读取中央目录与必要条目，不落盘解压。

| ZIP 条目 | 含义 | 处理 |
|---|---|---|
| `content.xml` | XMind 8 主体 | 按 XML 解析；仅在缺少 `content.json` 或 JSON 解析失败时使用 |
| `content.json` | XMind Zen / 2020+ / 2026 主体 | 按 JSON 解析，优先于 XML（新版 XMind 会附带占位 `content.xml` 兼容旧版） |
| `metadata.json` | 创建者版本等元数据 | 用于区分 Zen 与 2026（最佳努力） |
| `manifest.json` | 新格式清单 | 按结构查找 `encryption-data` 键（任意层级），附件名含 “encryption” 不误判 |
| `META-INF/manifest.xml` | 旧格式清单 | 按元素查找 `encryption-data`，同样不看路径字符串 |

判定顺序：先看加密标记 → 优先 `content.json`，JSON 缺失或解析失败时回退 `content.xml`。两者都没有时抛 `UnsupportedFormatError`。
ZIP 损坏、非 ZIP 抛 `CorruptedFileError`；后缀不是 `.xmind` 在入口即拒绝。

所有后端在读取内容前都执行容器预检：压缩包不超过 512 MiB、ZIP 条目不超过 10000 个、解压后总大小不超过 1 GiB、单条目不超过 64 MiB；解压后大于 1 MiB 的条目还受 1000 倍压缩比上限约束。超限会明确拒绝，不进行无界解压。显式 `--backend xmindparser` 也会预检 `content.xml` 的 DTD/实体声明，避免把未校验内容交给第三方解析器。

## 2. XMind 8（content.xml）

结构（已省略命名空间）：

```xml
<xmap-content>
  <sheet id="...">
    <title>Sheet 标题</title>
    <topic id="root">
      <title>中心主题</title>
      <notes><plain>纯文本备注</plain></notes>
      <labels><label>标签</label></labels>
      <marker-refs><marker-ref marker-id="priority-1"/></marker-refs>
      <extensions>
        <extension provider="org.xmind.ui.hyperlink"><content>https://...</content></extension>
      </extensions>
      <children>
        <topics type="attached">
          <topic id="child">...</topic>
        </topics>
      </children>
    </topic>
    <relationships>
      <relationship id="..." end1="child" end2="other"><title>关系标签</title></relationship>
    </relationships>
  </sheet>
</xmap-content>
```

| IR 字段 | XMind 8 来源 |
|---|---|
| `TopicNode.title` | `topic/title` 的文本 |
| `TopicNode.notes` | `topic/notes/plain`，缺失时取 `notes/html` 并清洗为纯文本（去标签、`<br>` 转换行） |
| `labels` | `topic/labels/label` |
| `markers` | `topic/marker-refs/marker-ref@marker-id` |
| `hyperlinks` | `topic@href`、`topic@{http://www.w3.org/1999/xlink}href`（即真实导出里的 `xlink:href`），以及 `extensions/extension` 中 provider 含 hyperlink 的 `content` |
| `children` | `children/topics[@type=attached]/topic`，保持原顺序 |
| `Relationship` | `relationships/relationship` 的 `end1` / `end2` / `title`（也兼容 `end-1` / `end-2`） |

`children/topics` 中非 `attached` 的组（常见 `detached`、`summary`）不进入图，按类型汇总为警告（`--backend xmindparser` 仅在该库输出保留对应字段时统计）。XMind 8 的另一类分组 `callout` 走同一条 `else` 分支，因此同样按 “callout” 计数告警。

Boundary 与 Summary 的范围标记挂在 topic 上，而不是 children 里：

```xml
<topic id="r">
  <title>根</title>
  <children>
    <topics type="attached">...</topics>
    <topics type="summary"><topic id="sum1"><title>小结</title></topic></topics>
  </children>
  <summaries><summary id="sm1" range="(0,2)" topicId="sum1"/></summaries>
  <boundaries><boundary id="bd1" range="(0,1)"/></boundaries>
</topic>
```

`<boundaries>/<boundary>` 与 `<summaries>/<summary>` 都不进入图，按类型计数警告；没有 children 的叶子主题同样统计。summary 主题位于 `topics type="summary"` 时，以 `<summaries>` 标记数为准，避免两处重复计数（容器缺失时回退到 topic 组）。图片与附件不进入图，当前不检测。

## 3. XMind Zen / 2020+ / 2026（content.json）

顶层是 Sheet 数组：

```json
[
  {
    "id": "sheet-1",
    "class": "sheet",
    "title": "项目流程",
    "rootTopic": {
      "id": "root",
      "class": "topic",
      "title": "中心主题",
      "notes": {"plain": {"content": "备注"}},
      "labels": ["标签"],
      "markers": [{"markerId": "priority-1"}],
      "href": "https://...",
      "children": {"attached": [{"id": "c1", "title": "子主题"}]}
    },
    "relationships": [
      {"id": "r1", "end1Id": "root", "end2Id": "c1", "title": "关联"}
    ]
  }
]
```

| IR 字段 | JSON 来源 |
|---|---|
| `title` | `title` |
| `source_id` | `id` |
| `notes` | `notes.plain.content`；否则 `notes.html.content` 或 `notes.realHTML.content` 去标签 |
| `labels` | `labels` |
| `markers` | `markers[].markerId`（也兼容纯字符串数组） |
| `hyperlinks` | `href` 或 `hyperlink.url` |
| `children` | `children.attached` |
| `Relationship` | `relationships[].end1Id` / `end2Id` / `title`（兼容 `end1` / `end2`） |

`children.detached`、`children.summary`、topic 级 `boundaries`（JSON 里的 `boundaries` 数组）与 topic 级 `summaries` 不进入图，按类型汇总警告；topic 没有 `children` 时同样统计边界。summary 的计数与 XMind 8 同口径：以 topic 级 `summaries` 数组为准，数组缺失时才回退统计 `children.summary`，两处并存也不会重复计数。`children.callout` 当前既不统计也不告警（适配器未读取该容器），与 XMind 8 的口径不同。
`labels` 必须是字符串数组；容器类型错误或数组内存在非字符串时，非法项被忽略并汇总告警。`relationships` 必须是对象数组；非对象项、缺少端点或端点无法解析的项会被丢弃并汇总告警，不会静默消失。`xmindparser` 适配器对转换后的数据执行同样的字段校验。
`content.json` 无法按 UTF-8 JSON 解析时抛 `ParseError`，提示可能加密或损坏。

## 4. 归一化规则

- 节点 ID 由 normalizer 统一分配（`n0001`…），跨 Sheet 唯一；`source_id` 保留 XMind 原 ID 供追溯。
- Sheet 没有标题时使用 `Sheet <序号>` 并给出警告；节点文本为空，或仅由零宽字符、BOM、双向控制符组成时使用 `（无标题）`（可配置）。
- 重复的 XMind 节点 ID 会告警，但不会覆盖已有映射；首个映射生效。
- 关联关系端点不存在（ID 找不到）时丢弃该关系并记录警告，不会编造节点。
- 超大 Sheet 按顶层分支拆图后，跨块的 Relationship 无法在单个 Mermaid 图中绘制，会在 Markdown 警告区、日志与报告中汇总说明；同一分块内的关系仍参与结构校验。
- 备注、标签、标记、链接会去首尾空白、去重、丢弃空值。
- 解析、归一化和图构建使用显式栈，深层嵌套不受 Python 递归上限约束；`content.json` 本身仍由 `json` 模块递归解码，实测 999 层可解析、1000 层起抛 `RecursionError`（CPython 3.12+ 的 C 递归上限 1500 帧，调高 `sys.setrecursionlimit` 不解），转换层会转成“层级过深”的明确报错；XMind 8 的 XML 不受该限制，3000 层实测正常。

## 5. 显式降级的内容

| 内容 | 处理 | 原因 |
|---|---|---|
| 图片 / 附件 | 不进入图 | 首版不引入资源目录与相对链接管理 |
| Boundary / Summary | 不进入图 | 属于视觉分组，不是流程节点 |
| 自由主题（detached） | 不进入图，警告 | 与主树没有父子关系，强行连边会改变语义 |
| 富文本备注 | 转纯文本 | 保证 Markdown 稳定、可 diff |
| 加密文件 | 报错跳过 | 无法读取内容，不能假装成功 |
| 超大 Sheet | 按顶层分支拆块 | 单图数百节点在 Obsidian 中几乎不可读 |

表中 Boundary / Summary / detached 的统计：内置解析器按上述结构计数；`xmindparser` 后端仅在其输出保留 `boundaries` / `summaries` / `detached` 字段时计数，不保证完整。

## 6. 与 Mermaid 的映射

| IR 节点类型 | Mermaid 形状 | 触发方式 |
|---|---|---|
| topic / step | `["..."]` 矩形 | 默认 |
| decision | `{"..."}` 菱形 | 标题以 `?`/`？` 结尾，或配置关键词 |
| start / end | `(["..."])` 体育场 | 配置 `start_keywords` / `end_keywords` |
| io | `[/"..."/]` 平行四边形 | 配置 `marker_type_map` |
| database | `[("...")]` 圆柱体 | 配置 `marker_type_map` |

父子边为实线 `-->`；Relationship 为虚线 `-.->`，带标签时写作 `-.->|"标签"|`。
`flow` 模式会把判断节点下的条件子节点合并成 `-->|"是"|` / `-->|"否"|`，且只为有子节点的条件节点合并；如果子节点同时是 Relationship 端点，则保留为可见节点，不合并成标签，以免虚线关系丢失。
