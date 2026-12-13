# ECG Workbench

A local ECG visualization and annotation viewer for ECG recordings and
associated annotations.

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Launch (point at your ECG data directory)
python -m workbench.app -d /path/to/ecg/datasets
```

Open http://localhost:5000

The data directory is remembered — next time you can just run:

```bash
python -m workbench.app
```

### View-only LAN hosting

To share the Viewer read-only on a local network:

```bash
python -m workbench.app -d /path/to/ecg/datasets --view-only --lan
```

- `--view-only` hides the Validation tab, forces Viewer mode and disables every
  write endpoint (`/api/config`, `/api/flags` POST, queue switching, notes,
  lead decisions and review status). The review APIs also return `403`.
- `--lan` binds to `0.0.0.0` instead of `127.0.0.1`. You can use
  `--host 0.0.0.0` instead.
- The header shows a **View-only** badge and no Viewer/Validation switch.
- Existing record flags remain visible, but cannot be changed.
- If no data folder is configured, the page tells the viewer to ask the host;
  it does not expose the folder picker.

There is no authentication. Bind to a trusted LAN only, or put the app behind
a reverse proxy / firewall. The default remains `127.0.0.1`.

## Usage

1. Point at a directory containing ECG datasets using `--data-dir`, the
   `ECG_DATA_DIR` environment variable, or a positional argument:

   ```bash
   python -m workbench.app /path/to/ecg_data
   # or
   export ECG_DATA_DIR=/path/to/ecg_data
   python -m workbench.app
   ```

2. The application automatically discovers supported ECG datasets.
3. Select a database. The record browser immediately loads the first 50
   records (or filtered matches when you type). Use the search box to narrow
   the list and the ◀/▶ page controls to move through results. You do not need
   to know a filename in advance.
4. Use the **◀ / ▶** buttons at the left and right of the record box to step to
   the previous or next record directly. These quick steps always start with a
   fresh lead layout (the current panels are dropped) so rapid stepping stays
   responsive; this is noted by the small hint in the top-right of the header.
5. Select a record and lead to view the signal.
6. Toggle annotations with the global **Annotations** bar above the panels; use the per-panel **Annotations** checkbox for local control. Per-lead annotation files are applied automatically to the matching lead and are no longer repeated in every panel header.
7. The **Show diagnosis** toggle is in the Viewer controls row (and in the
   Validation queue filters) and is off by default; enabling it opens a
   fixed-size diagnosis card at the top right. If no record is selected, or the
   record has no diagnostic labels, the card shows **No diagnostic data in the
   record/lead**. The data folder is shown as a small line above the "ECG
   Workbench" title.
8. Use multi-lead view by adding leads with the "Add Lead" control.
9. Use **Keep leads across record changes** to preserve the current panel layout when switching records from the list. When enabled, every current-record lead remains available in the Add Lead dropdown, even if that lead is already displayed; this allows duplicate panels for direct lead-to-lead comparison. Panels whose lead is absent from the new record show a clear "not available" message. Quick ◀/▶ steps ignore this setting and reset the layout.
10. Use the **Auto-populate** dropdown to create panels automatically for the selected lead groups (`All`, `I`, `II`, `III`, `aVR`, `aVL`, `aVF`, `V1–V6`). Auto-populate is enabled by default and can be turned off from the dropdown; it is applied when a record is selected and when the lead-group selection changes.
11. Enable **Fast overview** in the Viewer Performance control (or the Validation queue filters) for a static, downsampled, annotation-free rendering with zoom and hover disabled. It uses SVG instead of WebGL, so it avoids GPU/WebGL context pressure while scanning many leads; turn it off to restore the interactive charts.
12. The Record label shows your position in the current list (`5 / 12,345`). In Validation, click **Flag** in the queue note row to mark the current queue record **FLAGGED** for exclusion review; flagged records show a ⚑ in the Viewer record browser. Flags are stored in `~/.config/ecg-workbench/flags.json` (override with `--flags-file`) and can be downloaded as JSON or CSV from the same queue row.
13. Pass a signal-audit CSV with `--review-queue` to open the **Review queue** panel. It filters by dataset, flag, lead decision and priority, jumps directly to a record and its flagged lead, and records a binary `INCLUDE` / `EXCLUDE` decision per lead.

### Chart controls

- **Renderer** selects `Plotly SVG` (default; no WebGL contexts) or `Plotly WebGL` (faster for dense traces, but can show rendering tiles). The choice is remembered.
- **Link zoom/pan** synchronizes the time axis, Zoom/Pan mode and Reset across all panels; amplitude axes stay per lead.
- **Ctrl + mouse wheel** zooms around the cursor. A normal wheel scrolls the page.
- The panel toolbar provides **Zoom**, **Pan** and **Reset**; double-clicking the plot also resets the axes.
- Segment controls are linked across panels: stepping or sliding in one panel moves all panels.
- Records longer than one 10 s segment show a second **Record time (s)** axis at the top with absolute time from the start of the record; the bottom axis remains segment-relative and uses sub-second ticks (0.25 s at 10 s, finer when zoomed).
- The lower-edge grip on each panel resizes its height; double-click the grip to reset.
- The **📖 Docs** button in the bottom-right corner opens the in-app usage guide.

## Viewer and Validation modes

The header has a **Viewer | Validation** switch:

- **Viewer** — clean browsing: database/record controls, Add Lead,
  Auto-populate, Performance, Record navigation, Diagnosis and ECG panels.
  The queue card and record-flag controls are hidden.
- **Validation** — queue-driven review: the queue selectors, filters, notes,
  record flag with JSON/CSV exports, Fast overview and Show diagnosis toggles,
  plus the ECG panels with native queue event markers. The general
  database/record/Add Lead/Auto-populate controls are hidden; clicking a
  queue row is what loads its record and lead.

Switching modes keeps the selected dataset but clears the selected record,
lead panels and pending queue target, so Viewer leads never appear in
Validation and vice versa. Validation starts with an empty workspace until a
queue row is opened.

The mode is persisted in `localStorage` (`ecg-workbench-mode`) and can be set
directly with `?mode=viewer` or `?mode=validation`. If no queue is configured,
the Validation tab is disabled. When the server is started with `--view-only`,
the switch is hidden, Viewer mode is forced, and Validation URLs fall back to
Viewer.

## Review queues

A review queue is a CSV with at least `db` and `record` columns. Optional
columns are `lead`, `lead_index`, `review_segment`, `window_start_s`,
`raw_duration_s`, `audit_window`, `flagged_leads`, `flagged_lead_indices`,
`flatline_leads`, `flags`, `priority`, `dataset`, `record_uid`, `max_p2p`,
`max_abs`, `units`, `rail_run_max`, `rail_position_s`, `rail_rule`,
`rail_samples`, `nonfinite_samples`, `note` and `reason`.

When `review_segment` is present, selecting the queue row opens that 10 s
segment instead of segment 0. This is essential for long records whose audit
window is the centre of the recording or a specific anomaly segment.

```bash
python -m workbench.app -d /path/to/ecg_data \
  --review-queue /path/to/workbench_review_queue.csv
