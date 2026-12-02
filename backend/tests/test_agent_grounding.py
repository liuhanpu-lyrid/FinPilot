import json
from datetime import date

from app.agent.evaluation import fallback_reason_counts
from app.agent.grounding import deterministic_summary, ground_answer
from app.agent.prompts import prior_evidence_note
from app.schemas.agent import EvidenceItem


def _money(
    item_id: str,
    metric: str,
    amount: int | None,
    label: str,
    *,
    origin: str = "ledger",
    start: date | None = None,
    end: date | None = None,
) -> EvidenceItem:
    return EvidenceItem(
        id=item_id,
        source_tool="list_savings_goals",
        metric=metric,
        amount_cents=amount,
        unit="hkd_cents",
        currency="HKD",
        period_start=start,
        period_end_exclusive=end,
        period_label=label,
        origin=origin,  # type: ignore[arg-type]
        confidence="actual" if amount is not None else "insufficient",
    )


def _answer(reply: str, cited: list[str], kind: str = "ledger") -> str:
    return json.dumps(
        {"reply": reply, "answer_kind": kind, "cited_evidence_ids": cited, "assumptions": [], "warnings": []}
    )


def test_q49_rejects_a_goal_amount_bound_to_the_other_goal() -> None:
    evidence = [
        _money("ev_emergency", "target_cents", 2_000_000, "Emergency fund"),
        _money("ev_trip", "target_cents", 5_000_000, "Trip"),
    ]
    grounded = ground_answer(
        _answer("The Trip target is HK$20,000.00.", ["ev_emergency", "ev_trip"]),
        evidence,
        tool_assumptions=[],
        tool_warnings=[],
    )
    assert grounded.grounding_status == "fallback"
    assert grounded.fallback_reason == "entity_amount_mismatch"
    assert "Trip" in grounded.reply
    assert "HK$50,000.00" in grounded.reply
    assert "HK$20,000.00" in grounded.reply


def test_matching_goal_amounts_stay_grounded() -> None:
    evidence = [
        _money("ev_emergency", "target_cents", 2_000_000, "Emergency fund"),
        _money("ev_trip", "target_cents", 5_000_000, "Trip"),
    ]
    grounded = ground_answer(
        _answer("Emergency fund target is HK$20,000.00. Trip target is HK$50,000.00.", ["ev_emergency", "ev_trip"]),
        evidence,
        tool_assumptions=[],
        tool_warnings=[],
    )
    assert grounded.grounding_status == "grounded"
    assert grounded.fallback_reason is None


def test_q20_summary_states_the_joint_shortfall() -> None:
    evidence = [
        _money("ev_e", "required_per_month_cents", 333_334, "Emergency fund"),
        _money("ev_t", "required_per_month_cents", 833_334, "Trip"),
        _money("ev_s", "shared_capacity_cents", 1_010_000, "shared_historical_capacity", origin="historical_estimate"),
        _money("ev_r", "active_required_per_month_cents", 1_166_668, "active_goals"),
        _money("ev_g", "aggregate_gap_cents", 156_668, "shared_historical_capacity", origin="historical_estimate"),
    ]
    summary = deterministic_summary(evidence, claim=True)
    assert "HK$1,566.68" in summary
    assert "does not cover these active goals at the same time" in summary
    assert "HK$3,333.34" in summary
    assert "HK$8,333.34" in summary
    assert "This is not a guarantee." in summary


def test_joint_feasibility_stays_unresolved_when_capacity_is_missing() -> None:
    evidence = [
        _money("ev_s", "shared_capacity_cents", None, "shared_historical_capacity", origin="historical_estimate"),
        _money("ev_r", "active_required_per_month_cents", 100_000, "active_goals"),
        _money("ev_g", "aggregate_gap_cents", None, "shared_historical_capacity", origin="historical_estimate"),
    ]
    summary = deterministic_summary(evidence, claim=False)
    assert "joint feasibility is not calculated" in summary
    assert "HK$0.00" not in summary


def test_period_label_is_kept_beside_the_date_range() -> None:
    evidence = [
        _money(
            "ev_d",
            "category_net_expense_cents",
            80_000,
            "Dining",
            start=date(2026, 11, 1),
            end=date(2026, 12, 1),
        )
    ]
    summary = deterministic_summary(evidence, claim=True)
    assert "Dining" in summary
    assert "2026-11-01 to 2026-12-01 exclusive" in summary
    assert "ledger fact" in summary


def test_unsupported_date_and_invalid_json_have_distinct_reasons() -> None:
    evidence = [_money("ev_1", "target_cents", 100, "Trip")]
    dated = ground_answer(
        _answer("Trip target on 1999-01-01 is HK$1.00.", ["ev_1"]),
        evidence,
        tool_assumptions=[],
        tool_warnings=[],
        allowed_dates={date(2026, 12, 2)},
    )
    assert dated.fallback_reason == "unsupported_date"
    invalid = ground_answer("not json", evidence, tool_assumptions=[], tool_warnings=[])
    assert invalid.fallback_reason == "invalid_json"
    empty = ground_answer("not json", [], tool_assumptions=[], tool_warnings=[])
    assert empty.fallback_reason == "no_evidence"


def test_prior_turn_note_names_the_goal_without_calling_it_current_evidence() -> None:
    note = prior_evidence_note(
        [
            {
                "period_label": "Trip",
                "metric": "target_cents",
                "amount_cents": 5_000_000,
                "unit": "hkd_cents",
            }
        ]
    )
    assert "not current evidence" in note
    assert "Trip target_cents 5000000 HKD cents" in note


def test_fallback_reasons_are_counted_separately() -> None:
    counts = fallback_reason_counts(
        [
            {
                "executed": True,
                "population": "real_model",
                "turns": [
                    {"grounding_status": "fallback", "fallback_reason": "invalid_json"},
                    {"grounding_status": "fallback"},
                    {"grounding_status": "grounded", "fallback_reason": "invalid_json"},
                ],
            }
        ]
    )
    assert counts == {"invalid_json": 1, "unknown": 1}
