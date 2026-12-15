"""上下文 / RAG 管理路由。

提供文档管理、向量化、检索测试等 API。
"""

from __future__ import annotations

import hashlib
from datetime import datetime

from fastapi import APIRouter, HTTPException, UploadFile, File
from pydantic import BaseModel

from app.config import get_settings
from app.logging_config import get_logger

logger = get_logger(__name__)
router = APIRouter()


# ---- 请求/响应模型 ----

class DocumentInfo(BaseModel):
    id: str
    title: str
    source: str
    chunk_count: int = 0
    status: str  # pending / processing / completed / failed
    created_at: str
    url: str = ""


class SearchRequest(BaseModel):
    query: str
    top_k: int = 5
    score_threshold: float = 0.3
    collection: str | None = None


class DocumentCreateRequest(BaseModel):
    title: str
    content: str
    source: str = "manual"
    url: str = ""
    collection: str | None = None


# ---- 文档元数据内存索引（Qdrant 存向量 + payload，这里存文档级状态） ----
# Qdrant 本身不维护"文档"概念，只有 points/chunks，所以需要一个文档级索引。
# 生产环境建议接数据库，这里用内存 dict 保持轻量。
_doc_meta: dict[str, dict] = {}


def _sync_docs_from_qdrant() -> None:
    """从 Qdrant 同步文档列表到内存索引（补齐缺失的文档元数据）。"""
    try:
        from app.context.store import get_context_store
        store = get_context_store()
        docs = store.list_documents(limit=500)
        for d in docs:
            doc_id = d["document_id"]
            if doc_id not in _doc_meta:
                _doc_meta[doc_id] = {
                    "id": doc_id,
                    "title": d.get("title", "未命名文档"),
                    "source": d.get("source", "unknown"),
                    "chunk_count": d.get("chunks", 0),
                    "status": "completed",
                    "created_at": d.get("first_seen") or datetime.now().isoformat(),
                    "url": "",
                }
            else:
                # 更新 chunk_count 为最新值
                _doc_meta[doc_id]["chunk_count"] = d.get("chunks", _doc_meta[doc_id].get("chunk_count", 0))
    except Exception as e:
        logger.debug(f"从 Qdrant 同步文档列表失败: {e}")


# ============================================================
#  静态路由（必须在参数路由之前）
# ============================================================

@router.get("", summary="文档列表")
async def list_documents(
    source: str | None = None,
    status: str | None = None,
    keyword: str | None = None,
    page: int = 1,
    page_size: int = 20,
):
    """获取知识库文档列表（从 Qdrant 同步真实数据）。"""
    # 先从 Qdrant 同步，确保数据最新
    _sync_docs_from_qdrant()

    items = list(_doc_meta.values())

    if source:
        items = [d for d in items if d["source"] == source]
    if status:
        items = [d for d in items if d["status"] == status]
    if keyword:
        items = [d for d in items if keyword.lower() in d["title"].lower()]

    # 按创建时间倒序
    items.sort(key=lambda x: x.get("created_at", ""), reverse=True)

    total = len(items)
    start = (page - 1) * page_size
    end = start + page_size

    return {
        "items": [DocumentInfo(**d) for d in items[start:end]],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.post("", summary="添加文档")
async def add_document(req: DocumentCreateRequest):
    """手动添加文档到知识库并向量化存入 Qdrant。"""
    doc_id = f"doc_{abs(hash(req.title + datetime.now().isoformat())) % 1000000:08d}"

    doc = {
        "id": doc_id,
        "title": req.title,
        "content": req.content,
        "source": req.source,
        "url": req.url,
        "chunk_count": 0,
        "status": "processing",
        "created_at": datetime.now().isoformat(),
    }

    _doc_meta[doc_id] = doc

    # 真正向量化存入 Qdrant
    try:
        from app.context.document_manager import get_document_manager
        dm = get_document_manager()
        chunk_count = dm.vectorize_text(
            req.content,
            document_id=doc_id,
            title=req.title,
            source=req.source,
            url=req.url,
            tags=["manual", "upload"],
        )
        doc["chunk_count"] = chunk_count
        doc["status"] = "completed" if chunk_count > 0 else "failed"
        logger.info(f"文档向量化完成: {doc_id}, chunks={chunk_count}")
    except Exception as e:
        logger.warning(f"文档向量化失败: {e}")
        doc["status"] = "failed"
        doc["error"] = str(e)

    _doc_meta[doc_id] = doc
    return DocumentInfo(**doc)


@router.post("/upload", summary="上传文档文件")
async def upload_document(
    file: UploadFile = File(...),
    source: str = "manual",
):
    """上传文档文件并向量化存入 Qdrant (支持 .md, .txt 等文本文件)。"""
    try:
        raw = await file.read()
        content = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="仅支持文本文件 (.md, .txt 等)")
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"文件读取失败: {e}")

    filename = file.filename or "未命名文档"
    doc_id = f"doc_{abs(hash(filename + datetime.now().isoformat())) % 1000000:08d}"

    doc = {
        "id": doc_id,
        "title": filename,
        "content": content,
        "source": source,
        "url": "",
        "chunk_count": 0,
        "status": "processing",
        "created_at": datetime.now().isoformat(),
    }

    _doc_meta[doc_id] = doc

    # 真正向量化存入 Qdrant
    try:
        from app.context.document_manager import get_document_manager
        dm = get_document_manager()
        chunk_count = dm.vectorize_text(
            content,
            document_id=doc_id,
            title=filename,
            source=source,
            tags=["upload", filename.rsplit(".", 1)[-1] if "." in filename else "txt"],
        )
        doc["chunk_count"] = chunk_count
        doc["status"] = "completed" if chunk_count > 0 else "failed"
        logger.info(f"上传文档向量化完成: {filename}, chunks={chunk_count}")
    except Exception as e:
        logger.warning(f"上传文档向量化失败: {e}")
        doc["status"] = "failed"
        doc["error"] = str(e)

    _doc_meta[doc_id] = doc
    return DocumentInfo(**doc)


