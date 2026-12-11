"""Review-queue support for the ECG Workbench.

A review queue is a CSV produced from a signal-quality audit. It contains one
row per record to inspect and must provide at least ``db`` and ``record``
columns. Optional columns include ``lead``, ``lead_index``, ``flags``,
``priority``, ``dataset`` and context metrics.

Reviewed/skipped state is local QC state and is stored separately from the
exclusion flags in :mod:`workbench.flags`.
"""

from __future__ import annotations

import csv
import json
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

from workbench.config import USER_CONFIG

_SCHEMA_VERSION = 1
_STATUS_VALUES = {"reviewed", "skipped", "pending"}
_DECISION_VALUES = {"include", "exclude", "pending"}
_AUGMENTED_LEADS = {"III", "AVR", "AVL", "AVF"}
_LIMB_SOURCES = ("I", "II")
_LOCK = threading.Lock()
_QUEUE_CACHE: dict[Path, tuple[float, int, list[dict[str, object]]]] = {}
_DECISION_CACHE: dict[Path, tuple[float, int, dict[str, object]]] = {}


def review_queue_path() -> Path | None:
    """Return the configured review-queue CSV path, or ``None``."""
    override = os.environ.get("ECG_REVIEW_QUEUE")
    if not override:
        return None
    return Path(override).expanduser().resolve()


def review_status_path() -> Path:
    """Return the review-state JSON path.

    ``ECG_REVIEW_STATUS`` overrides the user-wide default at
    ``~/.config/ecg-workbench/review_status.json``.
    """
    override = os.environ.get("ECG_REVIEW_STATUS")
    if override:
        return Path(override).expanduser().resolve()
    return USER_CONFIG.parent / "review_status.json"


def lead_decisions_path() -> Path:
    """Return the per-lead INCLUDE/EXCLUDE state path.

    ``ECG_LEAD_DECISIONS`` overrides the user-wide default at
    ``~/.config/ecg-workbench/lead_decisions.json``.
    """
    override = os.environ.get("ECG_LEAD_DECISIONS")
    if override:
        return Path(override).expanduser().resolve()
    return USER_CONFIG.parent / "lead_decisions.json"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _norm_lead(value: str | None) -> str:
    return (value or "").strip().upper()


def _lead_key(
    db: str,
    record: str,
    lead: str,
    lead_index: int | None,
) -> str:
    """Stable per-lead key.

    Prefer the signal index because lead names differ in case and some adapters
    (e.g. MIT-BIH) expose a variable lead set.  The human-readable lead name is
    still stored in the entry.
    """
    if lead_index is not None:
        return f"{db}::{record}::#{int(lead_index)}"
    return f"{db}::{record}::{_norm_lead(lead)}"


def lead_key(db: str, record: str, lead: str, lead_index: int | None) -> str:
    """Public wrapper for the stable per-lead decision key."""
    return _lead_key(db, record, lead, lead_index)


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "y"}


def _split(value: str | None) -> list[str]:
    return [item for item in (value or "").split("|") if item]


def _normalise_row(row: dict[str, str], index: int) -> dict[str, object] | None:
    db = (row.get("db") or "").strip()
    record = (row.get("record") or "").strip()
    if not db or not record:
        return None

    lead_index: int | None = None
    raw_index = (row.get("lead_index") or "").strip()
    if raw_index:
        try:
            lead_index = int(raw_index)
        except ValueError:
            lead_index = None

    flags = row.get("flags") or ""
    return {
        "index": index,
        "db": db,
        "record": record,
        "lead": (row.get("lead") or "").strip(),
        "lead_index": lead_index,
        "dataset": (row.get("dataset") or db).strip(),
        "record_uid": (row.get("record_uid") or "").strip(),
        "flags": flags,
        "flag_list": _split(flags),
        "flagged_leads": [item.strip() for item in _split(row.get("flagged_leads"))],
        "flagged_lead_indices": _split(row.get("flagged_lead_indices")),
        "flatline_leads": [item.strip() for item in _split(row.get("flatline_leads"))],
        "flatline_lead_indices": _split(row.get("flatline_lead_indices")),
        "all_zero": _truthy(row.get("all_zero")),
        "n_leads": row.get("n_leads") or "",
        "review_segment": int(row["review_segment"]) if (row.get("review_segment") or "").isdigit() else 0,
        "window_start_s": row.get("window_start_s") or "",
        "raw_duration_s": row.get("raw_duration_s") or "",
        "audit_window": (row.get("audit_window") or "").strip(),
        "lead_default": _truthy(row.get("lead_default")),
        "units": (row.get("units") or "").strip(),
        "rail_run_max": row.get("rail_run_max") or "",
        "rail_position_s": row.get("rail_position_s") or "",
        "rail_rule": (row.get("rail_rule") or "").strip(),
        "priority": _truthy(row.get("priority")),
        "max_p2p": row.get("max_p2p") or "",
        "max_abs": row.get("max_abs") or "",
        "rail_samples": row.get("rail_samples") or "",
        "nonfinite_samples": row.get("nonfinite_samples") or "",
    }


