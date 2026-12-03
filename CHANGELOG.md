# Changelog

项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 的结构，版本号使用 `MAJOR.MINOR.PATCH`。

## [Unreleased]

### 2026-12-03 代码与文档一致性修正

#### Changed

- **文件级警告进入日志**：降级块、文件名冲突等警告改为 `logger.warning` 输出，同时进控制台（`--quiet` 时只进文件）、`logs/conversion.log` 与 `conversion-report.json`；README 里“警告区、日志和报告”的说法从此成立。此前警告只写报告和笔记，日志里一行都没有。
- **链接可点击**：导入的链接改为 `<https://…>` 自动链接，URL 中的 `_`、`~`、`#` 原样保留；含空白或尖括号的 URL 退回转义文本，避免生成坏标记。此前是转义纯文本，Obsidian 里点不开，源码模式复制还会带上 `\~`。
- **重复转换的可复现范围**：`conversion-report.json` 含 `duration_ms`，改为明确说明“`.md` / `.mmd` 字节一致，报告每次不同”。

#### Fixed

- **整份文件全部降级时静默成功**：`--format mmd` 且所有块都降级时不再“退出码 0、零产物、零提示”，追加“没有生成任何产物”的警告并写入日志/控制台/报告。
- **目录输入的错误文案**：`info <目录>` 现在报“输入不是文件”，不再报“不是 .xmind 文件”；`_parse_with_builtin` 补上与适配器一致的三项前置校验。
- **不可达的合并告警**：删除 `graph_builder` 中“关联关系端点已被合并”的警告分支（`_collect_merged` 永不合并关系端点），校验层保留同名防御性检查并注明原因。

#### Docs

- 重写 README 的 Obsidian 转义段落：补上 `*`、`~`、成对 `_` 与 `<https://…>` 自动链接，删掉已作废的“`_斜体_`、`~~删除~~` 目前不处理”。
- `--overwrite` 的“内容一致时复用”改为“内容一致也重写、字节不变”；`--split-sheets` 补“多 Sheet 时”前提；深层结构的上限从固定数字改为 600–1000 层区间；`docs/xmind-formats.md` 改用绝对链接（PyPI 不打包 `docs/`）。
- 新增两条一致性断言：README 参数表的**默认值列**与代码逐项比对；转义段落与 `_escape_inline` / `_hyperlink` 行为绑定。

#### Verification

- 全量测试：**371 passed / 6 skipped**（Windows + Python 3.11）。
- 覆盖率：**97%**（行 99% / 分支 94%）。
- `ruff check` / `ruff format --check`：通过。

### 2026-12-03 Code Review Fixes

#### Fixed

- **`info` 深层 JSON 异常**：捕获 `RecursionError` 并复用转换命令的可读错误文案，避免输出 Python traceback。
- **Front Matter YAML 字符串转义**：使用 JSON 双引号字符串编码，正确保留引号、反斜杠、换行、回车和制表符；JSON 保持原样但 YAML 会折行或拒收的 C1 控制符、NEL、U+2028/U+2029 再显式转成 `\uXXXX`。
- **Markdown 强调语法误解析**：为行内文本和备注转义星号、波浪线及成对强调下划线；保留 `c_symbol_heart` 等带内嵌下划线的技术标识。
- **无效扩展名的副作用**：现有文件不是 `.xmind` 时，在创建日志目录之前返回输入错误；不存在路径的既有前置校验保持不变。
- **打包脚本未过 lint 门禁**：`scripts/package.py` 按项目 `ruff` 配置重新格式化，并把末尾的 `False/True` 分支收成 `return not (...)`（SIM103），筛选行为不变。
- **旧代码页控制台上中文输出崩溃**：状态行是中文，cp1252 控制台（CI 的 Windows runner、英文 Windows、重定向管道）会抛 `UnicodeEncodeError` 把一次成功的运行变成 traceback。`scripts/package.py` 与 CLI 入口现在把 stdout/stderr 的编码错误改为替换，退出码、报告与文件内容不变；UTF-8 / cp936 终端无差异。

#### Added

- `scripts/package.py`：新增干净源码 ZIP 打包脚本，排除 `.git`、`.venv`、`.tmp`、缓存、构建产物和运行日志，打包当前工作树内容。
- 回归测试覆盖 `info` 递归错误、YAML 控制字符、Markdown 强调转义、无效输入副作用和源码包排除规则。
- README 增加源码 ZIP 打包命令。

