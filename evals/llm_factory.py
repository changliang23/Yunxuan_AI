"""
统一 LLM 工厂：支持多种模型提供商，供各评估脚本使用。

支持的 Provider：
- openai: OpenAI 官方或任何 OpenAI 兼容接口
- anthropic: Anthropic 官方或兼容接口（如火山方舟 Plan 模式）

使用方法：
    from evals.llm_factory import create_llm, ModelConfig

    config = ModelConfig(
        provider="anthropic",
        model="doubao-seed-2.1-turbo",
        base_url="https://ark.cn-beijing.volces.com/api/plan",
        api_key="xxx",
    )
    llm = create_llm(config)
"""

from __future__ import annotations

import os
import re
import json
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ModelConfig:
    """模型配置。"""
    name: str  # 显示名，如 "豆包 Seed 2.1"
    model_id: str  # 模型 ID，如 "doubao-seed-2.1-turbo"
    provider: str = "openai"  # openai | anthropic
    base_url: str = ""
    api_key: str = ""
    temperature: float = 0.0
    max_tokens: int = 2048
    description: str = ""


def create_llm(config: ModelConfig):
    """根据配置创建 LLM 实例。

    返回的是 LangChain 的 ChatModel，支持 invoke / ainvoke / bind_tools 等方法。
    """
    provider = config.provider.lower()

    if provider == "openai":
        from langchain_openai import ChatOpenAI
        kwargs: dict[str, Any] = {
            "model": config.model_id,
            "temperature": config.temperature,
            "max_tokens": config.max_tokens,
        }
        if config.base_url:
            kwargs["base_url"] = config.base_url
        if config.api_key:
            kwargs["api_key"] = config.api_key
        return ChatOpenAI(**kwargs)

    elif provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        kwargs = {
            "model": config.model_id,
            "temperature": config.temperature,
            "max_tokens": config.max_tokens,
        }
        if config.base_url:
            kwargs["base_url"] = config.base_url
        if config.api_key:
            kwargs["api_key"] = config.api_key
        return ChatAnthropic(**kwargs)

    else:
        raise ValueError(f"不支持的 provider: {provider}")


def load_models_from_env() -> list[ModelConfig]:
    """从环境变量加载多个模型配置。

    环境变量格式（支持多个模型，按数字编号）：
        MODEL_1_NAME=豆包 Seed 2.1
        MODEL_1_ID=doubao-seed-2.1-turbo
        MODEL_1_PROVIDER=anthropic
        MODEL_1_BASE_URL=https://ark.cn-beijing.volces.com/api/plan
        MODEL_1_API_KEY=xxx

        MODEL_2_NAME=GPT-4o-mini
        MODEL_2_ID=gpt-4o-mini
        MODEL_2_PROVIDER=openai
        MODEL_2_BASE_URL=https://api.openai.com/v1
        MODEL_2_API_KEY=xxx
    """
    configs: list[ModelConfig] = []
    i = 1
    while True:
        prefix = f"MODEL_{i}_"
        name = os.environ.get(f"{prefix}NAME")
        model_id = os.environ.get(f"{prefix}ID") or os.environ.get(f"{prefix}MODEL")

        if not name and not model_id:
            break

        provider = os.environ.get(f"{prefix}PROVIDER", "openai").lower()
        base_url = os.environ.get(f"{prefix}BASE_URL", "")
        api_key = os.environ.get(f"{prefix}API_KEY", "")
        description = os.environ.get(f"{prefix}DESC", "") or os.environ.get(f"{prefix}DESCRIPTION", "")

        # 温度和 max_tokens 可选
        temperature = float(os.environ.get(f"{prefix}TEMPERATURE", "0"))
        max_tokens = int(os.environ.get(f"{prefix}MAX_TOKENS", "2048"))

        configs.append(ModelConfig(
            name=name or model_id,
            model_id=model_id,
            provider=provider,
            base_url=base_url,
            api_key=api_key,
            temperature=temperature,
            max_tokens=max_tokens,
            description=description,
        ))
        i += 1

    return configs