def load_queue() -> tuple[Path | None, list[dict[str, object]]]:
    """Load and cache the configured queue, keyed by file mtime and size."""
    path = review_queue_path()
    if path is None or not path.is_file():
        return path, []

    try:
        stat = path.stat()
    except OSError:
        return path, []
    cached = _QUEUE_CACHE.get(path)
    if cached and cached[0] == stat.st_mtime and cached[1] == stat.st_size:
        return path, cached[2]

    rows: list[dict[str, object]] = []
    try:
        with path.open(newline="", encoding="utf-8") as handle:
            for raw in csv.DictReader(handle):
                row = _normalise_row(raw, len(rows))
                if row is not None:
                    rows.append(row)
    except (OSError, csv.Error):
        return path, []

    _QUEUE_CACHE[path] = (stat.st_mtime, stat.st_size, rows)
    return path, rows


def _empty_status() -> dict[str, object]:
    return {"schema_version": _SCHEMA_VERSION, "updated_at": None, "records": {}}


def load_review_status() -> dict[str, object]:
    path = review_status_path()
    try:
        with path.open() as handle:
            data = json.load(handle)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return _empty_status()
    if not isinstance(data, dict) or not isinstance(data.get("records"), dict):
        return _empty_status()
    return data


def set_review_status(db: str, record: str, status: str) -> dict[str, object]:
    """Set ``reviewed``, ``skipped`` or ``pending`` for a record."""
    if status not in _STATUS_VALUES:
        raise ValueError(f"status must be one of {sorted(_STATUS_VALUES)}")
    path = review_status_path()
    key = f"{db}::{record}"
    with _LOCK:
        data = load_review_status()
        records = data.setdefault("records", {})
        if status == "pending":
            records.pop(key, None)
        else:
            records[key] = {
                "db": db,
                "record": record,
                "status": status,
                "updated_at": _now(),
            }
        data["schema_version"] = _SCHEMA_VERSION
        data["updated_at"] = _now()
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".review-", suffix=".json", dir=path.parent)
        try:
            with os.fdopen(fd, "w") as handle:
                json.dump(data, handle, indent=2)
                handle.write("\n")
            os.replace(tmp, path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    return data


def status_map(data: dict[str, object] | None = None) -> dict[str, str]:
    if data is None:
        data = load_review_status()
    records = data.get("records") or {}
    return {
        key: str(entry.get("status"))
        for key, entry in records.items()
        if isinstance(entry, dict) and entry.get("status") in _STATUS_VALUES
    }


def _empty_lead_decisions() -> dict[str, object]:
    return {"schema_version": _SCHEMA_VERSION, "updated_at": None, "leads": {}}


def load_lead_decisions() -> dict[str, object]:
    path = lead_decisions_path()
    try:
        stat = path.stat()
    except OSError:
        return _empty_lead_decisions()
    cached = _DECISION_CACHE.get(path)
    if cached and cached[0] == stat.st_mtime and cached[1] == stat.st_size:
        return cached[2]
    try:
        with path.open() as handle:
            data = json.load(handle)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return _empty_lead_decisions()
    if not isinstance(data, dict) or not isinstance(data.get("leads"), dict):
        return _empty_lead_decisions()
    _DECISION_CACHE[path] = (stat.st_mtime, stat.st_size, data)
    return data


def lead_decision_entries(
    data: dict[str, object] | None = None,
) -> dict[str, dict[str, object]]:
    if data is None:
        data = load_lead_decisions()
    leads = data.get("leads") or {}
    return {
        key: entry
        for key, entry in leads.items()
        if isinstance(entry, dict)
    }


def lead_decision_map(
    data: dict[str, object] | None = None,
) -> dict[str, str]:
    return {
        key: str(entry.get("decision"))
        for key, entry in lead_decision_entries(data).items()
        if entry.get("decision") in _DECISION_VALUES
    }


def _record_entries(
    entries: dict[str, dict[str, object]],
    db: str,
    record: str,
) -> dict[str, dict[str, object]]:
    prefix = f"{db}::{record}::"
    return {
        key: entry
        for key, entry in entries.items()
        if key.startswith(prefix)
    }


def _lead_index_in(available: list[str], lead: str) -> int | None:
    target = _norm_lead(lead)
    for index, name in enumerate(available):
        if _norm_lead(name) == target:
            return index
    return None


def _augment_status(
    lead: str,
    available_leads: list[str],
    flagged_leads: list[str],
    entries: dict[str, dict[str, object]],
    db: str,
    record: str,
) -> tuple[bool, str]:
    """Return whether *lead* can be reconstructed from I and II."""
    lead_name = _norm_lead(lead)
    if lead_name not in _AUGMENTED_LEADS:
        return False, "not an augmented limb lead"

    available = [_norm_lead(name) for name in available_leads if _norm_lead(name)]
    missing = [name for name in _LIMB_SOURCES if name not in available]
    if missing:
        return False, f"missing source lead {', '.join(missing)}"

    flagged = {_norm_lead(name) for name in flagged_leads if _norm_lead(name)}
    flagged_sources = [name for name in _LIMB_SOURCES if name in flagged]
    if flagged_sources:
        return False, f"source lead {', '.join(flagged_sources)} is flagged"

    for source in _LIMB_SOURCES:
        index = _lead_index_in(available_leads, source)
        key = _lead_key(db, record, source, index)
        entry = entries.get(key)
        if entry and entry.get("decision") == "exclude":
            return False, f"source lead {source} is excluded"

    return True, "reconstructable from I and II"


def _recompute_augmented(
    entries: dict[str, dict[str, object]],
    db: str,
    record: str,
    available_leads: list[str],
    flagged_leads: list[str],
) -> None:
    record_entries = _record_entries(entries, db, record)
    if not record_entries:
        return

    available = list(available_leads)
    if not available:
        for entry in record_entries.values():
            stored = entry.get("available_leads") or []
            if stored:
                available = [str(name) for name in stored]
                break

    flagged = list(flagged_leads)
    if not flagged:
        for entry in record_entries.values():
            stored = entry.get("flagged_leads") or []
            if stored:
                flagged = [str(name) for name in stored]
                break

    for entry in record_entries.values():
        lead = str(entry.get("lead") or "")
        if _norm_lead(lead) not in _AUGMENTED_LEADS or entry.get("decision") != "exclude":
            entry["augmented"] = False
            entry["augment_reason"] = (
                "lead is included" if entry.get("decision") == "include"
                else "not an augmented limb lead"
            )
            continue
        augmented, reason = _augment_status(
            lead, available, flagged, entries, db, record
        )
        entry["augmented"] = augmented
        entry["augment_reason"] = reason
        entry["available_leads"] = available
        entry["flagged_leads"] = flagged


def set_lead_decision(
    db: str,
    record: str,
    lead: str,
    lead_index: int | None = None,
    flags: str = "",
    decision: str = "pending",
    record_uid: str = "",
    dataset: str = "",
    available_leads: list[str] | None = None,
    flagged_leads: list[str] | None = None,
    auto_status: str = "unknown",
    auto_detail: str = "",
    confirmed: bool = False,
) -> dict[str, object]:
    """Set ``include``, ``exclude`` or ``pending`` for one record lead.

    ``auto_status`` is the first validation layer (automated signal re-check).
    ``confirmed`` is the second layer (explicit human confirmation).  A
    proposed exclusion is retained but is not treated as an effective
    exclusion by the export/manifest builders.
    """
    if decision not in _DECISION_VALUES:
        raise ValueError(f"decision must be one of {sorted(_DECISION_VALUES)}")
    if not _norm_lead(lead):
        raise ValueError("lead is required")

    available = [str(name).strip() for name in (available_leads or []) if str(name).strip()]
    flagged = [str(name).strip() for name in (flagged_leads or []) if str(name).strip()]
    path = lead_decisions_path()
    key = _lead_key(db, record, lead, lead_index)

    with _LOCK:
        data = load_lead_decisions()
        entries = data.setdefault("leads", {})
        now = _now()

        if decision == "pending":
            entries.pop(key, None)
        else:
            augmented, reason = _augment_status(
                lead, available, flagged, entries, db, record
            )
            is_confirmed = bool(confirmed) or decision == "include"
            entries[key] = {
                "db": db,
                "record": record,
                "record_uid": record_uid,
                "dataset": dataset,
                "lead": lead,
                "lead_index": lead_index,
                "flags": flags,
                "decision": decision,
                "augmented": augmented if decision == "exclude" else False,
                "augment_reason": (
                    reason if decision == "exclude" else "lead is included"
                ),
                "auto_status": auto_status,
                "auto_detail": auto_detail,
                "confirmed": is_confirmed,
                "confirmed_at": now if is_confirmed else None,
                "available_leads": available,
                "flagged_leads": flagged,
                "updated_at": now,
            }

        _recompute_augmented(entries, db, record, available, flagged)
        data["schema_version"] = _SCHEMA_VERSION
        data["updated_at"] = now
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".lead-", suffix=".json", dir=path.parent)
        try:
            with os.fdopen(fd, "w") as handle:
                json.dump(data, handle, indent=2)
                handle.write("\n")
            os.replace(tmp, path)
            try:
                stat = path.stat()
                _DECISION_CACHE[path] = (stat.st_mtime, stat.st_size, data)
            except OSError:
                _DECISION_CACHE.pop(path, None)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    return data


