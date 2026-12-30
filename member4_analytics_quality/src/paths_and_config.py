"""Shared repository paths, environment config, hashing, and JSON/CSV utilities.

No hardcoded credentials, tokens, or secrets are stored here. Any optional runtime
salt for pseudonymisation is read from the CITYPULSE_PSEUDONYM_SALT environment
variable (falling back to a deterministic non-secret local-demo label only when
running offline simulations).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Directory anchors derived relative to this file so scripts run from any CWD.
M4_SRC_DIR = Path(__file__).resolve().parent
M4_ROOT = M4_SRC_DIR.parent
REPO_ROOT = M4_ROOT.parent

# Existing team directories (read-only inputs; Member 4 never mutates these).
MEMBER1_DIR = REPO_ROOT / "Member_1_Storage_Security"
MEMBER1_INCOMING = MEMBER1_DIR / "incoming"
MEMBER1_CONTRACTS = MEMBER1_DIR / "contracts"
MEMBER1_IAM_FILE = MEMBER1_DIR / "iam.json"
MEMBER1_REPORTS_DIR = MEMBER1_DIR / "reports"
MEMBER1_LAKE_DIR = MEMBER1_DIR / "lake"

MEMBER2_DIR = REPO_ROOT / "Member_2_Streaming"
MEMBER2_WINDOWS_EXEC = MEMBER2_DIR / "reports" / "windows_execution"
MEMBER2_HANDOFF_MANIFEST = MEMBER2_WINDOWS_EXEC / "handoff_manifest.json"

MEMBER3_RESULTS_DIR = REPO_ROOT / "results"
MEMBER3_DATA_DIR = REPO_ROOT / "Data"
MEMBER3_SQL_DIR = REPO_ROOT / "sql"

# Member 4 directories.
M4_CONFIG_DIR = M4_ROOT / "config"
M4_SQL_BQ_DIR = M4_ROOT / "sql" / "bigquery"
M4_SQL_DUCKDB_DIR = M4_ROOT / "sql" / "local_duckdb"
M4_OUTPUTS_DIR = M4_ROOT / "outputs"
M4_RECON_OUT = M4_OUTPUTS_DIR / "reconciliation"
M4_ANALYTICS_OUT = M4_OUTPUTS_DIR / "analytics"
M4_GOVERNANCE_OUT = M4_OUTPUTS_DIR / "governance"
M4_MONITORING_OUT = M4_OUTPUTS_DIR / "monitoring"
M4_DEMO_OUT = M4_OUTPUTS_DIR / "trusted_revenue_demo"
M4_RUNTIME_DIR = M4_ROOT / "runtime"
M4_DOCS_DIR = REPO_ROOT / "docs" / "member4"

DEFAULT_DUCKDB_PATH = M4_RUNTIME_DIR / "citypulse_m4.duckdb"
QUALITY_CONFIG_PATH = M4_CONFIG_DIR / "quality_config.json"
IAM_POLICY_PATH = M4_CONFIG_DIR / "iam_policy_m4.json"


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def load_json(path: Path) -> dict[str, Any]:
    """Read a UTF-8 JSON file into a Python dictionary."""
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Any) -> Path:
    """Write deterministic pretty-printed UTF-8 JSON, creating parents."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
    return path


def load_quality_config(path: Path | None = None) -> dict[str, Any]:
    """Load Member 4 data quality, gate, SLA, and cost configuration."""
    return load_json(path or QUALITY_CONFIG_PATH)


def load_iam_policy(path: Path | None = None) -> dict[str, Any]:
    """Load Member 4 extended least-privilege IAM policy."""
    return load_json(path or IAM_POLICY_PATH)


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file using streaming reads."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_output_dirs() -> None:
    """Ensure all Member 4 output and runtime directories exist."""
    for directory in (
        M4_RECON_OUT,
        M4_ANALYTICS_OUT,
        M4_GOVERNANCE_OUT,
        M4_MONITORING_OUT,
        M4_DEMO_OUT,
        M4_RUNTIME_DIR,
    ):
        directory.mkdir(parents=True, exist_ok=True)


def get_pseudonym_salt() -> bytes:
    """Return salt for HMAC pseudonymisation from environment variable.

    In deployed GCP, Secret Manager injects CITYPULSE_PSEUDONYM_SALT.
    Locally, if unset, uses a non-secret constant scoped to offline demo only.
    """
    env_val = os.getenv("CITYPULSE_PSEUDONYM_SALT")
    if env_val:
        return env_val.encode("utf-8")
    return b"citypulse-local-demo-nonsecret-salt"


def pseudonymise_id(value: str | None, prefix: str = "PSEUDO") -> str | None:
    """Produce stable HMAC-SHA256 pseudonym for sensitive entity IDs."""
    if value is None or str(value).strip() == "":
        return None
    digest = hmac.new(get_pseudonym_salt(), str(value).encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{prefix}_{digest[:12].upper()}"


def mask_keep_last4(value: str | None) -> str | None:
    """Mask identifier retaining only the last 4 characters."""
    if value is None or str(value).strip() == "":
        return None
    s = str(value)
    if len(s) <= 4:
        return "*" * len(s)
    return "*" * (len(s) - 4) + s[-4:]


def latest_member1_report_dir() -> Path | None:
    """Return the latest batch report directory created by Member 1, if present."""
    if not MEMBER1_REPORTS_DIR.exists():
        return None
    dirs = sorted(p for p in MEMBER1_REPORTS_DIR.iterdir() if p.is_dir())
    return dirs[-1] if dirs else None