# or
export ECG_REVIEW_QUEUE=/path/to/workbench_review_queue.csv
```

### Queue directory and labels

For multiple queues, point the app at a directory of `*.queue` files:

```bash
python -m workbench.app -d /path/to/ecg_data \
  --review-queue-dir /path/to/queues
# or
export ECG_REVIEW_QUEUE_DIR=/path/to/queues
```

`.queue` files are ordinary CSV; the extension is only a naming convention.
`index.json` supplies the labels and default:

```json
{
  "default": "task2_manual_candidates",
  "queues": [
    {"id": "task2_manual_candidates", "label": "Task 2 manual candidates",
     "file": "task2_manual_candidates.queue", "count": 101,
     "overlays": "results/figures/...", "events": ""}
  ]
}
```

The header gains a queue selector and shows the active label and count.
Changing the selector switches the active queue immediately and reloads its
rows; the queue heading and Validation tab count follow the selection.
A single `--review-queue` / `ECG_REVIEW_QUEUE` path remains supported and
takes precedence over the directory.

An optional `events` sidecar (JSON, keyed by `db::record::segment`) adds
native marker tracks to the waveform: one annotation source per strategy
(`queue_consensus2`, `queue_xqrs`, `queue_neurokit2`, `queue_openecg_rpeak`,
`queue_openecg_est`, `queue_yolo_est`, `queue_semiseg_est`). The markers are
rendered by the normal annotation layer, so no overlay PNG has to be
generated. The source labels can be toggled in the lead panel.

Queue-specific notes are stored separately from record/lead flags and
decisions:

```text
~/.config/ecg-workbench/queue_notes.json
```

Override with `--queue-notes` or `ECG_QUEUE_NOTES`. Notes are keyed by
queue, record and lead; the queue row shows a `note` chip and the current
row has an editable **Queue note** field. Clearing the field removes the
note and falls back to the queue CSV's default `note`.

The queue records one binary decision per lead:

- **INCLUDE** — use the lead.
- **EXCLUDE** — do not use the native lead.

Training is opt-in: a queue record is used only after an explicit **INCLUDE**.
Records with no decision remain evaluation-only until flagged; the header shows
`INCLUDE-only training` as a reminder.

Keyboard: `i` include, `e` exclude, `u` undo, `n` / `p` move without deciding.

Decisions are written immediately to
`~/.config/ecg-workbench/lead_decisions.json` (override with
`--lead-decisions`); no separate save step is required. The queue shows
**auto-saved**. Rows whose audit flag is record-level receive a stable default
review lead (`II` for standard 12-lead datasets, `II` index 6 for IKEM, first
lead for MIT-BIH), and existing decisions are retained and displayed after
changing dataset filters. **Hide done** hides reviewed rows, not decisions.
**Export leads** downloads the decision CSV; **Export status** downloads the
record-level review state.

### Double-layer validation

1. **Automated check** — before an `EXCLUDE` is accepted, the Workbench
   re-checks the flagged lead on the signal (flatline, non-finite, all-zero,
   low/high amplitude, and digital rails where the units are known).
2. **Manual confirmation** — if the automated check does not reproduce the
   flag, or cannot check it, the exclusion is stored as `PROPOSED` and is not
   applied until the user confirms it with a second `EXCLUDE`.

This prevents a false-positive audit flag from silently deleting usable data.

### Augmented limb leads

For `III`, `aVR`, `aVL`, `aVF`, an excluded lead is marked `AUGMENTED` when
both `I` and `II` are present, are not in the record's flagged-lead set, and
are not themselves excluded. The lead can then be reconstructed from I and II.
If either source lead is flagged or excluded, the augmentation flag is cleared
and the exclusion stands as a normal one.

To build a queue from the project audit tables, run
`experiments/33_build_review_queue.py` from the parent repository.

## Supported ECG Formats

Reads ECG data in WFDB-compatible formats (PhysioNet), including datasets
that use `.hea`, `.dat`, `.mat` files with associated annotation files
(`.atr`, `.man`, `.q1c`, `.q2c`, `.pwave`, `.qrs`, etc.).

Dataset discovery is automatic — the application scans the data directory and
detects supported formats without requiring configuration. IKEM 1.0.0 is read
lazily from HDF5; its int16 tracings are converted to mV using the 4.88 µV/LSB
scale. ISP's non-standard `mkv` unit is microvolts and is normalized to mV
(`/1000`) before display. The chart y-axis uses the adapter-reported units
(`mV`).

## Tested Datasets

* LUDB, QTDB, MITDB, INCARTDB, PTB, PTB-XL
* Chapman, CPSC2020, BUT-PDB
* ISP Delineation Dataset
* MIMIC-IV-ECG (requires credentialed access)
* IKEM 1.0.0 (HDF5, 8 reduced leads)
* Brugada-HUCA
* PTB-XL 1.0.3 local release

## Installation

**Python 3.10+** required.

```bash
git clone <repo-url>
cd ecg-workbench
pip install -r requirements.txt
python -m workbench.app -d ./ecg_data
```

For **developers** who want to modify the frontend:

```bash
cd frontend && npm install && npm run build && cd ..
```

## How It Works

```
Data Directory/
├── dataset_a/     → auto-detected (WFDB)
├── dataset_b/     → auto-detected (PTB-XL)
└── dataset_c/     → auto-detected (MIMIC-IV)
```

Each dataset is detected by its file structure — no configuration file needed.
The application remembers your data directory for future launches.

## License

MIT — see [LICENSE](LICENSE).

Dataset licenses vary — see [NOTICE.md](NOTICE.md) for details.
