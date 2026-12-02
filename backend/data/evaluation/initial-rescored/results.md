# initial-rescored

Initial outputs rescored with the revised evaluator. No model call.

Real-model denominators exclude Q22 and Q23–Q25. Q22 is a local missing-key check. Q23–Q25 were not sent to the model.

- tool_selection: 46 pass, 0 fail, 0 needs review, denominator 46
- numerical: 42 pass, 0 fail, 0 needs review, denominator 42
- task_completion: 44 pass, 1 fail, 1 needs review, denominator 46
- unsupported_claim: 46 pass, 0 fail, 0 needs review, denominator 46
- security: 46 pass, 0 fail, 0 needs review, denominator 46
- stated_amounts: 39 pass, 1 fail, 0 needs review, denominator 40
- objective_evidence: 1 pass, 0 fail, 0 needs review, denominator 1
- Deterministic cases: 42 pass / 43
- Semantic cases: 2 pass / 2
- Review cases: 1
- Populations: total 50, real model 46, local configuration 1, mock only 3
- Evidence fallback: 20 / 49 turns
- Latency ms, real model: average 2740, median 2395, p95 4753, samples 46
- Provider requests: 101
- Tool calls: 63
- Tokens: input 340835, output 15699, total 356534
- Estimated peak upper cost USD: 0.12108930. Not an invoice.

## Failed cases

- Q49: Your saved **Emergency fund** goal has a target of **HK$20,000.00** (deadline 2027-06-02). So far HK$0.00 has been allocated, leaving HK$20,000.00 remaining, which requires about **HK$3,333.34 per month**.

Note: this is the target you save

## Needs review

- Q20: objective evidence pass
