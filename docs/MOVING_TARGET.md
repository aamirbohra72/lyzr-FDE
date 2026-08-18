# Moving target — p95 tightens to 1.5s

We pick the harder prompt: **p95 <= 1.5s on escalated events**. Re-run with `--signature-cache` is the bonus; the reasoning stands without it.

## What breaks

Optimized already skips ~200 noise calls and collapses duplicates. Remaining p95 is **one gpt-4o-mini round-trip per new fingerprint** — typically 1.5-3.5s. Inside the original 4s SLO; **outside 1.5s** as soon as the network has a slow day. You cannot prompt-engineer 800ms off a 2s HTTP call. You stop waiting on the model on the hot path.

## What we change

1. **Known fingerprints return in-process (<5ms).** `--signature-cache` replays the last approved diagnosis when confidence was >= 0.85. At 50k/day this is most events.
2. **New fingerprints: fail open to `human_review` by 1.2s, then backfill.** The on-call gets a ticket, not a late guessed fix. We never return an unvalidated remediation to beat the clock.
3. **Turn off anything still in front of the model.** No RAG, reflection, RAI pack, or second agent. If KB was enabled “for completeness,” it goes off first.
4. **Do not buy a bigger/faster frontier model and hope.** Caching, not model shopping, is how you make p95.

## Accuracy cost

Repeats of known incidents: F1 unchanged. New wording of an old class: more `human_review`, so **auto-remediation coverage** drops; F1 on the 40 labeled rows stays high once those signatures are warm. True novel outages *should* be human. False-escalation should not get worse (noise still dies on the cheap path).

Tell the VP: you are selling coverage under a hard latency cap, not a better F1. After one warm-up pass this corpus’s labeled events stay auto-labeled; Monday’s new exception class is 0% coverage until a human or the async agent writes the signature. That is correct.

## If they had handed us “cut cost 40%” instead

We are already targeting >>50% vs naive. An extra 40% off the *optimized* bill: shrink the prompt, keep mini, raise cheap-path aggressiveness, cache signatures. Same accuracy trade: more humans, fewer tokens. We would not drop the closed-set validator to save money.

```bash
python harness/run_benchmark.py --provider lyzr --mode optimized
python harness/run_benchmark.py --provider lyzr --mode optimized --signature-cache
```