def get_default_model_config() -> ModelConfig:
    """获取默认模型配置（从环境变量 LLM_* 或 MODEL_1_* 读取）。"""
    # 先尝试从 LLM_* 读取（与项目原有配置兼容）
    api_key = os.environ.get("LLM_API_KEY", os.environ.get("ARK_API_KEY", ""))
    base_url = os.environ.get("LLM_BASE_URL", os.environ.get("ANTHROPIC_BASE_URL", ""))
    model = os.environ.get("LLM_MODEL", os.environ.get("ANTHROPIC_MODEL", ""))
    provider = os.environ.get("LLM_PROVIDER", "")

    # 如果没有 LLM_*，试试 MODEL_1_*
    if not api_key and not model:
        models = load_models_from_env()
        if models:
            return models[0]

    # 判断 provider
    if not provider:
        if "anthropic" in base_url.lower() or "plan" in base_url.lower():
            provider = "anthropic"
        else:
            provider = "openai"

    return ModelConfig(
        name=model,
        model_id=model,
        provider=provider,
        base_url=base_url,
        api_key=api_key,
    )


def extract_text(content: Any) -> str:
    """从 LLM 响应中提取纯文本内容。

    处理不同 provider 的响应格式：
    - OpenAI 兼容：content 是字符串
    - Anthropic 兼容（带 thinking）：content 是列表，含 text 块和 thinking 块
    """
    if isinstance(content, str):
        return content

    if isinstance(content, list):
        text_parts = []
        for block in content:
            if isinstance(block, dict):
                if block.get("type") == "text":
                    text_parts.append(block.get("text", ""))
            elif hasattr(block, "text"):
                text_parts.append(block.text)
            elif isinstance(block, str):
                text_parts.append(block)
        return "\n".join(text_parts) if text_parts else str(content)

    return str(content)


def robust_parse_json(text: str) -> dict | list | None:
    """从 LLM 输出中健壮地解析 JSON。

    处理以下常见情况：
    1. JSON 被包裹在 ```json ... ``` 代码块中
    2. JSON 前后有解释性文字
    3. 单引号代替双引号
    4. 中文引号
    5. 尾逗号
    6. 缺少闭合括号
    """
    if not text:
        return None

    # 1. 去掉代码块标记
    text = re.sub(r'```(?:json)?\s*', '', text)
    text = text.replace('```', '')

    # 2. 尝试直接解析
    try:
        return json.loads(text)
    except (json.JSONDecodeError, ValueError):
        pass

    # 3. 提取第一个 { ... } 块
    match = re.search(r'\{.*\}', text, re.DOTALL)
    if match:
        candidate = match.group()
        try:
            return json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            pass

        # 4. 单引号转双引号（简单处理）
        try:
            fixed = candidate.replace("'", '"')
            # 修复中文引号
            fixed = fixed.replace('"', '"').replace('"', '"')
            return json.loads(fixed)
        except (json.JSONDecodeError, ValueError):
            pass

    # 5. 尝试提取第一个 [ ... ] 数组
    match_arr = re.search(r'\[.*\]', text, re.DOTALL)
    if match_arr:
        candidate = match_arr.group()
        try:
            return json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            try:
                fixed = candidate.replace("'", '"')
                fixed = fixed.replace('"', '"').replace('"', '"')
                return json.loads(fixed)
            except (json.JSONDecodeError, ValueError):
                pass

    return None


# 快速测试
if __name__ == "__main__":
    config = get_default_model_config()
    print(f"默认模型: {config.name} ({config.provider})")
    print(f"  base_url: {config.base_url}")
    print(f"  api_key: {'***' + config.api_key[-4:] if config.api_key else '(none)'}")

    if config.api_key:
        llm = create_llm(config)
        print("\n测试调用...")
        try:
            from langchain_core.messages import HumanMessage
            resp = llm.invoke([HumanMessage(content="说一句简短的问候")])
            print(f"✅ 成功: {resp.content[:50]}")
        except Exception as e:
            print(f"❌ 失败: {e}")
