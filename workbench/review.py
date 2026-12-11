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
_LOCK = threading.Lock()
_QUEUE_CACHE: dict[Path, tuple[float, int, list[dict[str, object]]]] = {}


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


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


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


def filter_queue(
    rows: list[dict[str, object]],
    *,
    db: str = "",
    flag: str = "",
    q: str = "",
    priority: bool | None = None,
    status: str = "",
    statuses: dict[str, str] | None = None,
) -> list[dict[str, object]]:
    if statuses is None:
        statuses = status_map()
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
        if query:
            haystack = " ".join(
                str(row.get(key, ""))
                for key in ("db", "record", "flags", "record_uid", "dataset")
            ).lower()
            if query not in haystack:
                continue
        selected.append(row)
    return selected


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
