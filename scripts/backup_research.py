"""Copy the research datasets, model files and the code that reads them to a folder outside Git.

    .venv\\Scripts\\python.exe -B scripts\\backup_research.py DESTINATION

A private local copy for the project owner. Several datasets may not be redistributed: do not
upload or share the folder. V4FinBench (excluded from the research) and ``.env`` are never copied.
DESTINATION must be new and outside the repository. Every copy is checked against its source by
SHA-256 and listed in ``manifest.sha256``. Nothing in the repository is changed or removed.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDERS = (
    "data/models",
    "data/processed/supervised",
    "data/processed/kaggle",
    "data/processed/uci-bankruptcy",
    "data/raw/openfundex",
    "data/raw/uci",
    "data/raw/uci-polish",
    "data/raw/kaggle",
    "docs/ml-engine",
    "backend/external_data",
    "docs/04_quantitative-risk/engine-snapshots",
)
FILES = ("pyproject.toml", "requirements.txt", "docs/DATASET_REGISTER.md")
NOTE = """Private backup of AI Business Risk research data and models.

Do not upload, publish or share this folder. Licences differ and several are unverified or unknown:
see docs/DATASET_REGISTER.md and docs/ml-engine/integration-feasibility-review.md inside it.
V4FinBench and .env are not included. Model files (.joblib) run code when loaded.

The 2027 independent test needs data/models/supervised and data/processed/supervised as they are
(docs/ml-engine/final-ml-completion/future-validation-status.md). engine-1.2.0.zip is the risk
engine its baseline was developed against.
"""


def digest(path: Path) -> str:
    found = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            found.update(block)
    return found.hexdigest()


def sources() -> list[Path]:
    found: list[Path] = []
    for folder in FOLDERS:
        base = ROOT / folder
        if base.is_dir():
            found += [p for p in base.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    found += [ROOT / name for name in FILES if (ROOT / name).is_file()]
    return sorted(
        p for p in set(found)
        if p.name != ".env" and not any("v4finbench" in part.lower() for part in p.parts)
    )


def main(target: str) -> None:
    out = Path(target).resolve()
    if out.exists():
        raise SystemExit(f"{out} exists; nothing overwritten")
    if ROOT == out or ROOT in out.parents:
        raise SystemExit("the destination must be outside the repository")
    files = sources()
    out.mkdir(parents=True)
    lines = []
    for source in files:
        name = source.relative_to(ROOT)
        copy = out / name
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, copy)
        expected = digest(source)
        if digest(copy) != expected:
            raise SystemExit(f"copy differs from source: {name}")
        lines.append(f"{expected}  {name.as_posix()}")
    engine = out / "engine-1.2.0.zip"
    subprocess.run(
        ["git", "archive", "--format=zip", f"--output={engine}", "d5f1057", "backend"],
        cwd=ROOT, check=True,
    )
    lines.append(f"{digest(engine)}  engine-1.2.0.zip")
    (out / "manifest.sha256").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (out / "READ-ME-FIRST.txt").write_text(NOTE, encoding="utf-8")
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"{len(lines)} files verified, {size / 1e6:.0f} MB, at {out}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
