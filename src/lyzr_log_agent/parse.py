"""Parse agent output into the closed-set Diagnosis contract."""

from __future__ import annotations

import json
import re
from typing import Any

from .catalog import canonicalize, categories, remediations, root_causes
from .schemas import Diagnosis

JSON_RE = re.compile(r"\{.*\}", re.S)


def _load_json(text: str) -> dict[str, Any] | None:
    if not text:
        return None
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text).strip()
        text = re.sub(r"```$", "", text).strip()
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        m = JSON_RE.search(text)
        if not m:
            return None
        try:
            obj = json.loads(m.group(0))
            return obj if isinstance(obj, dict) else None
        except json.JSONDecodeError:
            return None


def parse_diagnosis(text: str, *, confidence_floor: float = 0.7) -> Diagnosis:
    obj = _load_json(text)
    if not obj:
        return Diagnosis.unknown(f"unparseable agent output: {text[:240]}")

    cat = canonicalize(str(obj.get("category", "")), categories()) or "unknown"
    rc = canonicalize(str(obj.get("root_cause", "")), root_causes()) or "unknown"
    rem = canonicalize(str(obj.get("remediation", "")), remediations())
    if rem is None:
        # Closed-set violation: never let a free-form fix through.
        return Diagnosis(
            is_incident=True,
            category=cat,
            root_cause=rc,
            remediation="human_review",
            confidence=0.3,
            rationale=f"remediation not in approved set: {obj.get('remediation')!r}",
            human_review=True,
        )

    try:
        conf = float(obj.get("confidence", 0.5))
    except (TypeError, ValueError):
        conf = 0.5
    conf = min(1.0, max(0.0, conf))

    is_incident = bool(obj.get("is_incident", cat != "noise"))
    if cat == "noise":
        is_incident = False
        rc = "none"
        rem = "no_action"

    human = bool(obj.get("human_review", False)) or conf < confidence_floor or rem == "human_review"
    if human and rem not in remediations():
        rem = "human_review"

    return Diagnosis(
        is_incident=is_incident,
        category=cat,
        root_cause=rc,
        remediation=rem if not (human and cat == "unknown") else rem,
        confidence=conf,
        rationale=str(obj.get("rationale") or obj.get("reason") or "")[:500],
        human_review=human,
    )
