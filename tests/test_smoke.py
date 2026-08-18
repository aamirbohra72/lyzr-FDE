"""Harness plumbing tests — no Studio key required."""

from __future__ import annotations

import csv
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lyzr_log_agent.fingerprint import fingerprint  # noqa: E402
from lyzr_log_agent.catalog import remediations  # noqa: E402
from lyzr_log_agent.local_classifier import classify_local  # noqa: E402
from lyzr_log_agent.router import is_obvious_noise  # noqa: E402


def test_dataset_and_eval_bar() -> None:
    csv_path = ROOT / "data" / "track_a_logs.csv"
    if not csv_path.exists():
        subprocess.check_call([sys.executable, str(ROOT / "scripts" / "generate_dataset.py")])
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
    assert len(rows) == 455
    assert sum(r["is_labeled"] == "yes" for r in rows) == 40
    assert sum(r["is_noise"] == "yes" for r in rows) == 200
    fps = {fingerprint(r["message"]) for r in rows}
    assert 8 <= len(fps) <= 30, f"expected heavy duplication, got {len(fps)} fingerprints"

    labeled = [r for r in rows if r["is_labeled"] == "yes"]
    ok_cat = ok_rc = ok_rem = 0
    for r in labeled:
        assert not is_obvious_noise(r["severity"], r["message"])
        d = classify_local(r["message"], r["severity"])
        ok_cat += d.category == r["gt_category"]
        ok_rc += d.root_cause == r["gt_root_cause"]
        ok_rem += d.remediation == r["gt_remediation"]
        assert d.remediation in remediations()
    assert ok_cat / 40 >= 0.85
    assert ok_rc / 40 >= 0.80
    assert ok_rem / 40 >= 0.80

    noise = [r for r in rows if r["is_noise"] == "yes"]
    false_esc = sum(1 for r in noise if not is_obvious_noise(r["severity"], r["message"]))
    assert false_esc / 200 <= 0.05, false_esc


if __name__ == "__main__":
    test_dataset_and_eval_bar()
    print("ok")
