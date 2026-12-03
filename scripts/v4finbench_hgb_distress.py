"""V4FinBench h=1 (HGB-Distress): data preparation and verification only.

Implements the data-processing parts of the frozen Draft 5 protocol
(docs/external-evaluation/WP2_V4FinBench_Protocol_Freeze_Proposal_draft5.md). Section numbers
below are the protocol's. Plan: docs/V4FINBENCH_PROCESSING_PLAN.md.

It fits, predicts and scores nothing. Prepared rows, identifiers, fold mappings and run-time
indices stay in memory; only aggregate counts, column names and environment values are written.
Running it on the real files needs separate approval. PF-8 is NOT AUTHORIZED.

Exact command (3.1), with INTERPRETER below:
    & "<INTERPRETER>" -I -X utf8 <this script>

Only ``os`` and ``sys`` are imported at module level (3.4 step 1); everything else is imported
inside functions, after the interpreter and environment checks. No local imports (3.1, Option A).
"""

from __future__ import annotations

import os
import sys

# --- environment constants (3) ---------------------------------------------------------------

# Resolved at run time, so that no machine-specific path is stored in the repository.
INTERPRETER = os.path.expandvars(r"%LOCALAPPDATA%\Programs\Python\Python310\python.exe")
PROJECT_VENV = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".venv")
VERSIONS = {
    "sklearn": "1.7.2",
    "pandas": "2.3.3",
    "pyarrow": "23.0.1",
    "numpy": "1.26.4",
    "scipy": "1.15.3",
    "joblib": "1.5.3",
    "threadpoolctl": "3.6.0",
}
MUST_BE_UNSET = (
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "BLIS_NUM_THREADS",
    "OMP_THREAD_LIMIT",
    "OMP_DYNAMIC",
    "KMP_AFFINITY",
    "KMP_BLOCKTIME",
    "LOKY_MAX_CPU_COUNT",
)
THREADS = 16
ARROW_IO_THREADS = 8

# --- columns and feature sets (1.4, 4, 5) ----------------------------------------------------

D1_FEATURES = (
    "Current_assets-inventories/short_term_liabilities",
    "Current_assets-inventories-receivables/short_term_liabilities",
    "Working_capital/total_assets",
    "Working_capital/total_operating_revenue",
    "Working_capital/total_liabilities",
    "Cash/total_assets",
    "Inventories/working_capital",
    "Working_capital/equity",
    "EBIT/total_liabilities",
    "Gross_profit+depreciation/total_liabilities",
    "Net_profit+depreciation/total_liabilities",
    "Total_liabilities-cash/total_operating_revenue",
    "Total_liabilities-cash/EBITDA",
    "Net_profit+depreciation/current_liabilities",
    "Net_profit/total_assets",
    "Gross_profit/total_assets",
    "EBIT/total_assets",
    "Net_profit/total_operating_revenue",
    "Gross_profit/total_operating_revenue",
    "EBIT/total_operating_revenue",
    "EBITDA/total_operating_revenue",
    "Net_profit/equity",
    "EBIT/equity",
    "Net_profit/inventories",
    "Gross_profit/short_term_liabilities",
    "Total_operating_revenue/total_assets",
    "Inventories/total_operating_revenue",
    "Receivables_turnover_days",
    "Short_term_liabilities_turnover_days",
    "Total_operating_revenue/inventories",
    "Total_operating_revenue/receivables",
    "Total_operating_revenue/short_term_liabilities",
    "Current_assets/total_operating_revenue",
    "Cash/total_operating_revenue",
    "Inventories+receivables/equity",
    "Current_assets/total_liabilities",
    "Short_term_liabilities/total_assets",
    "Interest_expense/revenue",
    "Inventory/current_liabilities",
    "Current_liabilities/equity",
    "Net_profit/current_assets",
    "Current_assets/sales",
    "Quick_assets/sales",
    "Working_capital/sales",
    "Cash/sales",
    "Revenue/current_assets",
    "Revenue/total_liabilities",
    "Equity/sales",
    "Current_liabilities/total_liabilities",
)
RATIO_CURRENT = "Current_assets/short_term_liabilities"
RATIO_EBITDA = "EBITDA/total_assets"
RATIO_EQUITY = "Equity/total_assets"
LABEL_RATIOS = (RATIO_CURRENT, RATIO_EBITDA, RATIO_EQUITY)
GROWTH_FEATURES = (
    "Operating_revenue_growth",
    "Total_assets_growth",
    "Current_assets_growth",
    "Operating_profit_growth",
    "Net_profit_growth",
    "Inventories_growth",
    "Receivables_growth",
    "Short_term_liabilities_growth",
)
FEATURE_SETS = {
    "D-0": D1_FEATURES + LABEL_RATIOS,
    "D-1": D1_FEATURES,
    "D-3": D1_FEATURES + GROWTH_FEATURES,
}
FEATURE_COLUMNS = D1_FEATURES + LABEL_RATIOS + GROWTH_FEATURES
H2_COLUMNS = FEATURE_COLUMNS + ("emis_id", "year", "main_label", "country")
BASE_COLUMNS = ("emis_id", "year")

