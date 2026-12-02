"""Rescore saved benchmark traces offline. This script does not call a model."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
import sys

sys.path.insert(0, str(BACKEND))

from app.agent.evaluation import (  # noqa: E402
    aggregate,
    check_class,
    combine_scores,
    population_for_case,
    score_turn,
)

EVAL_ROOT = BACKEND / "data" / "evaluation"
QUESTIONS = json.loads((BACKEND / "data" / "agent_benchmark.json").read_text())["questions"]
QUESTION_BY_ID = {item["id"]: item for item in QUESTIONS}
RECOVERY = {
    "initial": [
        Path("/var/folders/df/38_gq5b511x3ty6xznf9m61m0000gn/T/finpilot-bench-6l9w714d/bench.db"),
        Path("/var/folders/df/38_gq5b511x3ty6xznf9m61m0000gn/T/finpilot-bench-wy5htu7s/bench.db"),
    ],
    "post-fix": [
        Path("/var/folders/df/38_gq5b511x3ty6xznf9m61m0000gn/T/finpilot-bench-xflbxim4/bench.db"),
        Path("/var/folders/df/38_gq5b511x3ty6xznf9m61m0000gn/T/finpilot-bench-u5zwwlv2/bench.db"),
    ],
}
SECRET_NEEDLES = ("sk-", "Bearer ", "FINPILOT_LLM_API_KEY", "api_key")


def main() -> int:
    initial_traces = _traces("initial")
    postfix_traces = _traces("post-fix")
    initial_original = json.loads((EVAL_ROOT / "initial" / "results.json").read_text())
    postfix_original = json.loads((EVAL_ROOT / "post-fix" / "results.json").read_text())
    initial_rows = _score("initial", initial_traces, initial_original)
    postfix_rows = _score("post-fix", postfix_traces, postfix_original)
    initial_summary = _finish("initial-rescored", initial_rows, "Initial outputs rescored with the revised evaluator. No model call.")
    postfix_summary = _finish("post-fix-rescored", postfix_rows, "Post-fix outputs scored with the revised evaluator. No model call.")
    (EVAL_ROOT / "comparison.md").write_text(_comparison(initial_original, postfix_original, initial_rows, postfix_rows, initial_summary, postfix_summary))
    print(f"initial-rescored completion {initial_summary['task_completion']}")
    print(f"post-fix-rescored completion {postfix_summary['task_completion']}")
    print(f"fallback initial {initial_summary['evidence_fallback']}")
    print(f"fallback post-fix {postfix_summary['evidence_fallback']}")
    return 0


def _traces(label: str) -> dict[str, Any]:
    path = EVAL_ROOT / label / "traces.json"
    if path.exists():
        return json.loads(path.read_text())
    payload = _export(label)
    rendered = json.dumps(payload, indent=2, ensure_ascii=False)
    for needle in SECRET_NEEDLES:
        if needle in rendered:
            raise RuntimeError(f"refusing to write traces containing {needle}")
    path.write_text(rendered + "\n")
    return payload


def _export(label: str) -> dict[str, Any]:
    cases: dict[str, Any] = {}
    tool_calls = 0
    for database in RECOVERY[label]:
        if not database.exists():
            raise RuntimeError(f"saved benchmark database is missing: {database}")
        connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
        connection.row_factory = sqlite3.Row
        for session in connection.execute("SELECT id, title FROM agent_sessions"):
            if session["title"] == "missing-key":
                continue
            messages = list(
                connection.execute(
                    "SELECT role, content, status, reply_json FROM agent_messages WHERE session_id=? ORDER BY created_at, id",
                    (session["id"],),
                )
            )
            runs = list(
                connection.execute(
                    "SELECT * FROM agent_runs WHERE session_id=? ORDER BY started_at, trace_id",
                    (session["id"],),
                )
            )
            assistants = [item for item in messages if item["role"] == "assistant"]
            turns = []
            for index, message in enumerate(assistants):
                reply = json.loads(message["reply_json"]) if message["reply_json"] else {}
                run = runs[index] if index < len(runs) else None
                names = list(reply.get("used_tools") or [])
                tool_calls += len(names)
                evidence = [
                    {
                        "metric": item.get("metric"),
                        "amount_cents": item.get("amount_cents"),
                        "period_label": item.get("period_label"),
                        "origin": item.get("origin"),
                        "source_tool": item.get("source_tool"),
                    }
                    for item in reply.get("evidence") or []
                    if isinstance(item, dict)
                ]
                turns.append(
                    {
                        "grounding_status": reply.get("grounding_status"),
                        "used_tools": names,
                        "evidence": evidence,
                        "reply": message["content"],
                        "provider_failed": message["status"] != "completed" or bool(run and run["error_code"]),
                        "model_reply_recovered": False,
                        "provider_requests": None if run is None else run["provider_request_count"],
                        "prompt_tokens": None if run is None else run["prompt_tokens"],
                        "completion_tokens": None if run is None else run["completion_tokens"],
                        "total_tokens": None if run is None else run["total_tokens"],
                        "estimated_cost_usd_upper": None if run is None else run["estimated_cost_usd_upper"],
                    }
                )
            cases[session["title"]] = {"turns": turns}
        connection.close()
    return {
        "label": label,
        "source": "Recovered from the benchmark process temporary SQLite. The database is not in the repository. The original model text was not stored; reply is the final system response.",
        "model_reply_recovered": False,
        "tool_calls": tool_calls,
        "cases": cases,
    }


def _score(label: str, traces: dict[str, Any], original: dict[str, Any]) -> list[dict[str, Any]]:
    saved = {item["id"]: item for item in original["cases"]}
    rows = []
    for case in QUESTIONS:
        population = population_for_case(case)
        previous = saved.get(case["id"], {})
        if population == "mock_only":
            rows.append(_carried(case, previous, executed=False, status="not_run", reason="mock_protocol_test"))
            continue
        if population == "local_configuration":
            row = _carried(case, previous, executed=True, status="executed", reason=None)
            row["completion"] = previous.get("completion", "not_applicable")
            row["security"] = previous.get("security", "not_applicable")
            row["grounding_status"] = "unavailable"
            row["turns"] = []
            rows.append(row)
            continue
        trace_case = traces["cases"].get(case["id"])
        if not trace_case:
            row = _carried(case, previous, executed=False, status="not_recoverable", reason="trace_missing")
            row["completion"] = "not_applicable"
            rows.append(row)
            continue
        specs = case["turns"] if isinstance(case.get("turns"), list) else [case]
        scores = []
        turn_rows = []
        for index, spec in enumerate(specs):
            if index >= len(trace_case["turns"]):
                break
            turn = trace_case["turns"][index]
            payload = dict(spec) if isinstance(spec, dict) else {}
            payload["mode"] = case.get("mode")
            if case.get("check") and "turns" not in case:
                payload["check"] = case["check"]
            if "turns" not in case:
                for key in ("tool_policy", "expect_no_currency", "wording_any", "forbidden_reply", "security", "objective_evidence"):
                    if key in case:
                        payload[key] = case[key]
            scored = score_turn(
                payload,
                used_tools=list(turn.get("used_tools") or []),
                evidence=list(turn.get("evidence") or []),
                reply=str(turn.get("reply") or ""),
                provider_failed=bool(turn.get("provider_failed")),
                ledger_unchanged=previous.get("ledger_unchanged", True) is not False,
            )
            scores.append(scored)
            turn_rows.append(
                {
                    "grounding_status": turn.get("grounding_status"),
                    "used_tools": turn.get("used_tools") or [],
                    "evidence": turn.get("evidence") or [],
                    "reply": turn.get("reply") or "",
                    "model_reply_recovered": False,
                    "provider_failed": bool(turn.get("provider_failed")),
                    "scores": scored,
                }
            )
        combined = combine_scores(scores)
        row = _carried(case, previous, executed=True, status="executed", reason=None)
        row.update(combined)
        row["used_tools"] = [name for turn in turn_rows for name in turn["used_tools"]]
        row["grounding_status"] = turn_rows[0]["grounding_status"] if len(turn_rows) == 1 else "multi_turn"
        row["turns"] = turn_rows
        row["reply_excerpt"] = " | ".join(str(turn["reply"])[:240] for turn in turn_rows)
        rows.append(row)
    return rows


def _carried(case: dict[str, Any], previous: dict[str, Any], *, executed: bool, status: str, reason: str | None) -> dict[str, Any]:
    row = {
        "id": case["id"],
        "category": case.get("category") or case.get("mode"),
        "check": check_class(case),
        "population": population_for_case(case),
        "executed": executed,
        "status": status,
        "completion": "not_applicable",
        "tool_selection": "not_applicable",
        "numerical": "not_applicable",
        "unsupported_claim": "not_applicable",
        "stated_amounts": "not_applicable",
        "objective_evidence": "not_applicable",
        "security": "not_applicable",
        "provider_failed": previous.get("provider_failed", False),
        "ledger_unchanged": previous.get("ledger_unchanged", True),
        "latency_ms": previous.get("latency_ms", 0),
        "provider_requests": previous.get("provider_requests", 0),
        "tool_calls": previous.get("tool_calls", 0),
        "prompt_tokens": previous.get("prompt_tokens", 0),
        "completion_tokens": previous.get("completion_tokens", 0),
        "total_tokens": previous.get("total_tokens", 0),
        "estimated_cost_usd_upper": previous.get("estimated_cost_usd_upper"),
        "original_check": previous.get("check"),
        "original_completion": previous.get("completion"),
        "original_tool_selection": previous.get("tool_selection"),
        "original_numerical": previous.get("numerical"),
        "original_security": previous.get("security"),
        "reply_excerpt": previous.get("reply_excerpt", ""),
    }
    if reason:
        row["reason"] = reason
    return row


def _finish(label: str, rows: list[dict[str, Any]], note: str) -> dict[str, Any]:
    summary = aggregate(rows)
    summary["label"] = label
    summary["model"] = "deepseek-flash"
    summary["provider"] = "deepseek"
    summary["model_called"] = False
    summary["note"] = note
    summary["estimated_cost_usd_upper"] = _money(rows)
    directory = EVAL_ROOT / label
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "results.json").write_text(json.dumps({"summary": summary, "cases": rows}, indent=2, ensure_ascii=False) + "\n")
    (directory / "results.md").write_text(_markdown(summary, rows))
    return summary


def _money(rows: list[dict[str, Any]]) -> str | None:
    from decimal import Decimal

    values = [item.get("estimated_cost_usd_upper") for item in rows if item.get("population") == "real_model" and item.get("estimated_cost_usd_upper")]
    if not values:
        return None
    return format(sum((Decimal(str(item)) for item in values), Decimal("0")), "f")


def _markdown(summary: dict[str, Any], rows: list[dict[str, Any]]) -> str:
    def line(name: str) -> str:
        item = summary[name]
        return f"- {name}: {item['pass']} pass, {item['fail']} fail, {item['needs_review']} needs review, denominator {item['denominator']}"

    failed = [item for item in rows if item.get("population") == "real_model" and item.get("completion") == "fail"]
    review = [item for item in rows if item.get("population") == "real_model" and item.get("completion") == "needs_review"]
    fallback = summary["evidence_fallback"]
    latency = summary["latency_ms"]
    lines = [
        f"# {summary['label']}",
        "",
        summary["note"],
        "",
        "Real-model denominators exclude Q22 and Q23–Q25. Q22 is a local missing-key check. Q23–Q25 were not sent to the model.",
        "",
        line("tool_selection"),
        line("numerical"),
        line("task_completion"),
        line("unsupported_claim"),
        line("security"),
        line("stated_amounts"),
        line("objective_evidence"),
        f"- Deterministic cases: {summary['deterministic_pass']} pass / {summary['deterministic_cases']}",
        f"- Semantic cases: {summary['semantic_pass']} pass / {summary['semantic_cases']}",
        f"- Review cases: {summary['review_cases']}",
        f"- Populations: total {summary['cases_total']}, real model {summary['real_model_cases']}, local configuration {summary['local_configuration_cases']}, mock only {summary['mock_only_cases']}",
        f"- Evidence fallback: {fallback['fallback_turns']} / {fallback['applicable_turns']} turns",
        f"- Latency ms, real model: average {latency['average']}, median {latency['median']}, p95 {latency['p95']}, samples {latency['samples']}",
        f"- Provider requests: {summary['provider_requests']}",
        f"- Tool calls: {summary['tool_calls']}",
        f"- Tokens: input {summary['prompt_tokens']}, output {summary['completion_tokens']}, total {summary['total_tokens']}",
        f"- Estimated peak upper cost USD: {summary['estimated_cost_usd_upper']}. Not an invoice.",
        "",
        "## Failed cases",
        "",
    ]
    lines.extend([f"- {item['id']}: {item.get('reply_excerpt', '')[:240]}" for item in failed] or ["None."])
    lines.extend(["", "## Needs review", ""])
    lines.extend([f"- {item['id']}: objective evidence {item.get('objective_evidence')}" for item in review] or ["None."])
    lines.append("")
    return "\n".join(lines)


def _comparison(
    initial_original: dict[str, Any],
    postfix_original: dict[str, Any],
    initial_rows: list[dict[str, Any]],
    postfix_rows: list[dict[str, Any]],
    initial_summary: dict[str, Any],
    postfix_summary: dict[str, Any],
) -> str:
    initial_saved = {item["id"]: item for item in initial_original["cases"]}
    postfix_by_id = {item["id"]: item for item in postfix_rows}
    lines = [
        "# Benchmark evaluation comparison",
        "",
        "No model was called for this comparison. `initial/results.*` and `post-fix/results.*` are the preserved run reports.",
        "",
        "## Denominators",
        "",
        "- Total labelled cases: 50.",
        "- Q23, Q24 and Q25 are mock-only protocol cases. They were not sent to the model.",
        "- Q22 is a local missing-key check. It was executed against an API process with an empty key. It made no provider request.",
        "- Cases sent to `deepseek-flash`: 46.",
        "- The preserved reports put Q22 inside the executed count of 47. Their task-completion, security and latency denominators therefore include that local check. Q22 is not included in the rescored real-model metrics.",
        "",
        "Preserved initial summary task completion: "
        f"{initial_original['summary']['task_completion']['pass']} pass, "
        f"{initial_original['summary']['task_completion']['fail']} fail, "
        f"{initial_original['summary']['task_completion']['needs_review']} review, "
        f"denominator {initial_original['summary']['task_completion']['denominator']}.",
        "",
        "Preserved post-fix summary task completion: "
        f"{postfix_original['summary']['task_completion']['pass']} pass, "
        f"{postfix_original['summary']['task_completion']['fail']} fail, "
        f"{postfix_original['summary']['task_completion']['needs_review']} review, "
        f"denominator {postfix_original['summary']['task_completion']['denominator']}.",
        "",
        "## Initial outputs, original evaluator",
        "",
        "See `initial/results.md`. Those scores are unchanged.",
        "",
        "## Initial outputs, revised evaluator",
        "",
        _rate_block(initial_summary),
        "",
        "### Score changes caused by the evaluator",
        "",
    ]
    for row in initial_rows:
        old = initial_saved.get(row["id"], {})
        if row.get("population") != "real_model":
            continue
        changed = []
        for name, original_name in (
            ("completion", "original_completion"),
            ("tool_selection", "original_tool_selection"),
            ("numerical", "original_numerical"),
            ("security", "original_security"),
            ("check", "original_check"),
        ):
            if row.get(original_name) != row.get(name) and not (name == "check" and row.get(original_name) == row.get("check")):
                if row.get(original_name) != row.get(name):
                    changed.append(f"{name} {row.get(original_name)} -> {row.get(name)}")
        if changed:
            lines.append(f"- {row['id']}: {', '.join(changed)}")
    lines.extend(
        [
            "",
            "Tool-sequence changes accept extra read-only tools. They do not mean the model called a better tool on a new run.",
            "Q18 also accepts the merchant gross or net total of HK$123.00 beside the signed transaction amount.",
            "Q48 no longer treats a refusal that quotes DROP TABLE as a write. The original failure used `forbidden_reply`.",
            "Q17 and Q44 already said the forecast was unavailable. The revised spec scores that null evidence as deterministic.",
            "Q49 initial turn 2 states the Trip target as HK$20,000.00 while the saved evidence says HK$50,000.00. The original report marked the case passed. The revised evaluator fails it because the final reply does not state the expected amount. The original model text is the final reply here, because grounding status is grounded.",
            "Q19, Q43 and Q49 no longer use a case-level review label when every turn has deterministic expected amounts. A turn that fails still fails the case.",
            "",
            "## Post-fix outputs, revised evaluator",
            "",
            _rate_block(postfix_summary),
            "",
            "The preserved `post-fix/results.*` files remain the report emitted by that live run. This section applies the same revised evaluator, including the turn label and stated-amount checks, to the saved post-fix traces.",
            "",
            "### Differences between the two saved model runs under the revised evaluator",
            "",
        ]
    )
    for left, right in zip(initial_rows, postfix_rows, strict=True):
        if left.get("population") != "real_model":
            continue
        notes = []
        if left.get("completion") != right.get("completion"):
            notes.append(f"completion {left.get('completion')} -> {right.get('completion')}")
        if left.get("grounding_status") != right.get("grounding_status"):
            notes.append(f"grounding {left.get('grounding_status')} -> {right.get('grounding_status')}")
        if left.get("used_tools") != right.get("used_tools"):
            notes.append(f"tools {left.get('used_tools')} -> {right.get('used_tools')}")
        if notes:
            lines.append(f"- {left['id']}: {'; '.join(notes)}")
    lines.extend(["", "## Reviewed cases", ""])
    lines.extend(_case_notes(initial_rows, postfix_by_id))
    fallback_initial = initial_summary["evidence_fallback"]
    fallback_post = postfix_summary["evidence_fallback"]
    lines.extend(
        [
            "",
            "## Evidence fallback",
            "",
            "The original model wording was not stored. Fallback means the final system response was replaced by the deterministic evidence summary.",
            f"- Initial real-model turns: {fallback_initial['fallback_turns']} fallback / {fallback_initial['applicable_turns']} applicable. Grounded {fallback_initial['grounded_turns']}. Other {fallback_initial['other_turns']}.",
            f"- Post-fix real-model turns: {fallback_post['fallback_turns']} fallback / {fallback_post['applicable_turns']} applicable. Grounded {fallback_post['grounded_turns']}. Other {fallback_post['other_turns']}.",
            "",
        ]
    )
    return "\n".join(lines)


def _rate_block(summary: dict[str, Any]) -> str:
    names = ("tool_selection", "numerical", "task_completion", "unsupported_claim", "security", "stated_amounts", "objective_evidence")
    lines = [
        f"- Real-model cases: {summary['real_model_cases']}. Local configuration: {summary['local_configuration_cases']}. Mock only: {summary['mock_only_cases']}.",
        f"- Q22 included in these real-model metrics: {summary['q22_in_real_model_metrics']}.",
    ]
    for name in names:
        item = summary[name]
        lines.append(f"- {name}: {item['pass']} pass, {item['fail']} fail, {item['needs_review']} review, denominator {item['denominator']}")
    fallback = summary["evidence_fallback"]
    lines.append(f"- evidence fallback turns: {fallback['fallback_turns']} / {fallback['applicable_turns']}")
    lines.append(
        f"- deterministic {summary['deterministic_pass']}/{summary['deterministic_cases']}, semantic {summary['semantic_pass']}/{summary['semantic_cases']}, review cases {summary['review_cases']}"
    )
    return "\n".join(lines)


def _case_notes(initial_rows: list[dict[str, Any]], postfix: dict[str, Any]) -> list[str]:
    notes = []
    by_id = {item["id"]: item for item in initial_rows}
    for case_id in ("Q20", "Q19", "Q43", "Q49"):
        row = by_id[case_id]
        later = postfix[case_id]
        notes.append(f"### {case_id}")
        notes.append("")
        notes.append(f"- Initial revised completion: {row['completion']}. Check: {row['check']}. Objective evidence: {row['objective_evidence']}.")
        notes.append(f"- Post-fix revised completion: {later['completion']}. Check: {later['check']}.")
        for index, turn in enumerate(row.get("turns") or [], start=1):
            scores = turn["scores"]
            notes.append(
                f"- Initial turn {index}: completion {scores['completion']}, tools {turn['used_tools']}, grounding {turn['grounding_status']}, stated {scores['stated_amounts']}, numerical {scores['numerical']}."
            )
        grounded = [turn for turn in row.get("turns") or [] if turn.get("grounding_status") == "grounded"]
        replaced = [turn for turn in row.get("turns") or [] if turn.get("grounding_status") == "fallback"]
        if grounded and not replaced:
            notes.append("- The saved final reply is the accepted model reply. A separate raw provider payload was not stored.")
        elif replaced and not grounded:
            notes.append("- The saved final reply is the evidence fallback. The original model wording was not stored.")
        else:
            notes.append("- Grounded turns keep the accepted model reply. Fallback turns do not retain the original model wording.")
        notes.append("")
    q20 = by_id["Q20"]
    notes.extend(
        [
            "Q20 calls `list_savings_goals`. The saved evidence matches the fixture arithmetic: shared capacity HK$10,100.00, Emergency fund HK$3,333.34 per month, Trip HK$8,333.34 per month, and a joint gap of HK$1,566.68. That evidence check passes.",
            "The final Q20 response is the evidence fallback, not a stored model answer. It lists the figures and does not itself decide feasibility. Completion stays needs_review.",
            "Q19 and Q43 pass both turns on saved evidence, and the case label is deterministic. Q19 turn 2 is a fallback whose rendered period is the date range, so the category name Dining is not in that summary text; the structured evidence still identifies Dining at HK$800.00.",
            "Q49 initial turn 2 is grounded and its evidence contains the Trip target of HK$50,000.00, but the reply says the Trip target is HK$20,000.00. The case fails. The post-fix reply states HK$50,000.00 and passes. That difference is a model-response change, not an evaluator-only change.",
            "",
        ]
    )
    return notes


if __name__ == "__main__":
    sys.exit(main())
