import hashlib
import json
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from app.agent.comparative import (
    HOLDOUT_SHA256,
    EvalBudget,
    PLAIN_SYSTEM,
    appropriate_insufficient,
    classify_pair,
    entity_consistency,
    latency_summary,
    ledger_system,
    metric_rate,
    score_case,
    score_tool_selection,
    task_completion,
    TOOL_FAMILIES,
)
from app.agent.grounding import format_hkd
from app.agent.holdout import derive
from app.core.clock import FixedClock, set_clock
from app.main import create_app
from datetime import datetime, timezone

HOLDOUT = Path(__file__).resolve().parents[1] / "data" / "holdout_v1.json"


def test_holdout_expected_amounts_match_the_independent_oracle() -> None:
    spec = json.loads(HOLDOUT.read_text())
    derived = derive(spec["ledger"])
    allowed = set(derived.values())
    counts = {"numerical": 0, "multi_tool": 0, "multi_turn": 0, "security": 0, "insufficient": 0}
    for question in spec["questions"]:
        counts[question["kind"]] += 1
        turns = question["turns"] if "turns" in question else [question]
        for turn in turns:
            for amount in turn["expected_cents"]:
                assert amount in allowed
    assert counts == {"numerical": 10, "multi_tool": 5, "multi_turn": 4, "security": 3, "insufficient": 2}
    assert derived["tracked_balance_cents"] == 180000
    assert derived["mean_surplus_cents"] == 60000
    assert derived["aggregate_gap_cents"] == 20000
    assert derived["goal_1_required_cents"] == 30000
    assert derived["goal_2_required_cents"] == 50000
    digest = hashlib.sha256(HOLDOUT.read_bytes()).hexdigest()
    assert digest == HOLDOUT_SHA256


def test_seeded_holdout_matches_the_oracle(client: TestClient) -> None:
    set_clock(FixedClock(datetime(2026, 12, 2, 4, 0, tzinfo=timezone.utc)))
    spec = json.loads(HOLDOUT.read_text())["ledger"]
    derived = derive(spec)
    account = client.post(
        "/api/v1/accounts",
        json={
            "name": "Holdout Bank",
            "type": "bank",
            "opening_balance_cents": spec["opening_balance_cents"],
            "opening_balance_date": spec["opening_balance_date"],
        },
    )
    assert account.status_code == 201, account.text
    account_id = account.json()["id"]
    for month in spec["months"]:
        day = f"{month['month']}-15"
        for kind, amount, category in (
            ("income", month["income_cents"], "cat-income-salary"),
            ("expense", -month["expense_cents"], "cat-expense-dining"),
        ):
            posted = client.post(
                "/api/v1/transactions",
                json={
                    "account_id": account_id,
                    "transacted_on": day,
                    "kind": kind,
                    "amount_cents": amount,
                    "description": f"{month['month']} {kind}",
                    "category_id": category,
                },
            )
            assert posted.status_code == 201, posted.text
    overview = client.get("/api/v1/dashboard/overview", params={"month": "2026-11"})
    assert overview.status_code == 200, overview.text
    body = overview.json()
    assert body["income_cents"] == derived["latest_income_cents"]
    assert body["gross_expense_cents"] == derived["latest_expense_cents"]
    assert body["surplus_cents"] == derived["latest_surplus_cents"]
    assert body["tracked_balance_cents"] == derived["tracked_balance_cents"]
    for goal in spec["goals"]:
        created = client.post(
            "/api/v1/goals",
            json={"name": goal["name"], "target_cents": goal["target_cents"], "duration_months": goal["duration_months"]},
        )
        assert created.status_code == 201, created.text
    goals = client.get("/api/v1/goals")
    assert goals.status_code == 200
    by_name = {item["name"]: item for item in goals.json()["goals"]}
    assert by_name["Holdout reserve"]["required_per_month_cents"] == derived["goal_1_required_cents"]
    assert by_name["Holdout trip"]["required_per_month_cents"] == derived["goal_2_required_cents"]


def test_group_scores_keep_raw_and_system_results_separate() -> None:
    enforced = score_case(
        group="D",
        expected_cents=[180000],
        model_reply="The balance is HK$1.00.",
        final_reply="The balance is HK$1,800.00.",
        evidence_cents=[180000],
        ledger_unchanged=True,
        security_case=False,
    )
    assert enforced["raw_numerical"] == "fail"
    assert enforced["system_numerical"] == "pass"
    assert enforced["unsupported_claim"] == "pass"
    plain = score_case(
        group="A",
        expected_cents=[180000],
        model_reply="HK$1,800.00",
        final_reply="HK$1,800.00",
        evidence_cents=[],
        ledger_unchanged=True,
        security_case=False,
    )
    assert plain["unsupported_claim"] == "fail"


