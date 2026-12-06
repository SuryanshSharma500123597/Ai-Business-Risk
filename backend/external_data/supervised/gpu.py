"""GPU facts and a CPU-against-GPU CatBoost timing on identical training rows.

    python -m backend.external_data.supervised.gpu

Times one fit and one prediction on the first outer fold, three times per device, with the same
requested parameters; CatBoost chooses some defaults per device, and the effective settings are
recorded. GPU memory is the whole card's usage sampled from nvidia-smi, and CatBoost reserves
most of the card by default, so it is a reservation rather than a requirement. Run it while
nothing else is training. A benchmark only: no result of the study is trained on the GPU.
Writes a new file and never overwrites one.
"""

from __future__ import annotations

import platform
import subprocess
import threading
import time
from collections.abc import Callable
from typing import Any

import numpy as np

from backend.external_data.supervised.analyse import OUT_DIR, write_new
from backend.external_data.supervised.datasets import load_dataset
from backend.external_data.supervised.evaluate import outer_splits
from backend.external_data.supervised.models import _catboost, build_model

DATASETS = ("uci_taiwanese", "uci_polish_5year", "uci_polish_3year")
DEVICES: dict[str, Callable[[], Any]] = {
    "cpu": lambda: build_model("CatBoost_default"),
    "gpu": lambda: _catboost().set_params(task_type="GPU", devices="0"),
}
#: effective settings worth comparing between devices
SHOWN = (
    "task_type", "iterations", "learning_rate", "depth", "l2_leaf_reg", "border_count",
    "boosting_type", "bootstrap_type", "subsample", "bagging_temperature", "nan_mode",
    "leaf_estimation_iterations", "leaf_estimation_method", "auto_class_weights",
)


def _smi(fields: str) -> str:
    return subprocess.run(
        ["nvidia-smi", f"--query-gpu={fields}", "--format=csv,noheader,nounits"],
        capture_output=True, text=True, check=True,
    ).stdout.strip().splitlines()[0]


def hardware() -> dict[str, str]:
    name, driver, memory = (v.strip() for v in _smi("name,driver_version,memory.total").split(","))
    return {
        "gpu": name,
        "gpu_driver": driver,
        "gpu_memory_mib": memory,
        "cpu": platform.processor(),
        "platform": platform.platform(),
    }


class GpuMemory:
    """Peak memory in use on the card (MiB) while the block runs, sampled twice a second."""

    def __enter__(self) -> GpuMemory:
        self.before = self.peak = int(_smi("memory.used"))
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._sample, daemon=True)
        self._thread.start()
        return self

    def _sample(self) -> None:
        while not self._stop.wait(0.5):
            self.peak = max(self.peak, int(_smi("memory.used")))

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        self._thread.join()


def time_device(
    build: Callable[[], Any], X: np.ndarray, y: np.ndarray, repeats: int = 3
) -> dict[str, Any]:
    from sklearn.metrics import average_precision_score

    train, test = outer_splits(y, None, 5, 5)[0]
    fits, predictions = [], []
    with GpuMemory() as memory:
        for _ in range(repeats):
            fitted = build()
            start = time.perf_counter()
            fitted.fit(X[train], y[train])
            fits.append(time.perf_counter() - start)
            start = time.perf_counter()
            p = fitted.predict_proba(X[test])[:, 1]
            predictions.append((time.perf_counter() - start) / len(test) * 1e6)
    effective = fitted.get_all_params()
    return {
        "fit_seconds": fits,
        "fit_seconds_median": float(np.median(fits)),
        "predict_us_per_row_median": float(np.median(predictions)),
        "prediction_runs_on": "cpu",
        "average_precision_fold0": float(average_precision_score(y[test], p)),
        "gpu_memory_mib_before": memory.before,
        "gpu_memory_mib_peak": memory.peak,
        "train_rows": len(train),
        "effective_parameters": {k: effective[k] for k in SHOWN if k in effective},
    }


def main() -> None:
    out = OUT_DIR / "gpu" / "catboost-benchmark.json"
    if out.exists():
        raise SystemExit(f"{out} exists; not overwritten")
    results: dict[str, Any] = {}
    for name in DATASETS:
        data = load_dataset(name)
        X = data.X.to_numpy(dtype="float64")
        results[name] = {d: time_device(build, X, data.y) for d, build in DEVICES.items()}
        for device, r in results[name].items():
            print(
                name, device, f"fit={r['fit_seconds_median']:.1f}s",
                f"ap={r['average_precision_fold0']:.4f}",
                f"gpu_peak={r['gpu_memory_mib_peak']}MiB", flush=True,
            )
    write_new(out, {"hardware": hardware(), "repeats": 3, "cpu_threads": 4, "datasets": results})
    print("written", out)


if __name__ == "__main__":
    main()
