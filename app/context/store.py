"""Context Store - 基于 Qdrant 的统一向量存储。"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.exceptions import RAGError
from app.llm.embedding import EmbeddingClient, get_embedding_client
from app.logging_config import get_logger

logger = get_logger(__name__)

from .models import Chunk, ChunkACL, ChunkMetadata, DocumentSource, RetrievalResult


class ContextStore:
    """统一 Context Store（RAG 存储）。

    封装 Qdrant 向量数据库，支持：
    - 本地模式（local 模式，无需服务器）
    - 远程模式（remote 模式，连接 Qdrant 服务器）
    - 标准元数据字段 + ACL 过滤
    """

    def __init__(
        self,
        config: Any = None,
        embedding: EmbeddingClient | None = None,
        collection_name: str = "",
    ) -> None:
        settings = get_settings()
        # 优先用 vector_store.qdrant 配置；传入 config 时兼容旧的 QdrantConfig
        self._config = config or settings.vector_store.qdrant
        self._embedding = embedding or get_embedding_client()
        self._client = None
        self._collection_name = collection_name or self._config.collection or settings.vector_store.default_collection
        self._default_top_k = settings.context.default_top_k
        self._default_score_threshold = settings.context.default_score_threshold
        self._initialized = False

    # ---- 初始化 ----

    def _ensure_client(self) -> Any:
        """懒加载 Qdrant 客户端。"""
        if self._client is not None:
            return self._client

        try:
            from qdrant_client import QdrantClient, models
        except ImportError as e:
            raise RAGError("qdrant-client 未安装，请安装 qdrant-client") from e

        if self._config.mode == "local":
            path = Path(self._config.path).resolve()
            path.parent.mkdir(parents=True, exist_ok=True)
            self._client = QdrantClient(path=str(path))
        else:
            kwargs: dict[str, Any] = {"url": self._config.url}
            if self._config.api_key:
                kwargs["api_key"] = self._config.api_key
            self._client = QdrantClient(**kwargs)

        self._ensure_collection()
        return self._client

    def _ensure_collection(self) -> None:
        """确保集合存在，且维度与 embedding 配置一致。

        如果 collection 已存在但维度不匹配：
        - 本地模式：自动删除重建（本地数据可重建）
        - 远程模式：抛出清晰的错误提示
        """
        from qdrant_client import models

        client = self._client
        collections = client.get_collections().collections
        names = [c.name for c in collections]

        expected_dim = self._embedding.dimension
        expected_distance = (
            models.Distance.COSINE
            if self._config.distance == "cosine"
            else models.Distance.DOT
        )

        if self._collection_name not in names:
            # 不存在则创建
            client.create_collection(
                collection_name=self._collection_name,
                vectors_config=models.VectorParams(
                    size=expected_dim,
                    distance=expected_distance,
                ),
            )
            logger.info(
                f"Qdrant collection '{self._collection_name}' 已创建 "
                f"(维度={expected_dim}, 距离={self._config.distance})"
            )
        else:
            # 已存在则校验维度
            try:
                collection_info = client.get_collection(self._collection_name)
                # Qdrant 不同版本 API 略有差异，兼容处理
                vectors_config = getattr(collection_info, "config", None)
                if vectors_config is None:
                    vectors_config = getattr(collection_info, "params", None)
                if vectors_config:
                    actual_dim = getattr(
                        getattr(vectors_config, "vectors", None), "size", None
                    )
                    if actual_dim is None:
                        # 尝试从 dict 结构读取
                        if isinstance(vectors_config, dict):
                            actual_dim = vectors_config.get("vectors", {}).get("size")
                        elif hasattr(vectors_config, "__getitem__"):
                            try:
                                actual_dim = vectors_config["vectors"]["size"]
                            except (KeyError, TypeError):
                                pass

                    if actual_dim is not None and actual_dim != expected_dim:
                        logger.warning(
                            f"Qdrant collection '{self._collection_name}' 维度不匹配: "
                            f"实际 {actual_dim} 维, 预期 {expected_dim} 维 (embedding.dimension)"
                        )
                        if self._config.mode == "local":
                            # 本地模式：自动删除重建
                            logger.warning(
                                f"本地模式，自动删除并重建 collection '{self._collection_name}'"
                            )
                            client.delete_collection(self._collection_name)
                            client.create_collection(
                                collection_name=self._collection_name,
                                vectors_config=models.VectorParams(
                                    size=expected_dim,
                                    distance=expected_distance,
                                ),
                            )
                            logger.info(
                                f"Qdrant collection '{self._collection_name}' 已重建 "
                                f"(维度={expected_dim})"
                            )
                        else:
                            raise RAGError(
                                f"Qdrant collection '{self._collection_name}' 维度不匹配: "
                                f"collection 是 {actual_dim} 维，"
                                f"但 embedding.dimension={expected_dim}。"
                                f"请修改配置中的 embedding.dimension 或删除重建 collection。"
                            )
            except RAGError:
                raise
            except Exception as e:
                # 维度校验失败不阻塞基本功能，打个 warning
                logger.warning(f"校验 Qdrant collection 维度时出错: {e}")

    def _ensure_init(self) -> None:
        if not self._initialized:
            self._ensure_client()
            self._initialized = True

    # ---- 写入 ----

    def add_chunks(self, chunks: list[Chunk]) -> int:
        """批量添加 Chunks。"""
        self._ensure_init()
        from qdrant_client import models

        if not chunks:
            return 0

        texts = [c.content for c in chunks]
        vectors = self._embedding.embed_texts(texts)

        points = []
        for i, chunk in enumerate(chunks):
            cid = chunk.chunk_id or str(uuid.uuid4())
            payload = self._chunk_to_payload(chunk)
            points.append(
                models.PointStruct(id=cid, vector=vectors[i], payload=payload)
            )

        self._client.upsert(
            collection_name=self._collection_name,
            points=points,
        )
        return len(points)

    def add_texts(
        self,
        texts: list[str],
        metadatas: list[ChunkMetadata] | None = None,
        source: DocumentSource = DocumentSource.UNKNOWN,
    ) -> int:
        """简单添加文本列表。"""
        chunks = []
        for i, text in enumerate(texts):
            meta = metadatas[i] if metadatas else ChunkMetadata(source=source)
            chunks.append(Chunk(content=text, metadata=meta))
        return self.add_chunks(chunks)

    # ---- 检索 ----

    def search(
        self,
        query: str,
        *,
        top_k: int = 0,
        score_threshold: float = 0.0,
        filters: dict[str, Any] | None = None,
        user_roles: list[str] | None = None,
        user_id: str | None = None,
    ) -> RetrievalResult:
        """语义检索。

        Args:
            query: 查询文本
            top_k: 返回数量
            score_threshold: 最小相似度阈值
            filters: 额外过滤条件（键值对）
            user_roles: 用户角色（用于 ACL 过滤）
            user_id: 用户 ID（用于 ACL 过滤）
        """
        self._ensure_init()
        from qdrant_client import models

        # 使用配置默认值
        if top_k <= 0:
            top_k = self._default_top_k
        if score_threshold <= 0:
            score_threshold = self._default_score_threshold

        # Reranker 开启时，向量层多召回一批候选，精排后再截 top_k
        recall_k = top_k
        _reranker = None
        try:
            from app.context.reranker import get_reranker
            _reranker = get_reranker()
            if _reranker.enabled:
                mult = get_settings().context.rerank_recall_multiplier
                recall_k = top_k * max(1, mult)
        except Exception:
            _reranker = None

        start = time.time()
        query_vector = self._embedding.embed_query(query)

        # 构建过滤条件
        qdrant_filters = []
        if filters:
            for key, value in filters.items():
                if isinstance(value, list):
                    qdrant_filters.append(
                        models.FieldCondition(key=f"metadata.{key}", match=models.MatchAny(any=value))
                    )
                else:
                    qdrant_filters.append(
                        models.FieldCondition(key=f"metadata.{key}", match=models.MatchValue(value=value))
                    )

        # ACL 过滤（简化：用户角色在 read_roles 中）
        if user_roles:
            qdrant_filters.append(
                models.FieldCondition(
                    key="acl.read_roles", match=models.MatchAny(any=user_roles)
                )
            )

        search_filter = models.Filter(must=qdrant_filters) if qdrant_filters else None

        # qdrant-client 新版用 query_points，旧版用 search，做兼容
        if hasattr(self._client, 'query_points'):
            results = self._client.query_points(
                collection_name=self._collection_name,
                query=query_vector,
                limit=recall_k,
                score_threshold=score_threshold,
                query_filter=search_filter,
            ).points
        else:
            results = self._client.search(
                collection_name=self._collection_name,
                query_vector=query_vector,
                limit=recall_k,
                score_threshold=score_threshold,
                query_filter=search_filter,
            )

        chunks = []
        for point in results:
            # 兼容不同返回结构
            point_id = getattr(point, 'id', None)
            payload = getattr(point, 'payload', None)
            score = getattr(point, 'score', None) or 0.0
            chunk = self._payload_to_chunk(point_id, payload, score)
            chunks.append(chunk)

        # Reranker 精排：从 recall_k 候选中挑 top_k
        if _reranker is not None and _reranker.enabled:
            chunks = _reranker.rerank(query, chunks, top_k)

        elapsed = (time.time() - start) * 1000
        return RetrievalResult(
            query=query,
            chunks=chunks,
            total_count=len(chunks),
            search_time_ms=round(elapsed, 2),
        )

    # ---- 工具方法 ----

    def delete_by_document_id(self, document_id: str) -> int:
        """按文档 ID 删除所有 chunks。"""
        self._ensure_init()
        from qdrant_client import models

        self._client.delete(
            collection_name=self._collection_name,
            points_selector=models.FilterSelector(
                filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="metadata.document_id",
                            match=models.MatchValue(value=document_id),
                        )
                    ]
                )
            ),
        )
        return 1

    def count(self) -> int:
        """统计 chunks 总数。"""
        self._ensure_init()
        result = self._client.count(collection_name=self._collection_name)
        return result.count

    def health_check(self) -> dict[str, Any]:
        """健康检查 — 检查 Qdrant 是否可连接。"""
        try:
            self._ensure_client()
            # Qdrant client 的 health check
            if hasattr(self._client, 'health'):
                result = self._client.health()
                return {
                    "connected": True,
                    "mode": self._config.mode,
                    "version": getattr(result, 'version', 'unknown') if result else 'unknown',
                }
            # local 模式没有 health endpoint，直接尝试 count 来验证
            self._ensure_collection()
            return {
                "connected": True,
                "mode": self._config.mode,
                "version": "local-mode",
            }
        except Exception as e:
            return {
                "connected": False,
                "mode": self._config.mode,
                "error": str(e),
            }

    def collection_info(self) -> dict[str, Any]:
        """获取集合详细信息。"""
        self._ensure_init()

        info = self._client.get_collection(collection_name=self._collection_name)

        # 解析向量配置 — 兼容 local 和 remote 模式
        size = 0
        distance = 'cosine'

        # 尝试多种方式获取 vectors 配置
        config_obj = getattr(info, 'config', None)
        if config_obj is not None:
            # config.params.vectors 可能是 VectorParams 或 DictConfig
            params = getattr(config_obj, 'params', None)
            if params is not None:
                vectors = getattr(params, 'vectors', None)
                if vectors is not None:
                    # 可能是单个 VectorParams 对象
                    if hasattr(vectors, 'size'):
                        size = vectors.size
                        distance = str(getattr(vectors, 'distance', 'cosine')).split('.')[-1]
                    # 也可能是 dict（命名向量）
                    elif isinstance(vectors, dict) and vectors:
                        first_vec = list(vectors.values())[0]
                        if hasattr(first_vec, 'size'):
                            size = first_vec.size
                            distance = str(getattr(first_vec, 'distance', 'cosine')).split('.')[-1]

        # 如果没解析到，用配置的维度兜底
        if size == 0:
            from app.config import get_settings
            settings = get_settings()
            size = settings.embedding.dimension

        points_count = getattr(info, 'points_count', 0)
        if points_count == 0:
            # 用 count API 再确认
            try:
                points_count = self.count()
            except Exception:
                pass

        status_val = getattr(info, 'status', None)
        status_str = str(status_val).split('.')[-1].lower() if status_val else 'active'

        return {
            "name": self._collection_name,
            "vectors_count": points_count,
            "dimension": size,
            "distance": distance,
            "status": status_str,
            "mode": self._config.mode,
            "path": getattr(self._config, 'path', ''),
            "url": getattr(self._config, 'url', ''),
        }

    def group_by_source(self) -> list[dict[str, Any]]:
        """按来源分组统计向量数量。"""
        self._ensure_init()
        from qdrant_client import models

        sources = [e.value for e in DocumentSource]
        results = []
        for src in sources:
            try:
                count_result = self._client.count(
                    collection_name=self._collection_name,
                    count_filter=models.Filter(
                        must=[
                            models.FieldCondition(
                                key="metadata.source",
                                match=models.MatchValue(value=src),
                            )
                        ]
                    ),
                )
                count = count_result.count
            except Exception:
                count = 0
            if count > 0:
                results.append({"source": src, "count": count})
        return sorted(results, key=lambda x: x["count"], reverse=True)

    def list_documents(self, limit: int = 50) -> list[dict[str, Any]]:
        """列出集合中的文档（按 document_id 聚合）。"""
        self._ensure_init()
        from qdrant_client import models

        # scroll 所有点，按 document_id 聚合
        all_points = []
        next_offset = None
        while True:
            points, next_offset = self._client.scroll(
                collection_name=self._collection_name,
                limit=100,
                offset=next_offset,
                with_payload=True,
                with_vectors=False,
            )
            all_points.extend(points)
            if not next_offset or len(all_points) >= limit * 20:
                break

        # 按 document_id 聚合
        docs: dict[str, dict[str, Any]] = {}
        for p in all_points:
            payload = p.payload or {}
            meta = payload.get("metadata", {}) if isinstance(payload, dict) else {}
            doc_id = meta.get("document_id", p.id)
            if doc_id not in docs:
                docs[doc_id] = {
                    "document_id": doc_id,
                    "title": meta.get("title", "未命名文档"),
                    "source": meta.get("source", "unknown"),
                    "chunks": 0,
                    "first_seen": meta.get("created_at", ""),
                }
            docs[doc_id]["chunks"] += 1

        return list(docs.values())[:limit]

    @property
    def collection_name(self) -> str:
        """当前集合名称。"""
        return self._collection_name

    @property
    def dashboard_url(self) -> str:
        """Qdrant Dashboard URL（远程模式）。"""
        url = getattr(self._config, 'url', '')
        if not url and self._config.mode == 'remote':
            return "http://localhost:6333/dashboard"
        if url:
            # 从 url 中提取 host:port
            import re
            m = re.match(r'https?://([^/]+)', url)
            if m:
                return f"http://{m.group(1)}/dashboard"
        return "http://localhost:6333/dashboard"

    def clear(self) -> None:
        """清空集合（测试用）。"""
        self._ensure_init()
        from qdrant_client import models

        self._client.delete(
            collection_name=self._collection_name,
            points_selector=models.FilterSelector(filter=models.Filter()),
        )

    # ---- payload <-> chunk 转换 ----

    @staticmethod
    def _chunk_to_payload(chunk: Chunk) -> dict[str, Any]:
        meta = chunk.metadata.model_dump()
        # datetime 转字符串
        for k in ("created_at", "updated_at"):
            if meta.get(k):
                meta[k] = str(meta[k])
        return {
            "content": chunk.content,
            "metadata": meta,
            "acl": chunk.acl.model_dump(),
        }

    @staticmethod
    def _payload_to_chunk(
        chunk_id: str, payload: dict[str, Any] | None, score: float
    ) -> Chunk:
        payload = payload or {}
        meta_dict = payload.get("metadata", {})
        acl_dict = payload.get("acl", {})
        return Chunk(
            chunk_id=str(chunk_id),
            content=payload.get("content", ""),
            metadata=ChunkMetadata(**meta_dict),
            acl=ChunkACL(**acl_dict),
            score=score,
        )


# 全局单例
_instance: ContextStore | None = None


def get_context_store() -> ContextStore:
    """获取全局 ContextStore 单例。"""
    global _instance
    if _instance is None:
        _instance = ContextStore()
    return _instance
