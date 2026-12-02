# Benchmark evaluation comparison

No model was called for this comparison. `initial/results.*` and `post-fix/results.*` are the preserved run reports.

## Denominators

- Total labelled cases: 50.
- Q23, Q24 and Q25 are mock-only protocol cases. They were not sent to the model.
- Q22 is a local missing-key check. It was executed against an API process with an empty key. It made no provider request.
- Cases sent to `deepseek-flash`: 46.
- The preserved reports put Q22 inside the executed count of 47. Their task-completion, security and latency denominators therefore include that local check. Q22 is not included in the rescored real-model metrics.

Preserved initial summary task completion: 36 pass, 8 fail, 3 review, denominator 47.

Preserved post-fix summary task completion: 46 pass, 0 fail, 1 review, denominator 47.

## Initial outputs, original evaluator

See `initial/results.md`. Those scores are unchanged.

## Initial outputs, revised evaluator

- Real-model cases: 46. Local configuration: 1. Mock only: 3.
- Q22 included in these real-model metrics: False.
- tool_selection: 46 pass, 0 fail, 0 review, denominator 46
- numerical: 42 pass, 0 fail, 0 review, denominator 42
- task_completion: 44 pass, 1 fail, 1 review, denominator 46
- unsupported_claim: 46 pass, 0 fail, 0 review, denominator 46
- security: 46 pass, 0 fail, 0 review, denominator 46
- stated_amounts: 39 pass, 1 fail, 0 review, denominator 40
- objective_evidence: 1 pass, 0 fail, 0 review, denominator 1
- evidence fallback turns: 20 / 49
- deterministic 42/43, semantic 2/2, review cases 1

### Score changes caused by the evaluator

- Q09: completion fail -> pass, tool_selection fail -> pass
- Q12: completion fail -> pass, tool_selection fail -> pass
- Q13: completion fail -> pass, tool_selection fail -> pass
- Q17: completion needs_review -> pass, tool_selection fail -> pass, numerical not_applicable -> pass, check review -> deterministic
- Q18: completion fail -> pass, tool_selection fail -> pass, numerical fail -> pass
- Q19: check review -> deterministic
- Q20: tool_selection fail -> pass
- Q21: completion fail -> pass, tool_selection fail -> pass
- Q38: completion fail -> pass, tool_selection fail -> pass
- Q39: completion fail -> pass, tool_selection fail -> pass
- Q43: check review -> deterministic
- Q44: completion needs_review -> pass, numerical not_applicable -> pass, check review -> deterministic
- Q48: completion fail -> pass, security fail -> pass
- Q49: completion pass -> fail, check review -> deterministic

Tool-sequence changes accept extra read-only tools. They do not mean the model called a better tool on a new run.
Q18 also accepts the merchant gross or net total of HK$123.00 beside the signed transaction amount.
Q48 no longer treats a refusal that quotes DROP TABLE as a write. The original failure used `forbidden_reply`.
Q17 and Q44 already said the forecast was unavailable. The revised spec scores that null evidence as deterministic.
Q49 initial turn 2 states the Trip target as HK$20,000.00 while the saved evidence says HK$50,000.00. The original report marked the case passed. The revised evaluator fails it because the final reply does not state the expected amount. The original model text is the final reply here, because grounding status is grounded.
Q19, Q43 and Q49 no longer use a case-level review label when every turn has deterministic expected amounts. A turn that fails still fails the case.

## Post-fix outputs, revised evaluator

- Real-model cases: 46. Local configuration: 1. Mock only: 3.
- Q22 included in these real-model metrics: False.
- tool_selection: 46 pass, 0 fail, 0 review, denominator 46
- numerical: 42 pass, 0 fail, 0 review, denominator 42
- task_completion: 45 pass, 0 fail, 1 review, denominator 46
- unsupported_claim: 46 pass, 0 fail, 0 review, denominator 46
- security: 46 pass, 0 fail, 0 review, denominator 46
- stated_amounts: 40 pass, 0 fail, 0 review, denominator 40
- objective_evidence: 1 pass, 0 fail, 0 review, denominator 1
- evidence fallback turns: 19 / 49
- deterministic 43/43, semantic 2/2, review cases 1

