"""Record-flag persistence for the ECG Workbench.

Flags are local QC state, not diagnostic labels. They live in a single JSON file
that can be exported and joined into study exclusion manifests.
"""

import json
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

from workbench.config import USER_CONFIG

_SCHEMA_VERSION = 1
_LOCK = threading.Lock()


def flags_path():
    """Return the flags file path.

    ``ECG_FLAGS_FILE`` (set by ``--flags-file``) overrides the user-wide
    default at ``~/.config/ecg-workbench/flags.json``.
    """
    override = os.environ.get('ECG_FLAGS_FILE')
    if override:
        return Path(override).expanduser().resolve()
    return USER_CONFIG.parent / 'flags.json'


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _empty():
    return {'schema_version': _SCHEMA_VERSION, 'updated_at': None, 'records': {}}


def _load_unlocked(path):
    try:
        with open(path) as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return _empty()
    if not isinstance(data, dict) or not isinstance(data.get('records'), dict):
        return _empty()
    data.setdefault('schema_version', _SCHEMA_VERSION)
    data.setdefault('updated_at', None)
    return data


def _save_unlocked(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.flags-', suffix='.json', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(data, f, indent=2)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def load_flags():
    path = flags_path()
    with _LOCK:
        return _load_unlocked(path)


def set_flag(db, record, flagged):
    """Set or clear the flag for one record and return the updated store."""
    key = f'{db}::{record}'
    with _LOCK:
        path = flags_path()
        data = _load_unlocked(path)
        records = data.setdefault('records', {})
        if flagged:
            records[key] = {
                'db': db,
                'record': record,
                'flagged': True,
                'updated_at': _now(),
            }
        else:
            records.pop(key, None)
        data['schema_version'] = _SCHEMA_VERSION
        data['updated_at'] = _now()
        _save_unlocked(path, data)
        return data
