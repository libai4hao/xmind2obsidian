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
    %% sheet: 项目流程 | nodes: 7 | edges: 7

    N0001["项目规划"]
    N0002["需求分析"]
    N0003{"是否通过审核？"}
    N0004["是"]
    N0005["进入下一阶段"]
    N0006["否"]
    N0007["返回修改"]

    N0001 --> N0002
    N0001 --> N0003
    N0003 --> N0004
    N0003 --> N0006
    N0004 --> N0005
    N0006 --> N0007
    N0002 -.->|"前置"| N0003
```

### 转换信息

- 原始文件：`项目规划.xmind`
- Sheet：`项目流程`（xmind8）
- 节点数量：7
- 关联关系：1
- 转换模式：tree

### 节点 ID 映射

| Mermaid ID | XMind ID | 节点类型 | 文本 |
|---|---|---|---|
| N0001 | root-1 | topic | 项目规划 |
| N0002 | t-1 | step | 需求分析 |
| N0003 | t-2 | decision | 是否通过审核？ |
| N0004 | t-2-1 | step | 是 |
| N0005 | t-2-1-1 | step | 进入下一阶段 |
| N0006 | t-2-2 | step | 否 |
| N0007 | t-2-2-1 | step | 返回修改 |

### 节点备注

- **N0001 · 项目规划**：根节点备注

### 节点附加信息

- **N0001 · 项目规划**：标签：规划；标记：priority-1；链接：<https://example.com/plan>
