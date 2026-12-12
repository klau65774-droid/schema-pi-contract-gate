"""Raspberry Pi 4B 4 GB RAM cap, 75C/80C thermal guard, and upstream baseline integrity."""

from __future__ import annotations

import hashlib
import json
import math
import os
import pathlib
import platform
from dataclasses import dataclass
from typing import Literal

import psutil

PINNED_COMMIT = "310a1239b62f500284ce3bd91b7dabf70467f23e"
PINNED_META_SHA256 = "c3ae31ec9199d3e6e51dba590404cefd1e7101109f553420ad84a51c13709f43"


def baseline_path() -> pathlib.Path:
    package = pathlib.Path(__file__).resolve().parent
    bundled = package / "upstream_baseline"
    return bundled if bundled.is_dir() else package.parents[1] / "upstream_baseline"


ThermalState = Literal["NOMINAL", "THROTTLED", "TRIPPED"]


class ResourceBudgetError(RuntimeError):
    """Raised fail-closed when thermal trip or RAM cap prevents safe execution."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class SystemSnapshot:
    """Point-in-time Raspberry Pi 4B memory and thermal telemetry."""

    ram_cap_mb: int
    process_rss_mb: float
    system_used_mb: float
    system_total_mb: float
    headroom_mb: float
    ram_within_cap: bool
    thermal_c: float
    thermal_warn_c: float
    thermal_trip_c: float
    thermal_state: ThermalState


def _read_thermal_celsius() -> float:
    override = os.environ.get("PI_SIMULATED_TEMP_C", "").strip()
    if override:
        try:
            temp = float(override)
            if math.isfinite(temp):
                return temp
        except ValueError:
            pass
        raise ResourceBudgetError("THERMAL_OR_RAM_GUARD_TRIPPED", "Invalid temperature reading.")

    sysfs_path = pathlib.Path("/sys/class/thermal/thermal_zone0/temp")
    if sysfs_path.exists():
        try:
            millideg = int(sysfs_path.read_text(encoding="utf-8").strip())
            return millideg / 1000.0
        except (OSError, ValueError, OverflowError):
            pass

    try:
        sensors_fn = getattr(psutil, "sensors_temperatures", None)
        sensors = sensors_fn() if callable(sensors_fn) else None
        if isinstance(sensors, dict) and sensors:
            for entries in sensors.values():
                if entries:
                    temp = float(entries[0].current)
                    if math.isfinite(temp):
                        return temp
    except (OSError, ValueError, TypeError, OverflowError):
        pass

    if sysfs_path.exists() or platform.machine().lower() in {"aarch64", "arm64", "armv7l"}:
        raise ResourceBudgetError("THERMAL_OR_RAM_GUARD_TRIPPED", "Temperature sensor unavailable.")
    # Development hosts without sensors have no measured temperature.
    return 0.0


class PiResourceGuard:
    """Enforces Pi 4B 4 GB RAM budget and 75C/80C thermal guardrails."""

    def __init__(
        self,
        *,
        ram_cap_mb: int | None = None,
        thermal_warn_c: float | None = None,
        thermal_trip_c: float | None = None,
    ) -> None:
        self.ram_cap_mb = (
            ram_cap_mb if ram_cap_mb is not None else int(os.environ.get("PI_MAX_RAM_MB", "4096"))
        )
        self.thermal_warn_c = (
            thermal_warn_c
            if thermal_warn_c is not None
            else float(os.environ.get("PI_THERMAL_WARN_C", "75.0"))
        )
        self.thermal_trip_c = (
            thermal_trip_c
            if thermal_trip_c is not None
            else float(os.environ.get("PI_THERMAL_TRIP_C", "80.0"))
        )

        if not (
            0 < self.ram_cap_mb <= 4096
            and 0 < self.thermal_warn_c <= 75.0
            and self.thermal_warn_c < self.thermal_trip_c <= 80.0
        ):
            raise ValueError("Invalid resource guard limits.")

    def snapshot(self) -> SystemSnapshot:
        """Sample process RSS, virtual memory headroom, and CPU thermal state."""
        proc_rss = psutil.Process().memory_info().rss / (1024 * 1024)
        vm = psutil.virtual_memory()
        sys_total = vm.total / (1024 * 1024)
        sys_used = (vm.total - vm.available) / (1024 * 1024)
        sys_avail = vm.available / (1024 * 1024)

        # Effective Pi 4B 4 GB working-set cap: both process RSS must fit within ram_cap_mb
        # and host must retain >= 64 MB free headroom.
        process_cap_ok = proc_rss <= float(self.ram_cap_mb)
        host_headroom_ok = sys_avail >= 64.0
        ram_within_cap = process_cap_ok and host_headroom_ok

        thermal_c = _read_thermal_celsius()
        if not math.isfinite(thermal_c):
            raise ResourceBudgetError(
                "THERMAL_OR_RAM_GUARD_TRIPPED", "Invalid temperature reading."
            )
        if thermal_c >= self.thermal_trip_c:
            thermal_state: ThermalState = "TRIPPED"
        elif thermal_c >= self.thermal_warn_c:
            thermal_state = "THROTTLED"
        else:
            thermal_state = "NOMINAL"

        effective_headroom = max(0.0, min(float(self.ram_cap_mb) - proc_rss, sys_avail))
        return SystemSnapshot(
            ram_cap_mb=self.ram_cap_mb,
            process_rss_mb=round(proc_rss, 2),
            system_used_mb=round(sys_used, 2),
            system_total_mb=round(sys_total, 2),
            headroom_mb=round(effective_headroom, 2),
            ram_within_cap=ram_within_cap,
            thermal_c=round(thermal_c, 2),
            thermal_warn_c=self.thermal_warn_c,
            thermal_trip_c=self.thermal_trip_c,
            thermal_state=thermal_state,
        )

    def enforce(self, *, requested_batch_size: int = 1) -> SystemSnapshot:
        """Fail closed if thermal trip (>= 80C) or RAM cap is breached."""
        snap = self.snapshot()
        if not snap.ram_within_cap:
            raise ResourceBudgetError(
                "THERMAL_OR_RAM_GUARD_TRIPPED",
                f"Process RSS {snap.process_rss_mb} MB or low host headroom violates {snap.ram_cap_mb} MB cap.",
            )
        if snap.thermal_state == "TRIPPED":
            raise ResourceBudgetError(
                "THERMAL_OR_RAM_GUARD_TRIPPED",
                f"CPU temperature {snap.thermal_c}C reached thermal trip threshold {snap.thermal_trip_c}C.",
            )
        if snap.thermal_state == "THROTTLED" and requested_batch_size > 250:
            raise ResourceBudgetError(
                "THERMAL_THROTTLE_BATCH_CAP",
                f"CPU temperature {snap.thermal_c}C >= {snap.thermal_warn_c}C limits batch size to 250 items.",
            )
        return snap


def verify_upstream_baseline(baseline_dir: pathlib.Path) -> tuple[bool, str, str]:
    """Verify canonical LF SHA-256 & Git blob SHA-1 of every file in UPSTREAM_META.json."""
    meta_path = baseline_dir / "UPSTREAM_META.json"
    if not meta_path.exists():
        return False, "", ""

    try:
        raw_meta = meta_path.read_bytes()
        meta = json.loads(raw_meta)
        if (
            not isinstance(meta, dict)
            or meta.get("meta_sha256") != PINNED_META_SHA256
            or meta.get("upstream_commit") != PINNED_COMMIT
            or raw_meta != (json.dumps(meta, indent=2, sort_keys=True) + "\n").encode()
        ):
            return False, "", ""
        recorded_meta_sha = str(meta.get("meta_sha256", ""))
        upstream_commit = str(meta.get("upstream_commit", ""))
        files = meta.get("files", [])
        if not isinstance(files, list) or not recorded_meta_sha:
            return False, "", upstream_commit

        body = {k: v for k, v in meta.items() if k != "meta_sha256"}
        computed_meta_sha = hashlib.sha256(
            json.dumps(body, indent=2, sort_keys=True).encode("utf-8") + b"\n"
        ).hexdigest()
        if computed_meta_sha != recorded_meta_sha:
            return False, recorded_meta_sha, upstream_commit

        expected = {entry["path"] for entry in files} | {"UPSTREAM_META.json"}
        # Installers can compile wheel data. Never import those caches. The
        # source checkout and all other snapshots must contain exactly eight files.
        installed = baseline_dir == pathlib.Path(__file__).resolve().parent / "upstream_baseline"
        found = set()
        for entry_path in baseline_dir.rglob("*"):
            if entry_path.is_symlink() or not entry_path.resolve().is_relative_to(
                baseline_dir.resolve()
            ):
                return False, recorded_meta_sha, upstream_commit
            if not entry_path.is_file():
                continue
            if (
                installed
                and entry_path.parent.name == "__pycache__"
                and entry_path.suffix == ".pyc"
            ):
                continue
            found.add(entry_path.relative_to(baseline_dir).as_posix())
        if found != expected:
            return False, recorded_meta_sha, upstream_commit

        for entry in files:
            rel = str(entry["path"])
            target = baseline_dir / rel
            if not target.is_file():
                return False, recorded_meta_sha, upstream_commit
            raw = target.read_bytes()
            if b"\r" in raw:
                return False, recorded_meta_sha, upstream_commit
            sha256 = hashlib.sha256(raw).hexdigest()
            blob_sha1 = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
            if (
                len(raw) != int(entry["bytes"])
                or sha256 != str(entry["sha256"])
                or blob_sha1 != str(entry["git_blob_sha1"])
            ):
                return False, recorded_meta_sha, upstream_commit

        return True, recorded_meta_sha, upstream_commit
    except (OSError, KeyError, ValueError, TypeError, RecursionError):
        return False, "", ""
