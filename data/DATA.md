# Dataset notes (Appendix A equivalent)

The assignment delivers `track_a_logs.csv`. This repo **generates an equivalent calibrated corpus** so a reviewer can reproduce it:

```bash
python scripts/generate_dataset.py
```

Seed is fixed (`42`). Re-running overwrites `data/track_a_logs.csv` with the same rows.

## Spec mapping

| Spec | This corpus |
|---|---|
| ~455 events | 455 |
| ~16 distinct messages | 10 noise templates + 8 incident types × (canonical + paraphrase), ids stripped → ~16 fingerprints |
| ~200 pure noise | 200 (`is_noise=yes`) |
| 40 labeled | 5 per incident type (3 canonical + 2 paraphrase) |
| Columns | `event_id, service, severity, message, gt_*, is_labeled` |

## Documented extensions (allowed by the assignment)

| Column | Why |
|---|---|
| `ts` | Realistic burst timestamps; stripped by the fingerprint. |
| `is_noise` | Lets the harness compute **false-escalation** on the 200 noise rows. Ground truth for incidents remains the 40 `is_labeled=yes` rows only. The agent never sees this column. |

The agent / Studio prompt is given `service`, `severity`, and `message` only.

## Ground truth is not leaked

`gt_category`, `gt_root_cause`, `gt_remediation` are scored **after** the run. The cheap-path router and local classifier use runbook keywords from `data/remediation_catalog.json`, not the CSV labels.
