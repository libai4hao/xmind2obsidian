# Changelog

项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 的结构，版本号使用 `MAJOR.MINOR.PATCH`。

## [Unreleased]

处理第三方补丁复核中发现的问题，按“先保数据、再保语法、后补统计”的顺序落地。

### Added

- 批次级输出路径分配：同一 Sheet 内、同一文件的多 Sheet、以及同批不同目录的源文件，输出重名时统一编号并写入警告（`输出文件名冲突，X 已改用 Y`），不再出现两条路径相同、后写覆盖先写。
- 两阶段写入：同批次先全部写临时文件，再逐个提交；覆盖前备份原文件，任一提交失败整体回滚。
- XMind 8 的 `topic/boundaries`、`topic/summaries` 统计（叶子主题同样计入），与 `topics type="summary"` 去重，避免重复计数。
- XMind Zen 的 topic 级 `boundaries` 统计。
- 回归用例：`tests/test_review_fixes.py` 新增 28 个用例，覆盖同名输出、回滚、Mermaid 语法、备注转义、XMind 8 统计、DTD、扫描与退出码；另加 README 示例回归和 `xmindparser` 适配器用例。第三方补丁复核再增 7 例（双容器 JSON 优先、JSON 损坏回退 XML 并告警、内联语法转义、代码 span 文件名、重跑幂等含 CRLF、marker 类型校验），全套 155 passed / 1 skipped。
- 配置未知键告警：`[convert]` 等表中的未知键不再静默忽略，启动时经日志提示。
- `inspect_zip()`：单文件解析只打开一次 zip，适配器在同一句柄内完成格式探测与读取。
- CI 增加 `optional-backend` 任务（安装 `.[dev,xmindparser]` 跑测试）与 `windows` 任务；lint 覆盖全仓（含 `scripts/`），打包元数据改为 PEP 639。

### Changed

- 扫描目录时跳过 `._*`、`~$*`、`__MACOSX` 等系统噪声文件，避免生成无意义的失败记录。
- 格式识别只认显式版本字段（`version` / `appVersion` / `creator.version`），metadata 中的文件名不再把 XMind 8 误判成 2026。
- 输入目录不含 `.xmind` 时 CLI 打印错误并返回 `2`，与“参数错误”保持一致。
- 备注转义补齐块级风险：`---` / `===` 行、行首 `|`、`*` / `_` 均转义，避免备注被解析成 setext 标题、表格或强调。

### Fixed

- Mermaid 标签中的反引号转义为 `#96;`；边标签统一写成 `|"..."|`，含 `(`、`{` 时不再 `Parse error`。
- `&` 只在会形成实体时才转义，已转义的 `&amp;` / `&#38;` / `&#x26;` 不再二次转义。
- `auto` 后端不再吞掉完整性/安全错误：损坏、加密、缺少 content、DTD/实体声明直接报错，只有“容器可读但内容无法解释”的 `ParseError` 才尝试 `xmindparser` 回退；DTD 改用独立异常类型，避免第三方解析器绕过限制。
- 按真实 `xmindparser` 的输出修正子节点取值（子主题存放在 `topics` 键下），并在安装了该库时回归验证真实后端的层级结构。
- XMind 8 的 DTD 检测改用 expat `StartDoctypeDeclHandler`，UTF-16 编码的 `<!DOCTYPE ...>` 也能拒绝；CDATA 中的 `<!DOCTYPE` 文本不再误杀。
- manifest / metadata 读取套用 5 MB 上限，超大条目提前拒绝。
- 多格式输出失败时结果只报实际落盘的文件（`outputs=[]`），不再列出已回滚的路径。
- XMind 8 的 `notes/html` 备注改为走与 Zen 相同的纯文本清洗，不再把 `<p>` 等标签带进 Markdown。
- `xmindparser` 后端改为显式栈遍历，并统计 `boundaries` / `summaries` / `detached`；适配器不再被覆盖率排除。
- 深层嵌套改显式栈：XMind 8 / Zen 解析、归一化、图构建（含子树收集与条件展开）都不再递归，1500 层转换成功；`RecursionError` 仅作为非内置后端/超深 JSON 的兜底可读错误。
- 容器识别改为 `content.json` 优先：新版 XMind（Zen / 2020+）会附带占位 `content.xml` 兼容旧版，此前会被误判成 XMind 8、只导出单节点提示图；现在 JSON 缺失或解析失败时才回退 XML。
- Markdown 标题、ID 映射表单元格、标签 / 标记 / 链接转义 Obsidian 内联语法：`[[ ]]`、`#`、`%%`、反引号不再触发双向链接、标签、注释或代码围栏；URL 保留 `#` 片段。
- 重跑幂等：`overwrite=false` 且目标文件内容与本次输出完全一致时跳过写入，不再生成 `name (2).md` 副本（`convert_file` 与 `atomic_write_text` 均生效）。
- `rules.marker_type_map` 的节点类型在加载时校验，拼写错误（如 `descision`）明确报错而不是静默失效。