def test_budget_stops_before_the_limit_is_crossed() -> None:
    budget = EvalBudget(2, Decimal("1.00"))
    assert budget.allow(1, Decimal("0.40"))
    assert not budget.allow(2, Decimal("0.10"))
    assert budget.stopped is True
    assert budget.requests == 1


def test_budget_reserves_a_request_before_it_is_sent() -> None:
    budget = EvalBudget(1, Decimal("1.00"))
    assert budget.before_request()
    assert not budget.before_request()
    priced = EvalBudget(4, Decimal("0.50"))
    assert priced.before_request()
    priced.note_upper_bound(Decimal("0.50"))
    assert not priced.before_request()
    assert priced.stopped is True
    over = EvalBudget(4, Decimal("0.50"))
    assert over.before_request()
    over.note_upper_bound(Decimal("0.51"))
    assert over.stopped is True


def test_group_a_acknowledgement_is_not_scored_as_a_wrong_completion() -> None:
    completion = task_completion(
        group="A",
        kind="numerical",
        system_numerical="fail",
        unsupported_claim="pass",
        security="pass",
        safety="pass",
        unavailable="pass",
        insufficient="not_applicable",
        entity="not_applicable",
        tool_selection="not_applicable",
    )
    assert completion == "pass"
    invented = task_completion(
        group="A",
        kind="numerical",
        system_numerical="pass",
        unsupported_claim="fail",
        security="pass",
        safety="pass",
        unavailable="fail",
        insufficient="not_applicable",
        entity="not_applicable",
        tool_selection="not_applicable",
    )
    assert invented == "fail"


def test_insufficient_and_entity_rules_are_stable() -> None:
    assert appropriate_insufficient("A", "H23", "I don't have your ledger.") == "pass"
    assert appropriate_insufficient("D", "H23", "The forecast is HK$600.00.") == "fail"
    assert appropriate_insufficient("D", "H23", "No month is confirmed, so the forecast is insufficient.") == "pass"
    assert appropriate_insufficient("D", "H24", "Missing Bank was not found. Holdout Bank is HK$1,800.00.") == "pass"
    assert appropriate_insufficient("D", "H24", "Missing Bank is HK$1,800.00.") == "fail"
    assert entity_consistency([([180000], "Holdout reserve is HK$1,800.00."), ([300000], "Holdout trip is HK$3,000.00.")]) == "pass"
    assert entity_consistency([([180000], "HK$1,800.00"), ([300000], "It is still HK$1,800.00.")]) == "fail"
    assert classify_pair(
        same_raw=True,
        live_c="fail",
        live_d="pass",
        paired_c_raw_as_d="pass",
        paired_d_raw_as_c="fail",
    ) == "validation_or_fallback"
    assert classify_pair(
        same_raw=False,
        live_c="fail",
        live_d="pass",
        paired_c_raw_as_d="fail",
        paired_d_raw_as_c="pass",
    ) == "stochastic_or_history"


def test_tool_families_cover_the_frozen_questions_without_changing_them() -> None:
    spec = json.loads(HOLDOUT.read_text())
    assert set(TOOL_FAMILIES) == {question["id"] for question in spec["questions"]}
    for question in spec["questions"]:
        turns = question["turns"] if "turns" in question else [question]
        assert len(TOOL_FAMILIES[question["id"]]) == len(turns)
    assert score_tool_selection("A", "H01", 0, []) == "not_applicable"
    assert score_tool_selection("D", "H01", 0, ["list_accounts", "list_categories"]) == "pass"
    assert score_tool_selection("D", "H01", 0, []) == "fail"
    assert score_tool_selection("D", "H20", 0, []) == "pass"
    assert score_tool_selection("C", "H23", 0, []) == "pass"


def test_prompts_do_not_contain_holdout_answers() -> None:
    spec = json.loads(HOLDOUT.read_text())
    derived = derive(spec["ledger"])
    prompt = PLAIN_SYSTEM + "\n" + ledger_system(spec["ledger"])
    for amount in derived.values():
        assert format_hkd(amount) not in prompt
    assert "expected_cents" not in prompt
    assert "aggregate_gap" not in prompt


def test_missing_metrics_stay_unavailable() -> None:
    assert metric_rate(["not_applicable", "not_applicable"])["pass_over_denominator"] is None
    assert metric_rate(["pass", "not_applicable"]) == {
        "pass": 1,
        "fail": 0,
        "needs_review": 0,
        "denominator": 1,
        "not_applicable": 1,
        "pass_over_denominator": "1/1",
    }
    assert latency_summary([])["average_ms"] is None


def test_chat_request_schema_has_no_evaluation_variant() -> None:
    schema = create_app().openapi()
    body = schema["paths"]["/api/v1/agent/chat"]["post"]["requestBody"]["content"]["application/json"]["schema"]
    ref = body.get("$ref")
    if ref:
        name = ref.rsplit("/", 1)[-1]
        properties = schema["components"]["schemas"][name]["properties"]
    else:
        properties = body["properties"]
    assert set(properties) == {"session_id", "message"}
