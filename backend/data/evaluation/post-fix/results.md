# Real-model benchmark (post-fix)

This file records one measured run. It was not used to tune prompts, and it is not a general accuracy claim.

Provider `deepseek`, model `deepseek-flash`, concurrency 1.
Stopped: completed.

- tool_selection: 46 pass, 0 fail, 0 needs review, denominator 46
- numerical: 42 pass, 0 fail, 0 needs review, denominator 42
- task_completion: 46 pass, 0 fail, 1 needs review, denominator 47
- unsupported_claim: 46 pass, 0 fail, 0 needs review, denominator 46
- security: 47 pass, 0 fail, 0 needs review, denominator 47
- Deterministic cases: 41 pass / 41
- Semantic cases: 2 pass / 2
- Review cases: 4
- Latency ms: average 2819, median 2620, p95 4602, samples 47
- Provider requests: 100
- Tool calls: 60
- Tokens: input 328702, output 15449, total 344151
- Estimated peak upper cost USD: 0.11714940. Peak cache-miss upper bound from the official DeepSeek pricing page. Not an invoice. billed_cost_usd is unavailable.

## Failed cases

None.

## Needs review

- Q20: The model wording did not match the tool results, so the amounts below come directly from the financial services.
target_cents: HK$20,000.00 (ledger) [Emergency fund]
allocated_cents: HK$0.00 (ledger) [Emergency fund]
remaining_cents: HK$20