#### Verification

- 全量测试：**366 passed / 6 skipped**（Windows + Python 3.11；跳过项为未设 `X2O_SAMPLE_DIR` 的真实样本验收与 xmindparser 缺失分支）。
- 覆盖率：**97%**（行 99% / 分支 94%，`coverage report` 合计口径，高于项目 95% 门槛）。
- `ruff check` / `ruff format --check`：通过。
- `compileall`：通过。

### 2026-12-02 真实样本验收：测试脚手架修正

用 8 个 XMind Zen 2021 年导出的真实文件跑 `tests/test_local_samples.py`，转换结果全部正确，但测试自己读错了产物——修正的是脚手架，产品代码未动。

#### Fixed

- **只认方角节点，漏数菱形**：`_node_ids()` 用 `^ {4}(N\d+)\[` 取节点 ID，而判断节点渲染成 `N0032{"如何阅读一个类的源码呢？"}`，于是 33 个节点只数到 32 个，`test_split_keeps_every_node` 在真实样本上必红。改为按“ID + 形状起始符”匹配 `[` / `(` / `{` / `>` 四种，并下沉到 `xmind_fixtures.mermaid_*` 供两个测试文件共用（此前的合成夹具只造方角节点，所以一直没暴露）。
- **拆图断言与设计冲突**：`len(ids) == len(set(ids))` 要求节点 ID 全局唯一，`len(ids) == nodes + blocks - 1` 假定每块只重复一个祖先——但每个块都带“中心主题 → 分支根”的整条祖先链，178 节点的图拆 7 块后根节点出现 7 次。改为按 XMind 原始 ID 判覆盖：映射表去重后必须与解析结果全等（不重不漏），Mermaid ID 的多重集必须与图里的节点声明一致。

#### Added

- `tests/test_real_world.py::test_diamond_topic_is_counted_when_the_sheet_is_split`：36 节点、含一个“是否读完？”判断节点的合成导图，按 10 节点/块拆分，同时锁定“菱形节点不被漏数”和“拆分后覆盖完整”两条不变量。
- `tests/samples/`：两份**脱敏后的真实导出**（33 节点含判断节点、59 节点含 5 个标记 + 1 个 summary + 1 个 boundary），只存 `content.json`，测试时由 `conftest.py` 打包成 `.xmind`。结构保留 `style` / `extensions` / `structureClass` 噪声与空 `notes: {}`，文字全部换成 `主题 N`、`分支问题 N？`，因此可读、可 diff、不含任何原始内容。CI 每轮都会跑：菱形渲染、summary/boundary 告警、20 节点/块拆分后覆盖完整。
- `scripts/make_ci_samples.py`：从本机真实导出重新生成上述样本（不含任何绝对路径），带节点预算与“受保护子树”（标记 / 汇总 / 边界 / 备注）优先保留。
- `tests/test_client_samples.py`：5 条用例——标题占位符守卫（防真实文字误提交）、批量转换节点数与容器一致、菱形渲染、告警不静默、拆分覆盖。

#### 验证

- `X2O_SAMPLE_DIR=D:\TODO\xmind`：4 passed / 1 skipped（未装 `xmindparser`），此前是 3 passed / 1 failed。
- 全量 355 passed / 7 skipped（本机，无样本目录），覆盖率 97%，ruff 干净。
- Obsidian 1.15.1 实际打开 8 篇产物：frontmatter → 笔记属性表、Mermaid 流程图、节点 ID 映射表均正常；178 节点单图在默认宽度下缩成细线，拆成 7 块后可读（README 已补这条口径）。

### 2026-12-02 代码与文档一致性校验

逐条把 README / CHANGELOG / `docs/` 的可验证声明对回代码，表格类用脚本求差（argparse 开关 ↔ 参数表、TOML 键 ↔ `_ALLOWED_KEYS`），其余写探针实测。没有发现会导致数据损坏的偏差。

#### Fixed

