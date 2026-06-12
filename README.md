# Electrical Drawing RAG

面向成套低压电气原理图 PDF、PNG 的受约束信息抽取项目。系统使用：

1. PDF 文本层、页面图像和 PNG 图纸解析；
2. XLSX 构建的结构化知识库；
3. 视觉语言模型进行回路分类和属性抽取；
4. 枚举归一化、缺失值和越界值校验；
5. JSON 格式输出标签、标签值、证据和置信度。

## 架构

```text
PDF / PNG
 ├─ 文本层提取
 └─ 页面高分辨率渲染
          ↓
回路类型候选检索
          ↓
视觉模型回路分类
          ↓
从知识库检索该回路的标签和候选值
          ↓
视觉模型逐标签抽取
          ↓
枚举校验、归一化、置信度与证据输出
```

XLSX 是事实约束源，不需要把标签枚举写死在模型权重中。更新 Excel 后重新执行
`build-kb` 即可。

### Skill 工作流

运行时主流程已拆分为可组合的 Skill：

```text
drawing-parse
  → ocr
  → circuit-type
  → attribute-schema
  → component-match
  → attribute-extract
  → result-validate
  → result-present
```

Skill 实现位于 `src/electrical_rag/skills/`：

- `document.py`：PDF/PNG 解析、页面渲染和可插拔 OCR；
- `reasoning.py`：回路类型判断、属性定义检索、参考图匹配和属性抽取；
- `output.py`：结果校验、归一化和最终结果组装；
- `base.py`：共享上下文、Skill 接口、执行器和执行轨迹。

`RagPipeline` 只负责组织 Skill。可以注入自定义 OCR 或替换整个 Skill 列表：

```python
pipeline = RagPipeline(
    knowledge_base,
    settings,
    ocr_engine=my_ocr_engine,
)
```

每次分析结果包含 `skill_trace`，用于查看各节点是否成功、耗时以及关键执行信息。
这里的 Skill 是项目运行时节点，不是 Codex 的 `SKILL.md` 指令包。

### 可选择的 Skill

前端和 CLI 均支持单独或组合调用公开 Skill：

| Skill ID | 名称 | 说明 |
|---|---|---|
| `circuit-type` | 回路判断 | 判断回路类型、置信度和证据 |
| `component-recognition` | 元器件识别 | 使用知识库参考图执行独立视觉识别 |
| `attribute-extract` | 标签抽取 | 按回路属性定义抽取标签和值 |
| `label-correction` | 标签纠错 | 对标签名称和值执行属性库对齐和归一化 |

系统会自动补齐图纸解析、OCR、属性定义检索和参考图召回等依赖。例如：

```powershell
electrical-rag analyze `
  --input "drawing.png" `
  --knowledge "data\index\knowledge.json" `
  --skills "component-recognition"
```

不指定 `--skills` 时执行完整流程。API 可通过 `GET /api/skills`
查询 Skill 与预设列表，并在 `POST /analyze` 中提交
`selected_skills`。

### 图纸元件图标映射

图纸 `1.png`、`2.png`、`3.png` 与对应物料标签表建立了专属元件映射：

```text
data/index/component-symbol-map.json
data/index/component-symbol-map.csv
data/index/assets/component-symbols/
```

映射包含图纸文件、标签表、代号、元件名称、功能、符号类别、代表图标和可信状态。
当输入文件名与映射中的图纸名一致时，`component-match` Skill 会自动加载该图纸的
代号表，并将其作为多模态模型的约束上下文。详细说明见
`docs/component-symbol-mapping.md`。

### GB/T 4728.7-2022 参考知识

知识库已收录断路器、接触器主触点、熔断器、继电器线圈与触点、
按钮、转换开关、延时触点和热过载保护等9类参考样本。元器件条目
支持 `definition` 和 `standards` 字段，可按标准号、名称、代号或
功能描述检索。

这些图片来自用户提供图纸的裁剪样本，不是标准原版图形；定义为
面向识别任务的功能性归纳。范围及版权说明见
`docs/gb-t-4728.7-2022-symbols.md`。

## 安装

```powershell
cd C:\Users\Lenovo\Documents\Codex\electrical-drawing-rag
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
```

需要 HTTP API 时：

```powershell
pip install -e ".[api]"
```

## 构建知识库

```powershell
electrical-rag build-kb `
  --xlsx "D:\work\中安\其他事项\产品可行性\成套低压二次原理图属性_20160528_v0.1.XLSX" `
  --output "data\index\knowledge.json"