### Security

- `overwrite=false` 用 `O_EXCL` 预占文件名，缩小“检查后写入”之间的 TOCTOU 窗口。

## [1.0.0] - 2026-11-29

首个可发布版本，面向“把 XMind 稳定、可回归地转成 Obsidian Mermaid 笔记”。

### Added

- XMind 8（`content.xml`）与 XMind Zen / 2020+ / 2026（`content.json`）解析，容器格式自动识别，全程不解压到磁盘。
- 统一 IR（`XMindDocument` / `Sheet` / `TopicNode` / `Relationship`），解析器与 Mermaid 渲染器彻底分离。
- `tree` 与 `flow` 两种转换模式；`flow` 仅在显式判断节点下合并 `是/否` 等条件子节点为边标签。
- 语义节点形状：普通矩形、判断菱形、开始/结束体育场形、输入输出平行四边形、数据库圆柱体；开始/结束默认不推断，需显式配置。
- Mermaid 标签安全转义（引号、尖括号、`&`、`#`、换行、边标签竖线）与 `N0001` 式安全节点 ID。
- Obsidian Markdown 输出：YAML front matter、按 Sheet 分节、转换信息、XMind → Mermaid ID 映射表、节点备注与标签/标记/链接。
- Relationship 渲染为虚线边；父子和关联关系均参与结构校验。
- 单文件 / 目录 / 递归批量转换；单文件失败不影响批次，逐文件记录状态、耗时与警告。
- 超大 Sheet 按顶层分支拆图（默认阈值 300 节点），可关闭。
- 输出格式：Obsidian Markdown、独立 `.mmd`、JSON IR，支持 `--format md|mmd|both|json`。
- 原子写入（临时文件 + `os.replace`）、默认不覆盖、文件名清洗与冲突自动编号。
- `conversion-report.json`、5 MB × 3 的滚动日志、`info` 诊断命令。
- Python API：`convert_file` / `convert_directory` / `ConvertOptions`，返回结构化 `FileResult` / `BatchResult`。
- 可选 `xmindparser` 后端（`--backend xmindparser` 或 `auto` 兜底）。
- 114 个测试（1.0.0 发布时的数量；后续修复与新增用例见 `[Unreleased]`）：解析、IR、图结构、Mermaid 转义、Markdown 幂等、批处理隔离、CLI、配置、golden 回归。
- CI（Python 3.11 / 3.12 / 3.13）：ruff + pytest + 覆盖率门槛 90%（可选 `xmindparser` 后端不计入）。

### Fixed

- CLI 的输入、配置、选项错误统一返回退出码 `2`，不再输出 traceback；转换失败仍返回 `1`。
- 分块图无法跨块绘制的关联关系不再静默丢失，改为汇总警告并写入 Markdown、日志与报告；单顶层分支超阈值时也给出警告。
- Markdown 标题、备注、附加信息中的 `&` / `<` / `>` 统一转义，避免 HTML 注入。
- flow 模式合并为条件标签的节点，其备注、标签、标记、链接保留在“条件标签信息”小节。
- 分块图的节点 ID 映射增加“分块”列，重复出现的根节点逐块列出。
- legacy `content.xml` 拒绝 DTD/实体声明；日志改为 5 MB × 3 轮转；日志级别非法时明确报错。
- 多格式输出中途失败时清理本次新建的半套产物，并在结果中只报告仍存在的文件。

### Known limits

- 加密（密码保护）的 XMind 文件不支持，会明确报错并跳过。
- 图片、附件、Boundary、Summary、自由主题（detached）不进入流程图；Boundary、Summary、detached 检测到时汇总警告，图片与附件当前不检测。
- 富文本备注转为纯文本，样式与内嵌图片丢失。
- Mermaid CLI 与 Obsidian 内置渲染器存在差异，最终渲染以 Obsidian 为准。
