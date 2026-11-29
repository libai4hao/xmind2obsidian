# Changelog

项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 的结构，版本号使用 `MAJOR.MINOR.PATCH`。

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
- 114 个测试：解析、IR、图结构、Mermaid 转义、Markdown 幂等、批处理隔离、CLI、配置、golden 回归。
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
