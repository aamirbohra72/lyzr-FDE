"""Token accounting. Prefer API-reported usage; fall back to tiktoken / char heuristic."""

from __future__ import annotations

from dataclasses import dataclass

try:
    import tiktoken

    _ENC = tiktoken.get_encoding("cl100k_base")
except Exception:  # pragma: no cover
    _ENC = None

# OpenAI list prices used as a USD proxy for Lyzr token billing.
# Lyzr meters credits on the same token stream (prompt + KB + response).
PRICES_PER_MILLION = {
    "gpt-4o": (2.50, 10.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4.1-mini": (0.40, 1.60),
}


@dataclass
class Usage:
    prompt_tokens: int
    completion_tokens: int
    model: str

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def cost_usd(self) -> float:
        inn, out = PRICES_PER_MILLION.get(self.model, PRICES_PER_MILLION["gpt-4o"])
        return (self.prompt_tokens * inn + self.completion_tokens * out) / 1_000_000


def count_tokens(text: str) -> int:
    if not text:
        return 0
    if _ENC is not None:
        return len(_ENC.encode(text))
    return max(1, len(text) // 4)


def usage_from_response(payload: dict, prompt: str, completion: str, model: str) -> Usage:
    meta = payload.get("metadata") or payload.get("usage") or {}
    if isinstance(meta, dict):
        pt = meta.get("prompt_tokens") or meta.get("input_tokens") or meta.get("tokens_in")
        ct = meta.get("completion_tokens") or meta.get("output_tokens") or meta.get("tokens_out")
        if pt is not None and ct is not None:
            return Usage(int(pt), int(ct), model)
        total = meta.get("tokens") or meta.get("total_tokens")
        if total is not None:
            total = int(total)
            pt = count_tokens(prompt)
            ct = max(0, total - pt)
            return Usage(pt, ct, model)
    return Usage(count_tokens(prompt), count_tokens(completion), model)
