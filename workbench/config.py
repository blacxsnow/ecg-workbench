"""Workbench configuration.

Resolution order (CLI > project config > env var > user config > platform default):

1. ``--data-dir`` CLI argument                  (via app.py, sets env var)
2. ``./workbench-config.json``                   (project-local, clone workflow)
3. ``ECG_DATA_DIR`` environment variable          (overrides config file)
4. ``~/.config/ecg-workbench/config.json``        (user-wide, pip workflow)
5. Platform default:
   - Linux:   ``$HOME/database/``
   - macOS:   ``$HOME/database/``
   - Windows: ``$USERPROFILE/Documents/database/``
"""

import os
import sys
import json
from pathlib import Path

SEGMENT_SEC = 10

_PROJECT_DIR = Path(__file__).resolve().parent.parent
PROJECT_CONFIG = _PROJECT_DIR / 'workbench-config.json'
USER_CONFIG = Path(
    os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config')
) / 'ecg-workbench' / 'config.json'


def _default_data_dir():
    home = Path.home()
    if sys.platform == 'win32':
        doc = home / 'Documents'
        if doc.is_dir():
            return doc / 'database'
        return home / 'database'
    return home / 'database'


def _load_config(path):
    try:
        if path.exists():
            with open(path) as f:
                return json.load(f)
    except (json.JSONDecodeError, OSError):
        pass
    return {}


def _save_config(path, **kwargs):
    try:
        cfg = _load_config(path)
        cfg.update(kwargs)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'w') as f:
            json.dump(cfg, f, indent=2)
    except OSError:
        pass


def get_data_dir():
    env = os.environ.get('ECG_DATA_DIR')
    if env:
        return Path(env)

    cfg = _load_config(PROJECT_CONFIG)
    saved = cfg.get('data_dir')
    if saved:
        return Path(saved)

    cfg = _load_config(USER_CONFIG)
    saved = cfg.get('data_dir')
    if saved:
        return Path(saved)

    return _default_data_dir()


def remember_data_dir(path):
    resolved = str(Path(path).resolve())
    _save_config(PROJECT_CONFIG, data_dir=resolved)
