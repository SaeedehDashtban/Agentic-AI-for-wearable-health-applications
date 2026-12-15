"""Run viewer: turn one run's trace into a self-contained HTML page and a Markdown summary.

    python -m agent.trace_view reports/<run_id>          # writes trace/trace.html + trace/trace.md
    python -m agent.run ...                               # does the same automatically

Inputs (all inside the run directory): ``trace/spans.jsonl`` (OpenTelemetry spans, ADR 0014),
``trace/audit.jsonl`` (retrieval and guardrail events) and ``run_summary.json``.
The HTML needs no network and no JavaScript library: inline CSS, light and dark mode, a waterfall
of the run (node, tool, retrieval and LLM spans, with native hover tooltips) and tables for the same
data. Every value is HTML-escaped. Synthetic data only; no patient values are in the trace.
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from pathlib import Path

from agent.tracing import load_spans

KINDS = {  # categorical slots 1-4 of the reference palette, validated light + dark
    "node": ("Node", "#257de0", "#338ced"),
    "tool": ("Tool call", "#f47230", "#e76624"),
    "retrieval": ("Retrieval", "#00b894", "#00a888"),
    "llm": ("LLM call", "#f2a600", "#d28e05"),
}
CRITICAL = ("#dc3c3d", "#dc3c3d")


def kind_of(span: dict) -> str:
    name = span["name"]
    if name.startswith("llm:"):
        return "llm"
    if name.startswith("tool:"):
        return "retrieval" if "retrieval.query" in span["attributes"] else "tool"
    return "node"


def _tree(spans: list[dict]) -> list[tuple[int, dict]]:
    """Depth-first (depth, span) order, children by start time."""
    children: dict[str | None, list[dict]] = {}
    for s in sorted(spans, key=lambda s: s["start_ns"]):
        children.setdefault(s["parent_id"], []).append(s)
    out: list[tuple[int, dict]] = []

    def walk(pid: str | None, depth: int) -> None:
        for s in children.get(pid, []):
            out.append((depth, s))
            walk(s["span_id"], depth + 1)

    walk(None, 0)
    return out


def _events(run_dir: Path) -> list[dict]:
    path = run_dir / "trace" / "audit.jsonl"
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def collect(run_dir: Path) -> dict:
    spans = load_spans(run_dir / "trace" / "spans.jsonl")
    if not spans:
        raise FileNotFoundError(f"no spans in {run_dir / 'trace' / 'spans.jsonl'} "
                                "(runs before tracing was added have none)")
    root = next((s for s in spans if s["parent_id"] is None), spans[0])
    events = _events(run_dir)
    summary_path = run_dir / "run_summary.json"
    summary = json.loads(summary_path.read_text()) if summary_path.exists() else {}
    a = root["attributes"]
    return {
        "run": {"id": a.get("run.id"), "patient": a.get("run.patient_id"),
                "week": a.get("run.week"), "mode": a.get("run.mode"),
                "status": a.get("run.status"), "narrative": a.get("run.narrative_source"),
                "anomalies": a.get("run.anomalies"), "duration_ms": root["duration_ms"],
                "errors": summary.get("errors", []), "warnings": summary.get("warnings", [])},
        "root": root,
        "rows": _tree(spans),
        "nodes": [s for s in spans if s["name"].startswith("node:")],
        "tools": [s for s in spans if kind_of(s) == "tool"],
        "retrievals": [e for e in events if e.get("event") == "retrieval"],
        "llm": [s for s in spans if kind_of(s) == "llm"],
        "guardrail": [e for e in events if e.get("event") == "guardrail"],
    }


# ---------------------------------------------------------------- HTML

def _e(x) -> str:
    return html.escape("" if x is None else str(x))


def _ms(x) -> str:
    return "–" if x is None else (f"{x / 1000:.2f} s" if x >= 1000 else f"{x:.1f} ms")


def _tooltip(s: dict) -> str:
    attrs = "; ".join(f"{k}={v}" for k, v in s["attributes"].items())
    head = f"{s['name']} · {_ms(s['duration_ms'])} · {s['status']}"
    return head + (f" · {attrs}" if attrs else "")


def render_html(d: dict) -> str:
    r, root = d["run"], d["root"]
    t0, total = root["start_ns"], max(root["end_ns"] - root["start_ns"], 1)
    css_vars_light = "".join(f"--k-{k}:{v[1]};" for k, v in KINDS.items())
    css_vars_dark = "".join(f"--k-{k}:{v[2]};" for k, v in KINDS.items())
    rows = []
    for depth, s in d["rows"]:
        k = kind_of(s)
        left = 100 * (s["start_ns"] - t0) / total
        width = max(100 * (s["end_ns"] - s["start_ns"]) / total, 0.25)
        err = s["status"] == "ERROR"
        label = s["name"].split(":", 1)[-1] if s["name"] != "run_week" else "run_week"
        if k == "llm":
            label = f"LLM · {label}"
        rows.append(
            f'<div class="row" title="{_e(_tooltip(s))}">'
            f'<div class="lbl" style="padding-left:{depth * 14}px">'
            f'<span class="sw" style="background:var(--k-{k})"></span>{_e(label)}'
            + (' <span class="err">⚠ error</span>' if err else "") + "</div>"
            f'<div class="track"><div class="bar{" bar-err" if err else ""}" '
            f'style="left:{left:.3f}%;width:{width:.3f}%;background:var(--k-{k})"></div></div>'
            f'<div class="dur">{_ms(s["duration_ms"])}</div></div>')
    legend = "".join(f'<span class="leg"><span class="sw" style="background:var(--k-{k})"></span>'
                     f"{_e(v[0])}</span>" for k, v in KINDS.items())

    def table(head: list[str], body: list[list]) -> str:
        if not body:
            return '<p class="muted">None in this run.</p>'
        h = "".join(f"<th>{_e(c)}</th>" for c in head)
        b = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in body)
        return f"<table><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>"

    nodes = [[_e(s["name"][5:]), _ms(s["duration_ms"]),
              "⚠ error" if s["status"] == "ERROR" else "ok"] for s in d["nodes"]]
    tools = [[_e(s["attributes"].get("tool.call_id")), _e(s["attributes"].get("tool.node")),
              _e(s["attributes"].get("tool.name")), _e(s["attributes"].get("tool.status")),
              _e(s["attributes"].get("tool.items")), _ms(s["duration_ms"])] for s in d["tools"]]
    retr = []
    for e in d["retrievals"]:
        who, what = e.get("who", {}), e.get("what", {})
        res = "<br>".join(f"{_e(x['id'])} <span class='muted'>({x['score']:.3f})</span>"
                          for x in e.get("results", [])) or _e(e.get("error") or "no results")
        retr.append([_e(what.get("call_id")), _e(who.get("node")), _e(what.get("tool")),
                     _e(", ".join(e.get("collections", []))), _e(what.get("query")),
                     _e(e.get("status")), res])
    llm = [[_e(s["attributes"].get("llm.node")), _e(s["attributes"].get("llm.prompt_id")),
            _e(s["attributes"].get("gen_ai.request.model")),
            _e(s["attributes"].get("gen_ai.usage.input_tokens", "n/a")),
            _e(s["attributes"].get("gen_ai.usage.output_tokens", "n/a")),
            _ms(s["attributes"].get("llm.latency_ms"))] for s in d["llm"]]
    guard = [[_e(g.get("attempt")), _e(g.get("narrative_source")),
              "✅ pass" if g.get("passed") else "❌ issues",
              "<br>".join(_e(f"[{i['check']}] {i['location']}: {i['message']}")
                          for i in g.get("issues", [])[:6])] for g in d["guardrail"]]
    reported = [s for s in d["llm"] if "gen_ai.usage.input_tokens" in s["attributes"]]
    tokens_in = sum(s["attributes"]["gen_ai.usage.input_tokens"] for s in reported)
    tokens_out = sum(s["attributes"].get("gen_ai.usage.output_tokens", 0) for s in reported)
    stat = [("Status", r["status"]), ("Mode", r["mode"]), ("Total time", _ms(r["duration_ms"])),
            ("Anomalies", r["anomalies"]), ("Tool calls", len(d["tools"]) + len(d["retrievals"])),
            ("Retrievals", len(d["retrievals"])), ("LLM calls", len(d["llm"])),
            ("Tokens in / out", f"{tokens_in} / {tokens_out}" if reported else "n/a")]
    tiles = "".join(f'<div class="tile"><div class="tv">{_e(v)}</div><div class="tl">{_e(k)}</div>'
                    "</div>" for k, v in stat)
    problems = "".join(f"<li>{_e(x)}</li>" for x in r["errors"] + r["warnings"])
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Run trace · {_e(r['patient'])} · {_e(r['week'])}</title>
<style>
:root{{--s:#ffffff;--t1:#1f1f1f;--t2:#5c5c5c;--grid:#e6e6e6;--crit:{CRITICAL[0]};{css_vars_light}
color-scheme:light}}
@media (prefers-color-scheme: dark){{:root{{--s:#191919;--t1:#efefef;--t2:#9c9c9c;--grid:#333;
--crit:{CRITICAL[1]};{css_vars_dark}color-scheme:dark}}}}
body{{margin:0;padding:24px 32px;background:var(--s);color:var(--t1);
font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}}
h1{{font-size:20px;margin:0 0 4px}} h2{{font-size:16px;margin:28px 0 8px}}
.muted{{color:var(--t2)}} .tiles{{display:flex;flex-wrap:wrap;gap:12px;margin:16px 0}}
.tile{{border:1px solid var(--grid);border-radius:8px;padding:8px 14px;min-width:110px}}
.tv{{font-size:18px;font-weight:600}} .tl{{color:var(--t2);font-size:12px}}
.legend{{display:flex;gap:16px;margin:4px 0 10px;color:var(--t2)}}
.sw{{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px}}
.row{{display:grid;grid-template-columns:280px 1fr 80px;align-items:center;min-height:22px;
border-bottom:1px solid var(--grid)}} .row:hover{{background:color-mix(in srgb,var(--t1) 6%,
transparent)}}
.lbl{{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:13px}}
.track{{position:relative;height:12px}}
.bar{{position:absolute;top:0;height:12px;border-radius:0 4px 4px 0;min-width:2px}}
.bar-err{{outline:2px solid var(--crit);outline-offset:1px}}
.err{{color:var(--crit);font-weight:600}} .dur{{text-align:right;color:var(--t2);font-size:12px;
font-variant-numeric:tabular-nums}}
table{{border-collapse:collapse;width:100%;font-size:13px}}
th,td{{text-align:left;padding:5px 8px;border-bottom:1px solid var(--grid);vertical-align:top}}
th{{color:var(--t2);font-weight:600}} td{{font-variant-numeric:tabular-nums}}
</style></head><body>
<h1>Run trace: {_e(r['patient'])} · {_e(r['week'])}</h1>
<div class="muted">run {_e(r['id'])} · synthetic data · hover a bar for its details</div>
<div class="tiles">{tiles}</div>
{f'<h2>Errors and warnings</h2><ul>{problems}</ul>' if problems else ''}
<h2>Timeline</h2>
<div class="legend">{legend}</div>
{''.join(rows)}
<h2>Nodes</h2>{table(['Node', 'Duration', 'Status'], nodes)}
<h2>Data tool calls</h2>{table(['Call', 'Node', 'Tool', 'Status', 'Items', 'Duration'], tools)}
<h2>Retrievals (who · what · which collection · chunk ids and scores)</h2>
{table(['Call', 'Node', 'Tool', 'Collection(s)', 'Query', 'Status', 'Chunks (score)'], retr)}
<h2>LLM calls</h2>{table(['Node', 'Prompt', 'Model', 'Tokens in', 'Tokens out', 'Latency'], llm)}
<h2>Guardrail</h2>{table(['Attempt', 'Narrative', 'Result', 'Issues'], guard)}
</body></html>
"""


