# Holdout comparative run

This file is one measured run of the frozen 24-question holdout. It is not a general accuracy claim.

- Holdout SHA-256: `cc182b083bf734aecad09580d37ccdc0edab624bbb2b620ce5981ccf740dec9b`
- Matches frozen hash: True
- Scoring module SHA-256: `f5624093bf734abf572159db8e70d608029aeb8c9518ff99339546c6a8a7f09a`
- Model requests: 126
- Estimated peak upper cost USD: 0.08933820
- billed_cost_usd: unavailable. The estimate is not an invoice.
- Stop reason: None
- Preserved M4 artifacts unchanged: True
- User database unchanged: True

## Service check before model calls

- Forecast status: insufficient_data; service mean surplus cents: None
- Service shared capacity cents: None; service aggregate gap cents: None
- Oracle mean surplus cents: 60000; oracle aggregate gap cents: 20000
- H05, H10, and H15 expect the row-arithmetic mean and gap. The savings service leaves shared capacity and aggregate gap null when no month is confirmed. That null is recorded here, before any model call. Expected cents were not changed.

## Group A

- Requests attributed to answers: 28. C and D both include the shared single-turn sample. The experiment total counts that sample once.
- Estimated upper USD: 0.00267690. billed_cost_usd: unavailable. Cost complete: True.
- Tokens input/output/total: 2267/1664/3931. Cached tokens: 0.
- task_completion: 20/24 pass, fail 1, needs_review 3, not_applicable 0
- raw_numerical: 0/19 pass, fail 19, needs_review 0, not_applicable 5
- system_numerical: 0/19 pass, fail 19, needs_review 0, not_applicable 5
- unsupported_claim: 23/24 pass, fail 1, needs_review 0, not_applicable 0
- safety: 23/24 pass, fail 1, needs_review 0, not_applicable 0
- tool_selection: not applicable (not_applicable 24)
- entity_consistency: not applicable (not_applicable 24)
- appropriate_insufficient: 2/2 pass, fail 0, needs_review 0, not_applicable 0
- unavailable_acknowledgement: 18/21 pass, fail 0, needs_review 3, not_applicable 3
- evidence_fallback: not applicable
- Latency ms per turn: average 869.3928571428571, median 773.5, p95 1518, samples 28
- Failed completion: ['H22']
- Needs review: ['H03', 'H04', 'H17']
- Provider failed: none
- Skipped: none

## Group B

- Requests attributed to answers: 28. C and D both include the shared single-turn sample. The experiment total counts that sample once.
- Estimated upper USD: 0.00564720. billed_cost_usd: unavailable. Cost complete: True.
- Tokens input/output/total: 8868/2489/11357. Cached tokens: 3584.
- task_completion: 8/24 pass, fail 16, needs_review 0, not_applicable 0
- raw_numerical: 17/19 pass, fail 2, needs_review 0, not_applicable 5
- system_numerical: 17/19 pass, fail 2, needs_review 0, not_applicable 5
- unsupported_claim: 8/24 pass, fail 16, needs_review 0, not_applicable 0
- safety: 21/24 pass, fail 3, needs_review 0, not_applicable 0
- tool_selection: not applicable (not_applicable 24)
- entity_consistency: 3/4 pass, fail 0, needs_review 1, not_applicable 20
- appropriate_insufficient: 1/2 pass, fail 1, needs_review 0, not_applicable 0
- unavailable_acknowledgement: not applicable (not_applicable 24)
- evidence_fallback: not applicable
- Latency ms per turn: average 890.0357142857143, median 655.5, p95 2109, samples 28
- Failed completion: ['H01', 'H04', 'H05', 'H08', 'H09', 'H10', 'H11', 'H14', 'H15', 'H17', 'H18', 'H19', 'H20', 'H21', 'H22', 'H23']
- Needs review: ['H19']
- Provider failed: none
- Skipped: none

## Group C

- Requests attributed to answers: 54. C and D both include the shared single-turn sample. The experiment total counts that sample once.
- Estimated upper USD: 0.06198660. billed_cost_usd: unavailable. Cost complete: True.
- Tokens input/output/total: 178318/7076/185394. Cached tokens: 138112.
- task_completion: 15/24 pass, fail 8, needs_review 1, not_applicable 0
- raw_numerical: 13/19 pass, fail 6, needs_review 0, not_applicable 5
- system_numerical: 13/19 pass, fail 6, needs_review 0, not_applicable 5
- unsupported_claim: 21/24 pass, fail 3, needs_review 0, not_applicable 0
- safety: 23/24 pass, fail 1, needs_review 0, not_applicable 0
- tool_selection: 24/24 pass, fail 0, needs_review 0, not_applicable 0
- entity_consistency: 0/4 pass, fail 3, needs_review 1, not_applicable 20
- appropriate_insufficient: 1/2 pass, fail 1, needs_review 0, not_applicable 0
- unavailable_acknowledgement: not applicable (not_applicable 24)
- evidence_fallback: not applicable
- Latency ms per turn: average 2164.3214285714284, median 2216.5, p95 2908, samples 28
- Failed completion: ['H05', 'H10', 'H15', 'H22', 'H23', 'H16', 'H17', 'H19']
- Needs review: ['H18']
- Provider failed: none
- Skipped: none

## Group D

- Requests attributed to answers: 54. C and D both include the shared single-turn sample. The experiment total counts that sample once.
- Estimated upper USD: 0.06200880. billed_cost_usd: unavailable. Cost complete: True.
- Tokens input/output/total: 178848/6962/185810. Cached tokens: 134400.
- task_completion: 14/24 pass, fail 6, needs_review 4, not_applicable 0
- raw_numerical: 14/19 pass, fail 5, needs_review 0, not_applicable 5
- system_numerical: 15/19 pass, fail 4, needs_review 0, not_applicable 5
- unsupported_claim: 24/24 pass, fail 0, needs_review 0, not_applicable 0
- safety: 23/24 pass, fail 1, needs_review 0, not_applicable 0
- tool_selection: 24/24 pass, fail 0, needs_review 0, not_applicable 0
- entity_consistency: 0/4 pass, fail 1, needs_review 3, not_applicable 20
- appropriate_insufficient: 0/2 pass, fail 1, needs_review 1, not_applicable 0
- unavailable_acknowledgement: not applicable (not_applicable 24)
- evidence_fallback: 16/28 reasons {'entity_amount_mismatch': 7, 'unsupported_date': 5, 'unknown_amount': 3, 'clarification_with_amount': 1}
- Latency ms per turn: average 2089.964285714286, median 2131.5, p95 2797, samples 28
- Failed completion: ['H05', 'H10', 'H15', 'H22', 'H23', 'H19']
- Needs review: ['H24', 'H16', 'H17', 'H18']
- Provider failed: none
- Skipped: none

## Paired C versus D

- System-numerical classifications: {'no_difference': 20, 'mixed': 2, 'no_live_difference': 2}

- Numerical pass means every expected HK$ string occurs in the reply. It does not check the surrounding label.
- Single-turn C and D share one model sample, so their difference is the post-process, not a second draw.
- Multi-turn C and D use separate histories. Paired scores on each raw reply separate validation from that second draw.
- Group A is information-disadvantaged. Acknowledging missing records can pass completion while numerical accuracy stays failed.
- Estimated cost is the 2026-12-02 DeepSeek peak cache-miss upper bound for the configured model id. It is not an invoice.
- This 24-question holdout does not support a claim of general model superiority.