BLOCKS = ("train", "validation", "test")
OUTER_SEEDS = (42, 43)
INNER_SEEDS = (8800, 8900)
FOLDS = 5
D2_MAX_MISSING = 0.10

# --- pinned inputs and recorded figures (1.1, 2, 4, 6a) ---------------------------------------

INPUTS = {
    "h2": (
        "data/raw/v4finbench/company_years_h2.parquet",
        820175115,
        "e9fa1b9cb51ea03f3f2582d08674d7b5039e32fb049363f8f2aa12e4dfc76eeb",
    ),
    "base": (
        "data/raw/v4finbench/company_years.parquet",
        894452265,
        "8c83d2c296b369bd21efc4738b3f20237250a27f298e57401bea7cafeef464b5",
    ),
}
OUTPUT_FOLDER = "data/processed/v4finbench_runs"

# Fold columns: companies, positive companies, train pre / post / positives, validation
# pre / post / positives, test rows, test positives. Rotation columns: train rows / positives /
# companies, then the same for validation and test.
EXPECTED = {
    # Differences in these stop the run (section 12).
    "stop": {
        "h2_rows": 996500,
        "base_rows": 1106879,
        "eligible_rows": 811749,
        "eligible_positives": 3054,
        # rows before purge, positives before, rows after, positives after
        "blocks": {
            "train": [466729, 1313, 388705, 958],
            "validation": [109105, 383, 38723, 147],
            "test": [235915, 1358, 235915, 1358],
        },
        "companies": [153356, 3054, 150302],
        "fold_table": [
            [30672, 611, 91951, 76499, 195, 21849, 7763, 27, 47001, 281],
            [30672, 611, 93280, 77744, 195, 21615, 7630, 31, 47082, 267],
            [30671, 611, 94365, 78661, 193, 22057, 7845, 24, 47359, 265],
            [30671, 611, 93716, 78034, 191, 21984, 7875, 30, 47370, 268],
            [30670, 610, 93417, 77767, 184, 21600, 7610, 35, 47103, 277],
        ],
        "rotation_table": [
            [234462, 568, 49942, 7630, 31, 7630, 47001, 281, 22821],
            [232300, 570, 49703, 7845, 24, 7845, 47082, 267, 22943],
            [232010, 574, 49773, 7875, 30, 7875, 47359, 265, 23013],
            [232904, 583, 49870, 7610, 35, 7610, 47370, 268, 22998],
            [234439, 579, 49949, 7763, 27, 7763, 47103, 277, 22921],
        ],
    },
    # Recorded in the protocol but not among its stop conditions: differences are reported.
    "report": {
        "h2_last_rows": 93521,
        "h2_next_report_2021": 91230,
        "base_rows_not_in_h2": 110379,
        "base_rows_not_in_h2_dated_2021": 106792,
        "positives_with_gap_2_or_more": 518,
        "post_purge_gapped_positives": {"train": 180, "test": 89},
        "d3_rows_and_positives": {
            "train": [281209, 632],
            "validation": [31435, 119],
            "test": [155765, 786],
        },
        "whole_file_columns_over_10pct_missing": [
            "Total_liabilities-cash/EBITDA",
            "Net_profit/inventories",
            "Total_operating_revenue/inventories",
        ],
    },
}

