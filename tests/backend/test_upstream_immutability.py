"""Verify unmodified upstream_baseline immutability and isolated pytest integrity."""

from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

from schema_pi_gate.guards import verify_upstream_baseline

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
BASELINE_DIR = REPO_ROOT / "backend" / "upstream_baseline"


def test_upstream_baseline_canonical_lf_and_zero_pyc() -> None:
    pyc_files = list(BASELINE_DIR.rglob("*.pyc"))
    assert pyc_files == [], f"Unexpected .pyc files in upstream_baseline: {pyc_files}"

    ok, meta_sha, commit = verify_upstream_baseline(BASELINE_DIR)
    assert ok is True
    assert len(meta_sha) == 64
    assert commit == "310a1239b62f500284ce3bd91b7dabf70467f23e"


def test_unmodified_upstream_pytest_isolated() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        iso = pathlib.Path(tmp_dir) / "upstream_iso"
        shutil.copytree(BASELINE_DIR, iso)
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONPATH"] = str(iso)
        env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider", "test_schema.py"],
            cwd=str(iso),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"Upstream pytest failed:\n{proc.stdout}\n{proc.stderr}"
        assert "120 passed" in proc.stdout
        assert not list(iso.rglob("*.pyc"))
        assert not list(BASELINE_DIR.rglob("*.pyc"))
