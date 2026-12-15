#!/usr/bin/env bash
# Prototype 2 live demo: one patient-week in P1 and P2, the cited report, the trace viewer, and
# the P1-vs-P2 comparison. Synthetic data only. LLM off by default: no network, no Gemini quota,
# identical output every time.
#
#   bash scripts/demo.sh                 # interactive (press Enter between steps)
#   bash scripts/demo.sh --setup         # first time: generate cohort, build index, backfill history
#   bash scripts/demo.sh --no-pause --no-open --llm mock --patient SYN-0002 --review
#
# Options:
#   --patient ID     demo patient (default SYN-0009: 3 findings + an earlier reviewed week)
#   --week ISO       week (default 2026-W10)
#   --llm off|mock   narrative source (default off; mock = simulated LLM, still offline)
#   --cohort DIR     generated cohort (default data/synthetic/default)
#   --out DIR        demo output (default reports/demo, gitignored)
#   --setup          create whatever is missing (cohort, knowledge index, history for the patient)
#   --review         finish by signing the P2 report with agent.review (human-review step)
#   --no-pause       run straight through
#   --no-open        print file paths instead of opening them
# Respects AGENT_CONFIG (an alternative agent.toml), e.g. for tests.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
# Find the code in src/ even without `pip install -e .` (fresh clone, CI).
export PYTHONPATH="$ROOT/src:$ROOT${PYTHONPATH:+:$PYTHONPATH}"
PY="${PYTHON:-}"
if [[ -z "$PY" ]]; then
  if [[ -x "$ROOT/.venv/bin/python" ]]; then PY="$ROOT/.venv/bin/python"; else PY="python3"; fi
fi

PATIENT="SYN-0009"; WEEK="2026-W10"; LLM="off"; COHORT="data/synthetic/default"
OUT="reports/demo"; SETUP=0; REVIEW=0; PAUSE=1; OPEN=1
while [[ $# -gt 0 ]]; do
  case "$1" in
    --patient) PATIENT="$2"; shift 2 ;;
    --week) WEEK="$2"; shift 2 ;;
    --llm) LLM="$2"; shift 2 ;;
    --cohort) COHORT="$2"; shift 2 ;;
    --out) OUT="$2"; shift 2 ;;
    --setup) SETUP=1; shift ;;
    --review) REVIEW=1; shift ;;
    --no-pause) PAUSE=0; shift ;;
    --no-open) OPEN=0; shift ;;
    -h|--help) sed -n '2,22p' "$0"; exit 0 ;;
    *) echo "unknown option: $1 (see --help)" >&2; exit 2 ;;
  esac
done
case "$LLM" in off|mock) ;; *) echo "--llm must be off or mock (the demo never needs a network)" >&2; exit 2 ;; esac

bold() { printf '\n\033[1m%s\033[0m\n' "$*"; }
step() { bold "── $* ──"; }
fail() { printf '\n\033[31mdemo stopped: %s\033[0m\n' "$*" >&2; exit 1; }
setup_failed() {  # show why a setup step failed, then stop
  printf '\n   last lines of %s:\n' "$LOG" >&2
  tail -n 20 "$LOG" | sed 's/^/   | /' >&2
  fail "$1"
}
pause() { if [[ $PAUSE -eq 1 ]]; then read -r -p "   [Enter] to continue " _ || true; fi; }
show() {  # open a file, or print its path
  if [[ $OPEN -eq 1 ]] && command -v open >/dev/null 2>&1; then open "$1"
  elif [[ $OPEN -eq 1 ]] && command -v xdg-open >/dev/null 2>&1; then xdg-open "$1" >/dev/null 2>&1 &
  else echo "   → $1"; fi
}

# ---------------------------------------------------------------- 0. preflight
step "0. Preflight (synthetic data only)"
mkdir -p "$OUT"
LOG="$OUT/setup.log"; : >"$LOG"
history_weeks() {
  "$PY" -c "import json,sys; print(json.load(open('$COHORT/manifest.json')).get('history_weeks', 0))" \
    2>/dev/null || echo "-1"
}
if [[ "$(history_weeks)" -lt 1 ]]; then
  if [[ $SETUP -eq 1 ]]; then
    echo "   generating the cohort with history weeks into $COHORT ..."
    "$PY" -m sandbox.generator --cohort sandbox/cohorts/default.json --out "$COHORT" >>"$LOG" 2>&1 \
      || setup_failed "cohort generation failed"
  else
    fail "no generated cohort with history in $COHORT. Run with --setup, or: python -m sandbox.generator"
  fi
fi
echo "   cohort: $COHORT ($(history_weeks) history weeks)"

if ! "$PY" -m knowledge.ingest --all --check >>"$LOG" 2>&1; then
  if [[ $SETUP -eq 1 ]]; then
    echo "   building the knowledge index ..."
    "$PY" -m knowledge.ingest --all >>"$LOG" 2>&1 || setup_failed "knowledge ingest failed"
  else
    fail "knowledge index missing or stale. Run with --setup, or: python -m knowledge.ingest --all"
  fi
fi
echo "   knowledge index: up to date"

HIST="$("$PY" -m knowledge.history show --patient "$PATIENT" 2>/dev/null | grep -c "accepted" || true)"
if [[ "$HIST" -eq 0 ]]; then
  if [[ $SETUP -eq 1 ]]; then
    echo "   backfilling 4 earlier weeks for $PATIENT (LLM off, SIMULATED review) ..."
    "$PY" -m knowledge.history backfill --local "$COHORT" --patient "$PATIENT" >>"$LOG" 2>&1 \
      || setup_failed "history backfill failed"
    HIST="$("$PY" -m knowledge.history show --patient "$PATIENT" 2>/dev/null | grep -c "accepted" || true)"
  else
    fail "no stored history for $PATIENT. Run with --setup, or: python -m knowledge.history backfill"
  fi
