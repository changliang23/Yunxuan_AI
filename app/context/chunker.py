"""文档切分（Chunking）工具。

将长文本切分为适合向量化的小块，支持：
1. 按标题层级切分（Markdown/HTML）
2. 按字符数 + 重叠切分
3. 语义切分（基于句子边界）

每个 chunk 保留元数据（标题路径、位置索引等），便于 RAG 检索溯源。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class DocumentChunk:
    """文档分块。"""
    content: str
    chunk_index: int = 0
    total_chunks: int = 0
    title: str = ""
    section_path: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def full_title(self) -> str:
        """完整标题路径。"""
        return " > ".join(self.section_path) if self.section_path else self.title


class TextChunker:
    """文本切分器。

    优先按 Markdown 标题层级切分，不足的按字符数补充分块。
    """

    def __init__(
        self,
        chunk_size: int = 1000,
        chunk_overlap: int = 200,
        min_chunk_size: int = 100,
    ) -> None:
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.min_chunk_size = min_chunk_size

    # ---- 主入口 ----

    def chunk_markdown(self, text: str, title: str = "") -> list[DocumentChunk]:
        """切分 Markdown 文本。"""
        if not text.strip():
            return []

        # 1. 按标题切分
        sections = self._split_by_headings(text)

        # 2. 每个 section 内部按字符数再切分
        chunks: list[DocumentChunk] = []
        section_path: list[str] = []

        for section in sections:
            heading = section["heading"]
            level = section["level"]
            content = section["content"]

            # 更新 section path
            if level > 0:
                section_path = section_path[: level - 1]
                section_path.append(heading)

            if not content.strip():
                continue

            # 按字符数切分 section 内容
            section_chunks = self._chunk_by_chars(
                content,
                title=title,
                section_path=list(section_path),
            )
            chunks.extend(section_chunks)

        # 如果没有任何标题结构，直接按字符切分
        if not chunks:
            chunks = self._chunk_by_chars(text, title=title, section_path=[])

        # 设置 total_chunks
        total = len(chunks)
        for i, chunk in enumerate(chunks):
            chunk.chunk_index = i
            chunk.total_chunks = total

        return chunks

    def chunk_html(self, html: str, title: str = "") -> list[DocumentChunk]:
        """切分 HTML / Confluence Storage Format 文本。

        先转纯文本，再按段落和字符数切分。
        """
        # 转纯文本
        text = _html_to_text(html)
        return self.chunk_markdown(text, title=title)

    def chunk_plain_text(self, text: str, title: str = "") -> list[DocumentChunk]:
        """切分纯文本。"""
        return self._chunk_by_chars(text, title=title, section_path=[])

    # ---- 内部方法 ----

    def _split_by_headings(self, text: str) -> list[dict[str, Any]]:
        """按 Markdown 标题切分文本。"""
        sections: list[dict[str, Any]] = []
        lines = text.split("\n")
        current_heading = ""
        current_level = 0
        current_content: list[str] = []

        for line in lines:
            match = re.match(r"^(#{1,6})\s+(.+)$", line)
            if match:
                # 保存上一个 section
                if current_heading or current_content:
                    sections.append({
                        "heading": current_heading,
                        "level": current_level,
                        "content": "\n".join(current_content).strip(),
                    })

                current_level = len(match.group(1))
                current_heading = match.group(2).strip()
                current_content = []
            else:
                current_content.append(line)

        # 最后一个 section
        if current_heading or current_content:
            sections.append({
                "heading": current_heading,
                "level": current_level,
                "content": "\n".join(current_content).strip(),
            })

        return sections

    def _chunk_by_chars(
        self,
        text: str,
        *,
        title: str,
        section_path: list[str],
    ) -> list[DocumentChunk]:
        """按字符数切分文本，带重叠。"""
        text = text.strip()
        if not text:
            return []

        if len(text) <= self.chunk_size:
            return [DocumentChunk(
                content=text,
                title=title,
                section_path=list(section_path),
            )]

        chunks: list[DocumentChunk] = []
        start = 0
        step = self.chunk_size - self.chunk_overlap

        while start < len(text):
            end = min(start + self.chunk_size, len(text))

            # 尝试在句子边界处切分（句号、换行）
            if end < len(text):
                # 向前找最近的句子边界
                for boundary in ["\n\n", "\n", "。", ". ", "！", "！", "？", "?"]:
                    boundary_pos = text.rfind(boundary, start, end)
                    if boundary_pos > start + self.min_chunk_size:
                        end = boundary_pos + len(boundary)
                        break

            chunk_text = text[start:end].strip()
            if len(chunk_text) >= self.min_chunk_size:
                chunks.append(DocumentChunk(
                    content=chunk_text,
                    title=title,
                    section_path=list(section_path),
                ))

            if end >= len(text):
                break

            start = end - self.chunk_overlap

        return chunks


# ============================================================
#  辅助函数
# ============================================================

def _html_to_text(html: str) -> str:
    """简单的 HTML → 纯文本转换。

    保留段落和标题结构，用于后续切分。
    """
    text = html

    # 标题 → Markdown 标题
    for level in range(6, 0, -1):
        text = re.sub(
            rf"<h{level}[^>]*>(.*?)</h{level}>",
            lambda m, l=level: f"\n\n{'#' * l} {m.group(1).strip()}\n\n",
            text,
            flags=re.DOTALL | re.IGNORECASE,
        )

    # 段落 → 换行
    text = re.sub(r"</p>\s*", "\n\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<p[^>]*>", "", text, flags=re.IGNORECASE)

    # 换行
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</(div|li|tr|td)>\s*", "\n", text, flags=re.IGNORECASE)

    # 列表项
    text = re.sub(r"<li[^>]*>", "• ", text, flags=re.IGNORECASE)

    # 移除其他所有标签
    text = re.sub(r"<[^>]+>", "", text)

    # HTML 实体
    import html as _html
    text = _html.unescape(text)

    # 清理多余空行
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = text.strip()

    return text
