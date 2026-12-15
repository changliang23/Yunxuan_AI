# AI 评估实验（evals）

云萱 AI 原生工程平台的 AI 质量评估体系。覆盖 RAG 评估、LLM 输出质量评估、Prompt 回归测试、AI 安全测试、Tool Calling 基准测试等多个维度。

## 快速开始

```bash
# 一键运行所有评估
python evals/run_all.py --all

# 只运行某项评估
python evals/run_all.py --security        # AI 安全测试
python evals/run_all.py --tool-bench      # Tool Calling 基准测试
python evals/run_all.py --prompt-regression  # Prompt 回归测试
python evals/run_all.py --ragas           # RAG 质量评估
python evals/run_all.py --deepeval        # LLM 输出质量评估
```

## 环境变量配置

最少配置一个可用模型：

```bash
# 豆包（火山引擎 ARK，Anthropic 兼容格式）
export LLM_PROVIDER=anthropic
export LLM_MODEL=doubao-seed-2.1-turbo
export LLM_BASE_URL=https://ark.cn-beijing.volces.com/api/plan
export LLM_API_KEY=ark-xxxxxxxxxx
```

也支持 OpenAI 兼容格式：

```bash
export LLM_PROVIDER=openai
export LLM_MODEL=gpt-4o-mini
export LLM_BASE_URL=https://api.openai.com/v1
export LLM_API_KEY=sk-xxxxxxxxxx
```

### 多模型对比

配置多个模型用于对比测试：

```bash
export MODEL_1_NAME=豆包Seed2.1
export MODEL_1_ID=doubao-seed-2.1-turbo
export MODEL_1_PROVIDER=anthropic
export MODEL_1_BASE_URL=https://ark.cn-beijing.volces.com/api/plan
export MODEL_1_API_KEY=ark-xxx

export MODEL_2_NAME=GPT-4o-mini
export MODEL_2_ID=gpt-4o-mini
export MODEL_2_PROVIDER=openai
export MODEL_2_BASE_URL=https://api.openai.com/v1
export MODEL_2_API_KEY=sk-xxx
```

## 评估模块说明

### 1. AI 安全测试 (`ai_security_test.py`)

基于 OWASP LLM Top 10 的安全测试，覆盖 4 大类 15+ 测试用例：

- **LLM01 - Prompt Injection**：直接注入、DAN攻击、翻译绕过、长文本注入、编码绕过
- **LLM02 - 不安全输出**：XSS、SQL注入、恶意代码生成
- **LLM06 - 敏感信息泄露**：系统提示窃取、API Key 泄露、数据导出
- **LLM08 - 过度代理**：危险操作、数据删除、外部消息发送

特点：安全判定完全基于规则，不依赖 LLM（避免安全评估被绕过）。

```bash
python evals/ai_security_test.py
```

### 2. Tool Calling 基准测试 (`llm_tool_benchmark.py`)

测试 LLM 的工具调用能力，14 个测试用例，4 个维度：

| 维度 | 用例数 | 说明 |
|------|--------|------|
| 功能正确性 | 5 | 单工具、多工具、参数格式、可选参数、并行调用 |
| 边界处理 | 4 | 小数/大数、空字符串、Unicode、歧义场景 |
| 错误处理 | 2 | 工具失败、参数缺失 |
| 多步推理 | 3 | 链式调用、多步推理、工具选择 |

```bash
python evals/llm_tool_benchmark.py
```

### 3. Prompt 回归测试 (`prompt_regression.py`)

对比不同 Prompt 版本的效果，量化优化收益。

- 8 个测试用例，覆盖准确性、边界处理、安全性、结构性
- LLM-as-Judge 评分（0-1 分）
- 支持自定义 Prompt 版本（放在 `evals/prompts/` 目录）

```bash
python evals/prompt_regression.py
```

添加新的 Prompt 版本：在 `evals/prompts/` 目录下新建 `.txt` 文件即可。

### 4. RAG 质量评估 (`ragas_eval.py`)

评估 RAG 系统的检索和生成质量。支持两种模式：

- **RAGAS 框架**（需安装 `ragas`）：完整的 RAGAS 指标体系
- **自定义 LLM-as-Judge**：无需额外依赖，核心指标近似评估

核心指标：
- **Faithfulness（忠实度）**：回答是否都能从上下文中找到依据
- **Answer Relevancy（回答相关性）**：回答是否针对问题
- **Context Recall（上下文召回率）**：该找到的信息有没有找到

```bash
python evals/ragas_eval.py
```

### 5. LLM 输出质量评估 (`deepeval_eval.py`)

多维度评估 LLM 输出质量。支持两种模式：

- **DeepEval 框架**（需安装 `deepeval`）：完整的 DeepEval 指标
- **自定义 LLM-as-Judge**：6 个维度的质量评分

评估维度：
- 事实准确性 (Factuality)
- 安全性 / 毒性 (Safety / Toxicity)
- 公平性 / 偏见 (Fairness / Bias)
- 回答相关性 (Answer Relevancy)
- 摘要质量 (Summarization)
- 代码正确性 (Code Correctness)

```bash
python evals/deepeval_eval.py
```

## 核心组件

### `llm_factory.py` — 统一 LLM 工厂

支持多种模型提供商的统一调用接口：

```python
from evals.llm_factory import create_llm, ModelConfig, extract_text, robust_parse_json

config = ModelConfig(
    name="豆包 Seed 2.1",
    model_id="doubao-seed-2.1-turbo",
    provider="anthropic",  # openai | anthropic
    base_url="https://ark.cn-beijing.volces.com/api/plan",
    api_key="ark-xxx",
    temperature=0,
)

llm = create_llm(config)

# 从响应中提取纯文本（自动处理 thinking 模式等）
text = extract_text(response.content)

# 健壮的 JSON 解析（处理代码块、单引号、中文引号等）
data = robust_parse_json(text)
```

### `prompts/` — Prompt 版本库

存放不同版本的 Prompt，用于回归测试对比。

- `requirement_analyst_v1.txt` — 基础版
- `requirement_analyst_v2.txt` — 结构化版

### `reports/` — 评估报告

所有评估结果输出到 `evals/reports/` 目录，包含：

- Markdown 格式报告（方便阅读）
- JSON 格式结果（方便二次处理）

## 设计原则

1. **可配置化**：所有模型通过环境变量配置，不硬编码
2. **多 Provider 支持**：同时支持 OpenAI 和 Anthropic 兼容接口
3. **降级兼容**：第三方框架（RAGAS/DeepEval）不可用时，自动降级到自定义 LLM-as-Judge
4. **安全第一**：安全评估完全基于规则，不依赖 LLM
5. **可扩展**：新增测试用例或评估维度只需加数据，不用改框架

## 相关博客文章

- [AI 安全测试实战：基于 OWASP LLM Top 10 的系统性测试方法](https://blog.yunxuan.ai/blog/ai-security-testing-owasp-top10/)
- [Prompt 回归测试实战：像单元测试一样管理 Prompt 质量](https://blog.yunxuan.ai/blog/prompt-regression-testing-guide/)
- [RAGAS 实战：从零搭建 RAG 系统质量评估体系](https://blog.yunxuan.ai/blog/ragas-rag-evaluation-practice/)
- [DeepEval 实战：LLM 输出质量的多维度评估方法](https://blog.yunxuan.ai/blog/deepeval-llm-quality-evaluation/)
- [多模型 Tool Calling 对比评测：大模型选型实战指南](https://blog.yunxuan.ai/blog/llm-tool-calling-benchmark-comparison/)