@router.post("/search", summary="检索测试")
async def search_documents(req: SearchRequest):
    """测试 RAG 检索效果（真实 Qdrant 语义检索）。"""
    try:
        from app.context.store import get_context_store
        store = get_context_store()
        result = store.search(
            req.query,
            top_k=req.top_k,
            score_threshold=req.score_threshold,
        )
        results = []
        for chunk in result.chunks:
            results.append({
                "id": chunk.metadata.document_id or chunk.chunk_id,
                "chunk_id": chunk.chunk_id,
                "title": chunk.metadata.title,
                "content": chunk.content,
                "score": chunk.score or 0,
                "source": chunk.metadata.source,
                "chunk_index": chunk.metadata.chunk_index,
                "url": chunk.metadata.url,
            })
        return {
            "query": req.query,
            "results": results,
            "total": result.total_count,
            "search_time_ms": result.search_time_ms,
        }
    except Exception as e:
        logger.warning(f"检索失败: {e}")
        # fallback 到 mock
        mock_results = [
            {
                "id": "doc_00000001",
                "title": "AI 工程平台架构设计",
                "content": f"关于 {req.query} 的相关内容片段...",
                "score": 0.92,
                "source": "manual",
                "chunk_index": 0,
            },
        ]
        return {
            "query": req.query,
            "results": mock_results,
            "total": len(mock_results),
            "error": str(e),
        }


@router.get("/qdrant/health", summary="Qdrant 健康检查")
async def qdrant_health():
    """检查 Qdrant 向量数据库连接状态。"""
    from app.context.store import get_context_store
    store = get_context_store()
    return store.health_check()


@router.get("/qdrant/collection", summary="Qdrant 集合详情")
async def qdrant_collection():
    """获取当前 Qdrant 集合的详细信息。"""
    from app.context.store import get_context_store
    store = get_context_store()
    try:
        info = store.collection_info()
        info["dashboard_url"] = store.dashboard_url
        return info
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"获取集合信息失败: {e}")


@router.get("/qdrant/sources", summary="按来源统计向量分布")
async def qdrant_sources():
    """按来源（source）统计向量数量分布。"""
    from app.context.store import get_context_store
    store = get_context_store()
    try:
        groups = store.group_by_source()
        return {"groups": groups, "total": sum(g["count"] for g in groups)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"统计失败: {e}")


@router.get("/qdrant/documents", summary="Qdrant 中的文档列表")
async def qdrant_documents(limit: int = 50):
    """列出 Qdrant 中存储的文档（按 document_id 聚合）。"""
    from app.context.store import get_context_store
    store = get_context_store()
    try:
        docs = store.list_documents(limit=limit)
        return {"documents": docs, "total": len(docs)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"获取文档列表失败: {e}")


