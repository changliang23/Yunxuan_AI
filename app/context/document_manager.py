"""文档管理器 —— 需求文档生成、Confluence/禅道 同步、RAG 向量化。

功能：
1. 将用户需求（prompt）生成结构化的需求文档
2. 写入 Confluence 或禅道文档库
3. 切分文档并存入 Qdrant 向量数据库
4. 从 Confluence/禅道 拉取页面并向量化
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from typing import Any

from app.config import get_settings
from app.context.chunker import DocumentChunk, TextChunker
from app.context.store import ChunkMetadata, get_context_store
from app.integrations.confluence_client import (
    ConfluenceClient,
    ConfluenceError,
    storage_format_to_text,
)
from app.integrations.zentao_client import ZentaoClient, ZentaoError
from app.llm.embedding import get_embedding_client
from app.logging_config import get_logger

logger = get_logger(__name__)


class DocumentManager:
    """文档管理器。

    统一处理文档的生成、Confluence 同步和 RAG 向量化。
    """

    def __init__(
        self,
        *,
        confluence_client: ConfluenceClient | None = None,
        zentao_client: ZentaoClient | None = None,
        chunker: TextChunker | None = None,
        space_key: str = "",
        parent_page_id: str = "",
    ) -> None:
        settings = get_settings()

        # Confluence（从顶层 integrations.confluence 读取）
        self._space_key = space_key or settings.integrations.confluence.default_space
        self._parent_page_id = (
            parent_page_id or settings.integrations.confluence.default_parent_page_id
        )

        # 如果传了 client 就用传的，否则尝试从配置创建
        self._confluence = confluence_client
        if self._confluence is None:
            cfg = settings.integrations.confluence
            if cfg.base_url and cfg.username and cfg.api_token:
                self._confluence = ConfluenceClient(
                    base_url=cfg.base_url,
                    username=cfg.username,
                    api_token=cfg.api_token,
                    timeout=cfg.timeout,
                    context_path=cfg.context_path,
                    verify_ssl=getattr(cfg, 'verify_ssl', True),
                    max_retries=getattr(cfg, 'max_retries', 3),
                )

        # ---- 禅道 ----
        self._zentao_cfg = settings.integrations.zentao
        self._zentao = zentao_client
        self._zentao_default_lib_id: int | None = None  # 默认文档库 ID

        if self._zentao is None and self._zentao_cfg.enabled:
            if self._zentao_cfg.base_url and self._zentao_cfg.username and self._zentao_cfg.password:
                self._zentao = ZentaoClient(
                    base_url=self._zentao_cfg.base_url,
                    username=self._zentao_cfg.username,
                    password=self._zentao_cfg.password,
                    timeout=self._zentao_cfg.timeout,
                )

        # 切分器（从配置读取参数）
        self._chunker = chunker or TextChunker(
            chunk_size=settings.context.chunk_size,
            chunk_overlap=settings.context.chunk_overlap,
            min_chunk_size=settings.context.min_chunk_size,
        )

        # 向量存储
        self._vector_store = get_context_store()
        self._embedding = get_embedding_client()

    # ---- 属性 ----

    @property
    def confluence_enabled(self) -> bool:
        """Confluence 是否可用。"""
        return self._confluence is not None and bool(self._space_key)

    @property
    def zentao_enabled(self) -> bool:
        """禅道文档是否可用。"""
        return self._zentao is not None and self._zentao_cfg.enabled

    # ---- 需求文档生成 ----

    @staticmethod
    def build_requirement_doc(
        prompt: str,
        *,
        title: str = "",
        user: str = "",
        extra_sections: dict[str, str] | None = None,
    ) -> str:
        """将用户 prompt 整理为结构化的需求文档（HTML / Confluence Storage Format）。

        Args:
            prompt: 用户原始需求描述
            title: 文档标题（默认用 prompt 前 50 字）
            user: 提出需求的用户
            extra_sections: 额外的章节 {标题: 内容}

        Returns:
            Confluence Storage Format (XHTML) 字符串
        """
        if not title:
            title = prompt.strip().split("\n")[0][:80] or "需求文档"

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # 构建 HTML
        html_parts = [
            f'<h1>📋 {title}</h1>',
            '',
            '<table>',
            '  <tbody>',
            f'    <tr><th>提出人</th><td>{user or "未知"}</td></tr>',
            f'    <tr><th>创建时间</th><td>{now}</td></tr>',
            f'    <tr><th>状态</th><td>📝 待评审</td></tr>',
            '  </tbody>',
            '</table>',
            '',
            '<h2>📝 需求描述</h2>',
            f'<p>{_escape_html(prompt)}</p>',
            '',
            '<h2>🎯 目标</h2>',
            '<p>（待补充：需求要达成的业务目标）</p>',
            '',
            '<h2>✅ 验收标准</h2>',
            '<p>（待补充：如何确认需求已完成）</p>',
            '',
            '<h2>📐 范围界定</h2>',
            '<p><strong>包含范围：</strong></p><p>（待补充）</p>',
            '<p><strong>不包含：</strong></p><p>（待补充）</p>',
            '',
        ]

        # 额外章节
        if extra_sections:
            for sec_title, sec_content in extra_sections.items():
                html_parts.append(f'<h2>{sec_title}</h2>')
                html_parts.append(f'<p>{_escape_html(sec_content)}</p>')
                html_parts.append('')

        html_parts.append('<h2>📎 附件 / 相关链接</h2>')
        html_parts.append('<p>（无）</p>')

        return "\n".join(html_parts)

    # ---- Confluence 写入 ----

    def create_requirement_page(
        self,
        prompt: str,
        *,
        title: str = "",
        user: str = "",
        extra_sections: dict[str, str] | None = None,
        space_key: str = "",
        parent_page_id: str = "",
    ) -> dict[str, Any]:
        """创建需求文档页面到 Confluence。

        Returns:
            包含 page_id, title, url 的 dict
        """
        if not self.confluence_enabled:
            raise ConfluenceError("Confluence 未配置，无法创建页面")

        space = space_key or self._space_key
        parent = parent_page_id or self._parent_page_id

        # 生成文档
        doc_html = self.build_requirement_doc(
            prompt, title=title, user=user, extra_sections=extra_sections
        )
        doc_title = title or prompt.strip().split("\n")[0][:80] or "需求文档"

        # 写入 Confluence
        result = self._confluence.create_page(
            space_key=space,
            title=doc_title,
            body=doc_html,
            parent_id=parent or None,
        )

        page_id = result.get("id", "")
        url = self._confluence.get_page_url(page_id)

        logger.info(f"需求文档已创建到 Confluence: {doc_title} ({url})")

        return {
            "page_id": page_id,
            "title": doc_title,
            "url": url,
            "space_key": space,
            "content_html": doc_html,
        }

    # ---- 禅道文档写入 ----

    def create_zentao_doc(
        self,
        content: str,
        *,
        title: str = "",
        lib_id: int | str | None = None,
        product_id: int | str | None = None,
        project_id: int | str | None = None,
        doc_type: str = "",
        keywords: str = "",
        summary: str = "",
    ) -> dict[str, Any]:
        """创建文档到禅道文档库。

        Args:
            content: HTML 文档内容
            title: 文档标题
            lib_id: 文档库 ID（不填则用默认/产品文档库）
            product_id: 产品 ID（文档归属产品）
            project_id: 项目 ID（文档归属项目）
            doc_type: 文档类型 (html/text/markdown)
            keywords: 关键词（逗号分隔）
            summary: 文档摘要

        Returns:
            包含 doc_id, title, url 的 dict
        """
        if not self.zentao_enabled:
            raise ZentaoError("禅道未配置，无法创建文档")

        doc_title = title or "未命名文档"
        doc_type = doc_type or self._zentao_cfg.doc_default_type

        # 确定文档库和归属
        target_lib_id = None
        object_type = "custom"
        object_id = 0

        # 如果指定了产品，使用产品文档库
        if product_id is not None:
            prod_id = int(product_id) if str(product_id).isdigit() else self._resolve_zentao_product(product_id)
            object_type = "product"
            object_id = prod_id
            # 查找产品下的文档库
            if lib_id is None:
                libs = self._zentao.list_doc_libs(product_id=prod_id)
                if libs:
                    target_lib_id = libs[0].get("id")

        # 如果指定了项目，使用项目文档库
        elif project_id is not None:
            proj_id = int(project_id) if str(project_id).isdigit() else project_id
            object_type = "project"
            object_id = proj_id
            if lib_id is None:
                libs = self._zentao.list_doc_libs(project_id=proj_id)
                if libs:
                    target_lib_id = libs[0].get("id")

        # 直接指定了文档库
        if lib_id is not None:
            target_lib_id = int(lib_id) if str(lib_id).isdigit() else lib_id

        if target_lib_id is None:
            raise ZentaoError("无法确定禅道文档库，请指定 lib_id / product_id / project_id")

        # 创建文档
        result = self._zentao.create_doc(
            lib_id=target_lib_id,
            title=doc_title,
            content=content,
            doc_type=doc_type,
            keywords=keywords,
            summary=summary,
            product_id=object_id if object_type == "product" else None,
            project_id=object_id if object_type == "project" else None,
        )

        doc_id = result.get("id", "")
        url = self._zentao.get_doc_url(doc_id) if doc_id else ""

        logger.info(f"文档已创建到禅道: {doc_title} (ID: {doc_id})")

        return {
            "doc_id": doc_id,
            "title": doc_title,
            "url": url,
            "lib_id": target_lib_id,
            "content_html": content,
        }

    def create_requirement_in_zentao(
        self,
        prompt: str,
        *,
        title: str = "",
        user: str = "",
        extra_sections: dict[str, str] | None = None,
        product_id: int | str | None = None,
        lib_id: int | str | None = None,
    ) -> dict[str, Any]:
        """创建需求文档到禅道文档库。

        Returns:
            包含 doc_id, title, url, content_html 的 dict
        """
        # 生成文档（复用 HTML 生成逻辑）
        doc_html = self.build_requirement_doc(
            prompt, title=title, user=user, extra_sections=extra_sections
        )
        doc_title = title or prompt.strip().split("\n")[0][:80] or "需求文档"

        # 如果没有指定产品，尝试从配置取默认产品
        if product_id is None and self._zentao_cfg.default_product:
            product_id = self._zentao_cfg.default_product

        return self.create_zentao_doc(
            doc_html,
            title=doc_title,
            lib_id=lib_id,
            product_id=product_id,
            doc_type="html",
            keywords="requirement,需求文档",
            summary=f"需求文档: {doc_title}",
        )

    def vectorize_zentao_doc(
        self,
        doc_id: int | str,
        *,
        tags: list[str] | None = None,
    ) -> int:
        """从禅道拉取文档并向量化。

        Args:
            doc_id: 禅道文档 ID
            tags: 标签

        Returns:
            存储的 chunk 数量
        """
        if not self.zentao_enabled:
            raise ZentaoError("禅道未配置")

        doc = self._zentao.get_doc(doc_id)
        title = doc.get("title", "")
        content = doc.get("content", "")
        content_type = doc.get("type", "html")
        url = self._zentao.get_doc_url(doc_id)

        # HTML 转纯文本
        if content_type == "html" or "<" in content:
            from app.integrations.confluence_client import storage_format_to_text
            plain_text = storage_format_to_text(content)
        else:
            plain_text = content

        return self.vectorize_text(
            plain_text,
            document_id=f"zentao-doc-{doc_id}",
            title=title,
            source="zentao",
            source_id=str(doc_id),
            url=url,
            tags=tags or [],
        )

    def _resolve_zentao_product(self, product: int | str) -> int:
        """解析禅道产品（支持 ID 或名称）。"""
        if isinstance(product, int) or (isinstance(product, str) and product.isdigit()):
            return int(product)
        if not self._zentao:
            raise ZentaoError("禅道客户端未初始化")
        products = self._zentao.list_products()
        for p in products:
            if p.get("name") == product:
                return int(p["id"])
        raise ZentaoError(f"未找到禅道产品: {product}")

    # ---- 向量化 ----

    def vectorize_text(
        self,
        text: str,
        *,
        document_id: str = "",
        title: str = "",
        source: str = "manual",
        source_id: str = "",
        url: str = "",
        author: str = "",
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> int:
        """将文本切分并向量化存入 Qdrant。

        Args:
            text: 要向量化的文本
            document_id: 文档唯一标识（不填则用 content hash）
            title: 文档标题
            source: 来源 (confluence / jira / manual / code)
            source_id: 来源 ID（如 Confluence page_id）
            url: 访问链接
            author: 作者
            tags: 标签
            metadata: 额外元数据

        Returns:
            存储的 chunk 数量
        """
        if not text.strip():
            return 0

        # 生成 document_id
        if not document_id:
            document_id = hashlib.md5(text.encode("utf-8")).hexdigest()

        # 切分
        chunks = self._chunker.chunk_plain_text(text, title=title)
        if not chunks:
            return 0

        # 构建元数据
        metas: list[ChunkMetadata] = []
        for i, chunk in enumerate(chunks):
            metas.append(ChunkMetadata(
                source=source,
                source_id=source_id,
                document_id=document_id,
                chunk_index=i,
                total_chunks=len(chunks),
                title=chunk.full_title or title,
                url=url,
                author=author,
                tags=tags or [],
                extra=metadata or {},
            ))

        # 存入向量库（使用 add_texts，内部自动向量化）
        stored = self._vector_store.add_texts(
            texts=[c.content for c in chunks],
            metadatas=metas,
        )
        logger.info(f"向量化完成: {stored} chunks, document_id={document_id}")

        return len(chunks)

    def vectorize_confluence_page(
        self,
        page_id: str,
        *,
        space_key: str = "",
        tags: list[str] | None = None,
    ) -> int:
        """从 Confluence 拉取页面并向量化。

        Args:
            page_id: Confluence 页面 ID
            space_key: Space Key（可选）
            tags: 标签

        Returns:
            存储的 chunk 数量
        """
        if not self.confluence_enabled:
            raise ConfluenceError("Confluence 未配置")

        # 获取页面内容
        page = self._confluence.get_page(page_id)
        title = page.get("title", "")
        storage_html = page.get("body", {}).get("storage", {}).get("value", "")

        # 转为纯文本
        plain_text = storage_format_to_text(storage_html)

        # 计算 URL
        url = self._confluence.get_page_url(page_id)

        # 向量化
        return self.vectorize_text(
            plain_text,
            document_id=f"confluence-{page_id}",
            title=title,
            source="confluence",
            source_id=page_id,
            url=url,
            tags=tags or [],
        )

    def vectorize_html(
        self,
        html: str,
        *,
        document_id: str = "",
        title: str = "",
        source: str = "confluence",
        source_id: str = "",
        url: str = "",
        tags: list[str] | None = None,
    ) -> int:
        """向量化 HTML 内容（Confluence Storage Format 或普通 HTML）。"""
        from app.integrations.confluence_client import storage_format_to_text
        plain_text = storage_format_to_text(html)
        return self.vectorize_text(
            plain_text,
            document_id=document_id,
            title=title,
            source=source,
            source_id=source_id,
            url=url,
            tags=tags,
        )

    # ---- 一站式：创建文档 + 向量化 ----

    def create_and_vectorize_requirement(
        self,
        prompt: str,
        *,
        title: str = "",
        user: str = "",
        extra_sections: dict[str, str] | None = None,
        space_key: str = "",
        parent_page_id: str = "",
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        """一站式：生成需求文档 → 写入 Confluence → 向量化。

        Returns:
            {page_id, title, url, chunks_count}
        """
        # 1. 写入 Confluence
        page_info = self.create_requirement_page(
            prompt,
            title=title,
            user=user,
            extra_sections=extra_sections,
            space_key=space_key,
            parent_page_id=parent_page_id,
        )

        # 2. 向量化
        chunks_count = self.vectorize_html(
            page_info["content_html"],
            document_id=f"confluence-{page_info['page_id']}",
            title=page_info["title"],
            source="confluence",
            source_id=page_info["page_id"],
            url=page_info["url"],
            tags=tags or ["requirement"],
        )

        return {
            "page_id": page_info["page_id"],
            "title": page_info["title"],
            "url": page_info["url"],
            "chunks_count": chunks_count,
        }

    def create_and_vectorize_requirement_zentao(
        self,
        prompt: str,
        *,
        title: str = "",
        user: str = "",
        extra_sections: dict[str, str] | None = None,
        product_id: int | str | None = None,
        lib_id: int | str | None = None,
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        """一站式（禅道版）：生成需求文档 → 写入禅道 → 向量化。

        Returns:
            {doc_id, title, url, chunks_count}
        """
        # 1. 写入禅道
        doc_info = self.create_requirement_in_zentao(
            prompt,
            title=title,
            user=user,
            extra_sections=extra_sections,
            product_id=product_id,
            lib_id=lib_id,
        )

        # 2. 向量化
        chunks_count = self.vectorize_html(
            doc_info["content_html"],
            document_id=f"zentao-doc-{doc_info['doc_id']}",
            title=doc_info["title"],
            source="zentao",
            source_id=str(doc_info["doc_id"]),
            url=doc_info["url"],
            tags=tags or ["requirement"],
        )

        return {
            "doc_id": doc_info["doc_id"],
            "title": doc_info["title"],
            "url": doc_info["url"],
            "chunks_count": chunks_count,
        }


# ============================================================
#  辅助函数
# ============================================================

def _escape_html(text: str) -> str:
    """简单的 HTML 转义。"""
    import html as _html
    return _html.escape(text).replace("\n", "<br/>")


# 全局单例
_document_manager: DocumentManager | None = None


def get_document_manager() -> DocumentManager:
    """获取全局 DocumentManager 单例。"""
    global _document_manager
    if _document_manager is None:
        _document_manager = DocumentManager()
    return _document_manager
