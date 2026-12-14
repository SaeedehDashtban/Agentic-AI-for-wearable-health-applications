"""Loaders and cleaning: MD / HTML / PDF -> cleaned Markdown with headings."""

import pytest
from kb_helpers import make_pdf

from knowledge.ingest.clean import drop_page_furniture, normalize
from knowledge.ingest.loaders import UnsupportedFormat, html_to_markdown, load


def test_normalize_unicode_spacing_and_zero_width():
    out = normalize("eﬃcient​  text\r\n\r\n\r\n\r\nnext line   \n")
    assert out == "efficient text\n\nnext line\n"


def test_markdown_loaded_as_is(tmp_path):
    p = tmp_path / "a.md"
    p.write_text("# Title\n\n## Section\nBody text.\n")
    d = load(p, "a")
    assert d.format == "md" and "## Section" in d.text and d.warnings == []
    assert len(d.file_sha256) == 64


def test_html_to_markdown_keeps_structure_and_drops_boilerplate():
    html = """<html><head><style>p{}</style><script>alert('x')</script></head><body>
      <nav>Home | About</nav>
      <h1>Guide</h1><p>Heart&nbsp;rate is   measured &amp; stored.</p>
      <h2>Units</h2><ul><li>bpm</li><li>steps/min</li></ul>
      <table><tr><th>Modality</th><th>Unit</th></tr><tr><td>EDA</td><td>µS</td></tr></table>
      <footer>© 2026</footer></body></html>"""
    md = normalize(html_to_markdown(html))
    assert "# Guide" in md and "## Units" in md
    assert "Heart rate is measured & stored." in md
    assert "- bpm" in md and "- steps/min" in md
    assert "| Modality | Unit |" in md and "|---|---|" in md
    assert "| EDA | \u03bcS |" in md        # NFKC maps the micro sign (U+00B5) to Greek mu
    for junk in ("alert", "Home | About", "©", "p{}"):
        assert junk not in md


def test_pdf_headings_furniture_and_hyphenation(tmp_path):
    p = tmp_path / "g.pdf"
    make_pdf(p, [
        ["Synthetic Guideline Header", "1 Introduction",
         "Wearable devices record heart rate continu-", "ously during the day.", "Page 1 of 3"],
        ["Synthetic Guideline Header", "2 Resting Heart Rate",
         "Resting heart rate is measured during sleep.", "- a bullet item", "Page 2 of 3"],
        ["Synthetic Guideline Header", "2.1 Night Window",
         "The night window runs from midnight to six.", "Page 3 of 3"],
    ])
    d = load(p, "g")
    assert d.format == "pdf"
    assert "## 1 Introduction" in d.text and "### 2.1 Night Window" in d.text
    assert "continuously during the day." in d.text                 # hyphenation re-joined
    assert "Synthetic Guideline Header" not in d.text               # running header removed
    assert "Page 1 of 3" not in d.text                              # page numbers removed
    assert "- a bullet item" in d.text


def test_page_furniture_needs_repetition():
    pages = ["Header\nUnique A\n1", "Header\nUnique B\n2", "Header\nUnique C\n3"]
    assert drop_page_furniture(pages) == ["Unique A", "Unique B", "Unique C"]
    assert drop_page_furniture(["Only page\nText"]) == ["Only page\nText"]   # < 3 pages: kept


def test_unsupported_format_and_no_headings_warning(tmp_path):
    (tmp_path / "x.docx").write_bytes(b"PK")
    with pytest.raises(UnsupportedFormat):
        load(tmp_path / "x.docx", "x")
    (tmp_path / "plain.md").write_text("Just a paragraph without headings.\n")
    assert any("no headings" in w for w in load(tmp_path / "plain.md", "plain").warnings)