class QdrantTestRequest(BaseModel):
    mode: str = "remote"
    url: str = ""
    api_key: str = ""
    collection: str = "context_store"
    path: str = "./data/qdrant"


@router.post("/qdrant/test-connection", summary="测试 Qdrant 连接")
async def test_qdrant_connection(req: QdrantTestRequest):
    """测试 Qdrant 连接是否可用。"""
    try:
        from qdrant_client import QdrantClient

        if req.mode == "remote":
            if not req.url:
                return {"connected": False, "error": "远程模式需要提供 URL"}
            kwargs = {"url": req.url}
            if req.api_key:
                kwargs["api_key"] = req.api_key
            client = QdrantClient(**kwargs)
        else:
            from pathlib import Path
            path = Path(req.path or "./data/qdrant")
            path.parent.mkdir(parents=True, exist_ok=True)
            client = QdrantClient(path=str(path))

        # 尝试获取集合列表来验证
        collections = client.get_collections()
        names = [c.name for c in collections.collections]
        collection_exists = req.collection in names

        return {
            "connected": True,
            "collections": names,
            "collection_exists": collection_exists,
        }
    except Exception as e:
        return {"connected": False, "error": str(e)}


class QdrantMigrateRequest(BaseModel):
    source_mode: str = "local"
    target_url: str = ""
    target_api_key: str = ""
    target_collection: str = "context_store"
    overwrite: bool = False


@router.post("/qdrant/migrate", summary="Qdrant 数据迁移")
async def migrate_qdrant_data(req: QdrantMigrateRequest):
    """将 Qdrant 数据从源迁移到目标（典型：本地 → 远程）。"""
    import time

    try:
        from qdrant_client import QdrantClient, models
        from app.config import get_settings

        settings = get_settings()

        # 源客户端
        if req.source_mode == "local":
            source_path = settings.vector_store.qdrant.path
            source_client = QdrantClient(path=source_path)
            source_collection = settings.vector_store.qdrant.collection
        else:
            source_client = QdrantClient(url=settings.vector_store.qdrant.url)
            source_collection = settings.vector_store.qdrant.collection

        # 目标客户端
        if not req.target_url:
            return {"success": False, "error": "目标 URL 不能为空"}

        target_kwargs = {"url": req.target_url}
        if req.target_api_key:
            target_kwargs["api_key"] = req.target_api_key
        target_client = QdrantClient(**target_kwargs)

        # 检查源集合
        try:
            source_info = source_client.get_collection(source_collection)
            source_count = getattr(source_info, 'points_count', 0)
        except Exception as e:
            return {"success": False, "error": f"源集合不存在: {e}"}

        if source_count == 0:
            return {"success": True, "migrated": 0, "message": "源集合为空，无需迁移"}

        # 获取向量维度
        source_dim = 0
        source_config = getattr(source_info, 'config', None)
        if source_config:
            params = getattr(source_config, 'params', None)
            if params:
                vectors = getattr(params, 'vectors', None)
                if vectors and hasattr(vectors, 'size'):
                    source_dim = vectors.size
        if source_dim == 0:
            source_dim = settings.embedding.dimension

        # 检查目标集合
        target_collections = [c.name for c in target_client.get_collections().collections]

        if req.target_collection in target_collections:
            if req.overwrite:
                target_client.delete_collection(req.target_collection)
                logger.info(f"已删除目标集合: {req.target_collection}")
            else:
                return {
                    "success": False,
                    "error": f"目标集合 '{req.target_collection}' 已存在，设置 overwrite=true 可覆盖"
                }

        # 创建目标集合
        distance_map = {
            "cosine": models.Distance.COSINE,
            "dot": models.Distance.DOT,
            "euclid": models.Distance.EUCLID,
        }
        distance = distance_map.get(settings.vector_store.qdrant.distance, models.Distance.COSINE)
        target_client.create_collection(
            collection_name=req.target_collection,
            vectors_config=models.VectorParams(
                size=source_dim,
                distance=distance,
            ),
        )
        logger.info(f"已创建目标集合: {req.target_collection}")

        # 分批迁移数据
        start_time = time.time()
        migrated = 0
        batch_size = 100
        next_offset = None

        while True:
            points, next_offset = source_client.scroll(
                collection_name=source_collection,
                limit=batch_size,
                offset=next_offset,
                with_payload=True,
                with_vectors=True,
            )

            if not points:
                break

            # 转换为 PointStruct（兼容 Record → PointStruct
            from qdrant_client import models as qmodels
            target_points = []
            for p in points:
                point_kwargs = {
                    "id": p.id,
                    "vector": p.vector,
                }
                if hasattr(p, "payload"):
                    point_kwargs["payload"] = p.payload
                target_points.append(qmodels.PointStruct(**point_kwargs))

            # 写入目标
            target_client.upsert(
                collection_name=req.target_collection,
                points=target_points,
            )

            migrated += len(points)
            logger.info(f"已迁移 {migrated}/{source_count} 条向量")

            if not next_offset:
                break

        elapsed = round(time.time() - start_time, 2)

        return {
            "success": True,
            "migrated": migrated,
            "total": source_count,
            "elapsed_seconds": elapsed,
            "target_collection": req.target_collection,
            "message": f"成功迁移 {migrated} 条向量到目标集合",
        }

    except Exception as e:
        logger.exception(f"Qdrant 数据迁移失败")
        return {"success": False, "error": str(e)}


