"""Helpers for knowledge-base tests. All offline: hash embedder, a Chroma store in a temp
folder per test (in-process Chroma clients share state, so tests never use ephemeral mode)."""

from __future__ import annotations

from pathlib import Path

from knowledge.config import REPO_ROOT, ChunkingConfig, CollectionConfig, KnowledgeConfig

SEED = REPO_ROOT / "data" / "kb_sources"


def make_cfg(tmp: Path) -> KnowledgeConfig:
    return KnowledgeConfig(
        sources_dir=tmp / "kb_sources", audit_log=tmp / "kb" / "audit.jsonl", embedder="hash",
        embedding_model="hash", embedding_batch_size=8, model_cache_dir=tmp / "kb" / "models",
        embedding_cache=tmp / "kb" / "cache.sqlite", store="persistent",
        store_path=tmp / "kb" / "chroma", store_host="127.0.0.1", store_port=8001,
        chunking=ChunkingConfig(version="heading-v1", max_tokens=350, min_split_tokens=250,
                                overlap_tokens=50),
        collections={
            "clinical_guidelines": CollectionConfig(scope="shared",
                                                    allowed_classifications=["public"]),
            "agent_rules": CollectionConfig(scope="shared",
                                            allowed_classifications=["public", "internal"]),
            "platform_docs": CollectionConfig(scope="shared",
                                              allowed_classifications=["public", "internal"]),
            "testdocs": CollectionConfig(scope="shared",
                                         allowed_classifications=["public", "internal"]),
        })


def doc_entry(doc_id: str, file: str, *, version: int = 1, classification: str = "internal",
              review_by: str = "2099-01-01", title: str | None = None) -> str:
    return (f'\n[[documents]]\ndoc_id = "{doc_id}"\nfile = "{file}"\n'
            f'title = "{title or doc_id}"\nsource = "test fixture"\nlicense = "test"\n'
            f'classification = "{classification}"\nversion = {version}\ndate = 2026-01-01\n'
            f"review_by = {review_by}\n")


def write_collection(cfg: KnowledgeConfig, name: str, docs: dict[str, str],
                     entries: list[str]) -> Path:
    folder = cfg.sources_dir / name
    folder.mkdir(parents=True, exist_ok=True)
    for fname, text in docs.items():
        (folder / fname).write_text(text, encoding="utf-8")
    (folder / "MANIFEST.toml").write_text(f'collection = "{name}"\n' + "".join(entries),
                                          encoding="utf-8")
    return folder


def make_pdf(path: Path, pages: list[list[str]]) -> None:
    """Write a minimal valid text PDF (Helvetica, one text line per entry) without dependencies."""
    objs: list[bytes] = []
    n_pages = len(pages)
    page_ids = [3 + 2 * i for i in range(n_pages)]
    objs.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{p} 0 R" for p in page_ids).encode()
    objs.append(b"<< /Type /Pages /Kids [" + kids + b"] /Count " + str(n_pages).encode() + b" >>")
    font_id = 3 + 2 * n_pages
    for i, lines in enumerate(pages):
        ops = ["BT", "/F1 11 Tf", "14 TL", "72 760 Td"]
        for ln in lines:
            esc = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops.append(f"({esc}) Tj T*")
        ops.append("ET")
        stream = "\n".join(ops).encode("latin-1")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents "
                    f"{page_ids[i] + 1} 0 R /Resources << /Font << /F1 {font_id} 0 R >> >> >>"
                    .encode())
        objs.append(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream
                    + b"\nendstream")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))
