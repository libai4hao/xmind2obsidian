# 脱敏后的真实导出样本

这里放两份**真实 XMind Zen 2021 导出**的容器，用来让 CI 也跑一遍“客户端产物”而不是只有合成夹具。

- 只保留 `content.json`（纯文本，diff 可读），`tests/conftest.py` 在测试时把它打包回 `.xmind`。
- 结构与原文件一致：`style` / `extensions` / `structureClass` 噪声块、空 `notes: {}`、`markers`、一个 `summary`、一个 `boundary`、兼容用的 `content.xml` 由打包脚本补。
- 文字全部替换成 `主题 N`，判断节点替换成 `分支问题 N？`（保留结尾问号，才会渲染成菱形）。
- 原文件不入库：`tests/test_local_samples.py` 通过 `X2O_SAMPLE_DIR` 在本机跑真样本，CI 只跑这里的脱敏副本。

| 目录 | 节点 | 特征 |
|---|---|---|
| `zen-33-with-decision/` | 33 | 1 个判断节点、33 个空备注容器、labels / comments 字段 |
| `zen-60-with-marks/` | 59 | 5 个标记、1 个 summary、1 个 boundary、topic 级 `summaries` |

重新生成（需要本机有原始导出）：

```powershell
python scripts/make_ci_samples.py --source <含真实 .xmind 的目录> --out tests/samples --budget 60
```

脚本会保留受保护节点（带标记 / 汇总 / 边界 / 备注的子树），其余按预算裁剪，因此两份样本的节点数会随原始文件变化而浮动。