def build_record_decision_index(
    decisions: dict[str, dict[str, object]],
) -> dict[tuple[str, str], list[dict[str, object]]]:
    """Group decisions by (db, record) once per request."""
    index: dict[tuple[str, str], list[dict[str, object]]] = {}
    for key, entry in decisions.items():
        parts = key.split("::", 2)
        if len(parts) != 3:
            continue
        index.setdefault((parts[0], parts[1]), []).append(entry)
    for items in index.values():
        items.sort(
            key=lambda item: (
                str(item.get("updated_at") or ""),
                int(item.get("lead_index") or 0),
            )
        )
    return index


def decision_entry_for_row(
    row: dict[str, object],
    decisions: dict[str, dict[str, object]] | None = None,
    record_index: dict[tuple[str, str], list[dict[str, object]]] | None = None,
) -> dict[str, object] | None:
    """Resolve a row's decision, including record-level default-lead rows."""
    if decisions is None:
        decisions = lead_decision_entries()
    key = _lead_key(
        str(row["db"]),
        str(row["record"]),
        str(row.get("lead") or ""),
        row.get("lead_index"),
    )
    entry = decisions.get(key)
    if entry is not None or not row.get("lead_default"):
        return entry
    if record_index is None:
        record_index = build_record_decision_index(decisions)
    candidates = record_index.get(
        (str(row["db"]), str(row["record"])), []
    )
    return candidates[-1] if candidates else None


