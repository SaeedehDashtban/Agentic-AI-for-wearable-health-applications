"""Heading-aware chunker (ADR 0018).

- One chunk per section when ``heading path + body`` fits in ``max_tokens``.
- Longer sections are split on block boundaries (paragraphs, list items, whole tables) into chunks
  of roughly ``min_split_tokens``..``max_tokens``, with about ``overlap_tokens`` of trailing
  sentences repeated at the start of the next chunk. No overlap across sections.
- A single block larger than the cap is split by sentences; a table larger than the cap is kept
  whole (never cut a table) and reported as a warning.
- Every chunk starts with its heading path ("Title > Section"), which carries the topic.

Token counts use the embedding model's tokenizer when available (``ModelTokenCounter``), else a
deterministic approximation (``ApproxTokenCounter``). The counter's name is part of the chunker
version, so changing it forces a full re-ingest.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from knowledge.config import ChunkingConfig
from knowledge.models import Chunk, chunk_id

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")


class TokenCounter(Protocol):
    name: str

    def count(self, text: str) -> int: ...


class ApproxTokenCounter:
    """Deterministic stand-in for a WordPiece tokenizer: long words count as several tokens."""

    name = "approx-v1"

    def count(self, text: str) -> int:
        return sum(max(1, math.ceil(len(t) / 6)) if t[0].isalnum() else 1
                   for t in re.findall(r"\w+|[^\w\s]", text))


class ModelTokenCounter:
    """The embedding model's own tokenizer (``tokenizer.json`` from the downloaded model)."""

    def __init__(self, tokenizer_json: Path, name: str):
        from tokenizers import Tokenizer

        self._tok = Tokenizer.from_file(str(tokenizer_json))
        self._tok.no_truncation()
        self.name = name

    def count(self, text: str) -> int:
        return len(self._tok.encode(text, add_special_tokens=False).ids)


@dataclass
class Section:
    path: list[str]
    body: str


@dataclass
class ChunkResult:
    chunks: list[Chunk]
    warnings: list[str] = field(default_factory=list)


def parse_sections(markdown: str, title: str) -> list[Section]:
    """Split Markdown into sections with their heading path. Text before the first heading
    belongs to the document title. Headings inside fenced code blocks are ignored."""
    sections: list[Section] = []
    stack: list[tuple[int, str]] = []
    body: list[str] = []
    in_fence = False

    def flush() -> None:
        text = "\n".join(body).strip()
        if text:
            path = [h for _, h in stack]
            if not stack or stack[0][0] > 1:      # no H1 above: the manifest title is the root
                path = [title, *path]
            sections.append(Section(path, text))
        body.clear()

    for line in markdown.split("\n"):
        if line.strip().startswith("```"):
            in_fence = not in_fence
        m = None if in_fence else HEADING_RE.match(line)
        if m:
            flush()
            level, heading = len(m.group(1)), m.group(2).strip()
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, heading))
        else:
            body.append(line)
    flush()
    return sections


def _blocks(body: str) -> list[str]:
    """Paragraphs, list items and whole tables, in order."""
    blocks: list[str] = []
    for para in re.split(r"\n\s*\n", body):
        lines = para.split("\n")
        if all(ln.lstrip().startswith("|") for ln in lines if ln.strip()):
            blocks.append(para.strip())                    # a table stays one block
        elif sum(ln.lstrip().startswith(("- ", "* ", "1.")) for ln in lines) > 1:
            items: list[str] = []
            for ln in lines:
                if ln.lstrip().startswith(("- ", "* ")) or re.match(r"\s*\d+\.\s", ln) or not items:
                    items.append(ln)
                else:
                    items[-1] += "\n" + ln
            blocks.extend(i.strip() for i in items)
        elif para.strip():
            blocks.append(para.strip())
    return blocks


