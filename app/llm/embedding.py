"""Embedding 客户端封装。"""

from __future__ import annotations

import hashlib
import math
import os
from typing import Any

import requests
from langchain_core.embeddings import Embeddings

from app.config import EmbeddingConfig, get_settings
from app.logging_config import get_logger

logger = get_logger(__name__)


class _MockEmbeddings:
    """Mock embedding 实现 — 当无 API key 时使用，基于哈希生成确定性向量。

    用于开发/演示环境，避免向量化阶段完全失败。
    向量维度与配置一致，内容基于文本的 SHA-256 哈希展开。
    """

    def __init__(self, dimension: int = 1536) -> None:
        self._dimension = dimension

    def _text_to_vector(self, text: str) -> list[float]:
        """基于文本哈希生成确定性的单位向量。"""
        h = hashlib.sha256(text.encode("utf-8")).digest()
        # 用哈希值作为种子，生成伪随机向量
        vec = [0.0] * self._dimension
        for i in range(self._dimension):
            # 每次拿 4 字节拼成 uint32，归一化到 [-1, 1]
            start = (i * 4) % len(h)
            end = start + 4
            if end <= len(h):
                chunk = h[start:end]
            else:
                chunk = h[start:] + h[: end - len(h)]
            val = int.from_bytes(chunk, "big", signed=False) / 0xFFFFFFFF * 2 - 1
            vec[i] = val
        # L2 归一化
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._text_to_vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._text_to_vector(text)


class ArkMultimodalEmbeddings(Embeddings):
    """火山方舟多模态 Embedding（doubao-embedding-vision-* 系列）。

    这类模型只暴露 `/embeddings/multimodal` 接口，且入参是
    `input: [{type:"text", text:"..."}]`，返回 `data: {embedding: [...]}`，
    与 OpenAI `/embeddings` 形状不同，所以单独封装。

    通过环境变量 `EMBEDDING_MULTIMODAL=true` 启用。
    """

    def __init__(self, base_url: str, api_key: str, model: str) -> None:
        # base_url 例如 https://ark.cn-beijing.volces.com/api/v3
        self._url = base_url.rstrip("/") + "/embeddings/multimodal"
        self._api_key = api_key
        self._model = model

    def _embed_one(self, text: str) -> list[float]:
        resp = requests.post(
            self._url,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self._model,
                "input": [{"type": "text", "text": text}],
            },
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        # 响应里 data 是单个对象（不是数组）
        embedding = data["data"]["embedding"]
        return embedding

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        # 多模态接口一次只返回一个向量，逐条调用
        return [self._embed_one(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed_one(text)


class EmbeddingClient:
    """统一 Embedding 客户端。

    优先级：
    1. 显式配置的 embedding.base_url + api_key
    2. 复用 llm.base_url + llm.api_key（OpenAI 兼容服务通常同时支持）
    3. Mock fallback（基于哈希的确定性向量，仅用于开发/演示）
    """

    def __init__(self, config: EmbeddingConfig | None = None) -> None:
        settings = get_settings()
        self._config = config or settings.embedding
        self._llm_config = settings.llm
        self._embeddings = None  # 懒加载
        self._is_mock = False

    def _get_embeddings(self):
        """懒加载 Embeddings。"""
        if self._embeddings is None:
            self._embeddings, self._is_mock = self._build(self._config, self._llm_config)
        return self._embeddings

    @staticmethod
    def _build(
        config: EmbeddingConfig,
        llm_config: Any,
    ) -> tuple[Any, bool]:
        """构建 embedding 客户端，返回 (client, is_mock)。"""
        # 0. 火山方舟多模态 embedding（doubao-embedding-vision-* 系列）
        #    这类模型不支持 OpenAI 风格的 /embeddings，需要单独走 /embeddings/multimodal
        if getattr(config, "multimodal", False) and config.api_key and config.base_url:
            logger.info(f"使用火山方舟多模态 Embedding: model={config.model}")
            return ArkMultimodalEmbeddings(
                base_url=config.base_url,
                api_key=config.api_key,
                model=config.model,
            ), False

        # 1. 显式 embedding 配置
        if config.api_key:
            try:
                from langchain_openai import OpenAIEmbeddings

                kwargs: dict[str, Any] = {"model": config.model}
                if config.base_url:
                    kwargs["base_url"] = config.base_url
                kwargs["api_key"] = config.api_key
                return OpenAIEmbeddings(**kwargs), False
            except Exception as e:
                logger.warning(f"初始化 Embedding (显式配置) 失败: {e}，尝试复用 LLM 配置")

        # 2. 复用 LLM 配置（base_url + api_key）
        if llm_config and llm_config.api_key:
            try:
                from langchain_openai import OpenAIEmbeddings

                kwargs: dict[str, Any] = {"model": config.model}
                kwargs["api_key"] = llm_config.api_key
                # 如果 embedding 没配 base_url，用 LLM 的
                kwargs["base_url"] = config.base_url or llm_config.base_url
                return OpenAIEmbeddings(**kwargs), False
            except Exception as e:
                logger.warning(f"初始化 Embedding (复用 LLM 配置) 失败: {e}，使用 Mock")

        # 3. Mock fallback
        logger.warning(
            f"未配置 Embedding API key，使用 Mock embedding (维度={config.dimension})。"
            f" 请在 .env 中设置 EMBEDDING_API_KEY 或 LLM_API_KEY 以启用真实向量化。"
        )
        return _MockEmbeddings(dimension=config.dimension), True

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """批量 embedding 文本列表。"""
        return self._get_embeddings().embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        """embedding 查询文本。"""
        return self._get_embeddings().embed_query(text)

    @property
    def dimension(self) -> int:
        """embedding 维度。"""
        return self._config.dimension

    @property
    def is_mock(self) -> bool:
        """是否使用 mock embedding。"""
        self._get_embeddings()
        return self._is_mock

    @property
    def embeddings(self) -> Any:
        """获取底层 Embeddings 对象（供 Qdrant 等使用）。"""
        return self._get_embeddings()


# 全局单例
_instance: EmbeddingClient | None = None


def get_embedding_client() -> EmbeddingClient:
    """获取全局 Embedding 客户端单例。"""
    global _instance
    if _instance is None:
        _instance = EmbeddingClient()
    return _instance
