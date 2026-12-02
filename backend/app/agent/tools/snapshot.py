from datetime import date
from typing import Literal

from pydantic import Field
from sqlalchemy.orm import Session

from app.agent.tools.common import (
    ToolModel,
    ToolOutcome,
    count_evidence,
    ensure_range,
    includes_today,
    money_evidence,
    require_account,
)
from app.core.clock import Clock
from app.schemas.common import StrictDate
from app.services import finance
from app.services.ledger import list_accounts
from app.utils.money import ensure_aggregate


class SnapshotInput(ToolModel):
    start_date: StrictDate
    end_date: StrictDate = Field(description="Exclusive end date.")
    account_id: str | None = Field(default=None, min_length=1, max_length=64)


class SummarizeInput(ToolModel):
    start_date: StrictDate
    end_date: StrictDate = Field(description="Exclusive end date.")
    group_by: Literal["category", "month", "merchant"]
    account_id: str | None = Field(default=None, min_length=1, max_length=64)


def _checked(start: date, end_exclusive: date, today: date) -> list[str]:
    ensure_range(start, end_exclusive, today)
    if includes_today(start, end_exclusive, today):
        return ["includes_current_partial_month"]
    return []


def execute_snapshot(session: Session, clock: Clock, arguments: SnapshotInput) -> ToolOutcome:
    today = clock.today_hk()
    warnings = _checked(arguments.start_date, arguments.end_date, today)
    require_account(session, arguments.account_id)
    totals = finance.period_totals(
        session,
        start=arguments.start_date,
        end_exclusive=arguments.end_date,
        account_id=arguments.account_id,
    )
    as_of, accounts = list_accounts(session, clock)
    if arguments.account_id is not None:
        accounts = [(account, balance) for account, balance in accounts if account.id == arguments.account_id]
    evidence = [
        money_evidence(
            source_tool="get_financial_snapshot",
            metric=metric,
            amount_cents=amount,
            origin="ledger",
            confidence="actual",
            period_start=arguments.start_date,
            period_end_exclusive=arguments.end_date,
            period_label="statement_period",
            warnings=warnings,
        )
        for metric, amount in (
            ("income_cents", totals.income_cents),
            ("gross_expense_cents", totals.gross_expense_cents),
            ("refunds_cents", totals.refunds_cents),
            ("net_expense_cents", totals.net_expense_cents),
            ("surplus_cents", totals.surplus_cents),
        )
    ]
    summary: dict[str, object] = {
        "start_date": arguments.start_date.isoformat(),
        "end_date": arguments.end_date.isoformat(),
        "end_date_exclusive": True,
        "income_cents": totals.income_cents,
        "gross_expense_cents": totals.gross_expense_cents,
        "refunds_cents": totals.refunds_cents,
        "net_expense_cents": totals.net_expense_cents,
        "surplus_cents": totals.surplus_cents,
        "transfers_excluded_from_income_and_expense": True,
        "balance_as_of": as_of.isoformat(),
        "balance_note": "Balances are tracked balances on balance_as_of, not end-of-period balances.",
        "accounts": [
            {
                "account_id": account.id,
                "name": account.name,
                "current_balance_cents": balance,
                "balance_as_of": as_of.isoformat(),
            }
            for account, balance in accounts
        ],
    }
    tracked = ensure_aggregate(sum(balance for _, balance in accounts))
    summary["tracked_balance_cents"] = tracked
    evidence.append(
        money_evidence(
            source_tool="get_financial_snapshot",
            metric="tracked_balance_cents",
            amount_cents=tracked,
            origin="ledger",
            confidence="actual",
            period_label=f"as_of:{as_of.isoformat()}",
        )
    )
    for account, balance in accounts:
        evidence.append(
            money_evidence(
                source_tool="get_financial_snapshot",
                metric="current_balance_cents",
                amount_cents=balance,
                origin="ledger",
                confidence="actual",
                period_label=f"as_of:{as_of.isoformat()}:{account.name}",
            )
        )
    if arguments.account_id is not None:
        flows = finance.transfer_flows(
            session,
            start=arguments.start_date,
            end_exclusive=arguments.end_date,
            account_id=arguments.account_id,
        )
        summary["transfer_in_cents"] = flows.transfer_in_cents
        summary["transfer_out_cents"] = flows.transfer_out_cents
        evidence.append(
            money_evidence(
                source_tool="get_financial_snapshot",
                metric="transfer_in_cents",
                amount_cents=flows.transfer_in_cents,
                origin="ledger",
                confidence="actual",
                period_start=arguments.start_date,
                period_end_exclusive=arguments.end_date,
                period_label="account_transfer",
            )
        )
        evidence.append(
            money_evidence(
                source_tool="get_financial_snapshot",
                metric="transfer_out_cents",
                amount_cents=flows.transfer_out_cents,
                origin="ledger",
                confidence="actual",
                period_start=arguments.start_date,
                period_end_exclusive=arguments.end_date,
                period_label="account_transfer",
            )
        )
    return ToolOutcome(
        ok=True,
        code="OK",
        message="Snapshot calculated from the ledger.",
        summary=summary,
        evidence=evidence,
        warnings=warnings,
        assumptions=["Transfers are excluded from income, expense, refunds, and surplus."],
        row_count=len(accounts),
    )