# ---------------------------------------------------------------- Markdown

def render_markdown(d: dict) -> str:
    r = d["run"]
    lines = [f"# Run trace: {r['patient']} · {r['week']}", "",
             f"run `{r['id']}` · mode {r['mode']} · status **{r['status']}** · "
             f"total {_ms(r['duration_ms'])} · narrative {r['narrative']}", "",
             "## Timeline", "", "```"]
    for depth, s in d["rows"]:
        mark = " ERROR" if s["status"] == "ERROR" else ""
        lines.append(f"{'  ' * depth}{s['name']:<{44 - 2 * depth}} {_ms(s['duration_ms']):>10}"
                     f"{mark}")
    lines += ["```", "", "## Retrievals", ""]
    if d["retrievals"]:
        lines += ["| Call | Node | Tool | Collection(s) | Query | Chunks (score) |",
                  "|---|---|---|---|---|---|"]
        for e in d["retrievals"]:
            what = e.get("what", {})
            chunks = ", ".join(f"`{x['id']}` ({x['score']:.3f})" for x in e.get("results", []))
            q = str(what.get("query", "")).replace("|", "\\|")
            lines.append(f"| {what.get('call_id')} | {e.get('who', {}).get('node')} | "
                         f"{what.get('tool')} | {', '.join(e.get('collections', []))} | {q} | "
                         f"{chunks or e.get('error') or 'none'} |")
    else:
        lines.append("None in this run.")
    lines += ["", "## LLM calls", ""]
    if d["llm"]:
        lines += ["| Node | Prompt | Model | Tokens in | Tokens out | Latency |",
                  "|---|---|---|---|---|---|"]
        for s in d["llm"]:
            a = s["attributes"]
            lines.append(f"| {a.get('llm.node')} | {a.get('llm.prompt_id')} | "
                         f"{a.get('gen_ai.request.model')} | "
                         f"{a.get('gen_ai.usage.input_tokens', 'n/a')} | "
                         f"{a.get('gen_ai.usage.output_tokens', 'n/a')} | "
                         f"{_ms(a.get('llm.latency_ms'))} |")
    else:
        lines.append("None in this run (LLM off).")
    return "\n".join(lines) + "\n"


def write_views(run_dir: Path) -> dict[str, Path]:
    d = collect(Path(run_dir))
    out = Path(run_dir) / "trace"
    paths = {"html": out / "trace.html", "md": out / "trace.md"}
    paths["html"].write_text(render_html(d), encoding="utf-8")
    paths["md"].write_text(render_markdown(d), encoding="utf-8")
    return paths


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m agent.trace_view",
                                 description="Write trace.html and trace.md for a run.")
    ap.add_argument("run_dir")
    args = ap.parse_args(argv)
    try:
        paths = write_views(Path(args.run_dir))
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"wrote {paths['html']} and {paths['md']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
