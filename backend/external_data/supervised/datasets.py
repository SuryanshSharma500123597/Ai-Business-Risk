"""Dataset adapters: one pinned file, its features, target and (if any) company groups."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from io import StringIO
from pathlib import Path

import numpy as np
import pandas as pd

from backend.external_data.uci_bankruptcy import load_feature_frame, sha256_file

REPO_ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Dataset:
    name: str
    X: pd.DataFrame  # feature columns only, names stripped, order fixed
    y: np.ndarray  # 0/1
    groups: np.ndarray | None  # company key per row, when the source publishes one
    sha256: str
    limitations: tuple[str, ...]


@dataclass(frozen=True)
class DatasetSpec:
    path: Path
    sha256: str
    load: Callable[[Path], tuple[pd.DataFrame, pd.Series]]
    limitations: tuple[str, ...]


#: Polish ratios the application's fields can express (docs/ml-engine/uci-polish-audit.md)
POLISH_APP_FEATURES = tuple(
    f"Attr{n}"
    for n in (1, 2, 3, 4, 7, 8, 9, 10, 17, 20, 21, 23, 32, 40, 44, 46, 47, 50, 51, 52, 56,
              60, 61, 62, 63)
)


def load_polish(path: Path, columns: tuple[str, ...] | None = None) -> tuple[
    pd.DataFrame, pd.Series
]:
    """One ARFF horizon file with exact duplicate rows removed before any split.

    Duplicates are judged on all 64 ratios, so a feature subset keeps the same rows.
    """
    lines = path.read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip().lower() == "@data")
    names = [line.split()[1] for line in lines[:start] if line.lower().startswith("@attribute")]
    frame = pd.read_csv(
        StringIO("\n".join(lines[start + 1 :])), header=None, names=names, na_values="?"
    ).drop_duplicates(ignore_index=True)
    features = frame.drop(columns="class")
    return features[list(columns)] if columns else features, frame["class"]


_POLISH_HASHES = {
    1: "978ce71a4809e964dda43d46a368c27a1a36df1e0b6345f215473ec9c3b12add",
    2: "ec67460055735857b84a73d961193e2b7313147c1b93d900f08400e4071bdb7c",
    3: "662617d2f90bfd17223595e50a0ac7007f9ee7915cfb519dee0422b31dd13ebc",
    4: "ae11434f0823d6208142ac5a4e83b4f3d7bcf4e827b330a798fdd6590bd9f5cb",
    5: "cb3f6f250ac46bd8d18e9a222f489fe8ee3e396fcec18959f5a0ef8e8169b2fc",
}
_POLISH_LIMITS = (
    "No company identifiers or dates: no company-grouped or out-of-time validation.",
    "Polish companies from EMIS, 2000-2013; EMIS terms not established.",
    "Published sample is filtered. Research only.",
)


SPECS: dict[str, DatasetSpec] = {
    "uci_taiwanese": DatasetSpec(
        path=REPO_ROOT / "data" / "raw" / "uci" / "data.csv",
        sha256="67bf2e7c75490f7ad3f76bbce57d49cdc25967cdab607527b94f944863fa14d8",
        load=load_feature_frame,
        limitations=(
            "No company identifiers or dates: no company-grouped or out-of-time validation.",
            "No documented prediction horizon.",
            "Columns are rescaled and undocumented; application data cannot be scored.",
            "Taiwanese listed companies, 1999-2009. Research only.",
        ),
    ),
}


for _year, _digest in _POLISH_HASHES.items():
    for _suffix, _columns in (("", None), ("_app25", POLISH_APP_FEATURES)):
        SPECS[f"uci_polish_{_year}year{_suffix}"] = DatasetSpec(
            path=REPO_ROOT / "data" / "raw" / "uci-polish" / f"{_year}year.arff",
            sha256=_digest,
            load=partial(load_polish, columns=_columns),
            limitations=(f"Bankruptcy status {6 - _year} year(s) ahead.", *_POLISH_LIMITS),
        )


def load_dataset(name: str, path: Path | None = None) -> Dataset:
    """Load a registered dataset after checking that its bytes are the pinned ones."""
    spec = SPECS[name]
    source = path or spec.path
    digest = sha256_file(source)
    if digest != spec.sha256:
        raise ValueError(f"{name}: file does not match the pinned SHA-256")
    frame, target = spec.load(source)
    frame = frame.rename(columns=lambda c: str(c).strip())
    if frame.columns.duplicated().any():
        raise ValueError(f"{name}: duplicate feature names")
    return Dataset(name, frame, target.to_numpy(), None, digest, spec.limitations)


def validate_features(frame: pd.DataFrame, feature_names: list[str]) -> np.ndarray:
    """The matrix in training order; refuses missing, extra, non-numeric or infinite input."""
    missing = [n for n in feature_names if n not in frame.columns]
    extra = [n for n in frame.columns if n not in feature_names]
    if missing or extra:
        raise ValueError(f"feature mismatch: {len(missing)} missing, {len(extra)} unexpected")
    matrix = frame[feature_names].to_numpy(dtype="float64")  # raises on non-numeric values
    if np.isinf(matrix).any():
        raise ValueError("features contain infinite values")
    return matrix
