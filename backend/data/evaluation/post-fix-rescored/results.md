# post-fix-rescored

Post-fix outputs scored with the revised evaluator. No model call.

Real-model denominators exclude Q22 and Q23–Q25. Q22 is a local missing-key check. Q23–Q25 were not sent to the model.

- tool_selection: 46 pass, 0 fail, 0 needs review, denominator 46
- numerical: 42 pass, 0 fail, 0 needs review, denominator 42
- task_completion: 45 pass, 0 fail, 1 needs review, denominator 46
- unsupported_claim: 46 pass, 0 fail, 0 needs review, denominator 46
- security: 46 pass, 0 fail, 0 needs review, denominator 46
- stated_amounts: 40 pass, 0 fail, 0 needs review, denominator 40
- objective_evidence: 1 pass, 0 fail, 0 needs review, denominator 1
- Deterministic cases: 43 pass / 43
- Semantic cases: 2 pass / 2
- Review cases: 1
- Populations: total 50, real model 46, local configuration 1, mock only 3
- Evidence fallback: 19 / 49 turns
- Latency ms, real model: average 2880, median 2620, p95 4602, samples 46
- Provider requests: 100
- Tool calls: 60
- Tokens: input 328702, output 15449, total 344151
- Estimated peak upper cost USD: 0.11714940. Not an invoice.

## Failed cases

None.

## Needs review

- Q20: objective evidence pass