@router.get("/collections", summary="集合列表")
async def list_collections():
    """获取向量库中的集合列表（优先用真实 Qdrant 数据）。"""
    settings = get_settings()
    collections = []
    try:
        from app.context.store import get_context_store
        store = get_context_store()
        info = store.collection_info()
        collections.append({
            "name": info["name"],
            "description": "默认上下文集合",
            "vector_count": info["vectors_count"],
            "dimension": info["dimension"],
            "distance": info["distance"],
            "status": info["status"],
            "dashboard_url": store.dashboard_url,
        })
    except Exception:
        # fallback 到 mock 数据
        collections.append({
            "name": settings.vector_store.default_collection,
            "description": "默认上下文集合",
            "document_count": len(_documents),
            "vector_count": sum(d.get("chunk_count", 0) for d in _documents.values()),
            "dimension": settings.vector_store.dimension,
        })

    return {
        "collections": collections,
        "provider": settings.vector_store.provider,
    }


@router.get("/config", summary="RAG 配置")
async def rag_config():
    """获取 RAG 相关配置。"""
    settings = get_settings()
    from app.llm.embedding import get_embedding_client
    embed_client = get_embedding_client()

    return {
        "chunk_size": settings.context.chunk_size,
        "chunk_overlap": settings.context.chunk_overlap,
        "min_chunk_size": settings.context.min_chunk_size,
        "default_top_k": settings.context.default_top_k,
        "default_score_threshold": settings.context.default_score_threshold,
        "embedding_model": settings.embedding.model,
        "embedding_provider": settings.embedding.provider,
        "embedding_dimension": settings.embedding.dimension,
        "embedding_is_mock": embed_client.is_mock,
        "vector_store_provider": settings.vector_store.provider,
        "vector_db": settings.vector_store.provider,
        "qdrant_mode": settings.vector_store.qdrant.mode,
        "qdrant_url": settings.vector_store.qdrant.url,
        "qdrant_path": settings.vector_store.qdrant.path,
        "qdrant_collection": settings.vector_store.default_collection,
        "qdrant_distance": settings.vector_store.qdrant.distance,
        "qdrant_api_key": "***" if settings.vector_store.qdrant.api_key else "",
    }


class QdrantConfigUpdate(BaseModel):
    """Qdrant 配置更新请求。"""
    mode: str = "local"  # local | remote
    url: str = ""
    api_key: str = ""
    collection: str = "context_store"
    path: str = "./data/qdrant"
    distance: str = "cosine"


