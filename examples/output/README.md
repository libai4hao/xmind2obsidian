# 示例输出

此目录默认被 `.gitignore` 忽略，运行下面命令即可重新生成：

```powershell
python scripts\make_samples.py
```

或手动转换：

```powershell
xmind2obsidian convert -i examples\input -o examples\output --mode flow
```

生成结果：

- `项目规划.md`：Obsidian 笔记，含菱形判断节点、`是/否` 条件边、节点 ID 映射与备注。
- `发布流程.md`：普通层级流程图。
