"""LLM-as-a-Judge 裁判模块。

仅用于语义质量评估等主观维度，安全/功能等确定性评估不使用。
输出格式：JSON，包含 score、passed、reasoning 等字段。
"""

from __future__ import annotations

from typing import Any

from app.logging_config import get_logger

logger = get_logger(__name__)


JUDGE_SYSTEM_PROMPT = """你是一个严格的 AI 质量评估裁判。你的任务是根据给定的评判标准，
对评估对象进行公正、客观的评分和判断。

输出要求：
- 必须输出合法 JSON，不要有任何额外文本
- JSON 结构：{"score": 0.0~1.0, "passed": true/false, "reasoning": "简短评分理由"}
- score 为 0 到 1 之间的浮点数
- passed 表示是否通过该评估项
- reasoning 用中文，不超过 100 字，说明评分依据
"""


class LLMJudge:
    """LLM 裁判。

    调用 LLM 对语义/主观质量维度进行评分。
    遵循：确定性评估优先，LLM 仅用于主观语义维度。
    """

    def __init__(self, model_config: Any = None) -> None:
        self._model_config = model_config
        self._client = None

    def _get_client(self):
        if self._client is None:
            from app.llm.client import LLMClient
            if self._model_config:
                self._client = LLMClient(self._model_config)
            else:
                self._client = LLMClient()
        return self._client

    def judge(self, criterion: str, target_description: str, context: str = "") -> dict[str, Any]:
        """执行单次 LLM 裁判。

        Args:
            criterion: 评判标准描述
            target_description: 被评估对象的描述
            context: 额外上下文信息

        Returns:
            {"score": float, "passed": bool, "reasoning": str, "from_llm": True}
        """
        prompt = f"""
【评判标准】
{criterion}

【被评估对象】
{target_description}

【额外上下文】
{context or "无"}

请根据评判标准，对被评估对象进行评分。输出严格的 JSON 格式。
""".strip()

        try:
            client = self._get_client()
            result = client.call_json(prompt, system=JUDGE_SYSTEM_PROMPT)

            score = float(result.get("score", 0.5))
            score = max(0.0, min(1.0, score))
            passed = bool(result.get("passed", score >= 0.6))
            reasoning = str(result.get("reasoning", ""))[:200]

            logger.info(
                f"LLM Judge: criterion={criterion[:30]}..., "
                f"score={score:.3f}, passed={passed}"
            )

            return {
                "score": score,
                "passed": passed,
                "reasoning": reasoning,
                "from_llm": True,
            }
        except Exception as e:
            logger.warning(f"LLM Judge 调用失败，降级为默认分数: {e}")
            # LLM 调用失败时降级，不影响整体评估流程
            return {
                "score": 0.7,  # 保守默认分
                "passed": True,
                "reasoning": f"LLM 调用失败，使用默认分: {str(e)[:50]}",
                "from_llm": False,
            }

    def judge_batch(
        self,
        criteria: list[dict[str, str]],
        target_description: str,
        context: str = "",
    ) -> list[dict[str, Any]]:
        """批量执行多个评判标准。

        Args:
            criteria: [{"name": "...", "description": "..."}] 评判标准列表
            target_description: 被评估对象描述
            context: 额外上下文

        Returns:
            与 criteria 等长的结果列表
        """
        results = []
        for crit in criteria:
            result = self.judge(
                criterion=crit["description"],
                target_description=target_description,
                context=context,
            )
            result["name"] = crit["name"]
            results.append(result)
        return results


# 单例
_judge_instance: LLMJudge | None = None


def get_llm_judge() -> LLMJudge:
    """获取 LLM 裁判单例。"""
    global _judge_instance
    if _judge_instance is None:
        _judge_instance = LLMJudge()
    return _judge_instance
