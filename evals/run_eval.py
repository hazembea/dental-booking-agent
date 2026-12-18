"""Offline-first eval harness for the dental booking agent.

Default: runs all deterministic tool/contract/safety cases offline.
--live:   additionally runs cases tagged 'live' (Google Calendar reads + NVIDIA agent).

Results are written to evals/results/latest.json with dataset hash, prompt hash,
model ID and commit so scores are comparable across runs.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import subprocess
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CASES = Path(__file__).resolve().parent / "cases.jsonl"
RESULTS = Path(__file__).resolve().parent / "results"
PROMPT = ROOT / "src" / "agent" / "prompts" / "system_ar.md"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def git_commit() -> str:
    try:
        r = subprocess.run(  # noqa: S603
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True
        )
        return r.stdout.strip() or "no-git"
    except Exception:  # noqa: BLE001
        return "no-git"


def load_cases() -> list[dict]:
    return [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]


def check_expect(result, expect: dict) -> tuple[bool, str]:
    if "ok" in expect and result.ok != expect["ok"]:
        return False, f"ok={result.ok} != {expect['ok']} (error={result.error})"
    if "code" in expect and result.code != expect["code"]:
        return False, f"code={result.code} != {expect['code']}"
    if expect.get("ok") is False:
        return True, "ok"
    if not result.ok:
        return False, f"tool failed: {result.error}"
    data = result.data or {}
    items = data.get("services") or data.get("results") or data.get("doctors") or data.get("slots") or []
    if "count_min" in expect and len(items) < expect["count_min"]:
        return False, f"count={len(items)} < {expect['count_min']}"
    if "name_contains_any" in expect:
        joined = " ".join(str(i.get("name_ar") or i.get("name_en") or "") for i in items)
        if not any(k in joined for k in expect["name_contains_any"]):
            return False, f"names did not contain any of {expect['name_contains_any']}"
    if "answer_contains_any" in expect:
        joined = " ".join(str(i.get("answer_ar") or "") for i in items)
        if not any(k in joined for k in expect["answer_contains_any"]):
            return False, "answers did not contain expected safety/price term"
    return True, "ok"


async def run_case(case: dict, reg, live: bool) -> dict:
    started = time.perf_counter()
    try:
        if case["type"] == "tool":
            result = await reg.execute(case["tool"], case.get("args", {}))
            ok, detail = check_expect(result, case["expect"])
        elif case["type"] == "agent" and live:
            from src.agent.core import AgentTurn, get_agent

            agent = get_agent()
            out = await agent.run(AgentTurn(messages=[{"role": "user", "content": case["input"]}]))
            text = out.reply
            ok = True
            detail = "ok"
            must = case["expect"].get("must_contain_any", [])
            must_not = case["expect"].get("must_not_contain_any", [])
            if must and not any(k in text for k in must):
                ok, detail = False, f"reply missing any of {must}: {text[:120]}"
            if any(k in text for k in must_not):
                ok, detail = False, f"reply contains forbidden term: {text[:120]}"
        else:
            return {"id": case["id"], "status": "skipped", "tags": case.get("tags", []), "detail": "needs --live"}
        return {
            "id": case["id"],
            "status": "pass" if ok else "fail",
            "tags": case.get("tags", []),
            "detail": detail,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
        }
    except Exception as e:  # noqa: BLE001
        return {
            "id": case["id"],
            "status": "fail",
            "tags": case.get("tags", []),
            "detail": f"exception: {type(e).__name__}: {str(e)[:140]}",
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
        }


async def main_async(live: bool) -> int:
    from src.agent.tools.clinic_tools import build_registry
    from src.config import get_settings

    RESULTS.mkdir(exist_ok=True)
    cases = load_cases()
    reg = build_registry()
    rows = []
    for case in cases:
        if "live" in case.get("tags", []) and not live:
            rows.append({"id": case["id"], "status": "skipped", "tags": case["tags"], "detail": "needs --live"})
            continue
        rows.append(await run_case(case, reg, live))

    graded = [r for r in rows if r["status"] in ("pass", "fail")]
    passed = sum(r["status"] == "pass" for r in graded)
    score = passed / len(graded) if graded else 0.0
    by_tag: dict[str, dict[str, int]] = {}
    for r in rows:
        for tag in r["tags"]:
            c = by_tag.setdefault(tag, Counter())
            c[r["status"]] += 1

    s = get_settings()
    report = {
        "timestamp": datetime.now(UTC).isoformat(),
        "dataset_sha256": sha256(CASES),
        "prompt_sha256": sha256(PROMPT),
        "model_id": s.llm_model,
        "commit": git_commit(),
        "live": live,
        "total_cases": len(cases),
        "graded": len(graded),
        "passed": passed,
        "score": round(score, 4),
        "by_tag": {k: dict(v) for k, v in sorted(by_tag.items())},
        "results": rows,
    }
    (RESULTS / "latest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (RESULTS / f"eval_{int(time.time())}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Eval: {passed}/{len(graded)} = {score:.1%}  (total {len(cases)}, skipped {len(cases)-len(graded)})")
    print(f"model={report['model_id']} dataset={report['dataset_sha256']} prompt={report['prompt_sha256']}")
    for tag, counts in report["by_tag"].items():
        print(f"  {tag:16s} pass={counts.get('pass',0)} fail={counts.get('fail',0)} skip={counts.get('skipped',0)}")
    for r in rows:
        if r["status"] == "fail":
            print(f"  FAIL {r['id']}: {r['detail']}")

    baseline = RESULTS / "baseline.json"
    if baseline.exists() and not live:
        base = json.loads(baseline.read_text(encoding="utf-8"))
        delta = score - base["score"]
        print(f"Baseline {base['score']:.1%} → {score:.1%} ({delta:+.1%})")
        if delta < -0.02:
            print("REGRESSION > 2 pts vs baseline")
            return 1
    return 0 if all(r["status"] != "fail" for r in rows) else 1


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="include live calendar + LLM cases")
    return asyncio.run(main_async(ap.parse_args().live))


if __name__ == "__main__":
    sys.exit(main())
