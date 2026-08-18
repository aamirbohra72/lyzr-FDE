"""End-to-end submit path: smoke the bar, write the table."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    extra = sys.argv[1:]
    cmd = [sys.executable, str(ROOT / "harness" / "smoke_test.py")]
    if "--live" in extra:
        subprocess.check_call(cmd, cwd=ROOT)
    else:
        subprocess.check_call(cmd + ["--offline"], cwd=ROOT)
    print("\nSubmit artifacts:")
    print("  docs/RESULTS_TABLE.md")
    print("  docs/PART1_SCOPING_NOTE.md")
    print("  docs/AGENTS.md")
    print("  https://studio.lyzr.ai/agent/6a843b5ad108a5519f0e0b47")


if __name__ == "__main__":
    main()
