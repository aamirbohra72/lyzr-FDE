"""Cheap-path noise gate. No model, no tokens."""

from __future__ import annotations

import re

from .fingerprint import normalize_message

NOISE_PATTERNS = [
    re.compile(r"get /health"),
    re.compile(r"liveness probe passed"),
    re.compile(r"cache hit "),
    re.compile(r"login success"),
    re.compile(r"metrics scrape"),
    re.compile(r"scheduled job completed"),
    re.compile(r"connection pool stats"),
    re.compile(r"status=200 bytes="),
    re.compile(r"deprecated api usage"),
    re.compile(r"retry succeeded on attempt"),
]


def is_obvious_noise(severity: str, message: str) -> bool:
    if (severity or "").upper() == "INFO":
        norm = normalize_message(message)
        if any(p.search(norm) for p in NOISE_PATTERNS):
            return True
        # Remaining INFO without an ERROR/Exception token is still noise in this corpus.
        if not re.search(r"exception|error|fatal|oom|enospc|timeout|429", norm):
            return True
    norm = normalize_message(message)
    return any(p.search(norm) for p in NOISE_PATTERNS)
