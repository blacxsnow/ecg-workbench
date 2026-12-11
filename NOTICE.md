# Dataset License Attributions

This software does **not** include any ECG datasets. Users must obtain datasets
separately and comply with their respective licenses.

Datasets tested with this software include:

| Dataset | License | Attribution / restrictions |
|---|---|---|
| LUDB | ODC-By 1.0 | Attribution required |
| QTDB | PhysioNet terms | Cite source; redistribution restricted |
| MIT-BIH Arrhythmia | ODC-By 1.0 | Attribution required |
| INCART | ODC-By 1.0 | Attribution required |
| ISP ECG delineation | CC BY-ND 4.0 | Attribution; no redistribution of adapted material |
| BUT-PDB | CC BY 4.0 | Attribution required |
| PTB Diagnostic | ODC-By 1.0 | Attribution required |
| PTB-XL | CC BY 4.0 | Attribution required |
| Chapman-Shaoxing/Ningbo | CC BY 4.0 | Attribution required |
| CPSC 2018 / CPSC-Extra / Georgia | CC BY 4.0 | Attribution required |
| Brugada-HUCA | CC BY-SA 4.0 | Attribution and share-alike |
| MIMIC-IV-ECG | ODbL 1.0 | Credentialed access; ODbL and parent MIMIC-IV terms |
| IKEM 1.0.0 | CC BY-NC-ND 4.0 | Non-commercial; no derivatives; attribution required |

The IKEM adapter reads the released HDF5 files directly and converts stored
int16 values to mV using the published 4.88 µV/LSB scale. No IKEM data are
redistributed here.

See each dataset's documentation for full license terms and citation
requirements.