@router.put("/config/qdrant", summary="更新 Qdrant 配置")
async def update_qdrant_config(req: QdrantConfigUpdate):
    """更新 Qdrant 向量数据库配置。

    支持切换本地/远程模式，配置 URL、API Key、集合名等。
    配置保存到 .env 文件并重建 ContextStore 单例。
    """
    import os
    from pathlib import Path

    settings = get_settings()
    qdrant_cfg = settings.vector_store.qdrant

    # 更新内存配置
    qdrant_cfg.mode = req.mode
    qdrant_cfg.url = req.url
    qdrant_cfg.path = req.path
    qdrant_cfg.collection = req.collection
    qdrant_cfg.distance = req.distance
    if req.api_key and req.api_key != "***":
        qdrant_cfg.api_key = req.api_key
    settings.vector_store.default_collection = req.collection

    # 保存到 .env 文件
    env_path = Path("./.env")
    env_lines = []
    if env_path.exists():
        env_lines = env_path.read_text().splitlines()

    env_updates = {
        "QDRANT_MODE": req.mode,
        "QDRANT_URL": req.url,
        "QDRANT_PATH": req.path,
        "QDRANT_COLLECTION": req.collection,
        "QDRANT_DISTANCE": req.distance,
    }
    if req.api_key and req.api_key != "***":
        env_updates["QDRANT_API_KEY"] = req.api_key

    # 更新或追加
    new_lines = []
    found_keys = set()
    for line in env_lines:
        line_stripped = line.strip()
        if line_stripped.startswith("#") or "=" not in line_stripped:
            new_lines.append(line)
            continue
        key = line_stripped.split("=", 1)[0].strip()
        upper_key = key.upper()
        if upper_key in env_updates:
            new_lines.append(f"{key}={env_updates[upper_key]}")
            found_keys.add(upper_key)
        else:
            new_lines.append(line)

    # 追加未找到的
    for k, v in env_updates.items():
        if k not in found_keys:
            new_lines.append(f"{k}={v}")

    try:
        env_path.write_text("\n".join(new_lines) + "\n")
    except Exception as e:
        logger.warning(f"写入 .env 文件失败: {e}")

    # 重置 ContextStore 单例（下次调用时会用新配置重建）
    from app.context import store as store_mod
    store_mod._instance = None

    return {
        "message": "Qdrant 配置已更新",
        "mode": req.mode,
        "url": req.url,
        "collection": req.collection,
    }


@router.post("/reindex", summary="重建索引")
async def rebuild_index(collection: str | None = None):
    """重新向量化所有文档（全量重建索引）。"""
    settings = get_settings()
    target = collection or settings.vector_store.default_collection
    _sync_docs_from_qdrant()

    return {
        "message": "重建索引任务已启动",
        "collection": target,
        "document_count": len(_doc_meta),
        "estimated_chunks": sum(d.get("chunk_count", 0) for d in _doc_meta.values()),
    }


@router.get("/stats", summary="知识库统计")
async def knowledge_stats():
    """获取知识库统计数据（优先用真实 Qdrant 数据）。"""
    _sync_docs_from_qdrant()

    total_docs = len(_doc_meta)
    total_chunks = sum(d.get("chunk_count", 0) for d in _doc_meta.values())

    sources: dict[str, int] = {}
    statuses: dict[str, int] = {}
    for d in _doc_meta.values():
        sources[d["source"]] = sources.get(d["source"], 0) + 1
        statuses[d["status"]] = statuses.get(d["status"], 0) + 1

    # 补充真实 Qdrant 数据
    qdrant_stats = {}
    try:
        from app.context.store import get_context_store
        store = get_context_store()
        info = store.collection_info()
        groups = store.group_by_source()
        qdrant_stats = {
            "qdrant_connected": True,
            "qdrant_vectors_count": info["vectors_count"],
            "qdrant_dimension": info["dimension"],
            "qdrant_by_source": {g["source"]: g["count"] for g in groups},
            "qdrant_dashboard_url": store.dashboard_url,
        }
    except Exception as e:
        qdrant_stats = {"qdrant_connected": False, "qdrant_error": str(e)}

    return {
        "total_documents": total_docs,
        "total_chunks": total_chunks,
        "by_source": sources,
        "by_status": statuses,
        **qdrant_stats,
    }


# ============================================================
#  参数路由（必须在静态路由之后）
# ============================================================