NOTES = (
    "Preparation and verification only: no model was fitted or scored. PF-8 is not authorized.",
    "Research only. The target is a rule-defined financial-distress construct, not bankruptcy.",
    "Protocol environment uses scikit-learn 1.7.2, not the project's pinned 1.9.1.",
    "Data: V4FinBench, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/); underlying "
    "source EMIS. Changes: feature selection, derived populations and folds. Author names are "
    "not recorded in this project and must be added before sharing. No endorsement is implied.",
    "The limitations in protocol section 14 apply to any later result.",
)


class Stop(Exception):
    """A stop condition. Messages name steps, protocol columns and counts, never data values."""


# --- environment checks (3.3, 3.4) -----------------------------------------------------------


def _norm(path):
    return os.path.normcase(os.path.normpath(path))


def interpreter_problems(isolated, executable, prefix, base_prefix, path_entries):
    problems = []
    if isolated != 1:
        problems.append("not running in isolated mode (-I)")
    if _norm(executable) != _norm(INTERPRETER):
        problems.append("interpreter is not the protocol interpreter")
    if prefix != base_prefix:
        problems.append("running inside a virtual environment")
    venv = _norm(PROJECT_VENV)
    for entry in [*path_entries, prefix]:
        if entry and (_norm(entry) == venv or _norm(entry).startswith(venv + os.sep)):
            problems.append("the project virtual environment is on the path")
            break
    return problems


def environment_problems(environ):
    problems = [f"{name} must be unset" for name in MUST_BE_UNSET if name in environ]
    if environ.get("OMP_NUM_THREADS", str(THREADS)) != str(THREADS):
        problems.append(f"OMP_NUM_THREADS must be unset or {THREADS}")
    return problems


def version_problems(found):
    return [
        f"{name} version is not {wanted}"
        for name, wanted in VERSIONS.items()
        if found.get(name) != wanted
    ]


def thread_problems(cpu_count, pools, arrow_cpu, arrow_io, effective):
    problems = []
    if cpu_count != THREADS:
        problems.append("os.cpu_count() differs")
    apis = {pool.get("user_api") for pool in pools}
    if not {"openmp", "blas"} <= apis:
        problems.append("an OpenMP and a BLAS pool must both be present")
    if any(pool.get("num_threads") != THREADS for pool in pools):
        problems.append("a thread pool limit differs")
    if arrow_cpu != THREADS:
        problems.append("PyArrow CPU threads differ")
    if arrow_io != ARROW_IO_THREADS:
        problems.append("PyArrow I/O threads differ")
    if effective != THREADS:
        problems.append("the effective OpenMP thread count differs")
    return problems


def _require(problems, step):
    if problems:
        raise Stop(f"{step}: " + "; ".join(problems))


def check_interpreter():
    _require(
        interpreter_problems(
            sys.flags.isolated, sys.executable, sys.prefix, sys.base_prefix, sys.path
        ),
        "interpreter check",
    )


