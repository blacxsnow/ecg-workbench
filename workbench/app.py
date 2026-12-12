"""ECG Workbench — Flask viewer with adapter-based dataset discovery."""

import sys
import os
import io
import csv
import json
import argparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask, Response, jsonify, request, send_from_directory
from pathlib import Path
import numpy as np

from workbench.config import get_data_dir, SEGMENT_SEC
from workbench.discover import discover_datasets
from workbench.flags import flags_path, load_flags, set_flag
from workbench.review import (
    active_queue_meta,
    build_record_decision_index,
    decision_entry_for_row,
    filter_queue,
    lead_decision_entries,
    lead_decision_rows,
    lead_decisions_path,
    lead_key,
    lead_stats,
    load_lead_decisions,
    load_queue,
    load_review_status,
    queue_facets,
    queue_notes_path,
    queue_registry,
    queue_stats,
    review_queue_dir,
    review_queue_path,
    review_status_path,
    set_active_queue,
    set_lead_decision,
    set_queue_note,
    set_review_status,
    status_map,
)

app = Flask(__name__)
app.config['JSON_SORT_KEYS'] = False


def _env_flag(name: str) -> bool:
    return str(os.environ.get(name, '')).strip().lower() in {'1', 'true', 'yes', 'on'}


# View-only disables Validation and every write endpoint. It is intended for
# read-only LAN hosting of the Viewer.
_VIEW_ONLY = _env_flag('ECG_VIEW_ONLY')


def view_only() -> bool:
    return _VIEW_ONLY


def set_view_only(enabled: bool = True) -> None:
    global _VIEW_ONLY
    _VIEW_ONLY = bool(enabled)


@app.before_request
def _view_only_guard():
    if not _VIEW_ONLY:
        return None
    # Queue metadata is harmless and lets a stale ?mode=validation link fail
    # cleanly; all other review endpoints and every write are blocked.
    if request.path == '/api/review/queues':
        return jsonify({
            'queues': [],
            'active_id': '',
            'queue_dir': '',
            'notes_path': '',
            'view_only': True,
        })
    if request.path.startswith('/api/review'):
        return jsonify({'error': 'view-only mode'}), 403
    if request.method in {'POST', 'PUT', 'PATCH', 'DELETE'}:
        return jsonify({'error': 'view-only mode'}), 403
    return None


# ── Dataset discovery ──────────────────────────────────────────────────

_adapter_cache = {}
_sig_cache = {}
_queue_event_cache = {}


def _get_db_registry():
    return discover_datasets(get_data_dir())


def _get_adapter(db_name):
    if db_name not in _adapter_cache:
        registry = _get_db_registry()
        if db_name not in registry:
            raise ValueError(f'Unknown dataset: {db_name}')
        adapter_cls, db_path = registry[db_name]
        _adapter_cache[db_name] = adapter_cls(db_path)
    return _adapter_cache[db_name]


def _cached_signal(db_name, record):
    key = (db_name, record)
    if key not in _sig_cache:
        try:
            adapter = _get_adapter(db_name)
            sig, fields = adapter.load_signal(record)
            anns = adapter.load_annotations(record)
            _sig_cache[key] = (sig, fields, anns)
        except Exception:
            return None, None, None
    return _sig_cache[key]


_QUEUE_EVENT_SYMBOLS = {
    "consensus2": "C",
    "xqrs": "X",
    "neurokit2": "N",
    "openecg_rpeak": "O",
    "openecg_est": "E",
    "yolo_est": "Y",
    "semiseg_est": "S",
}


