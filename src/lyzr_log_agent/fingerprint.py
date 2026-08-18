"""Normalize messy log lines so duplicates collapse before they hit the model."""

from __future__ import annotations

import hashlib
import re

UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
RID_RE = re.compile(r"\b(?:rid|request[-_]?id|req|trace[-_]?id)=?\s*[:=]?\s*[A-Za-z0-9_\-:.]+", re.I)
HEX_RE = re.compile(r"\b(?:0x)?[0-9a-fA-F]{8,}\b")
TS_RE = re.compile(
    r"\b\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?\b"
)
IP_RE = re.compile(r"\bip-10-\d+-\d+-\d+\b")
INT_RE = re.compile(r"\b\d{3,}\b")
WS_RE = re.compile(r"\s+")


def normalize_message(message: str) -> str:
    s = message or ""
    s = UUID_RE.sub("<id>", s)
    s = RID_RE.sub("rid=<id>", s)
    s = TS_RE.sub("<ts>", s)
    s = IP_RE.sub("<host>", s)
    s = HEX_RE.sub("<hex>", s)
    s = INT_RE.sub("<n>", s)
    s = s.lower()
    s = WS_RE.sub(" ", s).strip()
    return s


def fingerprint(message: str) -> str:
    norm = normalize_message(message)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def cluster_key(service: str, message: str) -> str:
    return f"{service}|{fingerprint(message)}"