def environment_gate():
    """Apply and verify the thread configuration. Returns (metadata, recheck)."""
    _require(environment_problems(os.environ), "environment gate")
    os.environ["OMP_NUM_THREADS"] = str(THREADS)

    import platform

    import joblib
    import numpy
    import pandas
    import pyarrow
    import scipy
    import scipy.linalg  # noqa: F401  (loads SciPy's BLAS pool)
    import sklearn
    import threadpoolctl
    from sklearn.utils._openmp_helpers import _openmp_effective_n_threads

    modules = (sklearn, pandas, pyarrow, numpy, scipy, joblib, threadpoolctl)
    versions = {module.__name__: module.__version__ for module in modules}
    _require(version_problems(versions), "version check")

    limits = threadpoolctl.threadpool_limits(limits={"openmp": THREADS, "blas": THREADS})
    pyarrow.set_cpu_count(THREADS)
    pyarrow.set_io_thread_count(ARROW_IO_THREADS)

    def recheck(keep_alive=limits):
        values = {
            "os_cpu_count": os.cpu_count(),
            "threadpool_info": threadpoolctl.threadpool_info(),
            "pyarrow_cpu_count": pyarrow.cpu_count(),
            "pyarrow_io_thread_count": pyarrow.io_thread_count(),
            "effective_openmp_threads": _openmp_effective_n_threads(),
        }
        _require(thread_problems(*values.values()), "thread check")
        return values

    metadata = {
        "interpreter": sys.executable,
        "python": sys.version,
        "platform": platform.platform(),
        "platform_version": platform.version(),
        "machine": platform.machine(),
        "versions": versions,
        "physical_cores": joblib.cpu_count(only_physical_cores=True),
        "mechanisms": [
            "OMP_NUM_THREADS=16 before numerical imports",
            "threadpoolctl.threadpool_limits(openmp=16, blas=16)",
            "pyarrow.set_cpu_count(16)",
            "pyarrow.set_io_thread_count(8)",
        ],
        "threads": recheck(),
    }
    return metadata, recheck


# --- inputs (1.1, 5) -------------------------------------------------------------------------


def find_project_root(script_path):
    folder = os.path.dirname(os.path.realpath(script_path))
    while True:
        if os.path.isfile(os.path.join(folder, "pyproject.toml")):
            return folder
        parent = os.path.dirname(folder)
        if parent == folder:
            raise Stop("project root: no folder containing pyproject.toml")
        folder = parent


def verify_input(root, role, spec):
    import hashlib

    relative, size, wanted = spec
    path = os.path.join(root, *relative.split("/"))
    if not os.path.isfile(path):
        raise Stop(f"input check: the {role} file is missing")
    if os.path.getsize(path) != size:
        raise Stop(f"input check: the {role} file size differs")
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(1 << 24):
            digest.update(chunk)
    if digest.hexdigest() != wanted:
        raise Stop(f"input check: the {role} file SHA-256 differs")
    return path, {"file": relative, "bytes": size, "sha256": wanted}


def read_columns(path, columns, role):
    """Read only the named columns; names, links and other columns are never loaded."""
    import pyarrow.parquet

    present = set(pyarrow.parquet.read_schema(path).names)
    missing = [column for column in columns if column not in present]
    if missing:
        raise Stop(f"load: the {role} file lacks columns: {', '.join(missing)}")
    return pyarrow.parquet.read_table(path, columns=list(columns)).to_pandas()


def load_inputs(root, inputs=None):
    inputs = INPUTS if inputs is None else inputs
    # Both files are verified before either is read.
    verified = {role: verify_input(root, role, inputs[role]) for role in ("h2", "base")}
    h2 = read_columns(verified["h2"][0], H2_COLUMNS, "h2")
    base = read_columns(verified["base"][0], BASE_COLUMNS, "base")
    return h2, base, {role: record for role, (_, record) in verified.items()}


# --- timeline, population, rule (1.2 - 1.4, 2) ------------------------------------------------


def check_keys(frame, role):
    from pandas.api.types import is_integer_dtype

    for column in BASE_COLUMNS:
        if column not in frame.columns:
            raise Stop(f"keys: the {role} file lacks column {column}")
        if not is_integer_dtype(frame[column].dtype) or frame[column].isna().any():
            raise Stop(f"keys: {column} in the {role} file is not a complete integer column")
    duplicates = int(frame.duplicated(list(BASE_COLUMNS)).sum())
    if duplicates:
        raise Stop(f"keys: {duplicates} duplicate (emis_id, year) keys in the {role} file")