```

生成的知识库包含：

- 原理图回路类型；
- 每种回路对应的属性编码和属性名称；
- 每个属性允许的候选值。

## 配置视觉模型

复制配置模板：

```powershell
Copy-Item .env.example .env
```

编辑项目根目录下的 `.env`：

```dotenv
RAG_LLM_PROVIDER=openai_compatible
RAG_LLM_BASE_URL=https://your-endpoint.example/v1
RAG_LLM_API_KEY=your-secret-key
RAG_LLM_MODEL=your-vision-model
RAG_HTTP_RETRIES=6
RAG_RESPONSE_CACHE_DIR=data/cache/model
```

项目启动时会自动搜索当前目录或上级目录中的 `.env`。系统环境变量优先于 `.env`，
因此仍可用 PowerShell 环境变量临时覆盖配置。`.env` 已加入 `.gitignore`，不要把
真实密钥写入 `.env.example`、README 或提交到版本库。

也可以明确指定配置文件：

```powershell
electrical-rag analyze `
  --env-file "C:\secure\electrical-rag.env" `
  --pdf "D:\drawings\example.pdf" `
  --knowledge "data\index\knowledge.json"
```

项目调用支持图片输入和 JSON 输出的 OpenAI 兼容 `chat/completions` 接口。可接入
支持该协议的云端模型或本地推理服务，模型必须能够处理多张页面图片。

检查实际生效配置：

```powershell
electrical-rag show-config
```

该命令只显示 `api_key_configured: true/false`，不会输出密钥。

当模型服务在建立连接、TLS 握手阶段失败，或返回 `429/5xx` 时，系统会按
`RAG_HTTP_RETRIES` 自动重试。收到响应头后若读取响应失败，系统不会自动重试，
避免同一生成请求可能被重复计费。

成功响应会写入 `RAG_RESPONSE_CACHE_DIR`。例如分类成功、属性抽取失败后，再次运行
同一命令会直接复用分类结果，只重新请求属性抽取。修改模型、Prompt、图纸或参考图
后缓存键会自动变化。

## 分析 PDF 或 PNG

```powershell
electrical-rag analyze `
  --input "D:\drawings\example.pdf" `
  --knowledge "data\index\knowledge.json" `
  --output "data\output\example.json"
```

也可以直接把 XLSX 作为知识源：

```powershell
electrical-rag analyze `
  --input "D:\drawings\example.png" `
  --knowledge "D:\rules\attributes.xlsx"
```

### 离线诊断

没有模型密钥时，可以运行启发式模式，验证图纸、知识库和输出链路：

```powershell
electrical-rag analyze `
  --provider heuristic `
  --no-render `
  --input "D:\drawings\example.pdf" `
  --knowledge "data\index\knowledge.json"
```

启发式模式不是生产识别模型，只用于开发、测试和故障排查。

## HTTP API

```powershell
uvicorn electrical_rag.api:app --host 0.0.0.0 --port 8000
```

请求：

```bash
curl -X POST http://localhost:8000/analyze \
  -F "drawing=@example.png" \
  -F "knowledge_path=/app/data/index/knowledge.json"
```

## Web 推理工作台

安装 Web 依赖：

```powershell
pip install -e ".[api]"
```

启动页面：

```powershell
electrical-rag web
```

默认访问地址：

```text
http://127.0.0.1:8877
```

指定端口：

```powershell
electrical-rag web --port 8899
```

页面支持：

- 拖放或选择 PDF、PNG 图纸；
- 在多模态模型和离线规则之间切换；
- 展示当前模型、知识库和图片样本状态；
- 展示回路类型、标签值、置信度和证据；
- 筛选属性；
- 查看补充识别信息和系统警告；
- 复制或下载完整 JSON。

Web 页面只显示模型名称和密钥是否已配置，不会把 `.env` 中的 API 密钥发送到浏览器。

## 输出约定

```json
{
  "document": "example.pdf",
  "circuit_type": "双电源回路",
  "circuit_confidence": 0.96,
  "attributes": [
    {
      "code": "SXMC-00000267",
      "label": "双电源品牌",
      "value": "ASCO",
      "confidence": 0.99,
      "status": "matched",
      "evidence": [{"page": 1, "text": "ASCO", "region": null}],
      "notes": ""
    }
  ],
  "extracted_facts": {},
  "warnings": [],
  "skill_trace": [
    {
      "name": "drawing-parse",
      "status": "completed",
      "elapsed_ms": 521.34,
      "details": {"pages": 1, "rendered_images": 1}
    }
  ]
}
```

`status` 可能为：

- `matched`：值与知识库枚举一致；
- `normalized`：近似值已归一化为合法枚举；
- `out_of_vocabulary`：图纸值明确，但知识库没有收录；
- `missing`：图纸未提供或无法识别。

## 生产化建议

- 将低于置信度阈值的字段送入人工复核；
- 保存人工修正值、页面和证据区域，形成训练集；
- 对标题栏、BOM、主回路等区域增加切图策略；
- 为关键属性增加确定性电气规则；
- 按项目和图纸模板划分测试集，避免数据泄漏；
- 保存知识库版本、模型版本和 Prompt 版本以支持审计。
