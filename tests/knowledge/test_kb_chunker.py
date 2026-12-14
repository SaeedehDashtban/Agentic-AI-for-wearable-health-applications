"""Chunker (ADR 0018): sizes, heading paths, overlap, tables, determinism."""

from knowledge.config import ChunkingConfig
from knowledge.ingest.chunker import ApproxTokenCounter, Chunker, parse_sections

CFG = ChunkingConfig(version="heading-v1", max_tokens=350, min_split_tokens=250, overlap_tokens=50)
COUNT = ApproxTokenCounter()


def sentence(i: int) -> str:
    return (f"Sentence number {i} describes how wearable heart rate samples are aggregated "
            f"into one minute values before the weekly analysis starts.")


LONG = "# Guide\n\n## Long section\n\n" + "\n\n".join(
    " ".join(sentence(10 * p + s) for s in range(6)) for p in range(8))


def chunks(md: str, chunker: Chunker | None = None):
    return (chunker or Chunker(CFG)).chunk(md, title="Guide", collection="c", doc_id="d", version=1)


def test_small_sections_are_one_chunk_each_with_heading_path():
    md = "# Guide\n\nIntro text.\n\n## A\nAlpha body.\n\n### A1\nNested body.\n\n## B\nBeta body.\n"
    r = chunks(md)
    assert [c.section for c in r.chunks] == ["Guide", "Guide > A", "Guide > A > A1", "Guide > B"]
    assert r.chunks[2].text == "Guide > A > A1\n\nNested body."
    assert [c.chunk_id for c in r.chunks] == [f"kb:c/d@1#{n}" for n in range(1, 5)]


def test_manifest_title_is_root_when_document_has_no_h1():
    assert [s.path for s in parse_sections("## X\nbody\n", "Doc")] == [["Doc", "X"]]


def test_long_section_split_within_size_limits():
    r = chunks(LONG)
    assert len(r.chunks) >= 3
    sizes = [COUNT.count(c.text) for c in r.chunks]
    assert max(sizes) <= CFG.max_tokens                                    # never above the cap
    assert all(s >= CFG.min_split_tokens for s in sizes[:-1])  # only the last may be short
    assert sizes[-1] >= 32                                                 # but never a stub
    assert all(c.n_tokens == COUNT.count(c.text) for c in r.chunks)
    assert all(c.text.startswith("Guide > Long section\n\n") for c in r.chunks)


def test_consecutive_split_chunks_overlap_by_whole_sentences():
    r = chunks(LONG)
    for a, b in zip(r.chunks, r.chunks[1:], strict=False):
        overlap = b.text.split("\n\n")[1]               # the block right after the heading path
        assert a.text.endswith(overlap)                    # repeated from the end of chunk a
        assert overlap.endswith(".") and COUNT.count(overlap) <= CFG.overlap_tokens


def test_split_chunks_reach_the_size_target():
    """ADR 0018: split chunks aim for 250..350 tokens (the last one may be shorter)."""
    sizes = [COUNT.count(c.text) for c in chunks(LONG).chunks]
    assert all(s >= CFG.min_split_tokens for s in sizes[:-1]), sizes


def test_no_overlap_when_disabled():
    cfg = CFG.model_copy(update={"overlap_tokens": 0})
    r = chunks(LONG, Chunker(cfg))
    joined = sum(len(c.text.split("\n\n", 1)[1]) for c in r.chunks)
    original = len(LONG.split("## Long section\n\n", 1)[1])
    assert abs(joined - original) < 10 * len(r.chunks)                    # nothing repeated


def test_table_is_never_split():
    rows = "\n".join(f"| metric {i} | value {i} | unit {i} | note about metric {i} |"
                     for i in range(80))
    md = f"# Guide\n\n## Table\n\n| a | b | c | d |\n|---|---|---|---|\n{rows}\n"
    r = chunks(md)
    tables = [c for c in r.chunks if "| metric 0 |" in c.text]
    assert len(tables) == 1 and "| metric 79 |" in tables[0].text
    assert any("kept whole" in w for w in r.warnings)


def test_oversized_paragraph_falls_back_to_sentences():
    md = "# Guide\n\n## One huge paragraph\n\n" + " ".join(sentence(i) for i in range(60))
    r = chunks(md)
    assert len(r.chunks) > 1 and max(COUNT.count(c.text) for c in r.chunks) <= CFG.max_tokens


def test_deterministic_and_versioned():
    assert [c.text for c in chunks(LONG).chunks] == [c.text for c in chunks(LONG).chunks]
    assert Chunker(CFG).version == "heading-v1/350-50/approx-v1"


def test_headings_inside_code_fences_are_ignored():
    md = "# Guide\n\n## Real\n```\n# not a heading\n```\nafter\n"
    assert [s.path for s in parse_sections(md, "Guide")] == [["Guide", "Real"]]
