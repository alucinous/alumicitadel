"""Offline, copy-only preparation of a trusted stopped workspace for a new version."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from .backup import _validate, _snapshot_locked, _file_sha256, inspect_database
from .config import load_organization, export_organization
from .drafts import validate_host_organization
from .host import build_host
from .leases import workspace_lease
from .profile import load_profile, organization_digest, digest

MARKER = "UPGRADE_INCOMPLETE"


class UpgradeRefused(ValueError):
    """Fixed, content-free operator guidance for preflight refusal."""


def _regular(path):
    if path.is_symlink() or not path.is_file():
        raise UpgradeRefused("Expected a regular local file")
    return path


def _closed(db_path):
    if any(Path(str(db_path) + suffix).exists() or Path(str(db_path) + suffix).is_symlink()
           for suffix in ("-wal", "-shm", "-journal")):
        raise UpgradeRefused("Stop the old host and use a closed database or verified snapshot")


def _settings(path, org, profile):
    """Read existing identity/budget bindings without initializing the source."""
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        _validate(db)
        if db.execute("SELECT id,fingerprint FROM host_organization").fetchall() != [(1,organization_digest(org))]:
            raise UpgradeRefused("Source organization does not match its database")
        bound = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='host_profile'").fetchone() is not None
        if bound:
            if profile is None or db.execute("SELECT id,fingerprint FROM host_profile").fetchall() != [(1,digest(profile))]:
                raise UpgradeRefused("Original runtime profile required")
        elif profile is not None:
            raise UpgradeRefused("Cannot bind a previously unbound workspace")
        rows = db.execute("SELECT id,ceiling FROM model_budget").fetchall()
        caps = dict(db.execute("SELECT agent,ceiling FROM model_agent_limits"))
        if len(rows) != 1 or rows[0][0] != 1:
            raise UpgradeRefused("Invalid persistent budget")
        budget = rows[0][1]
        executors = {a.id for a in org.agents.values() if a.manager is not None}
        if type(budget) is not int or not 1 <= budget <= 10**12 or any(
                a not in executors or type(v) is not int or not 1 <= v <= budget for a,v in caps.items()):
            raise UpgradeRefused("Invalid persistent budget configuration")
        if bound and (profile["budget"] != budget or profile["agent_limits"] != caps):
            raise UpgradeRefused("Profile budget does not match database")
        return budget, caps


def prepare_upgrade(source, destination, *, profile_path=None):
    """Copy and initialize only the destination, retaining the original for rollback.

    The source must be trusted, stopped and closed. A cooperative source lease
    is held throughout. No inference, downloads, service startup or re-execution.
    """
    source = Path(source).resolve(strict=True)
    destination = Path(destination)
    if not source.is_dir() or not destination.parent.is_dir():
        raise UpgradeRefused("Expected workspace and existing destination parent")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("Destination already exists")
    if destination.resolve().is_relative_to(source):
        raise UpgradeRefused("Choose a separate destination outside the source")
    if (source / MARKER).exists() or (source / MARKER).is_symlink():
        raise UpgradeRefused("Source upgrade incomplete")
    original = _regular(source / "citadel.sqlite3")
    with workspace_lease(original):
        _closed(original)
        org = validate_host_organization(load_organization(_regular(source / "organization.json")))
        profile = load_profile(_regular(Path(profile_path)), org) if profile_path is not None else None
        budget, caps = _settings(original, org, profile)
        original_hash = _file_sha256(original)
        destination.mkdir(mode=0o700, parents=False, exist_ok=False)
        destination = destination.resolve()
        marker = destination / MARKER
        marker.write_text("Upgrade preparation did not finish. Keep the source and retry in a new directory.\n", encoding="utf-8")
        copied = destination / "citadel.sqlite3"
        with workspace_lease(copied):
            export_organization(org, destination / "organization.json")
            if profile is not None:
                with (destination / "runtime-profile.json").open("x",encoding="utf-8") as out:
                    json.dump(profile,out,indent=2,ensure_ascii=True)
                    out.write("\n")
            snapshot = _snapshot_locked(original, copied)
            # Constructing the current trusted runtime performs additive schema
            # initialization only. An unbound workspace has no persisted model
            # or research settings to recover; do not invent a binding.
            if profile is None:
                build_host(copied, organization=org, budget=budget, agent_limits=caps)
            else:
                build_host(copied, organization=org, profile=profile)
            checked = inspect_database(copied)
            for key in ("running_tasks","failed_tasks","open_budget_reservations",
                        "unlinked_open_budget_reservations","interrupted_budget_estimates","profile_bound"):
                if snapshot[key] != checked[key]:
                    raise RuntimeError("Recovery/accounting state changed during upgrade")
            _closed(original)
            _closed(copied)
            if _file_sha256(original) != original_hash:
                raise RuntimeError("Source database changed during preparation")
            report = {"schema_version":1,"prepared":True,"source_database_sha256":original_hash,
                      "copied_snapshot_sha256":snapshot["sha256"],
                      "prepared_database_sha256":_file_sha256(copied),"database":checked,
                      "profile_bound":profile is not None,"profile_schema":profile["schema"] if profile else None,
                      "budget_ceiling":budget,"agent_limits":caps,
                      "original_launch_settings_required":profile is None,
                      "services_started":False,"inference_requests":0,"automatic_recovery":False}
            with (destination / "upgrade.json").open("x",encoding="utf-8") as out:
                json.dump(report,out,indent=2)
                out.write("\n")
            marker.unlink()
        return report