def lead_decision_rows(
    data: dict[str, object] | None = None,
) -> list[dict[str, object]]:
    entries = lead_decision_entries(data)
    return [
        entry
        for _, entry in sorted(
            entries.items(),
            key=lambda item: (
                str(item[1].get("db", "")),
                str(item[1].get("record", "")),
                int(item[1].get("lead_index") or 0),
                str(item[1].get("lead", "")),
            ),
        )
    ]


def filter_queue(
    rows: list[dict[str, object]],
    *,
    db: str = "",
    flag: str = "",
    q: str = "",
    priority: bool | None = None,
    status: str = "",
    statuses: dict[str, str] | None = None,
    lead_status: str = "",
    special: str = "",
    decisions: dict[str, dict[str, object]] | None = None,
    record_index: dict[tuple[str, str], list[dict[str, object]]] | None = None,
) -> list[dict[str, object]]:
    if statuses is None:
        statuses = status_map()
    if decisions is None:
        decisions = lead_decision_entries()
    if record_index is None:
        record_index = build_record_decision_index(decisions)
    query = q.strip().lower()
    selected: list[dict[str, object]] = []
    for row in rows:
        if db and row["db"] != db:
            continue
        if flag and flag not in row["flag_list"]:
            continue
        if priority is not None and bool(row["priority"]) is not priority:
            continue
        state = statuses.get(f"{row['db']}::{row['record']}", "")
        if status == "unreviewed" and state in {"reviewed", "skipped"}:
            continue
        if status and status != "unreviewed" and state != status:
            continue

        entry = decision_entry_for_row(row, decisions, record_index)
        decision = str(entry.get("decision") or "") if entry else ""
        augmented = bool(entry.get("augmented")) if entry else False
        confirmed = bool(entry.get("confirmed")) if entry else False

        if lead_status == "undecided" and decision:
            continue
        if lead_status in {"include", "exclude"} and decision != lead_status:
            continue
        if special == "augmented":
            if not (decision == "exclude" and augmented):
                continue
        elif special == "truncated":
            if not (decision == "exclude" and not augmented):
                continue
        elif special == "proposed":
            if not (decision == "exclude" and not confirmed):
                continue
        elif special == "training_dropped":
            if not (decision == "exclude" and not augmented and confirmed):
                continue

        if query:
            haystack = " ".join(
                str(row.get(key, ""))
                for key in (
                    "db",
                    "record",
                    "flags",
                    "record_uid",
                    "dataset",
                    "lead",
                    "flagged_leads",
                )
            ).lower()
            if query not in haystack:
                continue
        selected.append(row)
    return selected


