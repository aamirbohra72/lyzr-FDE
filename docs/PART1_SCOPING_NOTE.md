# Client scoping note — auto-remediation from logs

**To:** VP, Platform Engineering  
**From:** Lyzr FDE  
**Re:** Fund a two-week auto-remediation engagement?  
**Track A** — log/alert noise to a closed-set fix, with an audit trail.

## The problem

Your on-call is not drowning in novel failures. They are drowning in the same Postgres pool error pasted forty times, plus health-checks that should never page a human. People spend the incident staring at duplicates instead of fixing the one real thing. We want a system that throws away noise, collapses repeats into one incident, names it in your language (category + root cause), and proposes a fix **only** from the list your SREs already approved.

## What “production-ready” means — and what a demo breaks

Not “an agent that answers one pasted log.” Production-ready is: the **full** firehose in one run; **measured** accuracy on labeled incidents (not “it looked right”); p95 on **new** escalated fingerprints inside a 6 second Studio hop (we measured 4.4–5.5s on this tenant — the old 4s demo SLO is below the platform floor); a token bill at least **half** of “send every line to GPT-4o”; unknowns going to a **human**, never a guessed kubectl command.

A naive chatbot-per-line fails three ways once real volume and real money show up. **Cost:** you pay a frontier model to classify `GET /health 200` two hundred times a burst. **People:** you page forty times for one incident because nothing deduplicated the stack trace. **Safety:** the model invents a fix that is not on the approved list. Wrong remediation is worse than no remediation.

## The trade-off

We optimize **cost and sanity-at-volume first**, then accuracy, then latency. We will send ambiguous WARNs to a human rather than auto-fix (give up coverage). We will not use the biggest model or reflection loops (give up prose). We will not RAG a 12-item catalog (give up a Studio checkbox). Right call: the catalog must be exact; duplicates are the actual bill; a wrong fix is worse than a slower human.

At 50k events/day this corpus’s mix is ~16 distinct fingerprints per 455 rows. The model sees **new signatures**, not 50k prompts. Average ingest is 0.6 events/s. A 60-second cluster window plus a fingerprint cache keeps LLM QPS in the tens at peak.

## Risks before you commit budget

1. **Signature drift.** New wording misses the cluster. De-risk: unknown fingerprints always go to the agent; confidence below 0.7 is human review; weekly fingerprint review from the audit log.
2. **Stale closed set.** You add a remediation; the agent cannot emit it. De-risk: catalog is a versioned file; the harness rejects anything outside it; deploy is a prompt change, not a retrain.
3. **Over-filtering.** A real ERROR rhymes with “retry succeeded.” De-risk: labeled set includes near-noise WARNs; we track missed-incident rate, not just F1.

## Two-week paid scope

**Week 1 — make it true.** Lock the 12-item catalog with your SRE lead. Stand up the Studio agent (JSON, no memory, no reflection). Ship fingerprinting, noise gate, retries. Run naive-vs-optimized on the full corpus. First accuracy / p95 / $ table.

**Week 2 — make it operable.** Confidence gating + audit log. Soak at 10x replay. Re-tune if you cut cost 40% more or tighten p95 to 1.5s. Handoff: how to re-run the harness, how to add a remediation, who owns the catalog.

Out of scope: auto-executing remediations against prod, a new paging product, training a custom model. Those wait until the table is green.
