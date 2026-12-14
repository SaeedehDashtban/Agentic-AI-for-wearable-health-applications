"""Loaders: Markdown, HTML and PDF -> cleaned Markdown with headings (knowledge-base.md §4, "load").

- Markdown is read as is.
- HTML is converted with the standard-library parser: h1-h6 -> '#', paragraphs, list items, tables
  (as Markdown rows); script/style/nav/header/footer/aside are dropped.
- PDF text comes from ``pypdf``, which has no heading structure. Headings are therefore *detected*:
  numbered lines ("2.1 Resting heart rate") and short Title Case lines become headings; wrapped
  lines are re-joined into paragraphs; running headers/footers and page numbers are removed.
  This is a heuristic (documented limitation): badly structured PDFs fall back to paragraph splits.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

from knowledge.ingest.clean import drop_page_furniture, normalize
from knowledge.models import LoadedDoc, sha256_bytes

SUPPORTED = {".md": "md", ".markdown": "md", ".html": "html", ".htm": "html", ".pdf": "pdf"}


class UnsupportedFormat(ValueError):
    pass


def load(path: Path, doc_id: str) -> LoadedDoc:
    fmt = SUPPORTED.get(path.suffix.lower())
    if fmt is None:
        raise UnsupportedFormat(f"{path.name}: unsupported format (use .md, .html or .pdf)")
    raw = path.read_bytes()
    warnings: list[str] = []
    if fmt == "md":
        text = raw.decode("utf-8")
    elif fmt == "html":
        text = html_to_markdown(raw.decode("utf-8", errors="replace"))
    else:
        text, warnings = pdf_to_markdown(path)
    text = normalize(text)
    if not re.search(r"^#{1,6} ", text, flags=re.M):
        warnings.append("no headings found: chunks fall back to paragraph splits")
    return LoadedDoc(doc_id=doc_id, format=fmt, text=text, file_sha256=sha256_bytes(raw),
                     warnings=warnings)


# ---------------------------------------------------------------- HTML

class _HtmlToMarkdown(HTMLParser):
    SKIP = {"script", "style", "nav", "header", "footer", "aside", "noscript", "form"}
    BLOCK = {"p", "div", "section", "article", "main", "blockquote", "pre", "ul", "ol", "table"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip_depth = 0
        self.row: list[str] | None = None
        self.cell: list[str] | None = None
        self.rows_in_table = 0

    def _emit(self, s: str) -> None:
        if self.cell is not None:
            self.cell.append(s)
        else:
            self.out.append(s)

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip_depth += 1
        if self.skip_depth:
            return
        if re.fullmatch(r"h[1-6]", tag):
            self.out.append("\n\n" + "#" * int(tag[1]) + " ")
        elif tag == "li":
            self.out.append("\n- ")
        elif tag == "br":
            self._emit("\n")
        elif tag == "table":
            self.rows_in_table = 0
            self.out.append("\n\n")
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.cell = []
        elif tag in self.BLOCK:
            self.out.append("\n\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth:
            return
        if tag in ("td", "th") and self.row is not None and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()).replace("|", "\\|"))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.out.append("| " + " | ".join(self.row) + " |\n")
            if self.rows_in_table == 0:
                self.out.append("|" + "---|" * len(self.row) + "\n")
            self.rows_in_table += 1
            self.row = None
        elif re.fullmatch(r"h[1-6]", tag) or tag in self.BLOCK:
            self.out.append("\n\n")

    def handle_data(self, data):
        if not self.skip_depth:
            self._emit(data if self.cell is not None else re.sub(r"\s+", " ", data))


def html_to_markdown(html: str) -> str:
    parser = _HtmlToMarkdown()
    parser.feed(html)
    parser.close()
    lines = [ln.strip() if not ln.lstrip().startswith("|") else ln.rstrip()
             for ln in "".join(parser.out).split("\n")]
    return "\n".join(lines)


# ---------------------------------------------------------------- PDF

NUMBERED_HEADING = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s+([A-Z][^.!?]{1,90})$")
SENTENCE_END = re.compile(r"[.!?:;)\]]$")


def _is_title_line(line: str, next_line: str) -> bool:
    words = line.split()
    if not 1 <= len(words) <= 8 or SENTENCE_END.search(line) or not next_line:
        return False
    capitalised = sum(w[0].isupper() for w in words if w[0].isalpha())
    alpha_words = sum(w[0].isalpha() for w in words)
    return alpha_words > 0 and capitalised / alpha_words >= 0.6 and not line.startswith(("-", "•"))


def pdf_to_markdown(path: Path) -> tuple[str, list[str]]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    pages = drop_page_furniture([page.extract_text() or "" for page in reader.pages])
    warnings = [] if any(p.strip() for p in pages) else ["no extractable text (scanned PDF?)"]
    lines = [ln.strip() for p in pages for ln in p.split("\n")]
    lines = [ln for ln in lines if ln]
    out: list[str] = []
    para: list[str] = []

    def flush() -> None:
        if para:
            out.append(re.sub(r"(\w)- (\w)", r"\1\2", " ".join(para)))   # re-join hyphenation
            para.clear()

    for i, line in enumerate(lines):
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        m = NUMBERED_HEADING.match(line)
        if m and len(line.split()) <= 12:
            flush()
            out.append("#" * min(m.group(1).count(".") + 2, 6) + " " + line)
        elif _is_title_line(line, nxt):
            flush()
            out.append("## " + line)
        elif line.startswith(("•", "- ", "* ")):
            flush()
            out.append("- " + line.lstrip("•-* ").strip())
        else:
            para.append(line)
            if SENTENCE_END.search(line):
                flush()
    flush()
    return "\n\n".join(out), warnings