def _queue_events(db, record, segment):
    """Return strategy event times for the active queue, if a sidecar exists."""
    meta = active_queue_meta() or {}
    raw = str(meta.get("events") or "").strip()
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        directory = review_queue_dir()
        if directory is None:
            return None
        path = directory / path
    try:
        stat = path.stat()
    except OSError:
        return None
    cached = _queue_event_cache.get(path)
    if not cached or cached[0] != stat.st_mtime or cached[1] != stat.st_size:
        try:
            cached = (stat.st_mtime, stat.st_size, json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            return None
        _queue_event_cache[path] = cached
    return (cached[2] or {}).get(f"{db}::{record}::{segment}")


# ── API Routes ──────────────────────────────────────────────────────────

@app.route('/')
def index():
    return send_from_directory(app.static_folder, 'index.html')


@app.route('/assets/<path:filename>')
def assets(filename):
    return send_from_directory(app.static_folder + '/assets', filename)


@app.route('/favicon.svg')
def favicon():
    return send_from_directory(app.static_folder, 'favicon.svg')


@app.route('/api/config')
def api_config_get():
    data_dir = str(get_data_dir())
    registry = _get_db_registry()
    return jsonify({
        'data_dir': data_dir,
        'dataset_count': len(registry),
        'view_only': _VIEW_ONLY,
    })


@app.route('/api/config', methods=['POST'])
def api_config_set():
    body = request.get_json(silent=True) or {}
    new_dir = body.get('data_dir', '').strip()
    if not new_dir:
        return jsonify({'error': 'data_dir is required'}), 400
    from pathlib import Path
    p = Path(new_dir).expanduser().resolve()
    if not p.is_dir():
        return jsonify({'error': f'directory does not exist: {p}'}), 400
    os.environ['ECG_DATA_DIR'] = str(p)
    from workbench.config import remember_data_dir
    remember_data_dir(str(p))
    _adapter_cache.clear()
    _sig_cache.clear()
    registry = _get_db_registry()
    return jsonify({
        'data_dir': str(p),
        'dataset_count': len(registry),
    })


@app.route('/api/flags')
def api_flags_get():
    return jsonify(load_flags())


@app.route('/api/flags', methods=['POST'])
def api_flags_set():
    body = request.get_json(silent=True) or {}
    db = str(body.get('db') or '').strip()
    record = str(body.get('record') or '').strip()
    flagged = body.get('flagged')
    if not db or not record:
        return jsonify({'error': 'db and record are required'}), 400
    if not isinstance(flagged, bool):
        return jsonify({'error': 'flagged must be a boolean'}), 400
    try:
        data = set_flag(db, record, flagged)
    except OSError as e:
        return jsonify({'error': str(e)}), 500
    return jsonify({
        'db': db,
        'record': record,
        'flagged': flagged,
        'updated_at': data.get('updated_at'),
        'flags_path': str(flags_path()),
    })


@app.route('/api/flags/export')
def api_flags_export():
    data = load_flags()
    fmt = (request.args.get('format') or 'json').lower()

    if fmt == 'csv':
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(['db', 'record', 'flagged', 'updated_at'])
        for entry in data.get('records', {}).values():
            writer.writerow([
                entry.get('db', ''),
                entry.get('record', ''),
                'true',
                entry.get('updated_at', ''),
            ])
        return Response(
            out.getvalue(),
            mimetype='text/csv',
            headers={'Content-Disposition': 'attachment; filename="workbench_flags.csv"'},
        )

    response = jsonify(data)
    response.headers['Content-Disposition'] = 'attachment; filename="workbench_flags.json"'
    return response


def _queue_payload():
    path, rows = load_queue()
    statuses = status_map()
    lead_data = load_lead_decisions()
    decisions = lead_decision_entries(lead_data)
    return path, rows, statuses, lead_data, decisions


@app.route('/api/review')
def api_review():
    path, rows, statuses, _, decisions = _queue_payload()
    record_index = build_record_decision_index(decisions)
    configured = bool(path and path.is_file())
    if not configured:
        return jsonify({
            'configured': False,
            'queue_path': str(path) if path else '',
            'status_path': str(review_status_path()),
            'lead_decisions_path': str(lead_decisions_path()),
            'total': 0,
            'offset': 0,
            'limit': 0,
            'rows': [],
            'stats': queue_stats([], statuses),
            'lead_stats': lead_stats([], decisions),
            'facets': queue_facets([]),
        })

    raw_priority = (request.args.get('priority') or '').strip().lower()
    priority = None
    if raw_priority in {'1', 'true', 'yes'}:
        priority = True
    elif raw_priority in {'0', 'false', 'no'}:
        priority = False

    try:
        limit = int(request.args.get('limit', 50))
    except (TypeError, ValueError):
        limit = 50
    limit = max(1, min(limit, 500))
    try:
        offset = int(request.args.get('offset', 0))
    except (TypeError, ValueError):
        offset = 0
    offset = max(0, offset)

    selected = filter_queue(
        rows,
        db=(request.args.get('db') or '').strip(),
        flag=(request.args.get('flag') or '').strip(),
        q=request.args.get('q') or '',
        priority=priority,
        status=(request.args.get('status') or '').strip(),
        statuses=statuses,
        lead_status=(request.args.get('lead_status') or '').strip(),
        special=(request.args.get('special') or '').strip(),
        decisions=decisions,
        record_index=record_index,
    )
    page = []
    for row in selected[offset:offset + limit]:
        state = statuses.get(f"{row['db']}::{row['record']}", '')
        entry = decision_entry_for_row(row, decisions, record_index)
        page_row = {**row}
        if entry is not None and row.get('lead_default'):
            page_row['lead'] = entry.get('lead', row.get('lead', ''))
            page_row['lead_index'] = entry.get('lead_index', row.get('lead_index'))
        entry = entry or {}
        page.append({
            **page_row,
            'review_status': state,
            'reviewed': state == 'reviewed',
            'skipped': state == 'skipped',
            'lead_decision': entry.get('decision', ''),
            'lead_confirmed': bool(entry.get('confirmed')),
            'lead_augmented': bool(entry.get('augmented')),
            'lead_augment_reason': entry.get('augment_reason', ''),
            'lead_auto_status': entry.get('auto_status', ''),
            'lead_auto_detail': entry.get('auto_detail', ''),
        })

    meta = active_queue_meta() or {}
    return jsonify({
        'configured': True,
        'queue_path': str(path),
        'queue_id': meta.get('id', ''),
        'queue_label': meta.get('label', ''),
        'queue_created': meta.get('created', ''),
        'queue_overlays': meta.get('overlays', ''),
        'queue_events': meta.get('events', ''),
        'queue_total': len(rows),
        'status_path': str(review_status_path()),
        'lead_decisions_path': str(lead_decisions_path()),
        'total': len(selected),
        'offset': offset,
        'limit': limit,
        'rows': page,
        'stats': queue_stats(rows, statuses),
        'lead_stats': lead_stats(rows, decisions, record_index),
        'facets': queue_facets(rows),
    })


@app.route('/api/review/queues')
def api_review_queues():
    entries = queue_registry()
    meta = active_queue_meta() or {}
    return jsonify({
        'queues': entries,
        'active_id': meta.get('id', ''),
        'queue_dir': str(os.environ.get('ECG_REVIEW_QUEUE_DIR', '')),
        'notes_path': str(queue_notes_path()),
    })


@app.route('/api/review/queue', methods=['POST'])
def api_review_set_queue():
    body = request.get_json(silent=True) or {}
    queue_id = str(body.get('id') or '').strip()
    if not queue_id:
        return jsonify({'error': 'id is required'}), 400
    entry = set_active_queue(queue_id)
    if entry is None:
        return jsonify({'error': f'unknown queue: {queue_id}'}), 404
    return jsonify({'queue': entry})


@app.route('/api/review/note', methods=['POST'])
def api_review_note():
    body = request.get_json(silent=True) or {}
    queue_id = str(body.get('queue_id') or '').strip()
    db = str(body.get('db') or '').strip()
    record = str(body.get('record') or '').strip()
    lead = str(body.get('lead') or '').strip()
    note = str(body.get('note') or '')
    if not queue_id or not db or not record:
        return jsonify({'error': 'queue_id, db and record are required'}), 400
    set_queue_note(queue_id, db, record, lead, note)
    return jsonify({'queue_id': queue_id, 'db': db, 'record': record, 'lead': lead,
                    'note': note.strip(), 'notes_path': str(queue_notes_path())})


@app.route('/api/review/stats')
def api_review_stats():
    path, rows, statuses, _, decisions = _queue_payload()
    record_index = build_record_decision_index(decisions)
    return jsonify({
        'configured': bool(path and path.is_file()),
        'queue_path': str(path) if path else '',
        'status_path': str(review_status_path()),
        'lead_decisions_path': str(lead_decisions_path()),
        'stats': queue_stats(rows, statuses),
        'lead_stats': lead_stats(rows, decisions, record_index),
    })


def _validate_lead_decision(
    db, record, lead, lead_index, flags, segment=0,
    rail_samples=0, max_abs_hint=None,
):
    """First validation layer: re-check the flagged lead on the signal.

    Returns ``confirmed`` when every checked flag is reproduced,
    ``not_reproduced`` when none is, ``partial`` when only some are, and
    ``unknown`` when the signal or the specific check is unavailable.
    """
    sig, fields, _ = _cached_signal(db, record)
    if sig is None or fields is None:
        return {
            'auto_status': 'unknown',
            'auto_detail': 'signal could not be loaded',
            'checks': {},
        }

    names = [str(name) for name in fields.get('sig_name', [])]
    index = None
    if lead_index is not None and 0 <= int(lead_index) < len(names):
        index = int(lead_index)
    else:
        target = str(lead).strip().lower()
        for candidate, name in enumerate(names):
            if name.strip().lower() == target:
                index = candidate
                break
    if index is None:
        return {
            'auto_status': 'unknown',
            'auto_detail': f'lead {lead} not found in {names}',
            'checks': {},
        }

    full_values = np.asarray(sig[:, index], dtype=float)
    units_list = fields.get('units') or []
    units = str(units_list[index]).strip().lower() if index < len(units_list) else 'mv'
    fs = float(fields.get('fs') or 0)
    values = full_values
    if segment and fs > 0:
        segment_samples = int(round(fs * SEGMENT_SEC))
        start = max(0, int(segment) * segment_samples)
        values = values[start:start + segment_samples]

    full_finite = np.isfinite(full_values)
    full_finite_values = full_values[full_finite]
    if full_finite_values.size == 0:
        flag_list = [item for item in (flags or '').split('|') if item]
        confirmed_nonfinite = 'nonfinite' in flag_list
        return {
            'auto_status': 'confirmed' if confirmed_nonfinite else 'not_reproduced',
            'auto_detail': (
                'automated check reproduced: nonfinite'
                if confirmed_nonfinite
                else 'all samples are non-finite; no finite signal to test'
            ),
            'checks': {'nonfinite': True},
            'units': units,
            'lead_index': index,
        }

    window_finite = np.isfinite(values)
    window_finite_values = values[window_finite]
    window_p2p = (
        float(np.ptp(window_finite_values))
        if window_finite_values.size else None
    )
    window_max_abs = (
        float(np.max(np.abs(window_finite_values)))
        if window_finite_values.size else None
    )
    full_p2p = float(np.ptp(full_finite_values))
    full_max_abs = float(np.max(np.abs(full_finite_values)))
    is_mkv = units == 'mkv'
    low_limit = 50.0 if is_mkv else 0.05
    high_limit = 50000.0 if is_mkv else 20.0
    rail_limit = 50000.0 if is_mkv else 30.0

    rail_confirmed = False
    if not is_mkv and window_max_abs is not None:
        if window_max_abs >= rail_limit:
            rail_confirmed = True
        elif rail_samples and max_abs_hint:
            tolerance = max(1e-6, abs(float(max_abs_hint)) * 1e-3)
            rail_confirmed = abs(window_max_abs - float(max_abs_hint)) <= tolerance

    checks = {
        # Local checks use the window shown in the viewer.
        'flatline': window_p2p is not None and window_p2p <= 1e-12,
        'nonfinite': bool(not window_finite.all()),
        'all_zero': (
            window_finite_values.size > 0
            and bool(np.all(window_finite_values == 0.0))
        ),
        # Amplitude metrics are defined on the full record by the audit.
        'low_amplitude': full_max_abs < low_limit,
        'extreme_amplitude': full_p2p > high_limit,
        # 8-bit ISP units are unresolved; do not pretend to validate them.
        'digital_rail': None if is_mkv else rail_confirmed,
    }

    flag_list = [item for item in (flags or '').split('|') if item]
    checked = [item for item in flag_list if checks.get(item) is not None]
    if not checked:
        return {
            'auto_status': 'unknown',
            'auto_detail': 'no automated check for ' + (', '.join(flag_list) or 'this flag'),
            'checks': checks,
            'units': units,
            'lead_index': index,
            'p2p': full_p2p,
            'max_abs': full_max_abs,
            'window_p2p': window_p2p,
            'window_max_abs': window_max_abs,
        }

    results = {item: checks[item] for item in checked}
    confirmed = [item for item, value in results.items() if value]
    failed = [item for item, value in results.items() if not value]
    if len(failed) == 0:
        status = 'confirmed'
        detail = 'automated check reproduced: ' + ', '.join(confirmed)
    elif len(confirmed) == 0:
        status = 'not_reproduced'
        detail = 'automated check did not reproduce: ' + ', '.join(failed)
    else:
        status = 'partial'
        detail = (
            'automated check reproduced ' + ', '.join(confirmed)
            + '; not reproduced ' + ', '.join(failed)
        )
    return {
        'auto_status': status,
        'auto_detail': detail,
        'checks': results,
        'units': units,
        'lead_index': index,
        'p2p': full_p2p,
        'max_abs': full_max_abs,
        'window_p2p': window_p2p,
        'window_max_abs': window_max_abs,
    }


@app.route('/api/review/lead', methods=['POST'])
def api_review_lead():
    body = request.get_json(silent=True) or {}
    db = str(body.get('db') or '').strip()
    record = str(body.get('record') or '').strip()
    lead = str(body.get('lead') or '').strip()
    decision = str(body.get('decision') or '').strip()
    if not db or not record or not lead:
        return jsonify({'error': 'db, record and lead are required'}), 400
    if decision not in {'include', 'exclude', 'pending'}:
        return jsonify({'error': 'decision must be include, exclude or pending'}), 400

    lead_index = body.get('lead_index')
    if lead_index is not None and str(lead_index).strip() != '':
        try:
            lead_index = int(lead_index)
        except (TypeError, ValueError):
            return jsonify({'error': 'lead_index must be an integer'}), 400
    else:
        lead_index = None

    try:
        segment = int(body.get('segment') or 0)
    except (TypeError, ValueError):
        segment = 0
    segment = max(0, segment)

    try:
        rail_samples = int(body.get('rail_samples') or 0)
    except (TypeError, ValueError):
        rail_samples = 0
    max_abs_hint = body.get('max_abs')
    try:
        max_abs_hint = float(max_abs_hint) if max_abs_hint not in (None, '') else None
    except (TypeError, ValueError):
        max_abs_hint = None

    available = body.get('available_leads') or []
    flagged = body.get('flagged_leads') or []
    if not isinstance(available, list) or not isinstance(flagged, list):
        return jsonify({'error': 'available_leads and flagged_leads must be lists'}), 400

    flags = str(body.get('flags') or '')
    confirm_requested = bool(body.get('confirm'))
    auto_status = 'not_applicable'
    auto_detail = ''
    checks = {}

    if decision == 'exclude':
        validation = _validate_lead_decision(
            db, record, lead, lead_index, flags, segment,
            rail_samples, max_abs_hint,
        )
        auto_status = str(validation.get('auto_status') or 'unknown')
        auto_detail = str(validation.get('auto_detail') or '')
        checks = validation.get('checks') or {}
        if lead_index is None and validation.get('lead_index') is not None:
            lead_index = int(validation['lead_index'])
        confirmed = confirm_requested or auto_status == 'confirmed'
        if confirm_requested and auto_status != 'confirmed':
            auto_detail = (auto_detail + '; confirmed manually').strip('; ')
    elif decision == 'include':
        confirmed = True
        auto_detail = 'include decisions do not require automated confirmation'
    else:
        confirmed = False

    try:
        data = set_lead_decision(
            db,
            record,
            lead,
            lead_index=lead_index,
            flags=flags,
            decision=decision,
            record_uid=str(body.get('record_uid') or ''),
            dataset=str(body.get('dataset') or ''),
            available_leads=[str(name) for name in available],
            flagged_leads=[str(name) for name in flagged],
            auto_status=auto_status,
            auto_detail=auto_detail,
            confirmed=confirmed,
        )
    except (OSError, ValueError) as exc:
        return jsonify({'error': str(exc)}), 500

    mark_reviewed = body.get('mark_reviewed', True)
    effective = decision == 'exclude' and confirmed
    review_status = 'reviewed' if (decision == 'include' or effective) else 'pending'
    if mark_reviewed:
        try:
            set_review_status(db, record, review_status)
        except OSError as exc:
            return jsonify({'error': str(exc)}), 500

    key = lead_key(db, record, lead, lead_index)
    entry = (data.get('leads') or {}).get(key) or {}
    return jsonify({
        'db': db,
        'record': record,
        'lead': lead,
        'lead_index': lead_index,
        'segment': segment,
        'decision': decision,
        'confirmed': confirmed,
        'requires_confirmation': decision == 'exclude' and not confirmed,
        'auto_status': auto_status,
        'auto_detail': auto_detail,
        'checks': checks,
        'entry': entry,
        'review_status': review_status if mark_reviewed else '',
        'lead_decisions_path': str(lead_decisions_path()),
    })


@app.route('/api/review/leads/export')
def api_review_leads_export():
    data = load_lead_decisions()
    decision_filter = (request.args.get('decision') or '').strip()
    augmented_filter = (request.args.get('augmented') or '').strip().lower()
    rows = []
    for entry in lead_decision_rows(data):
        if decision_filter and entry.get('decision') != decision_filter:
            continue
        if augmented_filter in {'1', 'true'} and not entry.get('augmented'):
            continue
        if augmented_filter in {'0', 'false'} and entry.get('augmented'):
            continue
        rows.append(entry)

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([
        'db', 'record', 'record_uid', 'dataset', 'lead', 'lead_index',
        'flags', 'decision', 'confirmed', 'auto_status', 'auto_detail',
        'augmented', 'augment_reason', 'updated_at',
    ])
    for entry in rows:
        writer.writerow([
            entry.get('db', ''),
            entry.get('record', ''),
            entry.get('record_uid', ''),
            entry.get('dataset', ''),
            entry.get('lead', ''),
            '' if entry.get('lead_index') is None else entry.get('lead_index'),
            entry.get('flags', ''),
            entry.get('decision', ''),
            'true' if entry.get('confirmed') else 'false',
            entry.get('auto_status', ''),
            entry.get('auto_detail', ''),
            'true' if entry.get('augmented') else 'false',
            entry.get('augment_reason', ''),
            entry.get('updated_at', ''),
        ])
    return Response(
        out.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename="workbench_lead_decisions.csv"'},
    )


@app.route('/api/review/status', methods=['POST'])
def api_review_status():
    body = request.get_json(silent=True) or {}
    db = str(body.get('db') or '').strip()
    record = str(body.get('record') or '').strip()
    status = str(body.get('status') or '').strip()
    if not db or not record:
        return jsonify({'error': 'db and record are required'}), 400
    if status not in {'reviewed', 'skipped', 'pending'}:
        return jsonify({'error': 'status must be reviewed, skipped or pending'}), 400
    try:
        data = set_review_status(db, record, status)
    except (OSError, ValueError) as exc:
        return jsonify({'error': str(exc)}), 500
    entry = (data.get('records') or {}).get(f'{db}::{record}')
    return jsonify({
        'db': db,
        'record': record,
        'status': status,
        'updated_at': entry.get('updated_at') if entry else data.get('updated_at'),
        'status_path': str(review_status_path()),
    })


@app.route('/api/review/export')
def api_review_export():
    data = load_review_status()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(['db', 'record', 'status', 'updated_at'])
    for entry in sorted((data.get('records') or {}).values(),
                        key=lambda item: (item.get('db', ''), item.get('record', ''))):
        writer.writerow([
            entry.get('db', ''),
            entry.get('record', ''),
            entry.get('status', ''),
            entry.get('updated_at', ''),
        ])
    return Response(
        out.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename="workbench_review_status.csv"'},
    )


@app.route('/api/dbs')
def api_dbs():
    registry = _get_db_registry()
    infos = []
    for name in sorted(registry.keys()):
        try:
            adapter = registry[name][0](registry[name][1])
            count = adapter.count_records()
            infos.append({'name': name, 'record_count': count})
        except Exception:
            infos.append({'name': name, 'record_count': 0})
    return jsonify(infos)


@app.route('/api/records')
def api_records():
    db = request.args.get('db')
    if not db:
        return jsonify([])
    q = request.args.get('q', '') or ''
    limit = request.args.get('limit', 50, type=int)
    offset = request.args.get('offset', 0, type=int)
    try:
        adapter = _get_adapter(db)
        records, total = adapter.list_records(query=q, limit=limit, offset=offset)
        return jsonify({'total': total, 'records': records})
    except (ValueError, KeyError):
        return jsonify({'total': 0, 'records': []})


@app.route('/api/record_info')
def api_record_info():
    db = request.args.get('db')
    record = request.args.get('record')
    if not db or not record:
        return jsonify({'error': 'missing params'}), 400
    try:
        adapter = _get_adapter(db)
        meta = adapter.get_metadata(record)
        meta['annotation_sources'] = list(adapter.load_annotations(record).keys())
        return jsonify(meta)
    except Exception as e:
        return jsonify({'error': str(e)}), 404


@app.route('/api/segment')
def api_segment():
    db = request.args.get('db')
    record = request.args.get('record')
    lead_name = request.args.get('lead')
    try:
        seg_idx = int(request.args.get('segment', 0))
    except (ValueError, TypeError):
        seg_idx = 0

    if not db or not record or lead_name is None:
        return jsonify({'error': 'missing params'}), 400

    try:
        sig, fields, anns = _cached_signal(db, record)
        if sig is None:
            return jsonify({'error': 'record not found'}), 404

        sig_names = fields['sig_name']
        if lead_name not in sig_names:
            try:
                lead_idx = int(lead_name)
            except ValueError:
                return jsonify({'error': f'lead {lead_name} not in {sig_names}'}), 400
        else:
            lead_idx = list(sig_names).index(lead_name)

        adapter = _get_adapter(db)
        data = adapter.get_segment(record, lead_idx, seg_idx)
        data['lead_name'] = lead_name
        queued = _queue_events(db, record, seg_idx)
        if queued:
            start = int(data.get('segment_start') or 0)
            fs = float(data.get('fs') or 1) or 1.0
            annotations = data.setdefault('annotations', {})
            for strategy, times in queued.items():
                samples = []
                for value in times:
                    sample = start + int(round(float(value) * fs / 1000.0))
                    if data['segment_start'] <= sample <= data['segment_end']:
                        samples.append(sample)
                if not samples:
                    continue
                symbol = _QUEUE_EVENT_SYMBOLS.get(strategy, "?")
                annotations[f"queue_{strategy}"] = {
                    'sample': samples,
                    'time': [(sample - data['segment_start']) / fs for sample in samples],
                    'symbol': [symbol] * len(samples),
                    'chan': [0] * len(samples),
                }
        data['n_segments'] = (sig.shape[0] + int(fields['fs'] * SEGMENT_SEC) - 1) // int(fields['fs'] * SEGMENT_SEC)

        return jsonify(data)
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/leads_info')
def api_leads_info():
    db = request.args.get('db')
    record = request.args.get('record')
    if not db or not record:
        return jsonify({'error': 'missing params'}), 400
    try:
        adapter = _get_adapter(db)
        meta = adapter.get_metadata(record)
        anns = adapter.load_annotations(record)

        from workbench.adapters.wfdb_adapter import WFDBAdapter
        lead_sources = {}
        for lead in meta['leads']:
            lead_lower = lead.lower()
            if lead_lower in anns:
                lead_sources[lead] = [lead_lower]
            else:
                lead_sources[lead] = list(anns.keys())

        return jsonify({
            'leads': meta['leads'],
            'fs': meta['fs'],
            'n_segments': meta['n_segments'],
            'duration_min': meta['duration_min'],
            'annotation_sources': list(anns.keys()),
            'lead_sources': lead_sources,
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 404


@app.route('/api/diagnosis')
def api_diagnosis():
    db = request.args.get('db')
    record = request.args.get('record')
    if not db or not record:
        return jsonify({'error': 'missing params'}), 400
    try:
        adapter = _get_adapter(db)
        diag = adapter.get_diagnosis(record)
        return jsonify({'diagnosis': diag})
    except Exception as e:
        return jsonify({'error': str(e)}), 404


# ── Entrypoint ─────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description='ECG Workbench — Browse and view ECG datasets.',
        epilog='Example: python -m workbench.app -d /path/to/ecg_data',
    )
    parser.add_argument('data_dir', nargs='?', default=None,
                        help='Directory containing ECG datasets (also: -d / --data-dir, or $ECG_DATA_DIR env var)')
    parser.add_argument('-d', '--data-dir', dest='data_dir_opt', default=None,
                        help='Directory containing ECG datasets')
    parser.add_argument('--port', type=int, default=5000, help='Server port (default: 5000)')
    parser.add_argument('--host', default='127.0.0.1',
                        help='Bind address (default: 127.0.0.1; use 0.0.0.0 to expose)')
    parser.add_argument('--lan', action='store_true',
                        help='Bind to 0.0.0.0 so the Viewer is reachable on the LAN')
    parser.add_argument('--view-only', action='store_true',
                        help='Viewer only: disable Validation and all write APIs')
    parser.add_argument('--flags-file', default=None,
                        help='JSON file for record flags (default: ~/.config/ecg-workbench/flags.json)')
    parser.add_argument('--review-queue', default=None,
                        help='CSV review queue with db,record columns (or $ECG_REVIEW_QUEUE)')
    parser.add_argument('--review-queue-dir', default=None,
                        help='Directory of *.queue files and index.json (or $ECG_REVIEW_QUEUE_DIR)')
    parser.add_argument('--queue-notes', default=None,
                        help='JSON file for queue-specific notes (or $ECG_QUEUE_NOTES)')
    parser.add_argument('--review-status', default=None,
                        help='JSON file for reviewed/skipped state (or $ECG_REVIEW_STATUS)')
    parser.add_argument('--lead-decisions', default=None,
                        help='JSON file for per-lead INCLUDE/EXCLUDE state (or $ECG_LEAD_DECISIONS)')
    args = parser.parse_args()

    if args.view_only:
        set_view_only(True)
    host = '0.0.0.0' if args.lan else args.host

    if args.flags_file:
        os.environ['ECG_FLAGS_FILE'] = str(Path(args.flags_file).expanduser())
    if args.review_queue:
        os.environ['ECG_REVIEW_QUEUE'] = str(Path(args.review_queue).expanduser())
    if args.review_queue_dir:
        os.environ['ECG_REVIEW_QUEUE_DIR'] = str(Path(args.review_queue_dir).expanduser())
    if args.queue_notes:
        os.environ['ECG_QUEUE_NOTES'] = str(Path(args.queue_notes).expanduser())
    if args.review_status:
        os.environ['ECG_REVIEW_STATUS'] = str(Path(args.review_status).expanduser())
    if args.lead_decisions:
        os.environ['ECG_LEAD_DECISIONS'] = str(Path(args.lead_decisions).expanduser())

    data_dir = args.data_dir or args.data_dir_opt
    if data_dir:
        os.environ['ECG_DATA_DIR'] = data_dir
        from workbench.config import remember_data_dir
        remember_data_dir(data_dir)

    data_dir = get_data_dir()
    print(f'Flag file: {flags_path()}')
    if view_only():
        print('Mode: view-only (Validation and write APIs disabled)')
        print('Review queue: disabled in view-only mode')
    else:
        print('Mode: read/write')
        queue_path = review_queue_path()
        if queue_path:
            _, queue_rows = load_queue()
            meta = active_queue_meta() or {}
            print(f'Review queue: {meta.get("label", queue_path.stem)} [{meta.get("id", "")}] ({len(queue_rows):,} rows)')
            print(f'Queue notes: {queue_notes_path()}')
            print(f'Review state: {review_status_path()}')
            print(f'Lead decisions: {lead_decisions_path()}')
        else:
            print('Review queue: not configured (--review-queue or $ECG_REVIEW_QUEUE)')
    registry = _get_db_registry()
    if registry:
        print(f'ECG data directory: {data_dir}')
        print(f'Discovered datasets ({len(registry)}):')
        for name, (cls, path) in sorted(registry.items()):
            print(f'  ✓ {name}  ({cls.__name__})')
    else:
        print(f'ECG data directory: {data_dir}')
        print(f'No datasets discovered.')
        print('Pass --data-dir /path/to/ecg_data or set ECG_DATA_DIR.')

    if host == '0.0.0.0':
        print(f'Listening on http://0.0.0.0:{args.port} (LAN)')
    else:
        print(f'Listening on http://{host}:{args.port}')
    if not view_only():
        print('View-only hosting: add --view-only --lan')

    if os.environ.get('USE_FLASK'):
        app.run(host=host, port=args.port, debug=False, threaded=True)
    else:
        from waitress import serve
        serve(app, host=host, port=args.port, threads=8)


if __name__ == '__main__':
    main()
