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
3. Select a database, record, and lead to view the signal.
4. Toggle annotation sources and diagnosis information on/off.
5. Use multi-lead view by adding leads with the "Add Lead" control.

## Supported ECG Formats

Reads ECG data in WFDB-compatible formats (PhysioNet), including datasets
that use `.hea`, `.dat`, `.mat` files with associated annotation files
(`.atr`, `.man`, `.q1c`, `.q2c`, `.pwave`, `.qrs`, etc.).

Dataset discovery is automatic — the application scans the data directory and
detects supported formats without requiring configuration.

## Tested Datasets

* LUDB, QTDB, MITDB, INCARTDB, PTB, PTB-XL
* Chapman, CPSC2020, BUT-PDB
* ISP Delineation Dataset
* MIMIC-IV-ECG (requires credentialed access)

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