def timeline(base):
    """Next-report year, gap and prior-report year for every base row (1.2)."""
    ordered = base[list(BASE_COLUMNS)].sort_values(list(BASE_COLUMNS)).reset_index(drop=True)
    years = ordered.groupby("emis_id", sort=False)["year"]
    ordered["next_year"] = years.shift(-1)
    ordered["prior_year"] = years.shift(1)
    ordered["gap"] = ordered["next_year"] - ordered["year"]
    return ordered


def join_timeline(h2, base):
    """Add the base timeline to the h2 rows, keeping the h2 row order."""
    check_keys(h2, "h2")
    check_keys(base, "base")
    joined = h2.merge(
        timeline(base),
        on=list(BASE_COLUMNS),
        how="left",
        indicator=True,
        validate="one_to_one",
    )
    unmatched = int((joined["_merge"] != "both").sum())
    if unmatched:
        raise Stop(f"join: {unmatched} h2 rows do not match a base row")
    return joined.drop(columns="_merge")


def rule_true(frame):
    """The three-ratio rule at row t; a missing value makes its comparison false (1.4)."""
    return (
        (frame[RATIO_EQUITY] < 0) & (frame[RATIO_EBITDA] < 0) & (frame[RATIO_CURRENT] < 0.6)
    )


def block_masks(frame):
    """(rows before purge, rows after purge) for each time block (1.3, 2)."""
    eligible = frame["next_year"] <= 2020  # a missing next report compares as False
    year, following = frame["year"], frame["next_year"]
    rows = {
        "train": (year <= 2014, following <= 2014),
        "validation": (year.between(2015, 2016), following <= 2016),
        "test": (year.between(2017, 2019), following <= 2020),
    }
    masks = {
        block: (eligible & in_block, eligible & in_block & resolved)
        for block, (in_block, resolved) in rows.items()
    }
    return eligible, masks


def check_labels(frame, eligible):
    """Eligible labels must be present and 0 or 1. Ineligible labels are never used."""
    labels = frame.loc[eligible, "main_label"]
    missing = int(labels.isna().sum())
    if missing:
        raise Stop(f"labels: {missing} eligible rows have no label")
    invalid = int((~labels.isin([0, 1])).sum())
    if invalid:
        raise Stop(f"labels: {invalid} eligible rows have a label other than 0 or 1")
    return eligible & (frame["main_label"] == 1)


# --- folds (6, 6a) ---------------------------------------------------------------------------


def assign_folds(companies, positive_companies, seeds):
    """Fold index 0-4 for each company (6). Returns (ascending ids, folds)."""
    import numpy

    ids = numpy.unique(numpy.asarray(companies, dtype="int64"))
    positive = numpy.isin(ids, numpy.asarray(positive_companies, dtype="int64"))
    folds = numpy.full(len(ids), -1, dtype="int64")
    for members, seed in ((numpy.flatnonzero(positive), seeds[0]),
                          (numpy.flatnonzero(~positive), seeds[1])):
        order = numpy.random.default_rng(seed).permutation(len(members))
        folds[members[order]] = numpy.arange(len(members)) % FOLDS
    return ids, folds


def row_folds(companies, ids, folds):
    """The fold of each row's company; -1 for companies outside the universe."""
    import numpy

    companies = numpy.asarray(companies, dtype="int64")
    result = numpy.full(len(companies), -1, dtype="int64")
    if len(ids):
        position = numpy.minimum(numpy.searchsorted(ids, companies), len(ids) - 1)
        found = ids[position] == companies
        result[found] = folds[position[found]]
    return result