- **参数表漏两个开关**：`--max-edges` / `--max-chars` 早已实现并生效（`--max-edges 2` 会把叶子块降级为列表），README 参数表只列了 `--max-nodes`；补两行并注明对齐 Mermaid 的 `maxEdges` / `maxTextSize`。
- **深嵌套数字与成因写错**：错误文案原写“解析器递归上限（约 1000 层）”。实测发现 `content.json` 的深度上限**不是本项目能承诺的常量**——本机 Windows/3.13 是 999 层，GitHub 的 ubuntu/3.11 上 600 层就失败，3.13 的 runner 反而能过 1600 层，取决于解释器版本与线程栈大小。文案、README、`docs/xmind-formats.md` 三处改为“阈值随环境浮动 + 超限给出明确报错”，不再写死层数（XMind 8 的 XML 3000 层实测正常，不受此限）。
- **备注转义口径过宽**：README 称备注会转义“强调等块级语法”，实测只处理 `*`，`_斜体_` 与 `~~删除~~` 原样渲染；文档改为如实描述（代码行为未变）。
- **拆分块带祖先路径未写明**：每个块都含“中心主题 → 分支根”的祖先链，三道预算按“祖先 + 分支”计，因此深度超过节点上限的导图拆不出合规块、会整块降级；补进 README，并给 `--max-nodes` 标注“含祖先路径”。

#### Changed

- README 措辞收紧：覆盖行为补“未开启 `--overwrite` 时”前提；退出码 `1` 补“或日志 / 报告写入失败”；`--timestamp` 标注写的是 UTC；`callout` 说明由 `topics type` 非 `attached` 分组计数，而非专门的 callout 逻辑；测试样本表述改为“不依赖不可读的二进制夹具，`examples/` 下的示例由脚本生成”。
- CHANGELOG `[1.0.0]` 的覆盖率条目加脚注：门槛后续提升到 95%，`xmindparser` 适配器也已计入覆盖，见 `[Unreleased]`。

#### Added

- `tests/test_doc_code_consistency.py`：5 条结构性用例——参数表覆盖全部 `--flag`、README 配置示例与 `_ALLOWED_KEYS` 全等、600 层 `content.json` 可解析、1600 层得到“层级过深”而非 traceback、三个预算默认值与文档一致。

### 2026-12-02 第四轮评审复核

外部评审提了 4 条，逐条在本机复现后落地：3 条属实（1 条 P1 数据覆盖、2 条边界），第 4 条方向成立但归因不完整，改动比评审建议更大一点。

#### Fixed

- **`--overwrite` 覆盖用户已有的编号文件（P1，数据丢失）**：源文件名为 `conversion-report.xmind`、`--format json`、启用报告时，JSON IR 会落到 `conversion-report (2).json` 这类编号候选上，而分配器把编号候选当成“本次运行自己的文件”，`--overwrite` 下直接覆盖。实测预置内容 `KEEP ME` 被 JSON IR 冲掉且无警告。现在编号候选一律先查存在性（`allow_existing=False`），只有内容完全一致才复用；重跑幂等仍由 `find_identical` 保证。
- **Windows 保留设备名漏检（P2）**：判断用完整文件名，Windows 实际按第一个句点前解析，`CON.txt`、`NUL.tar.gz`、`aux.md` 原样通过；补 `COM¹²³` / `LPT¹²³` 上标变体和 `CONIN$` / `CONOUT$` / `CLOCK$`，并按首段判断。
- **超深单链拆图平方级耗时（P3）**：5000 节点单链实测 18.5s。评审归因到 `_subtree_size` 重复遍历，实测只占 2.4s；主要成本是 `_plan_block` 每下降一层就重建一次“从根到当前分支”的整条祖先路径（300 次构建、60 万次标签转义）。改为一次后序遍历预算子树规模 + 预检查改用 `祖先深度 + 1 + 子树规模`（`build` 的 scope 本来就含祖先，沿单链该值恒定），5000 节点降到 0.03s，输出不变（仍是整链一个降级块）。

#### Changed

- 报告文件覆盖策略按“方案 A”定稿并写进文档：`conversion-report.json` 是每次运行整份刷新的派生文件，不受 `--overwrite` 影响、不走编号保护；README 的安全条目、“路径与文件名”条目和“日志与报告位置”条目都补了口径。

#### Added

- `tests/test_fourth_review_fixes.py`：15 条用例锁定本轮结论（编号文件不被覆盖、`--overwrite` 仍覆盖未编号目标、10 类保留名、深链构建次数上限、底部有分支仍正常拆图）。

