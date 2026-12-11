"""PhysioNet Challenge 2020 adapter.

The Challenge 2020 release stores each source as ``<source>/g<N>/`` group
directories.  Each group contains a ``RECORDS`` file plus ``.hea`` / ``.mat``
WFDB records (MATLAB-v4 containers with a 24-byte header).  The standard
``WFDBAdapter`` only lists ``.dat`` files when no root ``RECORDS`` exists, so
it reports zero records for this layout.  This adapter handles the nested
group layout, loads signals through WFDB, and resolves ``# Dx`` SNOMED codes
against the Challenge scored/unscored mapping.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

import wfdb

from .base import DatasetAdapter

_LABEL_MAP: dict[str, dict[str, object]] | None = None


def _group_sort_key(path: Path):
    match = re.fullmatch(r"g(\d+)", path.name)
    return (0, int(match.group(1))) if match else (1, path.name)


def _load_label_map() -> dict[str, dict[str, object]]:
    global _LABEL_MAP
    if _LABEL_MAP is not None:
        return _LABEL_MAP

    mapping: dict[str, dict[str, object]] = {}
    data_dir = Path(__file__).resolve().parent / "data"
    for name, scored in [
        ("dx_mapping_scored.csv", True),
        ("dx_mapping_unscored.csv", False),
    ]:
        path = data_dir / name
        if not path.exists():
            continue
        with path.open(encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                code = (row.get("SNOMED CT Code") or "").strip()
                if not code:
                    continue
                mapping[code] = {
                    "name": (row.get("Dx") or "").strip(),
                    "acronym": (row.get("Abbreviation") or "").strip(),
                    "scored": scored,
                }
    _LABEL_MAP = mapping
    return mapping


def _parse_comments(comments) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for raw in comments:
        line = str(raw).strip()
        if line.startswith("#"):
            line = line[1:].strip()
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        value = value.strip()
        if value:
            parsed[key] = value
    return parsed


class Challenge2020Adapter(DatasetAdapter):
    """Read a Challenge 2020 source directory containing ``g<N>`` groups."""

    @classmethod
    def detect(cls, path):
        path = Path(path)
        if not path.is_dir():
            return False
        groups = [
            child
            for child in path.iterdir()
            if child.is_dir()
            and re.fullmatch(r"g\d+", child.name)
            and (child / "RECORDS").exists()
        ]
        if not groups:
            return False
        return any(
            any(group.glob("*.hea")) or any(group.glob("*.mat"))
            for group in groups
        )

    def _groups(self) -> list[Path]:
        return sorted(
            [
                child
                for child in self.path.iterdir()
                if child.is_dir()
                and re.fullmatch(r"g\d+", child.name)
                and (child / "RECORDS").exists()
            ],
            key=_group_sort_key,
        )

    def list_records(self, query=None, limit=None, offset=0):
        records: list[str] = []
        for group in self._groups():
            rec_file = group / "RECORDS"
            if rec_file.exists():
                with rec_file.open() as handle:
                    for line in handle:
                        record_id = line.strip()
                        if record_id and not record_id.startswith("#"):
                            records.append(f"{group.name}/{record_id}")
            else:
                for header in sorted(group.glob("*.hea")):
                    records.append(f"{group.name}/{header.stem}")
        return self._filter_records(records, query, limit, offset)

    def load_signal(self, record):
        return wfdb.rdsamp(str(self.path / record))

    def load_annotations(self, record):
        # The public Challenge release contains no .atr/.ann files.
        return {}

    def get_diagnosis(self, record):
        try:
            _, fields = wfdb.rdsamp(str(self.path / record), sampto=1)
        except Exception:
            return None

        parsed = _parse_comments(fields.get("comments", []))
        result: dict[str, object] = {
            "age": parsed.get("age"),
            "sex": parsed.get("sex"),
            "rx": parsed.get("rx"),
            "hx": parsed.get("hx"),
            "sx": parsed.get("sx"),
        }

        codes = [
            code.strip()
            for code in parsed.get("dx", "").split(",")
            if code.strip()
        ]
        if codes:
            label_map = _load_label_map()
            result["dx_codes"] = [
                {
                    "code": code,
                    **label_map.get(
                        code,
                        {"name": "", "acronym": "", "scored": False},
                    ),
                }
                for code in codes
            ]
        return result