class Chunker:
    def __init__(self, cfg: ChunkingConfig, counter: TokenCounter | None = None):
        self.cfg = cfg
        self.counter = counter or ApproxTokenCounter()

    @property
    def version(self) -> str:
        c = self.cfg
        return f"{c.version}/{c.max_tokens}-{c.overlap_tokens}/{self.counter.name}"

    def chunk(self, markdown: str, *, title: str, collection: str, doc_id: str,
              version: int) -> ChunkResult:
        out: list[tuple[str, str]] = []     # (section path, text)
        warnings: list[str] = []
        for sec in parse_sections(markdown, title):
            path = " > ".join(sec.path)
            for piece in self._split(sec.body, path, warnings):
                out.append((path, f"{path}\n\n{piece}"))
        chunks = [Chunk(chunk_id=chunk_id(collection, doc_id, version, n), collection=collection,
                        doc_id=doc_id, chunk_n=n, section=path, text=text,
                        n_tokens=self.counter.count(text))
                  for n, (path, text) in enumerate(out, start=1)]
        return ChunkResult(chunks, warnings)

    # -- internals --
    def _split(self, body: str, path: str, warnings: list[str]) -> list[str]:
        budget = self.cfg.max_tokens - self.counter.count(path) - 2
        if self.counter.count(body) <= budget:
            return [body]
        units: list[str] = []
        for block in _blocks(body):
            if self.counter.count(block) <= budget:
                units.append(block)
            elif block.lstrip().startswith("|"):
                warnings.append(
                    f"table in '{path}' exceeds {self.cfg.max_tokens} tokens; kept whole")
                units.append(block)
            else:
                units.extend(self._sentences(block, budget))
        return self._pack(units, budget)

    def _sentences(self, block: str, budget: int) -> list[str]:
        """Split an oversized block into sentence groups that fit the budget."""
        groups, cur = [], ""
        for sent in SENTENCE_SPLIT.split(block):
            cand = f"{cur} {sent}".strip()
            if cur and self.counter.count(cand) > budget:
                groups.append(cur)
                cur = sent
            else:
                cur = cand
        if cur:
            groups.append(cur)
        final = []
        for g in groups:                    # a single huge "sentence": hard split on words
            if self.counter.count(g) <= budget:
                final.append(g)
                continue
            words, buf = g.split(), []
            for w in words:
                if buf and self.counter.count(" ".join([*buf, w])) > budget:
                    final.append(" ".join(buf))
                    buf = []
                buf.append(w)
            if buf:
                final.append(" ".join(buf))
        return final

    def _pack(self, units: list[str], budget: int) -> list[str]:
        """Greedy packing toward ``min_split_tokens``..``budget``.

        When the current chunk is still below the target and the next paragraph does not fit, the
        paragraph's leading sentences fill the gap and the rest is carried forward (tables are
        never split). The next chunk starts with ~overlap_tokens of trailing sentences.
        """
        chunks: list[str] = []
        cur: list[str] = []
        queue = list(units)
        while queue:
            unit = queue.pop(0)
            cand = "\n\n".join([*cur, unit])
            if not cur or self.counter.count(cand) <= budget:
                cur.append(unit)
                continue
            if (self.counter.count("\n\n".join(cur)) < self.cfg.min_split_tokens
                    and not unit.lstrip().startswith("|")):
                head, rest = self._fill(cur, unit, budget)
                if head:
                    cur.append(head)
                    if rest:
                        queue.insert(0, rest)
                    continue
            chunks.append("\n\n".join(cur))
            overlap = self._tail(cur[-1])
            cur = ([overlap, unit] if overlap and self.counter.count(f"{overlap}\n\n{unit}")
                   <= budget else [unit])
        if cur:
            chunks.append("\n\n".join(cur))
        # merge a tiny last chunk into the previous one when both fit (avoid stub chunks)
        if len(chunks) > 1 and self.counter.count(chunks[-1]) < self.cfg.min_split_tokens // 2:
            merged = f"{chunks[-2]}\n\n{chunks[-1]}"
            if self.counter.count(merged) <= budget:
                chunks[-2:] = [merged]
        return chunks

    def _fill(self, cur: list[str], unit: str, budget: int) -> tuple[str, str]:
        """Leading sentences of ``unit`` that still fit after ``cur``; returns (head, rest)."""
        sents = SENTENCE_SPLIT.split(unit)
        taken: list[str] = []
        for sent in sents:
            if self.counter.count("\n\n".join([*cur, " ".join([*taken, sent])])) > budget:
                break
            taken.append(sent)
        return " ".join(taken), " ".join(sents[len(taken):])

    def _tail(self, block: str) -> str:
        """Trailing whole sentences of ``block`` totalling at most ``overlap_tokens``."""
        if self.cfg.overlap_tokens == 0 or block.lstrip().startswith("|"):
            return ""
        tail: list[str] = []
        for sent in reversed(SENTENCE_SPLIT.split(block)):
            if self.counter.count(" ".join([sent, *tail])) > self.cfg.overlap_tokens:
                break
            tail.insert(0, sent)
        return " ".join(tail)
