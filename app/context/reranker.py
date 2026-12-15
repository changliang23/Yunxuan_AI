"""Reranker（精排）：向量召回 top-N 后，用 cross-encoder 对 query×chunk 重排。

两级检索：
  1. 向量召回（粗排）：Qdrant 返回 top_k * recall_multiplier 候选；
  2. Cross-encoder 精排：逐对打分，取 top_k。

依赖：优先使用 sentence-transformers 的 CrossEncoder（ms-marco-MiniLM 等）；
未安装时回退到词面重叠打分（BM25-lite），保证无重依赖也能跑。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.config import get_settings
from app.logging_config import get_logger

logger = get_logger(__name__)


@dataclass
class RerankResult:
    index: int          # 在候选列表中的原始下标
    score: float


class Reranker:
    """query-document 精排器。"""

    def __init__(self) -> None:
        settings = get_settings()
        cfg = getattr(settings, "context", None)
        self.enabled = bool(getattr(cfg, "rerank_enabled", False)) if cfg else False
        self.model_name = getattr(cfg, "rerank_model", "") if cfg else ""
        self._model = None
        if self.enabled:
            self._try_load_model()

    def _try_load_model(self) -> None:
        try:
            from sentence_transformers import CrossEncoder
            name = self.model_name or "cross-encoder/ms-marco-MiniLM-L-6-v2"
            self._model = CrossEncoder(name)
            logger.info(f"[Reranker] 加载 cross-encoder: {name}")
        except Exception as e:  # noqa: BLE001
            logger.warning(f"[Reranker] cross-encoder 不可用，回退词面打分: {e}")
            self._model = None

    # ---- 打分 ----

    def _lexical_score(self, query: str, doc: str) -> float:
        """无模型时的轻量兜底：query 词在 doc 中的命中率。"""
        q_tokens = set(re.findall(r"\w+", query.lower()))
        d_tokens = set(re.findall(r"\w+", doc.lower()))
        if not q_tokens:
            return 0.0
        return len(q_tokens & d_tokens) / len(q_tokens)

    def score(self, query: str, docs: list[str]) -> list[float]:
        if not docs:
            return []
        if self._model is not None:
            try:
                pairs = [[query, d] for d in docs]
                return [float(s) for s in self._model.predict(pairs)]
            except Exception as e:  # noqa: BLE001
                logger.warning(f"[Reranker] 打分失败，回退词面: {e}")
        return [self._lexical_score(query, d) for d in docs]

    def rerank(self, query: str, chunks: list, top_k: int) -> list:
        """对 chunks（含 .content）精排，返回重排后的 top_k。"""
        if not self.enabled or len(chunks) <= top_k:
            return chunks[:top_k]
        docs = [getattr(c, "content", "") or "" for c in chunks]
        scores = self.score(query, docs)
        order = sorted(range(len(chunks)), key=lambda i: scores[i], reverse=True)
        top = order[:top_k]
        # 把精排分数写回 chunk 的 score（便于观察）
        for rank, i in enumerate(top):
            try:
                chunks[i].score = scores[i]
            except Exception:  # noqa: BLE001
                pass
            chunks[i].rerank_rank = rank + 1  # type: ignore[attr-defined]
        return [chunks[i] for i in top]


# 全局单例
_instance: Reranker | None = None


def get_reranker() -> Reranker:
    global _instance
    if _instance is None:
        _instance = Reranker()
    return _instance
