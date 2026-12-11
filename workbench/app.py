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

app = Flask(__name__)
app.config['JSON_SORT_KEYS'] = False

# ── Dataset discovery ──────────────────────────────────────────────────

_adapter_cache = {}
_sig_cache = {}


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
        adapter = _get_adapter(db_name)
        try:
            sig, fields = adapter.load_signal(record)
            anns = adapter.load_annotations(record)
            _sig_cache[key] = (sig, fields, anns)
        except Exception:
            return None, None, None
    return _sig_cache[key]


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
    parser.add_argument('--flags-file', default=None,
                        help='JSON file for record flags (default: ~/.config/ecg-workbench/flags.json)')
    args = parser.parse_args()

    if args.flags_file:
        os.environ['ECG_FLAGS_FILE'] = str(Path(args.flags_file).expanduser())

    data_dir = args.data_dir or args.data_dir_opt
    if data_dir:
        os.environ['ECG_DATA_DIR'] = data_dir
        from workbench.config import remember_data_dir
        remember_data_dir(data_dir)

    data_dir = get_data_dir()
    print(f'Flag file: {flags_path()}')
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

    if os.environ.get('USE_FLASK'):
        app.run(host=args.host, port=args.port, debug=False, threaded=True)
    else:
        from waitress import serve
        serve(app, host=args.host, port=args.port, threads=8)


if __name__ == '__main__':
    main()
