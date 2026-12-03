# XMind2Obsidian

把 XMind 思维导图转换成 **Obsidian 原生可渲染的 Mermaid 流程图笔记**。

![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![CI](https://github.com/libai4hao/xmind2obsidian/actions/workflows/ci.yml/badge.svg)
[![Tests](https://img.shields.io/badge/tests-verified%20in%20CI-brightgreen)](https://github.com/libai4hao/xmind2obsidian/actions/workflows/ci.yml)

XMind 擅长表达层级，Obsidian 擅长把结构沉淀成可检索、可版本管理的笔记。这个工具负责中间那一步：
读取 `.xmind`（XMind 8 / Zen / 2020+ / 2026），归一化成统一 IR，再生成一份可以直接放进 Vault 的 Markdown，
里面是 Mermaid `flowchart` 代码块，而不是静态图片。

```mermaid
flowchart TD
    N0001["项目规划"]
    N0002["需求分析"]
    N0003{"是否通过审核？"}
    N0004["进入下一阶段"]
    N0005["返回修改"]
    N0001 --> N0002
    N0001 --> N0003
    N0003 -->|"是"| N0004
    N0003 -->|"否"| N0005
```

> 上图是 `--mode flow` 的输出示意：判断节点保留菱形，`是 / 否` 从子节点变成边的条件标签。

## 特性

- **格式覆盖**：XMind 8（`content.xml`）、XMind Zen / 2020+ / 2026（`content.json`），自动识别，无需手工指定版本。
- **两种转换模式**：`tree` 完整保留父子结构；`flow` 在显式判断节点下把条件子节点合并为边标签，但关系端点会保留为可见节点，避免丢失虚线关系。
- **批量可靠**：单文件 / 目录 / 递归扫描；单个文件损坏不会中断整个批次。
- **Obsidian 友好**：YAML front matter、按 Sheet 分节、Mermaid 代码块、节点 ID 映射表、备注与标签。
- **安全**：默认不覆盖已有文件（内容完全一致时直接跳过，其余冲突生成 `name (2).md` 并写入“已存在同名输出”警告，提示改用 `--overwrite`）；`--overwrite` 只替换本次运行的目标文件，**编号文件（`name (2).md`）绝不会被覆盖**；单个源文件的多产物先暂存再统一提交，中途失败会回滚该文件的已覆盖产物；批次按文件逐个提交，失败文件不影响其他文件；源文件全程只读。启用报告时会预先预留 `conversion-report.json`，避免覆盖 JSON IR。
- **报告是派生文件**：`conversion-report.json` 每次运行都会整份重写（不受 `--overwrite` 影响，也不会生成编号副本），用于对照本次批次结果；要长期留存某次结果请另存或改名。
- **结构校验**：每个图写出前都会与 IR 对比，节点丢失、父子边丢失、条件分支数量不足、关系标签/样式/重复数量变化会直接判定该文件失败；超大 Sheet 拆图时无法跨块绘制的关联关系会显式警告，不静默丢失。校验复用构建器的条件展开函数，保证的是“图与 IR 自洽”，不能替代对展开算法本身的独立验证。
- **深层结构**：解析、归一化、图构建与拆图都用显式栈（XML/JSON 遍历同样不递归），XMind 8（`content.xml`）实测 3000 层正常。`content.json` 仍由 Python 标准库的 `json` 递归解码，深度上限**不是本项目的常量**：同一份文件在一台机器上能过、在另一台上可能就报“层级过深”，取决于解释器版本与线程栈大小，实测落在 600–1000 层区间（越新的 CPython 越深，不写成固定数字，免得随机器漂移）。超限时转换层给出明确报错而不是 traceback，需要更深就把该分支拆成多个 Sheet。`xmindparser` 后端另受该库自身实现限制。
- **可复用**：解析器与渲染器分离，既提供 CLI，也提供 Python API；额外支持 `.mmd` 与 JSON IR 输出。
- **零运行时依赖**：只用标准库（`zipfile` / `ElementTree` / `expat` / `json` / `tomllib` / `argparse`）。`xmindparser` 作为可选交叉校验后端（实验性）。

## 安装

要求 Python 3.11+。

```powershell
git clone https://github.com/libai4hao/xmind2obsidian.git
cd xmind2obsidian
python -m pip install -e .
```

或者用仓库自带脚本（Windows，PowerShell 5.1 / 7 均可）：

```powershell
.\scripts\install.ps1          # 创建 .venv 并安装开发依赖
.\scripts\test.ps1             # ruff + pytest
```

不安装也可以直接运行：

```powershell
$env:PYTHONPATH = "src"
python -m xmind2obsidian --version
```

可选：安装 `xmindparser` 作为第二解析后端（实验性；遇到疑难文件时可用 `--backend xmindparser` 对比结果，不与内置后端等价）。

```powershell
python -m pip install -e ".[xmindparser]"
```

## 快速开始

```powershell
# 单文件
xmind2obsidian convert -i ".\input\项目规划.xmind" -o ".\vault\inbox"

# 整个目录
xmind2obsidian convert -i ".\input" -o ".\vault\inbox"

# 递归子目录 + 流程语义增强 + 横向布局
xmind2obsidian convert -i ".\input" -o ".\vault\inbox" --recursive --mode flow --direction LR

# 同时产出 Markdown 和独立 .mmd（一个文件一张图）
xmind2obsidian convert -i ".\input" -o ".\vault\inbox" --format both

# 只看解析结果，不写文件
xmind2obsidian info ".\input\项目规划.xmind" --json
```

输出默认与源文件同名：`项目规划.xmind` → `项目规划.md`，多 Sheet 文件默认合成一个 Markdown，按 Sheet 分节；开启 `--split-sheets` 且文件含多个 Sheet 时，按 `源文件名 - Sheet 标题.md` 命名（单 Sheet 文件仍用 `源文件名.md`）。同名冲突（两张 Sheet 标题相同、清洗后同名、或批量内不同目录同名）会自动编号为 `name (2).md`；同一次运行内的冲突会写入结果警告、日志与报告；未开启 `--overwrite` 时磁盘已有的文件只顺延编号、不会被覆盖（开启后只替换同名主文件，编号文件仍不动）；目标文件内容与本次输出完全一致时直接跳过写入，重复运行不会产生副本。

`--format mmd` / `both` 额外输出的 `.mmd` 一个文件只放一张图：多 Sheet 文件按 `源文件名 - Sheet 标题.mmd` 命名，超大 Sheet 被按顶层分支拆图时每个分支单独输出 `源文件名 - 分支标题.mmd`（多 Sheet 与拆分同时生效时两段后缀都在）。

### 参数

| 参数 | 作用 | 默认 |
|---|---|---|
| `-i, --input` | 输入文件或目录 | 必填 |
| `-o, --output` | 输出目录 | 必填 |
| `--recursive` | 递归扫描子目录 | `false` |
| `--direction` | `TD` / `TB` / `LR` / `RL` / `BT` | `TD` |
| `--mode` | `tree` / `flow` | `tree` |
| `--format` | `md` / `mmd` / `both` / `json` | `md` |
| `--split-sheets` | 一个 Sheet 输出一个 Markdown | `false` |
| `--preserve-subdirs` | 保留源目录结构 | `true` |
| `--overwrite` | 覆盖同名主文件（内容一致也重写，字节不变）；编号文件不覆盖，仅本次运行内冲突时复用 | `false` |
| `--id-map` | 附加 XMind → Mermaid 节点 ID 映射表 | `true` |
| `--timestamp` | front matter 写入转换时间（UTC，关闭以保证可复现） | `false` |
| `--split-large-sheets` | 超大 Sheet 按顶层分支拆图 | `true` |
| `--max-nodes` | 单图节点上限（含从中心主题到分支根的祖先路径） | `300` |
| `--max-edges` | 单图边上限（对齐 Mermaid `maxEdges`） | `500` |
| `--max-chars` | 单图字符上限（对齐 Mermaid `maxTextSize`） | `50000` |
| `--backend` | `auto` / `builtin` / `xmindparser` | `auto` |
| `--report` | 生成 `conversion-report.json` | `true` |
| `--config` | TOML 配置文件 | 无 |
| `--log-dir` | 日志目录 | `<output>/logs` |
| `--log-level` | `DEBUG` / `INFO` / `WARNING` / `ERROR` | `INFO` |
| `--quiet` | 不在控制台输出日志 | `false` |

退出码：`0` 全部成功，`1` 存在失败文件（失败详情见控制台、日志和报告）或日志 / 报告写入失败，`2` 参数错误或输入目录里没有任何 `.xmind`。

## 输出示例

以下为 `examples/input/项目规划.xmind` 在 `tree` 模式下的实际产物（完整文件）：

````markdown
---
type: xmind-flowchart
source: "项目规划.xmind"
format: xmind8
mode: tree
direction: TD
sheets: 1
converter: xmind2obsidian
---

# 项目规划

> 由 xmind2obsidian 从 `项目规划.xmind` 转换生成，请勿直接反写原文件。

## 项目流程

```mermaid
flowchart TD
    %% sheet: 项目流程 | nodes: 9 | edges: 9

    N0001["项目规划"]
    N0002["需求分析"]
    N0003["技术设计"]
    N0004{"是否通过评审？"}
    N0005["是"]
    N0006["进入开发"]
    N0007["否"]
    N0008["返工修改"]
    N0009["灰度发布"]

    N0001 --> N0002
    N0001 --> N0003
    N0001 --> N0004
    N0001 --> N0009
    N0004 --> N0005
    N0004 --> N0007
    N0005 --> N0006
    N0007 --> N0008
    N0002 -.->|"输出"| N0003
```

### 转换信息

- 原始文件：`项目规划.xmind`
- Sheet：`项目流程`（xmind8）
- 节点数量：9
- 关联关系：1
- 转换模式：tree

### 节点 ID 映射

| Mermaid ID | XMind ID | 节点类型 | 文本 |
|---|---|---|---|
| N0001 | root-plan | topic | 项目规划 |
| N0002 | plan-1 | step | 需求分析 |
| N0003 | plan-2 | step | 技术设计 |
| N0004 | plan-3 | decision | 是否通过评审？ |
| N0005 | plan-3-y | step | 是 |
| N0006 | plan-3-y-1 | step | 进入开发 |
| N0007 | plan-3-n | step | 否 |
| N0008 | plan-3-n-1 | step | 返工修改 |
| N0009 | plan-4 | step | 灰度发布 |

### 节点备注

- **N0001 · 项目规划**：示例：从需求到发布的主流程
````

要点：

- **Mermaid ID 与标题解耦**：统一使用 `N0001` 这类安全 ID，中文、重名、特殊字符、`end` 保留字都不会污染 ID。
- **关联关系用虚线**：XMind 的 Relationship 渲染成 `-.->|"标签"|`，与父子边区分。
- **可追溯**：front matter 记录来源与模式，映射表保留原始 XMind 节点 ID。
- **可复现**：默认不写时间戳，同一输入重复转换得到的 `.md` / `.mmd` 字节一致（回归测试覆盖）；`conversion-report.json` 是带耗时的派生文件，每次运行都会不同。

## 转换原则：不把思维导图硬掰成流程图

XMind 主要表达层级，流程图表达执行顺序、条件与分支。把每个父子关系都解释成 `A → B` 的先后步骤，
会改变作者的原意。因此：

| 模式 | 行为 | 适用 |
|---|---|---|
| `tree`（默认） | 父子关系 = 有向边，结构一一对应 | 保留原貌、做结构笔记 |
| `flow` | 在**已判定为判断节点**的下面，把 `是/否/yes/no` 这类子节点合并为边标签 | 明确写了判断分支的流程 |

默认规则保持克制：

- 标题以 `?` / `？` 结尾 → 判断节点（菱形）。
- **默认不推断开始/结束**：根节点不等于 `开始`，叶子也不等于 `完成`。需要时在配置里显式列出 `start_keywords` / `end_keywords`。
- 条件标签只在 `flow` 模式下、且父节点是判断节点时才合并；没有子节点的 `是/否` 会保留为普通节点，避免生成没有终点的非法边。

## 架构

```
输入层      .xmind 文件 / 目录 / 递归
                │
解析层      adapters/   XMind 8 content.xml
            ├────────   XMind Zen/2020+/2026 content.json
            └────────   xmindparser（可选后端）
                │
IR 层       core/       RawDocument → Normalizer → XMindDocument
                │          （Sheet / TopicNode / Relationship / 备注 / 标签 / 标记）
转换层      core/       RuleEngine（节点类型）→ GraphBuilder（节点+边）→ validation
                │
输出层      exporters/  Mermaid / Obsidian Markdown / JSON IR
                │
应用层      application + cli + infrastructure（扫描、安全写入、日志、报告）
```

关键约束：

1. **解析器与渲染器必须分离**：exporter 只读 IR，不碰 XMind 原始字典。
2. **IR 与输出格式分离**：新增 Graphviz / SVG / HTML 时不需要重写解析。
3. **CLI 与 Python API 分离**：业务 API 不依赖 argparse，也不创建线程或后台服务。
4. **不修改源文件**：转换全程只读 `.xmind`。

## Python API

```python
from xmind2obsidian import (
    ConvertOptions,
    convert_directory,
    convert_file,
    write_json_report,
)

options = ConvertOptions(direction="TD", mode="flow", output_format="md")

result = convert_file("项目规划.xmind", "vault/inbox", options)
print(result.success, result.outputs, result.nodes, result.warnings)

batch = convert_directory("xmind", "vault/inbox", options, recursive=True)
print(batch.total_files, batch.success_count, batch.failed_count)
for failed in batch.failed_results():
    print(failed.source, failed.error)
```

`FileResult` / `BatchResult` 都是结构化结果，包含状态、Sheet/节点/关联数量、输出文件、警告、错误与耗时；
批量结果可直接 `to_dict()` 序列化，或交给 `write_json_report`（已从包根导出）落盘。

## 配置

`configs/default.toml` 是仓库内完整的默认配置，所有字段可省略。
注意：wheel 只打包 Python 包，不包含 `configs/default.toml`；用 pip 安装的用户如需示例配置，请从仓库复制，或以下面的内容为准。

```toml
[convert]
direction = "TD"          # TD / TB / LR / RL / BT
mode = "tree"             # tree 保留父子结构；flow 增强判断分支
format = "md"             # md / mmd / both / json
split_sheets = false      # false 时多 Sheet 合并为一个 Markdown；true 时每个 Sheet 单独成文
preserve_subdirs = true   # 批量转换时保留源目录结构
overwrite = false         # 默认不覆盖已有文件；内容完全一致时跳过，冲突时生成 “name (2).md”
recursive = false
include_id_map = true     # 笔记内附 XMind ID -> Mermaid ID 映射表
include_timestamp = false # 关闭以保持输出可复现
split_large_sheets = true # 超过任一上限时按分支递归拆图
max_nodes_per_graph = 300
max_edges_per_graph = 500   # Mermaid 默认 maxEdges，超过则整块不渲染
max_chars_per_graph = 50000 # Mermaid 默认 maxTextSize
empty_title_label = "（无标题）"
backend = "auto"          # auto / builtin / xmindparser
report = true

[rules]
decision_suffixes = ["?", "？"]
decision_keywords = []    # 默认关闭以免误判；例如 ["是否", "判断"]
condition_labels = ["是", "否", "yes", "no", "通过", "不通过", "成功", "失败", "确认", "取消", "true", "false"]
start_keywords = []       # 需要时显式配置，例如 ["开始"]
end_keywords = []

[rules.marker_type_map]
# 例如 priority-1 = "decision"；留空表示不做标记映射

[logging]
level = "INFO"
dir = ""                  # 留空使用输出目录下的 logs/
```

CLI 显式传入的参数优先于配置文件；配置文件优先于内置默认值。

## 格式支持与边界

| 容器 | 识别方式 | 支持 |
|---|---|---|
| XMind 8 | ZIP 内 `content.xml` | 主题层级、备注、标签、标记、超链接（`href` 与 `xlink:href` 两种写法）、Relationship |
| XMind Zen / 2020+ | ZIP 内 `content.json` | 同上（JSON 结构） |
| XMind 2026 | `content.json` + 元数据识别 | 同上（结构兼容，识别为最佳努力） |
| 密码加密文件 | manifest 中的加密标记 | **不支持**，明确报错并跳过该文件 |

明确不处理或降级的内容：

- 图片、附件、Boundary、Summary、自由主题（detached）：不进入流程图。使用内置解析器时，XMind 8 的 `topic/boundaries/boundary`、`topic/summaries/summary`（叶子主题同样适用），以及 Zen 的 topic 级 `boundaries` 与 topic 级 `summaries`（`children.summary` 仅在该数组缺失时兜底，避免重复计数）会按类型汇总警告；`--backend xmindparser` 仅在该库输出保留对应字段时统计，不保证与内置解析器同口径。`callout` 两个适配器口径不同：XMind 8 由 `topics type` 的非 `attached` 分组统一计数（因此按 `callout` 组名进警告），Zen 既不统计也不告警。图片与附件当前不检测，也不会声称“已处理”。
- 富文本备注：转换为纯文本（保留换行，HTML 标签丢弃）。
- 一个 Sheet 超过任意一道 Mermaid 上限（`max_nodes_per_graph` / `max_edges_per_graph` / `max_chars_per_graph`）时按**分支递归**拆成多个 Mermaid 块：顶层分支仍然过大就按它自己的分支继续拆；实在没有同级分支可拆（例如一条上千节点的长链）时，该块降级为**嵌套 Markdown 列表**并在警告区、日志和报告中说明，而不是输出一个 Obsidian 根本不会渲染的代码块。注意每个块都带着「中心主题 → 分支根」的祖先路径（深拆时不丢中间节点），所以三道预算是**按祖先 + 分支**算的：导图本身深度就超过节点上限时，怎么拆都放不下一张合规图，会整块降级。整份文件都降级时 `--format mmd` 不会产出任何文件：此时会在控制台、日志和报告里给出“没有生成任何产物”的警告，改用 `--format md` 或 `both` 能在笔记里看到降级后的列表。

详细的容器结构与字段映射见 [docs/xmind-formats.md](https://github.com/libai4hao/xmind2obsidian/blob/main/docs/xmind-formats.md)（PyPI 页面不打包 `docs/`，用绝对链接才能点开）。

## 稳定性与安全性

- **Mermaid 转义**：`"` → `#quot;`、`<`/`>` → `#lt;`/`#gt;`、`#` → `#35;`、`&` → `#amp;`、反引号 → `#96;`（否则会触发 Mermaid 的 markdown 字符串并解析失败）、换行 → `<br/>`、边标签中的 `|` → `#124;`；连续 2 个以上空格或制表符折叠为一个空格；边标签统一写成 `|"..."|`，括号、花括号等字符不再破坏语法。
- **Obsidian 语法隔离**：Mermaid 代码块之外，标题、ID 映射表单元格、标签 / 标记中的 `[[ ]]`、`#`、`%%`、反引号、`*`、`~` 与成对 `_` 都会转义（`c_symbol_heart` 这类词内下划线原样保留，不会被写成斜体），已有反斜杠会先双写以避免绕过；链接写成 `<https://…>` 自动链接，可直接点击，URL 里的 `#` 片段保留原样（含空白或尖括号的 URL 退回转义文本）；文件名使用动态反引号分隔符的代码 span。备注除上述字符外还会转义代码围栏、setext 标题与表格。双向链接、标签与注释不会因为导入内容而生成。
- **结构校验**：每个图写出前按边的端点、样式、标签和数量检查节点、父子边、条件分支与当前图内的关联关系，边端点也必须有效；不通过则该文件失败，不生成残缺笔记。拆图后跨块的关联关系无法绘制时，会在 Markdown 警告区、日志和报告中说明。
- **写入策略**：单个源文件的多产物先写入同目录临时文件，再逐个 `os.replace`；覆盖前把原文件移到 `.bak`，该文件任一产物提交失败就整体回滚。`overwrite=false` 时用 `O_EXCL` 预占文件名，两个进程不会抢到同一个名字；目标文件内容与本次输出完全一致时跳过写入，重复运行不产生副本。暂存失败会清理已预占的空目标；进程崩溃仍可能遗留 `.*.tmp` / `.*.bak`，不会自动递归清理用户目录。
- **批次隔离**：解析失败、加密、损坏、写入失败都只影响当前文件，报告里逐条记录；批次不承诺跨文件事务。
- **路径与文件名**：清洗 Windows 非法字符与保留设备名（按第一个句点前判断，`CON.txt`、`NUL.tar.gz` 及 `COM¹` / `LPT³` 上标变体都算保留名）；`#`、`^`、`[`、`]` 会被替换成全角字符，避免生成的笔记在 Obsidian 里无法被 `[[双链]]` 引用；按 Unicode 码点、UTF-8 字节和 UTF-16 单元三重预算截断每个片段，拼装完成的文件名再统一收敛到 200 字节以内（ext4 / APFS 单名上限 255），保留源目录结构。
- **Mermaid 预算**：默认对齐 Mermaid 自身的 `maxEdges: 500` 与 `maxTextSize: 50000`。超限内容不会原样写进笔记：先拆图，拆不动再降级为列表，笔记里始终有可读内容。
- **日志与报告位置**：默认写在输出目录下的 `logs/conversion.log` 与 `conversion-report.json`，便于和产物一起归档；`conversion-report.json` 属于每次运行都整份刷新的派生结果（不受 `--overwrite` 影响，也不走编号保护），需要留存历史请另存；如果输出目录就是 Vault 根目录，用 `--log-dir` 或 `[logging].dir` 指到库外。输入路径校验通过之后才会创建日志目录。
- **输入资源边界**：ZIP 压缩包、条目数量、解压后总大小、单条目大小与压缩比均设上限；超限文件明确拒绝，不进行无界解压。

## 测试与质量

```powershell
python -m pytest              # 单元 + 集成 + golden 回归
python -m ruff check .
python -m ruff format --check .
python -m coverage run --branch -m pytest
python -m coverage report     # 全包（含 xmindparser 适配器）门槛 95%
python scripts/package.py     # 生成 dist/xmind2obsidian-source.zip（自动排除本机环境与临时产物）
# CI：ubuntu 3.11/3.12/3.13 + windows 3.12 + 安装 .[xmindparser] 的 optional-backend 任务
```

测试覆盖：两种容器解析、多 Sheet、加密/损坏/非 XMind、IR 唯一性与父子一致性、判断节点与 flow 重连、
Mermaid 特殊字符、Markdown 结构与幂等、批处理隔离与覆盖策略、CLI 退出码、配置加载、结构校验负向用例、
规则引擎的节点分类与条件标签判定、归档预算与条目校验，以及固定 golden 文件对比。测试用 `.xmind` 样本由
`tests/xmind_fixtures.py` 现场生成，不依赖不可读的二进制夹具；`examples/input/` 下两个示例 `.xmind` 由
`scripts/make_samples.py` 生成，可解压核对内容。

其中 `test_real_world.py` 用“真实形态”夹具端到端跑一遍：`content.json` 与兼容用的 `content.xml` 存根共存、
theme/style/extensions 噪声、富文本备注、标记与标签、summary / boundary、六层深度、拆图后节点不重不漏、
二次运行字节一致。想把本机保存的真实 `.xmind` 也纳入验收，用环境变量临时指向目录即可（不写进仓库、不带本机路径）：

```powershell
$env:X2O_SAMPLE_DIR = "D:\path\to\xmind\samples"
python -m pytest tests/test_local_samples.py    # 未设置时整组自动 skip
```

仓库里另有一组**脱敏后的真实导出**（`tests/samples/`，只存 `content.json`，标题全部替换为 `主题 N`），由
`scripts/make_ci_samples.py` 从原始文件重新生成，测试时打包成 `.xmind`。它保留 `style` / `extensions` /
`structureClass` 噪声、空 `notes: {}`、`markers`、`summary`、`boundary`，因此 CI 每轮都会跑一遍“客户端产物”：
判断节点渲染成菱形、汇总与边界给出告警、拆图后节点不重不漏。这样既不用把二进制和别人的笔记塞进版本库，也不至于
CI 只认合成夹具。

Mermaid CLI 可以作为额外语法校验手段，但它与 Obsidian 内置渲染器并非完全一致；最终以 Obsidian 打开为准。
本机用 Obsidian 1.15.1 实测：frontmatter 显示为「笔记属性」表、流程图与节点 ID 映射表都正常渲染，转义字符还原成原字符。
**宽图要留意**：Obsidian 按容器宽度缩放流程图，178 节点的单图在默认视图里会缩成一条细线、只能靠右上角放大按钮勉强查看，
同一张图用 `--max-nodes 50` 拆成 7 块后每块都可读——节点数多的导图建议直接拆分后再入库。

## 目录结构

```
xmind2obsidian/
├── pyproject.toml
├── configs/default.toml
├── docs/xmind-formats.md
├── examples/                 # 示例输入与产物
├── scripts/                  # install / run / test / package / make_samples / make_ci_samples
├── src/xmind2obsidian/
│   ├── cli.py                # argparse 入口
│   ├── application.py        # 单文件 / 批量 / 输出编排
│   ├── core/                 # IR、normalizer、graph builder、rules、escaper、validation
│   ├── adapters/             # XMind 8 / Zen / xmindparser
│   ├── exporters/            # Mermaid / Markdown / JSON IR
│   └── infrastructure/       # 扫描、安全写入、日志、配置、报告
└── tests/                    # 夹具、单元测试、golden 回归、samples/（脱敏真实导出）
```

## 设计取舍

- **为什么内置解析器是默认，而不是直接依赖 xmindparser？**
  解析质量是本项目的核心，内置实现只依赖标准库、离线可用，并且能精确控制 ID、备注、Relationship 与降级策略；
  `xmindparser` 通过同一套 adapter 接口接入，作为交叉校验。`auto` 只在容器可读、内置解析器无法解释内容时回退；
  损坏、加密、缺少 content、以及带 DTD/实体声明的文件一律直接报错；显式 `--backend xmindparser` 也会先执行同一套容器、大小和 DTD 预检，不把未校验内容交给第三方解析器。
- **为什么配置用 TOML 而不是 YAML？**
  `tomllib` 是 3.11 标准库，零额外依赖；YAML 需要 PyYAML，收益不足以抵消依赖成本。
- **为什么不做 GUI / Obsidian 插件？**
  V1 的瓶颈在解析完整性与 Mermaid 语义正确性，不在界面。CLI + 库形态已经覆盖批处理与自动化场景。

## 路线图

- P1：SVG / Graphviz exporter（复用同一 IR）。
- P2：更细的图片与附件引用（生成旁挂资源，而不是丢弃）。
- P3：可选 Mermaid CLI 语法校验开关。
- 暂不做：XMind 反向写回、Obsidian 插件、云端服务。

## 参考

- [xmindparser](https://github.com/tobyqin/xmindparser)：XMind 交叉校验参考实现（可选实验性后端，不是解析核心）。
- [xmind2open](https://github.com/beccari/xmind2open)：多格式转换与 Mermaid 生成的对照实现。
- [xmind2md](https://github.com/jellzone/xmind2md)：Markdown 转换及元信息处理参考。
- [Mermaid flowchart 语法](https://mermaid.js.org/syntax/flowchart.html)：节点形状、连线与特殊字符。
- [Obsidian 高级语法](https://help.obsidian.md/advanced-syntax)：代码块与嵌入方式。

## License

MIT，见 [LICENSE](LICENSE)。
