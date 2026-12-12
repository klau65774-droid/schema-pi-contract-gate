"""Independent checks on pinned inputs, contract exports and recovery evidence."""

import hashlib
import json
import os
import re
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from schema_pi_gate.api import create_app
from schema_pi_gate.guards import verify_upstream_baseline
from schema_pi_gate.provenance import compute_source_hashes, load_verified_benchmarks
from schema_pi_gate.storage import WalAuditStore

ROOT = Path(__file__).resolve().parents[2]
BASELINE = ROOT / "backend" / "upstream_baseline"


def test_release_blobs_match_git_filters() -> None:
    meta = json.loads((BASELINE / "UPSTREAM_META.json").read_bytes())
    recorded = meta.pop("meta_sha256")
    assert (
        recorded
        == hashlib.sha256((json.dumps(meta, sort_keys=True, indent=2) + "\n").encode()).hexdigest()
    )
    assert len(meta["files"]) == 7 and not list(BASELINE.rglob("*.pyc"))
    for item in meta["files"]:
        p = BASELINE / item["path"]
        raw = p.read_bytes()
        assert b"\r" not in raw and len(raw) == item["bytes"]
        assert hashlib.sha256(raw).hexdigest() == item["sha256"]
        assert (
            hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() == item["git_blob_sha1"]
        )
        if (ROOT / ".git").exists() and shutil.which("git"):
            rel = p.relative_to(ROOT).as_posix()
            assert (
                subprocess.check_output(
                    ["git", "hash-object", f"--path={rel}", rel], cwd=ROOT, text=True
                ).strip()
                == item["git_blob_sha1"]
            )


def test_copy_with_recomputed_empty_manifest_is_untrusted(audit_dir: Path) -> None:
    copy = audit_dir / "copy"
    shutil.copytree(BASELINE, copy)
    meta_file = copy / "UPSTREAM_META.json"
    meta = json.loads(meta_file.read_bytes())
    meta.pop("meta_sha256")
    meta["files"] = []
    meta["meta_sha256"] = hashlib.sha256(
        (json.dumps(meta, indent=2, sort_keys=True) + "\n").encode()
    ).hexdigest()
    meta_file.write_bytes((json.dumps(meta, indent=2, sort_keys=True) + "\n").encode())
    assert not verify_upstream_baseline(copy)[0]


def test_every_sealed_entry_is_hashed(audit_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    verify = runpy.run_path(str(ROOT / "benchmarks" / "run_sealed_benchmarks.py"))[
        "_verify_sealed_manifest"
    ]
    entries = []
    for i in range(61):
        name = f"sample-{i}.json"
        (audit_dir / name).write_bytes(b"{}")
        entries.append({"path": name, "bytes": 2, "sha256": hashlib.sha256(b"{}").hexdigest()})
    meta = {
        "files": entries,
        "file_count": len(entries),
        "dataset_bundle": verify.__globals__["SEALED_BUNDLE"],
    }
    sha = hashlib.sha256((json.dumps(meta, indent=2, sort_keys=True) + "\n").encode()).hexdigest()
    (audit_dir / "MANIFEST.json").write_text(
        json.dumps(dict(meta, manifest_sha256=sha)), encoding="utf-8"
    )
    with pytest.raises(RuntimeError):
        verify(audit_dir)
    monkeypatch.setitem(verify.__globals__, "SEALED_SHA256", sha)
    assert verify(audit_dir) == sha
    (audit_dir / name).write_bytes(b"[]")
    with pytest.raises(RuntimeError, match="integrity"):
        verify(audit_dir)


def test_fail_closed_benchmark_evidence(audit_dir: Path) -> None:
    metrics = ROOT / "docs" / "test_metrics.json"
    assert load_verified_benchmarks(repo_root=ROOT, metrics_path=metrics)[:5] == (
        True,
        False,
        [],
        10,
        10,
    )
    payload = json.loads(metrics.read_bytes())
    assert compute_source_hashes(ROOT) == payload["evaluated_source_hashes"]
    trial = audit_dir / "metrics.json"
    for raw in (b"[]", b"\xff", b"{}", b'{"ci_gates":NaN}'):
        trial.write_bytes(raw)
        assert not load_verified_benchmarks(repo_root=ROOT, metrics_path=trial)[0]
    for key, value in (
        ("ci_gates", {"total": 10, "passed": 10}),
        ("ci_gates", {**payload["ci_gates"], "all_passed": False}),
        ("ci_gates", {**payload["ci_gates"], "passed": "10"}),
        ("sealed_manifest_sha256", "0" * 64),
        ("upstream_commit", "0" * 40),
        (
            "tier3_redaction_and_guards",
            {**payload["tier3_redaction_and_guards"], "ood_exact_full_span_hits": 1},
        ),
    ):
        trial.write_text(json.dumps({**payload, key: value}), encoding="utf-8")
        assert not load_verified_benchmarks(repo_root=ROOT, metrics_path=trial)[0]


def test_markdown_operations_and_error_schemas(audit_dir: Path) -> None:
    doc = (ROOT / "docs" / "API_CONTRACT.md").read_text(encoding="utf-8")
    documented = re.findall(r"^### 2\.\d+ .(GET|POST) ([^ \n]+).$", doc, re.M)
    spec = create_app(db_path=audit_dir / "openapi.db").openapi()
    operations = {
        (method.upper(), path) for path, methods in spec["paths"].items() for method in methods
    }
    assert set(documented) == operations and len(operations) == 8
    assert set(spec["components"]["schemas"]["ErrorResponse"]["required"]) == {
        "error_code",
        "detail",
    }
    for method, path in operations:
        responses = spec["paths"][path][method.lower()]["responses"]
        assert "200" in responses
        if method == "POST":
            assert {"400", "422", "503"}.issubset(responses)
        for code, description in responses.items():
            if code != "200":
                assert description["content"]["application/json"]["schema"]["$ref"].endswith(
                    "/ErrorResponse"
                )


def test_wal_recovers_after_process_exit(audit_dir: Path) -> None:
    db = audit_dir / "abrupt.db"
    WalAuditStore(db)
    # Leave a reader open so the committed transaction stays in the WAL.
    writer = """
import os, sqlite3, sys
from pathlib import Path
from schema_pi_gate.storage import WalAuditStore
db = Path(sys.argv[1])
store = WalAuditStore(db)
reader = sqlite3.connect(db)
reader.execute("BEGIN")
reader.execute("SELECT count(*) FROM audit_events").fetchone()
store.record_event(request_id="committed", contract_id="sample", mode="compare",
                   status="PASSED", error_code=None, latency_ms=1.0, redactions_count=0,
                   diagnostic_preview="ok")
conn = sqlite3.connect(db, isolation_level=None)
conn.execute("BEGIN IMMEDIATE")
conn.execute("DELETE FROM audit_events")
os._exit(23)
"""
    env = {
        **os.environ,
        "PYTHONPATH": str(ROOT / "backend" / "src"),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    result = subprocess.run(
        [sys.executable, "-B", "-c", writer, str(db)], cwd=audit_dir, env=env, timeout=30
    )
    assert result.returncode == 23
    assert Path(str(db) + "-wal").stat().st_size > 32
    recovered = WalAuditStore(db)
    assert (recovered.wal_mode, recovered.synchronous) == ("wal", "FULL")
    assert [event.request_id for event in recovered.list_events()[1]] == ["committed"]
    recovered.checkpoint_truncate()
    assert WalAuditStore(db).list_events()[0] == 1
