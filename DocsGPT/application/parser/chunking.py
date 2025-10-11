"""
chunking.py - 文档解析处理
功能：文档解析处理，处理相关业务逻辑
创建时间：2024年
依赖：标准库
"""
import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple  # 类型提示
import logging  # 日志记录
from application.parser.schema.base import Document
from application.utils import get_encoding

logger = logging.getLogger(__name__)

@dataclass
class _SectionBlock:
    text: str
    heading: Optional[str]


class SemanticChunkAdjuster:
    """Apply semantic-aware post-processing to structured chunks."""

    _sentence_splitter = re.compile(r"(?<=[。！？!?；;：:\.\?\!])\s+")
    _sentence_end = re.compile(r"[。！？!?；;：:\.\!\?…]$")

    def __init__(
        self,
        *,
        encoding,
        min_chunk_tokens: int,
        max_chunk_tokens: Optional[int] = None,
        overlap_similarity_threshold: float = 0.65,
    ) -> None:
        self.encoding = encoding
        self.min_chunk_tokens = max(1, min_chunk_tokens)
        self.max_chunk_tokens = max_chunk_tokens or int(self.min_chunk_tokens * 3)
        self.overlap_similarity_threshold = overlap_similarity_threshold

    @staticmethod
    def _merge_text(text_a: str, text_b: str) -> str:
        if not text_a.strip():
            return text_b
        if not text_b.strip():
            return text_a
        if text_a.endswith("\n") or text_a.endswith("\n\n"):
            return f"{text_a.rstrip()}\n\n{text_b.lstrip()}".strip()
        return f"{text_a.strip()}\n\n{text_b.strip()}"

    def _token_len(self, text: str) -> int:
        return len(self.encoding.encode(text))

    def _ends_with_sentence(self, text: str) -> bool:
        return bool(self._sentence_end.search(text.strip()))

    def _token_overlap_ratio(self, tokens_a: List[int], tokens_b: List[int]) -> float:
        if not tokens_a or not tokens_b:
            return 0.0
        overlap = min(len(tokens_a), len(tokens_b))
        shared = 0
        min_len = min(len(tokens_a), len(tokens_b))
        for idx in range(1, min_len + 1):
            if tokens_a[-idx] == tokens_b[idx - 1]:
                shared += 1
            else:
                break
        if shared == 0:
            return 0.0
        return shared / overlap

    def _split_sentences(self, text: str) -> List[str]:
        pieces = [segment.strip() for segment in self._sentence_splitter.split(text) if segment.strip()]
        if pieces:
            return pieces
        return [text.strip()]

    def _split_long_chunk(self, doc: Document) -> List[Document]:
        sentences = self._split_sentences(doc.text)
        if len(sentences) <= 1:
            return [doc]

        buckets: List[List[str]] = [[]]
        counts: List[int] = [0]

        for sentence in sentences:
            token_len = self._token_len(sentence)
            if counts[-1] + token_len > self.max_chunk_tokens and buckets[-1]:
                buckets.append([])
                counts.append(0)
            buckets[-1].append(sentence)
            counts[-1] += token_len

        new_docs: List[Document] = []
        for idx, bucket in enumerate(buckets):
            combined = " ".join(bucket).strip()
            if not combined:
                continue
            extra_info = dict(doc.extra_info or {})
            merged_from = extra_info.get("split_from") or []
            if doc.extra_info and doc.extra_info.get("chunk_id"):
                merged_from = merged_from or [doc.extra_info["chunk_id"]]
            extra_info.update(
                {
                    "token_count": self._token_len(combined),
                    "split_from": merged_from,
                }
            )
            new_docs.append(
                Document(
                    text=combined,
                    doc_id=doc.doc_id,
                    embedding=doc.embedding,
                    extra_info=extra_info,
                )
            )
        return new_docs

    def _merge_pair(self, first: Document, second: Document) -> Document:
        merged_text = self._merge_text(first.text, second.text)
        extra_info = dict(first.extra_info or {})
        other_info = dict(second.extra_info or {})
        merged_from = list(extra_info.get("merged_from", []))
        if not merged_from and extra_info.get("chunk_id"):
            merged_from.append(extra_info["chunk_id"])
        if other_info.get("merged_from"):
            merged_from.extend(other_info.get("merged_from", []))
        elif other_info.get("chunk_id"):
            merged_from.append(other_info["chunk_id"])

        extra_info.update(
            {
                "token_count": self._token_len(merged_text),
                "merged_from": merged_from,
            }
        )
        span = extra_info.get("section_window_span") or []
        current_span = [
            first.extra_info.get("section_window"),
            second.extra_info.get("section_window"),
        ]
        span.extend([value for value in current_span if value is not None])
        if span:
            extra_info["section_window_span"] = [min(span), max(span)]

        return Document(
            text=merged_text,
            doc_id=first.doc_id,
            embedding=first.embedding,
            extra_info=extra_info,
        )

    def adjust(self, documents: List[Document], base_id: str) -> List[Document]:
        sections: Dict[int, List[Document]] = defaultdict(list)
        for doc in documents:
            section_idx = doc.extra_info.get("section_index", 0)
            sections[section_idx].append(doc)

        adjusted_docs: List[Document] = []
        for section_index in sorted(sections.keys()):
            ordered = sorted(
                sections[section_index],
                key=lambda item: item.extra_info.get("section_window", 0),
            )

            updated: List[Document] = []
            idx = 0
            modified = False
            while idx < len(ordered):
                current = ordered[idx]
                current_tokens = self._token_len(current.text)

                if idx + 1 < len(ordered):
                    nxt = ordered[idx + 1]
                    next_tokens = self._token_len(nxt.text)
                    overlap_ratio = self._token_overlap_ratio(
                        self.encoding.encode(current.text),
                        self.encoding.encode(nxt.text),
                    )
                    if (
                        current_tokens < self.min_chunk_tokens
                        or next_tokens < self.min_chunk_tokens
                        or not self._ends_with_sentence(current.text)
                        or overlap_ratio >= self.overlap_similarity_threshold
                    ):
                        merged = self._merge_pair(current, nxt)
                        updated.append(merged)
                        idx += 2
                        modified = True
                        continue

                updated.append(current)
                idx += 1

            if updated and self._token_len(updated[-1].text) < self.min_chunk_tokens and len(updated) > 1:
                previous = updated[-2]
                merged_tail = self._merge_pair(previous, updated[-1])
                updated = updated[:-2] + [merged_tail]
                modified = True

            final_section_docs: List[Document] = []
            for doc in updated:
                if self._token_len(doc.text) > self.max_chunk_tokens:
                    splits = self._split_long_chunk(doc)
                    if len(splits) > 1:
                        modified = True
                    final_section_docs.extend(splits)
                else:
                    final_section_docs.append(doc)

            for window_idx, doc in enumerate(final_section_docs):
                extra_info = dict(doc.extra_info or {})
                extra_info.update(
                    {
                        "section_index": section_index,
                        "section_window": window_idx,
                        "chunk_id": f"{base_id}-sec{section_index}-win{window_idx}",
                        "token_count": self._token_len(doc.text),
                    }
                )
                if modified:
                    extra_info["semantic_adjusted"] = True

                adjusted_docs.append(
                    Document(
                        text=doc.text,
                        doc_id=extra_info["chunk_id"],
                        embedding=doc.embedding,
                        extra_info=extra_info,
                    )
                )

        return adjusted_docs


