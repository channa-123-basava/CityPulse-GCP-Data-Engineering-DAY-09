"""Read-only compatibility bridge for Member 3's existing local MySQL results.

Important separation guarantee:
- Member 3's `results/` outputs were generated from an earlier/different synthetic dataset
  (25,000 trips, 800 vehicles, 1,200 drivers, 22,318 payments, 74,908 GPS, 119,156 trip_events;
   note `Data/` in Git omits trips.csv, vehicles.csv, and trip_events.csv).
- Member 4 runs primarily on Shared Baseline B1 (`Member_1_Storage_Security/incoming/`).
- This bridge reads Member 3's published summary files for cross-member visibility and
  NEVER merges or sums rows across the two dataset generations.
"""

from __future__ import annotations

import csv
from collections import Counter
from typing import Any

from .paths_and_config import MEMBER3_DATA_DIR, MEMBER3_RESULTS_DIR, utc_now_iso


def inspect_member3_outputs() -> dict[str, Any]:
    """Inspect Member 3's saved CSV/text results read-only."""
    recon_csv = MEMBER3_RESULTS_DIR / "payment_reconciliation" / "payment_reconciliation.csv"
    refined_counts_csv = MEMBER3_RESULTS_DIR / "refined_validation" / "refined_table_counts.csv"
    failure_tests_csv = MEMBER3_RESULTS_DIR / "failure_tests" / "failure_test_results.csv"

    m3_refined_counts: dict[str, int] = {}
    if refined_counts_csv.exists():
        with refined_counts_csv.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                m3_refined_counts[row["table_name"]] = int(row["total_records"])

    m3_recon_statuses: dict[str, int] = {}
    m3_recon_rows = 0
    if recon_csv.exists():
        counter: Counter[str] = Counter()
        with recon_csv.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                m3_recon_rows += 1
                counter[row["reconciliation_status"]] += 1
        m3_recon_statuses = dict(sorted(counter.items()))

    m3_failure_tests = {"total": 0, "passed": 0}
    if failure_tests_csv.exists():
        with failure_tests_csv.open(encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        m3_failure_tests["total"] = len(rows)
        m3_failure_tests["passed"] = sum(
            1 for r in rows if str(r.get("status", "")).upper() == "PASS"
        )

    m3_data_files = sorted(p.name for p in MEMBER3_DATA_DIR.glob("*") if p.is_file()) if MEMBER3_DATA_DIR.exists() else []
    missing_from_data_dir = [f for f in ("trips.csv", "vehicles.csv", "trip_events.csv") if f not in m3_data_files]

    return {
        "evaluated_at_utc": utc_now_iso(),
        "member3_results_present": MEMBER3_RESULTS_DIR.exists(),
        "datasets_combined": False,
        "dataset_compatibility_note": (
            "Member 3 results were produced on a different synthetic generation (800 vehicles, "
            "1,200 drivers, 22,318 payments, Nov 2026 timestamps) than Shared Baseline B1 "
            "(1,000 vehicles, 1,000 drivers, 22,501 payments, Dec 2026 timestamps). "
            "Rows are intentionally NOT merged or summed across generations."
        ),
        "member3_data_dir_files": m3_data_files,
        "missing_from_member3_data_dir": missing_from_data_dir,
        "member3_refined_table_counts": m3_refined_counts,
        "member3_reconciliation_total_rows": m3_recon_rows,
        "member3_reconciliation_status_counts": m3_recon_statuses,
        "member3_failure_tests": m3_failure_tests,
    }