def verify_assignment(ids, folds, companies, label):
    """Every company of the universe is in exactly one fold (6a, checks 1 and 2)."""
    import numpy

    universe = numpy.unique(numpy.asarray(companies, dtype="int64"))
    if (
        len(ids) != len(universe)
        or not numpy.array_equal(ids, universe)
        or len(folds) != len(ids)
        or not numpy.isin(folds, range(FOLDS)).all()
    ):
        raise Stop(f"fold check: {label}: a company is unassigned or assigned twice")


def verify_disjoint(first, second, label):
    """No company appears on both sides (6a, check 3)."""
    import numpy

    shared = len(numpy.intersect1d(first, second))
    if shared:
        raise Stop(f"fold check: {label}: {shared} companies appear on both sides")


def rotation_folds(rotation):
    """(test fold, validation fold, training folds), zero-based, for rotation 1-5."""
    test = rotation - 1
    validation = rotation % FOLDS
    training = [fold for fold in range(FOLDS) if fold not in (test, validation)]
    return test, validation, training


def d2_columns(training_rows):
    """D-1 without columns whose missing share exceeds 10% in the given rows (4)."""
    share = training_rows[list(D1_FEATURES)].isna().mean()
    return [column for column in D1_FEATURES if not share[column] > D2_MAX_MISSING]


# --- preparation -----------------------------------------------------------------------------


def _expect(summary, label, actual, expected):
    """Record a stop check (expected beside actual), then stop if they differ."""
    summary.setdefault("stop_checks", []).append(
        {"check": label, "expected": expected, "actual": actual, "match": actual == expected}
    )
    if actual != expected:
        raise Stop(f"count check: {label} differs: expected {expected}, found {actual}")