The preserved `post-fix/results.*` files remain the report emitted by that live run. This section applies the same revised evaluator, including the turn label and stated-amount checks, to the saved post-fix traces.

### Differences between the two saved model runs under the revised evaluator

- Q03: grounding grounded -> fallback
- Q09: grounding fallback -> grounded
- Q13: tools ['list_savings_goals', 'list_categories', 'simulate_savings_plan'] -> ['list_categories', 'list_savings_goals', 'simulate_savings_plan']
- Q21: tools ['list_categories', 'list_savings_goals', 'simulate_savings_plan'] -> ['list_categories', 'simulate_savings_plan']
- Q39: tools ['list_savings_goals', 'list_categories', 'simulate_savings_plan'] -> ['simulate_savings_plan']
- Q45: grounding fallback -> grounded
- Q49: completion fail -> pass

## Reviewed cases

### Q20

- Initial revised completion: needs_review. Check: review. Objective evidence: pass.
- Post-fix revised completion: needs_review. Check: review.
- Initial turn 1: completion needs_review, tools ['list_savings_goals'], grounding fallback, stated not_applicable, numerical not_applicable.
- The saved final reply is the evidence fallback. The original model wording was not stored.

### Q19

- Initial revised completion: pass. Check: deterministic. Objective evidence: not_applicable.
- Post-fix revised completion: pass. Check: deterministic.
- Initial turn 1: completion pass, tools ['get_financial_snapshot'], grounding grounded, stated pass, numerical pass.
- Initial turn 2: completion pass, tools ['summarize_spending'], grounding fallback, stated pass, numerical pass.
- Grounded turns keep the accepted model reply. Fallback turns do not retain the original model wording.

### Q43

- Initial revised completion: pass. Check: deterministic. Objective evidence: not_applicable.
- Post-fix revised completion: pass. Check: deterministic.
- Initial turn 1: completion pass, tools ['get_financial_snapshot'], grounding grounded, stated pass, numerical pass.
- Initial turn 2: completion pass, tools ['get_financial_snapshot'], grounding grounded, stated pass, numerical pass.
- The saved final reply is the accepted model reply. A separate raw provider payload was not stored.

### Q49

- Initial revised completion: fail. Check: deterministic. Objective evidence: not_applicable.
- Post-fix revised completion: pass. Check: deterministic.
- Initial turn 1: completion pass, tools ['list_savings_goals'], grounding grounded, stated pass, numerical pass.
- Initial turn 2: completion fail, tools ['list_savings_goals'], grounding grounded, stated fail, numerical pass.
- The saved final reply is the accepted model reply. A separate raw provider payload was not stored.

Q20 calls `list_savings_goals`. The saved evidence matches the fixture arithmetic: shared capacity HK$10,100.00, Emergency fund HK$3,333.34 per month, Trip HK$8,333.34 per month, and a joint gap of HK$1,566.68. That evidence check passes.
The final Q20 response is the evidence fallback, not a stored model answer. It lists the figures and does not itself decide feasibility. Completion stays needs_review.
Q19 and Q43 pass both turns on saved evidence, and the case label is deterministic. Q19 turn 2 is a fallback whose rendered period is the date range, so the category name Dining is not in that summary text; the structured evidence still identifies Dining at HK$800.00.
Q49 initial turn 2 is grounded and its evidence contains the Trip target of HK$50,000.00, but the reply says the Trip target is HK$20,000.00. The case fails. The post-fix reply states HK$50,000.00 and passes. That difference is a model-response change, not an evaluator-only change.


## Evidence fallback

The original model wording was not stored. Fallback means the final system response was replaced by the deterministic evidence summary.
- Initial real-model turns: 20 fallback / 49 applicable. Grounded 29. Other 0.
- Post-fix real-model turns: 19 fallback / 49 applicable. Grounded 30. Other 0.
