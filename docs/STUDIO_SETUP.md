# Agent Studio — UI fallback

Use this if `python harness/provision_agent.py` returns 4xx.

1. Open [https://studio.lyzr.ai](https://studio.lyzr.ai).
2. **Create agent** named `Log Auto-Remediation (optimized)`.
3. Model: `gpt-4o-mini`. Temperature: `0`.
4. Paste [prompts/optimized_agent.md](../prompts/optimized_agent.md) into Role / Goal / Instructions (the file is the full instruction block).
5. Features:
   - Memory: **off**
   - Reflection: **off**
   - Knowledge Base: **off** (optional: upload `data/kb/approved_runbooks.md` later)
   - Tools: **none**
   - Structured / JSON output: **on** if the builder exposes it
6. Save. Copy the agent id into `LYZR_OPTIMIZED_AGENT_ID`.
7. Repeat for the naive agent with [prompts/naive_agent.md](../prompts/naive_agent.md), model `gpt-4o`, temperature `0.7`, memory on.
8. Make the optimized agent **publicly accessible** (share / publish control in Studio) and put the URL in your submission.

Why these toggles: [docs/OPTIMIZATION_WRITEUP.md](OPTIMIZATION_WRITEUP.md).