def prepare(h2, base, expected, summary, progress):
    """Run every preparation step, filling ``summary`` with aggregates only."""
    import numpy

    stop, report = expected["stop"], expected["report"]
    summary["rows"] = {"h2": len(h2), "base": len(base)}
    _expect(summary, "h2 rows", len(h2), stop["h2_rows"])
    _expect(summary, "base rows", len(base), stop["base_rows"])

    missing = [column for column in H2_COLUMNS if column not in h2.columns]
    if missing:
        raise Stop(f"load: the h2 file lacks columns: {', '.join(missing)}")
    h2 = h2[list(H2_COLUMNS)]
    try:
        h2 = h2.astype({column: "float64" for column in FEATURE_COLUMNS})
    except (TypeError, ValueError):
        raise Stop("preprocessing: a feature column is not numeric") from None
    for name, columns in FEATURE_SETS.items():
        if len(set(columns)) != {"D-0": 52, "D-1": 49, "D-3": 57}[name]:
            raise Stop(f"feature sets: {name} has the wrong column count")

    frame = join_timeline(h2, base)
    progress("join and timeline")

    eligible, masks = block_masks(frame)
    positive = check_labels(frame, eligible)
    summary["eligible"] = {"rows": int(eligible.sum()), "positives": int(positive.sum())}
    summary["blocks"] = {
        block: [
            int(before.sum()),
            int((before & positive).sum()),
            int(after.sum()),
            int((after & positive).sum()),
        ]
        for block, (before, after) in masks.items()
    }
    _expect(summary, "eligible rows", summary["eligible"]["rows"], stop["eligible_rows"])
    _expect(
        summary,
        "eligible positives",
        summary["eligible"]["positives"],
        stop["eligible_positives"],
    )
    for block in BLOCKS:
        _expect(summary, f"{block} block counts", summary["blocks"][block], stop["blocks"][block])
    progress("population, labels and purge")

    company = frame["emis_id"].to_numpy("int64")
    eligible_rows, positive_rows = eligible.to_numpy(), positive.to_numpy()
    before = {block: masks[block][0].to_numpy() for block in BLOCKS}
    after = {block: masks[block][1].to_numpy() for block in BLOCKS}

    universe = company[eligible_rows]
    ids, folds = assign_folds(universe, company[positive_rows], OUTER_SEEDS)
    verify_assignment(ids, folds, universe, "outer folds")
    positive_ids = numpy.unique(company[positive_rows])
    summary["companies"] = [len(ids), len(positive_ids), len(ids) - len(positive_ids)]
    _expect(summary, "companies", summary["companies"], stop["companies"])
    fold_of_row = row_folds(company, ids, folds)

    def rows_and_positives(mask):
        return [int(mask.sum()), int((mask & positive_rows).sum())]

    table = []
    for fold in range(FOLDS):
        mine = fold_of_row == fold
        test_rows = rows_and_positives(mine & after["test"])
        table.append(
            [
                int((folds == fold).sum()),
                int((folds[numpy.isin(ids, positive_ids)] == fold).sum()),
                int((mine & before["train"]).sum()),
                *rows_and_positives(mine & after["train"]),
                int((mine & before["validation"]).sum()),
                *rows_and_positives(mine & after["validation"]),
                *test_rows,
            ]
        )
    summary["fold_table"] = table
    _expect(summary, "outer fold table", table, stop["fold_table"])
    progress("outer folds")

    rotation_table, inner_sizes, d2 = [], [], []
    for rotation in range(1, FOLDS + 1):
        test, validation, training = rotation_folds(rotation)
        parts = {
            "train": numpy.isin(fold_of_row, training) & after["train"],
            "validation": (fold_of_row == validation) & after["validation"],
            "test": (fold_of_row == test) & after["test"],
        }
        row = []
        for part in BLOCKS:
            row += [*rows_and_positives(parts[part]), len(numpy.unique(company[parts[part]]))]
        rotation_table.append(row)
        for other in ("validation", "test"):
            verify_disjoint(
                company[parts["train"]], company[parts[other]], f"rotation {rotation}"
            )

        inner_rows = company[parts["train"]]
        inner_positive_rows = positive_rows[parts["train"]]
        inner_ids, inner = assign_folds(
            inner_rows,
            inner_rows[inner_positive_rows],
            (INNER_SEEDS[0] + rotation, INNER_SEEDS[1] + rotation),
        )
        verify_assignment(inner_ids, inner, inner_rows, f"rotation {rotation} inner folds")
        inner_of_row = row_folds(inner_rows, inner_ids, inner)
        sizes = []
        for index in range(FOLDS):
            held = inner_of_row == index
            verify_disjoint(
                inner_rows[held], inner_rows[~held], f"rotation {rotation} inner split"
            )
            positives = int(inner_positive_rows[held].sum())
            if not positives:
                raise Stop(
                    f"fold check: rotation {rotation} inner fold {index + 1} has no positive"
                )
            sizes.append({"rows": int(held.sum()), "positives": positives})
        inner_sizes.append(sizes)

        kept = d2_columns(frame.loc[parts["train"]])
        d2.append(
            {
                "rotation": rotation,
                "columns": kept,
                "removed": [column for column in D1_FEATURES if column not in kept],
            }
        )
    summary["rotation_table"] = rotation_table
    summary["inner_fold_sizes"] = inner_sizes
    summary["d2"] = d2
    _expect(summary, "rotation table", rotation_table, stop["rotation_table"])
    progress("inner folds and D-2 columns")

    summary["feature_sets"] = {name: list(columns) for name, columns in FEATURE_SETS.items()}

    previous_year = frame["prior_year"] == frame["year"] - 1
    gapped = frame["gap"] >= 2
    keys = h2[list(BASE_COLUMNS)]
    not_in_h2 = base[list(BASE_COLUMNS)].merge(keys, how="left", indicator=True)
    not_in_h2 = not_in_h2[not_in_h2["_merge"] == "left_only"]
    whole_share = frame[list(D1_FEATURES)].isna().mean()
    actual = {
        "h2_last_rows": int(frame["next_year"].isna().sum()),
        "h2_next_report_2021": int((frame["next_year"] == 2021).sum()),
        "base_rows_not_in_h2": len(not_in_h2),
        "base_rows_not_in_h2_dated_2021": int((not_in_h2["year"] == 2021).sum()),
        "positives_with_gap_2_or_more": int((positive & gapped).sum()),
        "post_purge_gapped_positives": {
            block: int((masks[block][1] & positive & gapped).sum()) for block in ("train", "test")
        },
        "d3_rows_and_positives": {
            block: [
                int((masks[block][1] & previous_year).sum()),
                int((masks[block][1] & previous_year & positive).sum()),
            ]
            for block in BLOCKS
        },
        "whole_file_columns_over_10pct_missing": [
            column for column in D1_FEATURES if whole_share[column] > D2_MAX_MISSING
        ],
    }
    summary["reference_figures"] = [
        {
            "figure": name,
            "expected": report[name],
            "actual": value,
            "match": value == report[name],
        }
        for name, value in actual.items()
    ]
    progress("feature sets and reference figures")
    return all(item["match"] for item in summary["reference_figures"])


