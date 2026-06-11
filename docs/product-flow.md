# 电气图纸多模态 RAG 产品流程

```mermaid
flowchart LR
  subgraph KB["知识库建设"]
    X["属性定义 XLSX"] -->|"解析标签与枚举值"| K["结构化知识库<br/>knowledge.json"]
    I["元器件 / 图形样本图片"] -->|"文件名或人工标注"| M["图片标签与视觉指纹"]
    M --> K
  end

  subgraph UI["推理工作台"]
    U["用户上传 PDF 图纸"] --> S["选择多模态模型<br/>或离线规则"]
    S --> B["点击开始推理"]
  end

  subgraph PIPE["推理流水线"]
    B --> P["PDF 解析"]
    P --> T["提取文本层"]
    P --> R["页面渲染为图片"]
    T --> C["检索候选回路类型"]
    K --> C
    C --> D{"运行模式"}

    D -->|"离线规则"| H["关键词分类<br/>规则属性抽取"]
    D -->|"多模态模型"| V["视觉模型<br/>回路分类"]

    R --> V
    V --> Q["检索并补齐<br/>知识库参考图片"]
    K --> Q
    Q --> E["属性与图形标识抽取"]
    R --> E
    T --> E

    E --> Z{"强制重新调用模型？"}
    Z -->|"是"| A["调用模型 API"]
    Z -->|"否"| Cache{"模型缓存命中？"}
    Cache -->|"命中"| O["获得模型结果"]
    Cache -->|"未命中"| A
    A --> O
    H --> O
  end

  subgraph OUT["结果处理与展示"]
    O --> VLD["属性枚举校验<br/>归一化与告警"]
    VLD --> J["生成结构化 JSON"]
    J --> F["回路类型、标签值<br/>置信度与证据"]
    J --> G["识别到的元器件<br/>与图形标识"]
    J --> L["模型调用次数<br/>缓存状态与告警"]
    F --> XPT["复制 / 下载结果"]
    G --> XPT
    L --> XPT
  end

  style KB fill:#eef7f3,stroke:#147d64,color:#172033
  style UI fill:#f0f7fc,stroke:#1769aa,color:#172033
  style PIPE fill:#f6f8fb,stroke:#667085,color:#172033
  style OUT fill:#fff8ed,stroke:#a35d08,color:#172033
```