### 2026-12-02 第三方评审复核

处理外部代码评审提出的问题，先用探针逐条复现结论，再按“先修静默丢数据、再修误判、最后调口径”的顺序落地。

#### Fixed

- **XMind 8 超链接静默丢失**：真实导出把链接写在 `xlink:href` 上，适配器只读 `href`，带链接的主题解析出空数组；现在两种写法都读，并补了带 `xmlns:xlink` 的真实形态夹具。
- **加密文件误判**：`manifest.xml` 解析异常（格式损坏或带 DOCTYPE）时回退到 `b"encryption" in payload`，附件路径 `attachments/encryption-diagram.png` 会把健康文件判成密码保护；回退改为匹配 `encryption-data` 元素名，不再匹配裸词。
- **超大画布生成 Obsidian 不渲染的图**：原先只在顶层分支拆分且只数节点，单分支 1200 节点的画布会输出 1199 条边的单个代码块，而 Mermaid 默认 `maxEdges` 为 500；现按节点 / 边 / 字符三道预算递归拆分，拆不动时降级为嵌套 Markdown 列表（关联关系一并保留），并跳过没有图的 `.mmd`。
- **改图重跑静默生成副本**：磁盘上已有同名文件时只顺延编号、“name (2).md”不告警；现在生成编号文件时写入“已存在同名输出…请加 `--overwrite`”警告。
- **文件名对 Obsidian 不友好**：`sanitize_filename` 只清 Windows 非法字符，`C# [notes] ^ref` 这类名字无法被 `[[双链]]` 引用；`#` `^` `[` `]` 改为全角同形字符。
- **`__MACOSX` 过滤误伤**：判断用绝对路径，输入目录本身位于 `__MACOSX` 下时整批被当成垃圾文件；改为相对输入根目录判断。
- **`O_EXCL` 预留窗口**：提交预留目标时先把占位文件改名成 `.bak`，瞬间释放了目标名，预留形同虚设；预留目标改为直接 `os.replace` 覆盖，回滚时删除。
- **`.mmd` 文件名超长**：主体名 + 画布后缀 + 分支后缀各按 110 字节截断，拼起来可达约 330 字节，超过 ext4 / APFS 的 255 字节上限；拼装完成的文件名统一收敛到 200 字节。
- **输入不存在也建日志目录**：日志目录在输入校验之前创建，写错路径会留下空的 `logs/`；改为校验通过后再建。

#### Added

- `max_edges_per_graph`（默认 500）与 `max_chars_per_graph`（默认 50000）配置项与 `--max-edges` / `--max-chars` 参数，对齐 Mermaid 自身的 `maxEdges` / `maxTextSize`。
- 降级输出：无法继续拆分的块写成嵌套列表，超过 8 层后缩进压平、行尾保留 `〔L<n>〕` 层级标记，块内关联关系另列。
- `tests/test_third_review_fixes.py`：29 条用例逐条锁定本轮结论（xlink、加密兜底、三道预算、降级列表、文件名、`__MACOSX`、预留窗口、版本号、日志目录、编号副本警告）。完整套件 330 passed / 6 skipped，分支覆盖率 98%。

#### Changed

- `_VERSION_TOKEN` 只认首段为 `2026` / `26` 的版本号；`2.27.0`、`3.4.27.1` 这类构建号不再被识别成 XMind 2026。
- README 把“结构自检”改回“结构校验 / 图与 IR 自洽”，并注明校验复用构建器的条件展开函数；打包分类从 Production/Stable 降到 Beta，与“`xmindparser` 后端实验性、示例文件由脚本生成”的口径一致。

### 上一轮（第三方补丁复核）

按“先保数据、再保语法、后补统计”的顺序落地。

#### Fixed