# --- run and report (11, 12) -----------------------------------------------------------------


def new_run_folder(output_root):
    import time

    stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
    folder = os.path.join(output_root, f"run-{stamp}-{time.time_ns() % 10**9:09d}Z")
    os.makedirs(output_root, exist_ok=True)
    os.mkdir(folder)  # never overwrites an earlier run
    return folder


def run(output_root, gate, load, expected):
    """Prepare and verify, writing a summary and a log. Returns (status, folder).

    Both files are rewritten after every completed step with status INCOMPLETE, so a killed
    process still leaves a record of how far it got (12).

    ``gate()`` returns (environment metadata, recheck) and ``load()`` returns
    (h2 frame, base frame, input records).
    """
    import json
    import time
    import warnings

    folder = new_run_folder(output_root)
    log: list[str] = []
    summary = {"status": "INCOMPLETE", "last_completed_step": None, "notes": list(NOTES)}

    def save(name, text):
        # Replaced in one step, so a kill during a write cannot leave a truncated file.
        path = os.path.join(folder, name)
        with open(path + ".tmp", "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(path + ".tmp", path)

    def write():
        save("summary.json", json.dumps(summary, indent=2))
        save("run.log", "\n".join([*log, f"status: {summary['status']}"]) + "\n")

    def progress(step):
        summary["last_completed_step"] = step
        log.append(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} completed: {step}")
        write()

    write()
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            summary["environment"], recheck = gate()
            progress("environment gate")
            h2, base, summary["inputs"] = load()
            progress("input checks and load")
            matched = prepare(h2, base, expected, summary, progress)
            summary["threads_at_end"] = recheck()
            progress("final thread check")
        # Categories only: warning text can quote data.
        summary["warning_categories"] = sorted({item.category.__name__ for item in caught})
        summary["status"] = "VERIFIED" if matched else "NOT_VERIFIED"
    except Stop as stop:
        summary["status"] = "STOPPED"
        summary["reason"] = str(stop)
        log.append(f"stopped: {stop}")
    except BaseException as error:  # noqa: B036  (includes MemoryError and interruption)
        # The type only: library messages and tracebacks can quote cell values.
        summary["reason"] = f"{type(error).__name__} after the last completed step"
        log.append(f"incomplete: {summary['reason']}")
    write()
    return summary["status"], folder


def main():
    try:
        check_interpreter()
        root = find_project_root(__file__)
    except Stop as stop:
        print(f"STOPPED: {stop}")
        return 1
    status, folder = run(
        os.path.join(root, *OUTPUT_FOLDER.split("/")),
        environment_gate,
        lambda: load_inputs(root),
        EXPECTED,
    )
    print(f"{status}: {folder}")
    return {"VERIFIED": 0, "NOT_VERIFIED": 2}.get(status, 1)


if __name__ == "__main__":
    sys.exit(main())
