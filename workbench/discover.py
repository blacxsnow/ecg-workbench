"""Dataset auto-discovery — scan a directory and detect supported ECG formats."""

from pathlib import Path
from workbench.adapters import (
    WFDBAdapter,
    ISPAdapter,
    MatWFDBAdapter,
    MIMICIVAdapter,
    IKEMAdapter,
    PTBXLAdapter,
    Challenge2020Adapter,
)

ALL_ADAPTERS = [
    Challenge2020Adapter,
    WFDBAdapter,
    ISPAdapter,
    MatWFDBAdapter,
    MIMICIVAdapter,
    IKEMAdapter,
    PTBXLAdapter,
]


def discover_datasets(root_dir):
    """Scan *root_dir* and return {name: (adapter_class, path)} for each detected dataset.

    Supports two layouts:

        ECG_DATA/
        ├── ludb/
        ├── mitdb/
        └── ...

    and pointing directly at a single dataset directory.
    """
    datasets = {}
    root = Path(root_dir)
    if not root.is_dir():
        return datasets

    # First pass: scan subdirectories for datasets
    for item in sorted(root.iterdir()):
        if not item.is_dir() or item.name.startswith('.'):
            continue
        for adapter_cls in ALL_ADAPTERS:
            if adapter_cls.detect(item):
                datasets[item.name] = (adapter_cls, item)
                break

    # Second pass: if nothing found, the root itself may be a dataset
    if not datasets:
        for adapter_cls in ALL_ADAPTERS:
            if adapter_cls.detect(root):
                datasets[root.name] = (adapter_cls, root)
                break

    return datasets