- XMind Zen 的 topic 级 `summaries`（真实 2020+ 导出的实际写法）此前完全不计入告警，只有 `children.summary` 被统计；现在以 topic 级数组为准、`children.summary` 仅作兜底，既不会再静默丢弃，也不会重复计数。
- 图构建的遍历补上已访问集合：IR 中出现重复子引用或环引用时不再死循环，也不会重复输出节点。
- `overwrite=true` 重跑不再递增编号副本：同名冲突时，内容未变的已有编号文件被复用，用户已有的其他编号文件仍不会被覆盖。
- `.mmd` 输出一个文件只含一张图：Sheet 被按顶层分支拆分时，每个分支单独输出 `<name> - <分支>.mmd`。
- XMind 8 加密检测改为识别 `manifest.xml` 中的 `encryption-data` 元素，不再因附件路径含 “encryption” 而误判为加密。
- `manifest.json` 的加密检测改为任意层级的 `encryption-data` 键查找：标记嵌在 `file-entries` 之下时也能识别，附件名含 “encryption” 同样不会误判。

#### Added

- 批次级输出路径分配：同一 Sheet 内、同一文件的多 Sheet、以及同批不同目录的源文件，输出重名时统一编号并写入警告（`输出文件名冲突，X 已改用 Y`），不再出现两条路径相同、后写覆盖先写。
- 单文件多产物两阶段写入：先写临时文件，再逐个提交；覆盖前备份原文件，该源文件任一产物提交失败即回滚其已覆盖产物。批次仍逐文件提交，不承诺跨文件事务。
- 启用报告时预留 `conversion-report.json`，JSON IR 等同名产物自动顺延编号，不再相互覆盖；连续重跑保持同一编号产物（内容一致的已有编号文件直接复用，不再新增副本）。
- XMind 8 的 `topic/boundaries`、`topic/summaries` 统计（叶子主题同样计入），与 `topics type="summary"` 去重，避免重复计数；XMind Zen 的 topic 级 `boundaries` 也纳入统计。
- 归档资源预算：压缩包最大 512 MiB、最多 10000 个条目、解压后总计最大 1 GiB、单条目最大 64 MiB；大于 1 MiB 的条目还受 1000 倍压缩比上限约束。
- 回归用例覆盖同名输出、单文件回滚、图结构与关系校验、Mermaid/Obsidian 语法、配置边界、解析告警、DTD、归档预算、扫描、日志与退出码；另含 README 示例、真实 `xmindparser` 适配器和 Windows 文件名预算回归。完整套件为 301 passed / 6 skipped，分支覆盖率 98%（门槛 95%）。
- “真实形态”夹具 `write_realistic_zen_xmind`：`content.json` 与兼容用 `content.xml` 存根共存、theme/style/extensions 噪声、富文本备注、标记与标签、summary/boundary、六层深度的 42 节点树；`test_real_world.py` 据此端到端验证容器优先级、告警、转义、拆图不重不漏、二次运行字节一致与双后端节点数一致。
- 真实样本可选验收 `test_local_samples.py`：设置 `X2O_SAMPLE_DIR` 即对本机真实 `.xmind` 批量转换、拆图覆盖、幂等与后端一致性做验收，未设置时整组 skip，仓库不携带样本与本机路径。
- 补齐规则引擎（节点分类、条件标签、`marker_type_map` 口径）、XMind 8 适配器分支、归档条目校验与预算、应用层失败路径（命名耗尽、无法解码的已有文件、递归过深、非预期异常、报告根目录外产物）、日志与 CLI 的边界用例。
- 配置未知键告警：`[convert]` 等表中的未知键不再静默忽略，启动时经日志提示。
- CI 增加 `optional-backend` 任务（安装 `.[dev,xmindparser]` 跑测试）与 `windows` 任务；lint 覆盖全仓（含 `scripts/`），打包元数据改为 PEP 639。

#### Changed

- 扫描目录时跳过 `._*`、`~$*`、`__MACOSX` 等系统噪声文件，避免生成无意义的失败记录。
- 格式识别只认显式版本字段（`version` / `appVersion` / `creator.version`），metadata 中的文件名不再把 XMind 8 误判成 2026。
- 输入目录不含 `.xmind` 时 CLI 打印错误并返回 `2`，与“参数错误”保持一致。
- 备注转义补齐块级风险：`---` / `===` 行、行首 `|`、`*` 与仅由 `_` 组成的规则行均转义，避免备注被解析成 setext 标题、表格或强调（行内 `_强调_` 不属于块级风险，保持原样）。
- Zen 与 `xmindparser` 适配器对非法的 labels / relationships 容器及缺失端点给出汇总告警，不再静默丢弃异常项。
- 默认规则集按实例深拷贝，避免调用方修改一个 `RuleEngine` / `ConvertOptions` 后污染后续实例。
- 输出文件名同时按 Unicode 码点、UTF-8 字节与 UTF-16 单元预算截断，降低 Windows 路径超限风险。
- `flow` 模式不再把 Relationship 端点合并成条件标签，虚线关系与条件分支可以同时保留。

