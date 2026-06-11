# Electrical Drawing RAG

面向成套低压电气原理图 PDF 的受约束信息抽取项目。系统使用：

1. PDF 文本层和页面图像解析；
2. XLSX 构建的结构化知识库；
3. 视觉语言模型进行回路分类和属性抽取；
4. 枚举归一化、缺失值和越界值校验；
5. JSON 格式输出标签、标签值、证据和置信度。

## 架构

```text
PDF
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

## 分析 PDF

```powershell
electrical-rag analyze `
  --pdf "D:\drawings\example.pdf" `
  --knowledge "data\index\knowledge.json" `
  --output "data\output\example.json"
```

也可以直接把 XLSX 作为知识源：

```powershell
electrical-rag analyze `
  --pdf "D:\drawings\example.pdf" `
  --knowledge "D:\rules\attributes.xlsx"
```

### 离线诊断

没有模型密钥时，可以运行启发式模式，验证 PDF、知识库和输出链路：

```powershell
electrical-rag analyze `
  --provider heuristic `
  --no-render `
  --pdf "D:\drawings\example.pdf" `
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
  -F "pdf=@example.pdf" \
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

- 拖放或选择 PDF 图纸；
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
  "warnings": []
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