def execute_summarize(session: Session, clock: Clock, arguments: SummarizeInput) -> ToolOutcome:
    today = clock.today_hk()
    warnings = _checked(arguments.start_date, arguments.end_date, today)
    require_account(session, arguments.account_id)
    totals = finance.period_totals(
        session,
        start=arguments.start_date,
        end_exclusive=arguments.end_date,
        account_id=arguments.account_id,
    )
    evidence = [
        money_evidence(
            source_tool="summarize_spending",
            metric="gross_expense_cents",
            amount_cents=totals.gross_expense_cents,
            origin="ledger",
            confidence="actual",
            period_start=arguments.start_date,
            period_end_exclusive=arguments.end_date,
            period_label="statement_period",
            warnings=warnings,
        ),
        money_evidence(
            source_tool="summarize_spending",
            metric="net_expense_cents",
            amount_cents=totals.net_expense_cents,
            origin="ledger",
            confidence="actual",
            period_start=arguments.start_date,
            period_end_exclusive=arguments.end_date,
            period_label="statement_period",
        ),
    ]
    groups: list[dict[str, object]] = []
    truncated = False
    if arguments.group_by == "category":
        category_rows = finance.category_totals(
            session,
            start=arguments.start_date,
            end_exclusive=arguments.end_date,
            account_id=arguments.account_id,
        )
        truncated = len(category_rows) > 100
        for category in category_rows[:100]:
            groups.append(
                {
                    "category_id": category.category_id,
                    "name": category.name,
                    "gross_expense_cents": category.gross_expense_cents,
                    "refunds_cents": category.refunds_cents,
                    "net_expense_cents": category.net_expense_cents,
                }
            )
            evidence.append(
                money_evidence(
                    source_tool="summarize_spending",
                    metric="category_gross_expense_cents",
                    amount_cents=category.gross_expense_cents,
                    origin="ledger",
                    confidence="actual",
                    period_start=arguments.start_date,
                    period_end_exclusive=arguments.end_date,
                    period_label=category.name,
                )
            )
            evidence.append(
                money_evidence(
                    source_tool="summarize_spending",
                    metric="category_net_expense_cents",
                    amount_cents=category.net_expense_cents,
                    origin="ledger",
                    confidence="actual",
                    period_start=arguments.start_date,
                    period_end_exclusive=arguments.end_date,
                    period_label=category.name,
                )
            )
    elif arguments.group_by == "month":
        month_rows = finance.month_slices(
            session,
            start=arguments.start_date,
            end_exclusive=arguments.end_date,
            account_id=arguments.account_id,
        )
        truncated = len(month_rows) > 100
        for month_row in month_rows[:100]:
            groups.append(
                {
                    "month": month_row.month,
                    "start": month_row.start.isoformat(),
                    "end_exclusive": month_row.end_exclusive.isoformat(),
                    "gross_expense_cents": month_row.totals.gross_expense_cents,
                    "net_expense_cents": month_row.totals.net_expense_cents,
                    "income_cents": month_row.totals.income_cents,
                    "surplus_cents": month_row.totals.surplus_cents,
                }
            )
            evidence.append(
                money_evidence(
                    source_tool="summarize_spending",
                    metric="month_net_expense_cents",
                    amount_cents=month_row.totals.net_expense_cents,
                    origin="ledger",
                    confidence="actual",
                    period_start=month_row.start,
                    period_end_exclusive=month_row.end_exclusive,
                    period_label=month_row.month,
                )
            )
    else:
        report = finance.merchant_totals(
            session,
            start=arguments.start_date,
            end_exclusive=arguments.end_date,
            account_id=arguments.account_id,
        )
        truncated = report.truncated
        for merchant in report.items:
            label = merchant.merchant or "(no merchant)"
            groups.append(
                {
                    "merchant": label[:40],
                    "gross_expense_cents": merchant.gross_expense_cents,
                    "refunds_cents": merchant.refunds_cents,
                    "net_expense_cents": merchant.net_expense_cents,
                }
            )
            evidence.append(
                money_evidence(
                    source_tool="summarize_spending",
                    metric="merchant_gross_expense_cents",
                    amount_cents=merchant.gross_expense_cents,
                    origin="ledger",
                    confidence="actual",
                    period_start=arguments.start_date,
                    period_end_exclusive=arguments.end_date,
                    period_label=label[:40],
                )
            )
            evidence.append(
                money_evidence(
                    source_tool="summarize_spending",
                    metric="merchant_net_expense_cents",
                    amount_cents=merchant.net_expense_cents,
                    origin="ledger",
                    confidence="actual",
                    period_start=arguments.start_date,
                    period_end_exclusive=arguments.end_date,
                    period_label=label[:40],
                )
            )
        if truncated:
            warnings.append("merchant_list_truncated")
    if truncated:
        warnings.append("result_truncated")
    evidence.append(
        count_evidence(
            source_tool="summarize_spending",
            metric="group_count",
            count=len(groups),
            period_start=arguments.start_date,
            period_end_exclusive=arguments.end_date,
        )
    )
    return ToolOutcome(
        ok=True,
        code="OK",
        message="Spending summary calculated from the ledger.",
        summary={
            "group_by": arguments.group_by,
            "start_date": arguments.start_date.isoformat(),
            "end_date": arguments.end_date.isoformat(),
            "gross_expense_cents": totals.gross_expense_cents,
            "net_expense_cents": totals.net_expense_cents,
            "truncated": truncated,
            "groups": groups,
        },
        evidence=evidence,
        warnings=warnings,
        assumptions=["Signed net expense subtracts refunds. Gross expense does not."],
        row_count=len(groups),
    )