#### Fixed（Mermaid 与解析细节）

- Mermaid 标签中的反引号转义为 `#96;`；边标签统一写成 `|"..."|`，含 `(`、`{` 时不再 `Parse error`。
- `&` 只在会形成实体时才转义，已转义的 `&amp;` / `&#38;` / `&#x26;` 不再二次转义。
- `auto` 后端不再吞掉完整性/安全错误：损坏、加密、缺少 content、DTD/实体声明直接报错，只有“容器可读但内容无法解释”的 `ParseError` 才尝试 `xmindparser` 回退；DTD 改用独立异常类型，避免第三方解析器绕过限制。
- 按真实 `xmindparser` 的输出修正子节点取值（子主题存放在 `topics` 键下），并在安装了该库时回归验证真实后端的层级结构。
- XMind 8 的 DTD 检测改用 expat `StartDoctypeDeclHandler`，UTF-16 编码的 `<!DOCTYPE ...>` 也能拒绝；CDATA 中的 `<!DOCTYPE` 文本不再误杀。
- manifest / metadata / content 等条目读取统一套用单条目大小与压缩比预算，超大条目提前拒绝。
- 多格式输出失败时结果只报实际落盘的文件（`outputs=[]`），不再列出已回滚的路径；暂存失败也会清理已预占的空目标。
- XMind 8 的 `notes/html` 备注改为走与 Zen 相同的纯文本清洗，不再把 `<p>` 等标签带进 Markdown。
- `xmindparser` 后端改为显式栈遍历，并统计 `boundaries` / `summaries` / `detached`；适配器不再被覆盖率排除。
- 深层嵌套改显式栈：XMind 8 / Zen 解析、归一化、图构建（含子树收集与条件展开）都不再递归，1500 层转换成功；`RecursionError` 仅作为非内置后端/超深 JSON 的兜底可读错误。
- 容器识别改为 `content.json` 优先：新版 XMind（Zen / 2020+）会附带占位 `content.xml` 兼容旧版，此前会被误判成 XMind 8、只导出单节点提示图；现在 JSON 缺失或解析失败时才回退 XML。
- Markdown 标题、ID 映射表单元格、标签 / 标记 / 链接转义 Obsidian 内联语法，并先双写已有反斜杠；文件名改用动态反引号分隔符的代码 span；拆图后重复根节点的全部 Mermaid ID 都写入备注和附加信息。
- 结构校验按边的端点、样式、标签和数量比对，能识别实线/虚线混淆、关系标签变化、重复关系丢失与条件目标减少。
- 重跑幂等：`overwrite=false` 且目标文件内容与本次输出完全一致时跳过写入，不再生成 `name (2).md` 副本（`convert_file` 与 `atomic_write_text` 均生效）。
- `rules.marker_type_map` 的节点类型在加载时校验，拼写错误（如 `descision`）明确报错而不是静默失效。
- 配置中的 `convert` / `rules` / `logging` 必须是表；配置路径必须是可读文件，读取失败转换为明确的输入错误。
- 超限或不安全的 `content.json` 不再被 XML 回退吞掉；只有允许回退的 `ParseError` 才会尝试兼容 XML。
- 仅由零宽字符、BOM 或双向控制符组成的节点标题按空标题处理，不再生成不可见节点。

### Security

- `overwrite=false` 用 `O_EXCL` 预占文件名，缩小“检查后写入”之间的 TOCTOU 窗口。
- 所有后端在解析前检查归档资源预算；显式 `xmindparser` 后端也会预检 content XML 的 DTD/实体声明，不把未校验内容交给第三方解析器。
- 日志、异常 traceback 与 CLI 输出转义换行及 C0/C1 控制字符，避免伪造日志行或终端控制序列。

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
  > 后续变化：门槛已提升到 95%，`xmindparser` 适配器也纳入了覆盖统计（见 `[Unreleased]` 的“第三方补丁复核”与“覆盖率门槛提到 95%”两条）。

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