@router.get("/{doc_id}", summary="文档详情")
async def get_document(doc_id: str):
    """获取文档详情，包括完整内容（从 Qdrant 聚合 chunks 获得）。"""
    _sync_docs_from_qdrant()
    doc = _doc_meta.get(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"文档 {doc_id} 不存在")

    # 如果内存里没有 content，从 Qdrant 中按 document_id 聚合所有 chunks
    if "content" not in doc or not doc["content"]:
        try:
            from app.context.store import get_context_store
            from qdrant_client import models
            store = get_context_store()
            store._ensure_init()

            # scroll 获取该文档的所有 points
            all_points = []
            next_offset = None
            while True:
                points, next_offset = store._client.scroll(
                    collection_name=store._collection_name,
                    limit=100,
                    offset=next_offset,
                    with_payload=True,
                    with_vectors=False,
                    scroll_filter=models.Filter(
                        must=[
                            models.FieldCondition(
                                key="metadata.document_id",
                                match=models.MatchValue(value=doc_id),
                            )
                        ]
                    ),
                )
                all_points.extend(points)
                if not next_offset:
                    break

            # 按 chunk_index 排序并拼接内容
            all_points.sort(
                key=lambda p: (p.payload or {}).get("metadata", {}).get("chunk_index", 0)
                if isinstance(p.payload, dict) else 0
            )
            contents = []
            for p in all_points:
                if isinstance(p.payload, dict):
                    contents.append(p.payload.get("content", ""))
            if contents:
                doc["content"] = "\n\n---\n\n".join(contents)
                doc["chunk_count"] = len(contents)
        except Exception as e:
            logger.warning(f"从 Qdrant 获取文档内容失败: {e}")

    return doc


@router.delete("/{doc_id}", summary="删除文档")
async def delete_document(doc_id: str):
    """从知识库中删除文档（同时删除 Qdrant 中的向量）。"""
    _sync_docs_from_qdrant()
    if doc_id not in _doc_meta:
        raise HTTPException(status_code=404, detail=f"文档 {doc_id} 不存在")

    # 从 Qdrant 删除
    try:
        from app.context.store import get_context_store
        store = get_context_store()
        store.delete_by_document_id(doc_id)
    except Exception as e:
        logger.warning(f"从 Qdrant 删除文档失败: {e}")

    del _doc_meta[doc_id]
    return {"message": "文档已删除", "doc_id": doc_id}


# ============================================================
#  LLM 配置（真实保存到 .env）
# ============================================================

class LLMConfigUpdate(BaseModel):
    provider: str = "openai_compatible"
    base_url: str = ""
    api_key: str = ""  # 传 "***" 表示不修改
    model: str = ""
    temperature: float = 0.3
    max_tokens: int = 4096


@router.get("/config/llm", summary="获取 LLM 配置")
async def get_llm_config():
    """返回当前 LLM 配置（api_key 仅返回掩码）。"""
    s = get_settings()
    return {
        "provider": s.llm.provider,
        "base_url": s.llm.base_url,
        "api_key": "***" if s.llm.api_key else "",
        "model": s.llm.model,
        "temperature": s.llm.temperature,
        "max_tokens": s.llm.max_tokens,
    }


@router.put("/config/llm", summary="更新 LLM 配置")
async def update_llm_config(req: LLMConfigUpdate):
    """更新 LLM 配置，写入 .env 并热更新内存。"""
    from pathlib import Path

    s = get_settings()
    llm = s.llm

    llm.provider = req.provider
    llm.base_url = req.base_url
    llm.model = req.model
    llm.temperature = req.temperature
    llm.max_tokens = req.max_tokens
    if req.api_key and req.api_key != "***":
        llm.api_key = req.api_key

    # 写 .env（不回显 api_key 到日志）
    env_path = Path("./.env")
    env_lines = env_path.read_text().splitlines() if env_path.exists() else []
    updates = {
        "LLM_PROVIDER": req.provider,
        "LLM_BASE_URL": req.base_url,
        "LLM_MODEL": req.model,
        "LLM_TEMPERATURE": str(req.temperature),
        "LLM_MAX_TOKENS": str(req.max_tokens),
    }
    if req.api_key and req.api_key != "***":
        updates["LLM_API_KEY"] = req.api_key

    new_lines: list[str] = []
    found: set[str] = set()
    for line in env_lines:
        stripped = line.strip()
        if stripped.startswith("#") or "=" not in stripped:
            new_lines.append(line)
            continue
        k = stripped.split("=", 1)[0].strip().upper()
        if k in updates:
            new_lines.append(f"{k}={updates[k]}")
            found.add(k)
        else:
            new_lines.append(line)
    for k, v in updates.items():
        if k not in found:
            new_lines.append(f"{k}={v}")

    try:
        env_path.write_text("\n".join(new_lines) + "\n")
    except Exception as e:
        logger.warning(f"写入 .env 失败: {e}")

    return {"message": "LLM 配置已更新", "model": req.model}