fi
echo "   patient history: $HIST accepted earlier weeks for $PATIENT (simulated review)"
pause

# ---------------------------------------------------------------- 1-2. the two runs
run_mode() {  # $1 = p1|p2 ; prints the run directory
  local mode="$1" log="$OUT/$1.json"
  "$PY" -m agent.run --patient "$PATIENT" --week "$WEEK" --llm "$LLM" --mode "$mode" \
    --local "$COHORT" --out "$OUT/$mode" --requested-by "demo" >"$log" 2>"$OUT/$mode.err" \
    || fail "$mode run failed (see $OUT/$mode.err)"
  "$PY" -c "import json; print(json.load(open('$log'))['files']['trace'].rsplit('/trace', 1)[0])"
}

step "1. Prototype 1: $PATIENT, $WEEK (rules + guardrail, no knowledge base)"
P1_DIR="$(run_mode p1)"
echo "   report: $P1_DIR/report.md"
"$PY" -c "
import json; r=json.load(open('$P1_DIR/report.json'))
print('   attention:', r['overview']['attention_level'])
for a in r['anomalies']: print(f\"   {a['anomaly_id']} {a['type']} ({a['severity']}, rule {a['rule_id']})\")
for i in r['data_quality']: print(f\"   {i['issue_id']} {i['type']} ({i['device']})\")"
pause

step "2. Prototype 2: the same week, with cited background and earlier weeks"
P2_DIR="$(run_mode p2)"
grep -q "## Background and context (cited)" "$P2_DIR/report.md" \
  || fail "P2 report has no cited background section"
awk '/^## Background and context \(cited\)/{f=1} /^## Questions for the clinician/{f=0} f' \
  "$P2_DIR/report.md" | sed 's/^/   /'
show "$P2_DIR/report.md"
pause

# ---------------------------------------------------------------- 3. trace viewer
step "3. Trace viewer: every node, tool call, retrieval (chunk ids + scores) and LLM call"
[[ -f "$P2_DIR/trace/trace.html" ]] || fail "no trace viewer in $P2_DIR/trace"
"$PY" -c "
import json
ev=[json.loads(l) for l in open('$P2_DIR/trace/audit.jsonl')]
for e in ev:
    if e['event']=='retrieval':
        res=', '.join(f\"{x['id']} ({x['score']:.2f})\" for x in e['results']) or e.get('error') or 'no results'
        print(f\"   {e['who']['node']:<17} {e['what']['tool']:<20} {','.join(e['collections'])}: {res}\")"
show "$P2_DIR/trace/trace.html"
pause

# ---------------------------------------------------------------- 4. comparison
step "4. P1 vs P2: same flags, more evidence"
"$PY" - "$P1_DIR" "$P2_DIR" <<'EOF' || fail "P1 and P2 flags differ (this must never happen)"
import json, sys
from pathlib import Path

def load(d):
    d = Path(d)
    r = json.loads((d / "report.json").read_text())
    s = json.loads((d / "run_summary.json").read_text())
    spans = [json.loads(x) for x in (d / "trace" / "spans.jsonl").read_text().splitlines() if x]
    root = next(x for x in spans if x["parent_id"] is None)
    ev = [json.loads(x) for x in (d / "trace" / "audit.jsonl").read_text().splitlines() if x]
    k = r.get("knowledge") or {}
    return {
        "flags": [(a["type"], a["start_utc"], a["end_utc"], a["severity"]) for a in r["anomalies"]],
        "Anomalies": len(r["anomalies"]),
        "Data-quality issues": len(r["data_quality"]),
        "Attention level": r["overview"]["attention_level"],
        "Cited explanations": len(k.get("explanations", [])),
        "Citations": sum(len(e["citations"]) for e in k.get("explanations", [])),
        "Earlier weeks cited": len(k.get("history", [])),
        "Retrievals": sum(e["event"] == "retrieval" for e in ev),
        "Tool calls": s["tool_calls"],
        "Run time (ms)": round((root["end_ns"] - root["start_ns"]) / 1e6),
        "Guardrail": "pass" if not s["errors"] else "errors",
    }

p1, p2 = load(sys.argv[1]), load(sys.argv[2])
same = p1["flags"] == p2["flags"]
print(f"   {'':<22}{'P1':>15}{'P2':>15}")
for key in [k for k in p1 if k != "flags"]:
    print(f"   {key:<22}{str(p1[key]):>15}{str(p2[key]):>15}")
print(f"\n   Flags identical in P1 and P2: {'YES' if same else 'NO'}"
      " (retrieval can only attach references, never change a flag)")
sys.exit(0 if same else 1)
EOF
FIG="eval/reports/figures/p2_cost_b.svg"
[[ -f "$FIG" ]] || FIG="eval/reports/figures/p1_vs_p2_condition_a.svg"
if [[ -f "$FIG" ]]; then echo "   evaluation chart (all patients):"; show "$FIG"; fi
[[ -f eval/reports/prototype2.md ]] && echo "   full evaluation: eval/reports/prototype2.md"

# ---------------------------------------------------------------- 5. human review (optional)
if [[ $REVIEW -eq 1 ]]; then
  pause
  step "5. Human review: a named reviewer signs the P2 report"
  "$PY" -m agent.review --run-dir "$P2_DIR" --decision accepted --reviewer "Dr Demo" \
    >/dev/null 2>"$OUT/review.err" || fail "review failed (see $OUT/review.err)"
  head -1 "$P2_DIR/report.md" | sed 's/^/   /'
fi

bold "Demo finished. Outputs in $OUT/  (P1: $P1_DIR · P2: $P2_DIR)"