class Chunker:
    def __init__(
        self,
        chunking_strategy: str = "classic_chunk",
        max_tokens: int = 2000,
        min_tokens: int = 150,
        duplicate_headers: bool = False,
        structured_chunk_size: int = 600,
        structured_chunk_overlap: int = 120,
        enable_semantic_adjustment: bool = False,
        semantic_min_chunk_tokens: int = 180,
        semantic_max_chunk_tokens: Optional[int] = None,
        semantic_overlap_similarity_threshold: float = 0.65,
    ):
        if chunking_strategy not in ["classic_chunk", "structured_chunk"]:
            raise ValueError(f"Unsupported chunking strategy: {chunking_strategy}")
        self.chunking_strategy = chunking_strategy
        self.max_tokens = max_tokens
        self.min_tokens = min_tokens
        self.duplicate_headers = duplicate_headers
        self.encoding = get_encoding()
        self.structured_chunk_size = structured_chunk_size
        self.structured_chunk_overlap = structured_chunk_overlap
        self.enable_semantic_adjustment = enable_semantic_adjustment
        self.semantic_adjuster = None
        if self.enable_semantic_adjustment:
            self.semantic_adjuster = SemanticChunkAdjuster(
                encoding=self.encoding,
                min_chunk_tokens=semantic_min_chunk_tokens,
                max_chunk_tokens=semantic_max_chunk_tokens,
                overlap_similarity_threshold=semantic_overlap_similarity_threshold,
            )
        self._paragraph_splitter = re.compile(r"\n\s*\n")
        self._heading_pattern = re.compile(
            r"^(第[一二三四五六七八九十百千]+[章节条]\s*|[A-Z]?[0-9]+[\.).、：:]\s*|[一二三四五六七八九十]+、\s*)"
        )

    def separate_header_and_body(self, text: str) -> Tuple[str, str]:
        header_pattern = r"^(.*?\n){3}"
        match = re.match(header_pattern, text)
        if match:
            header = match.group(0)
            body = text[len(header):]
        else:
            header, body = "", text  # No header, treat entire text as body
        return header, body


    
    def split_document(self, doc: Document) -> List[Document]:
        split_docs = []
        header, body = self.separate_header_and_body(doc.text)
        header_tokens = self.encoding.encode(header) if header else []
        body_tokens = self.encoding.encode(body)

        current_position = 0
        part_index = 0
        while current_position < len(body_tokens):
            end_position = current_position + self.max_tokens - len(header_tokens)
            chunk_tokens = (header_tokens + body_tokens[current_position:end_position]
                            if self.duplicate_headers or part_index == 0 else body_tokens[current_position:end_position])
            chunk_text = self.encoding.decode(chunk_tokens)
            new_doc_id = f"{doc.doc_id}-{part_index}" if doc.doc_id else None
            extra_info = dict(doc.extra_info or {})
            extra_info.update({"token_count": len(chunk_tokens)})
            new_doc = Document(
                text=chunk_text,
                doc_id=new_doc_id,
                embedding=doc.embedding,
                extra_info=extra_info,
            )
            if new_doc_id:
                new_doc.extra_info.setdefault("chunk_id", new_doc_id)
            split_docs.append(new_doc)
            current_position = end_position
            part_index += 1
            header_tokens = []
        return split_docs

    def _split_by_structure(self, text: str) -> List[_SectionBlock]:
        segments = [seg for seg in self._paragraph_splitter.split(text) if seg]
        if not segments:
            stripped = text.strip()
            heading = None
            if stripped:
                first_line = stripped.splitlines()[0]
                if self._heading_pattern.match(first_line):
                    heading = first_line.strip()
            return [_SectionBlock(stripped, heading)]

        structured_blocks: List[_SectionBlock] = []
        current_block: List[str] = []
        current_heading: Optional[str] = None

        for segment in segments:
            stripped_segment = segment.strip()
            if not stripped_segment:
                continue

            segment_is_heading = bool(self._heading_pattern.match(stripped_segment.splitlines()[0]))

            if not current_block:
                current_block.append(stripped_segment)
                current_heading = stripped_segment if segment_is_heading else None
                continue

            if segment_is_heading:
                structured_blocks.append(
                    _SectionBlock("\n\n".join(current_block).strip(), current_heading)
                )
                current_block = [stripped_segment]
                current_heading = stripped_segment
            else:
                current_block.append(stripped_segment)

        if current_block and any(s.strip() for s in current_block):
            structured_blocks.append(
                _SectionBlock("\n\n".join(current_block).strip(), current_heading)
            )

        if not structured_blocks:
            stripped = text.strip()
            return [_SectionBlock(stripped, None if not stripped else stripped.splitlines()[0])]

        merged_blocks: List[_SectionBlock] = []
        for block in structured_blocks:
            tokens_len = len(self.encoding.encode(block.text))
            if merged_blocks and tokens_len < self.min_tokens:
                previous = merged_blocks[-1]
                merged_text = (previous.text + "\n\n" + block.text).strip()
                merged_blocks[-1] = _SectionBlock(
                    merged_text,
                    previous.heading or block.heading,
                )
            else:
                merged_blocks.append(block)

        return merged_blocks

    def _window_tokens(self, tokens: List[int]) -> Iterable[List[int]]:
        if not tokens:
            return []
        chunk_size = max(self.structured_chunk_size, 1)
        overlap = max(min(self.structured_chunk_overlap, chunk_size - 1), 0)
        start = 0
        total = len(tokens)
        while start < total:
            end = min(start + chunk_size, total)
            yield tokens[start:end]
            if end >= total:
                break
            start = max(end - overlap, start + 1)

    def _structured_chunk_document(self, doc: Document) -> List[Document]:
        sections = self._split_by_structure(doc.text)
        processed: List[Document] = []
        base_id = doc.doc_id or "doc"

        for section_index, section in enumerate(sections):
            section_text = section.text
            section_tokens = self.encoding.encode(section_text)
            if not section_tokens:
                continue

            for window_index, window_tokens in enumerate(self._window_tokens(section_tokens)):
                chunk_text = self.encoding.decode(window_tokens)
                extra_info = dict(doc.extra_info or {})
                extra_info.setdefault("section_heading", section.heading)
                extra_info.setdefault("section_source", section_text[:400])
                extra_info.setdefault("section_token_count", len(section_tokens))
                extra_info.update(
                    {
                        "token_count": len(window_tokens),
                        "structured": True,
                        "section_index": section_index,
                        "section_window": window_index,
                    }
                )
                new_doc = Document(
                    text=chunk_text,
                    doc_id=f"{base_id}-sec{section_index}-win{window_index}",
                    embedding=doc.embedding,
                    extra_info=extra_info,
                )
                extra_info.setdefault("chunk_id", new_doc.doc_id)
                processed.append(new_doc)
        if self.semantic_adjuster:
            return self.semantic_adjuster.adjust(processed, base_id)
        return processed

    def classic_chunk(self, documents: List[Document]) -> List[Document]:
        processed_docs = []
        i = 0
        while i < len(documents):
            doc = documents[i]
            tokens = self.encoding.encode(doc.text)
            token_count = len(tokens)

            if self.min_tokens <= token_count <= self.max_tokens:
                doc.extra_info = doc.extra_info or {}
                doc.extra_info["token_count"] = token_count
                processed_docs.append(doc)
                i += 1
            elif token_count < self.min_tokens:
  
                doc.extra_info = doc.extra_info or {}
                doc.extra_info["token_count"] = token_count
                processed_docs.append(doc)
                i += 1
            else:
                # Split large documents
                processed_docs.extend(self.split_document(doc))
                i += 1
        return processed_docs

    def structured_chunk(self, documents: List[Document]) -> List[Document]:
        processed_docs: List[Document] = []
        for doc in documents:
            structured = self._structured_chunk_document(doc)
            if not structured:
                processed_docs.append(doc)
            else:
                processed_docs.extend(structured)
        return processed_docs

    def chunk(
        self,
        documents: List[Document]
    ) -> List[Document]:
        if self.chunking_strategy == "classic_chunk":
            return self.classic_chunk(documents)
        if self.chunking_strategy == "structured_chunk":
            return self.structured_chunk(documents)
        else:
            raise ValueError("Unsupported chunking strategy")
