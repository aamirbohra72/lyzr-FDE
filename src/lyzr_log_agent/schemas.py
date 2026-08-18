from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class Diagnosis(BaseModel):
    is_incident: bool
    category: str
    root_cause: str
    remediation: str
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str
    human_review: bool = False

    @classmethod
    def noise(cls, rationale: str = "cheap-path noise filter") -> "Diagnosis":
        return cls(
            is_incident=False,
            category="noise",
            root_cause="none",
            remediation="no_action",
            confidence=0.99,
            rationale=rationale,
            human_review=False,
        )

    @classmethod
    def unknown(cls, rationale: str) -> "Diagnosis":
        return cls(
            is_incident=True,
            category="unknown",
            root_cause="unknown",
            remediation="human_review",
            confidence=0.2,
            rationale=rationale,
            human_review=True,
        )


class EventResult(BaseModel):
    event_id: str
    path: str
    fingerprint: str
    cluster_id: str
    diagnosis: Diagnosis
    latency_ms: float
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    llm_calls: int = 0
    raw_response: Optional[str] = None
    extra: dict[str, Any] = Field(default_factory=dict)
