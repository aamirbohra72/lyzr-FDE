"""Lyzr Agent Studio inference client with retries and idempotent session ids."""

from __future__ import annotations

import json
import os
import time
from typing import Any

import requests
from dotenv import load_dotenv

load_dotenv()

DEFAULT_BASE = "https://agent-prod.studio.lyzr.ai"


class LyzrError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class CreditsExhausted(LyzrError):
    pass


class LyzrClient:
    def __init__(
        self,
        api_key: str | None = None,
        user_id: str | None = None,
        base_url: str | None = None,
        timeout_s: float = 45.0,
    ) -> None:
        self.api_key = api_key or os.getenv("LYZR_API_KEY", "")
        self.user_id = user_id or os.getenv("LYZR_USER_ID", "fde-takehome@local")
        self.base_url = (base_url or os.getenv("LYZR_BASE_URL") or DEFAULT_BASE).rstrip("/")
        self.timeout_s = timeout_s
        self.credits_exhausted = False
        self.session = requests.Session()
        self.session.headers.update(
            {
                "x-api-key": self.api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
        )

    @property
    def enabled(self) -> bool:
        return bool(self.api_key) and self.api_key not in {"sk-default-...", ""}

    def create_agent(self, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}/v3/agents/"
        r = self.session.post(url, json=payload, timeout=self.timeout_s)
        if r.status_code >= 400:
            raise LyzrError(f"create_agent {r.status_code}: {r.text[:800]}")
        return r.json()

    def chat(self, agent_id: str, message: str, session_id: str) -> dict[str, Any]:
        """Idempotent per session_id. Retries transient 429/5xx. 402 opens a circuit."""
        if not self.enabled:
            raise LyzrError("LYZR_API_KEY is not set")
        if self.credits_exhausted:
            raise CreditsExhausted("chat 402: credits exhausted (circuit open)", status_code=402)
        body = {
            "user_id": self.user_id,
            "agent_id": agent_id,
            "session_id": session_id,
            "message": message,
        }
        url = f"{self.base_url}/v3/inference/chat/"
        last_err: Exception | None = None
        for attempt in range(4):
            t0 = time.perf_counter()
            try:
                r = self.session.post(url, json=body, timeout=self.timeout_s)
                latency_ms = (time.perf_counter() - t0) * 1000
                if r.status_code in {429, 500, 502, 503, 504}:
                    time.sleep(0.4 * (2**attempt))
                    last_err = LyzrError(f"transient {r.status_code}: {r.text[:400]}", status_code=r.status_code)
                    continue
                if r.status_code == 402:
                    self.credits_exhausted = True
                    raise CreditsExhausted(
                        "chat 402: credits exhausted. Remaining events use the local runbook path.",
                        status_code=402,
                    )
                if r.status_code >= 400:
                    raise LyzrError(f"chat {r.status_code}: {r.text[:800]}", status_code=r.status_code)
                data = r.json()
                data["_latency_ms"] = latency_ms
                data["_http_status"] = r.status_code
                return data
            except CreditsExhausted:
                raise
            except (requests.Timeout, requests.ConnectionError) as e:
                last_err = e
                time.sleep(0.4 * (2**attempt))
        raise LyzrError(f"chat failed after retries: {last_err}")

    @staticmethod
    def extract_text(payload: dict[str, Any]) -> str:
        for key in ("response", "message", "output", "content", "text"):
            val = payload.get(key)
            if isinstance(val, str) and val.strip():
                return val
            if isinstance(val, dict):
                inner = val.get("content") or val.get("text")
                if isinstance(inner, str):
                    return inner
        # Some Studio payloads nest under data
        data = payload.get("data")
        if isinstance(data, dict):
            return LyzrClient.extract_text(data)
        if isinstance(data, str):
            return data
        return json.dumps(payload)