def lead_stats(
    rows: list[dict[str, object]],
    decisions: dict[str, dict[str, object]] | None = None,
    record_index: dict[tuple[str, str], list[dict[str, object]]] | None = None,
) -> dict[str, object]:
    if decisions is None:
        decisions = lead_decision_entries()
    if record_index is None:
        record_index = build_record_decision_index(decisions)

    counts = {
        "total": len(rows),
        "decided": 0,
        "include": 0,
        "exclude": 0,
        "confirmed": 0,
        "proposed": 0,
        "augmented": 0,
        "truncated": 0,
        "training_dropped": 0,
        "priority_total": 0,
        "priority_decided": 0,
        "priority_include": 0,
        "priority_exclude": 0,
        "priority_confirmed": 0,
        "priority_proposed": 0,
        "priority_augmented": 0,
        "priority_truncated": 0,
        "priority_training_dropped": 0,
    }

    for row in rows:
        entry = decision_entry_for_row(row, decisions, record_index)
        decision = str(entry.get("decision") or "") if entry else ""
        augmented = bool(entry.get("augmented")) if entry else False
        confirmed = bool(entry.get("confirmed")) if entry else False
        truncated = decision == "exclude" and not augmented
        training_dropped = truncated and confirmed

        if decision in {"include", "exclude"}:
            counts["decided"] += 1
            counts[decision] += 1
            if confirmed:
                counts["confirmed"] += 1
            else:
                counts["proposed"] += 1
        if decision == "exclude" and augmented:
            counts["augmented"] += 1
        if truncated:
            counts["truncated"] += 1
        if training_dropped:
            counts["training_dropped"] += 1

        if row["priority"]:
            counts["priority_total"] += 1
            if decision in {"include", "exclude"}:
                counts["priority_decided"] += 1
                counts[f"priority_{decision}"] += 1
                if confirmed:
                    counts["priority_confirmed"] += 1
                else:
                    counts["priority_proposed"] += 1
            if decision == "exclude" and augmented:
                counts["priority_augmented"] += 1
            if truncated:
                counts["priority_truncated"] += 1
            if training_dropped:
                counts["priority_training_dropped"] += 1

    counts["pending"] = counts["total"] - counts["decided"]
    counts["priority_pending"] = counts["priority_total"] - counts["priority_decided"]
    counts["auto_screened"] = sum(
        1 for entry in decisions.values() if entry.get("auto_screened")
    )
    return counts


def queue_stats(
    rows: list[dict[str, object]],
    statuses: dict[str, str] | None = None,
) -> dict[str, object]:
    if statuses is None:
        statuses = status_map()

    reviewed = skipped = priority_total = priority_done = 0
    by_dataset: dict[str, int] = {}
    by_flag: dict[str, int] = {}
    for row in rows:
        key = f"{row['db']}::{row['record']}"
        state = statuses.get(key, "")
        if state == "reviewed":
            reviewed += 1
        elif state == "skipped":
            skipped += 1
        if row["priority"]:
            priority_total += 1
            if state in {"reviewed", "skipped"}:
                priority_done += 1
        by_dataset[str(row["dataset"])] = by_dataset.get(str(row["dataset"]), 0) + 1
        for item in row["flag_list"]:
            by_flag[str(item)] = by_flag.get(str(item), 0) + 1

    total = len(rows)
    return {
        "total": total,
        "priority_total": priority_total,
        "reviewed": reviewed,
        "skipped": skipped,
        "pending": total - reviewed - skipped,
        "priority_done": priority_done,
        "by_dataset": dict(sorted(by_dataset.items())),
        "by_flag": dict(sorted(by_flag.items(), key=lambda item: (-item[1], item[0]))),
    }


def queue_facets(rows: list[dict[str, object]]) -> dict[str, object]:
    datasets: dict[str, int] = {}
    flags: dict[str, int] = {}
    for row in rows:
        datasets[str(row["db"])] = datasets.get(str(row["db"]), 0) + 1
        for item in row["flag_list"]:
            flags[str(item)] = flags.get(str(item), 0) + 1
    return {
        "datasets": [
            {"name": name, "count": count}
            for name, count in sorted(datasets.items(), key=lambda item: (-item[1], item[0]))
        ],
        "flags": [
            {"name": name, "count": count}
            for name, count in sorted(flags.items(), key=lambda item: (-item[1], item[0]))
        ],
    }
