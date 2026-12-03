"""Checks T1-T11 of docs/V4FINBENCH_PROCESSING_PLAN.md, on made-up data only.

No test reads a V4FinBench file or calls ``main()``. Written with ``unittest`` so it runs under
pytest (project environment, no pyarrow) and directly under the protocol interpreter:

    python -I -X utf8 backend/tests/unit/test_v4finbench_processing.py
"""

from __future__ import annotations

import ast
import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "scripts" / "v4finbench_hgb_distress.py"
PROTOCOL = (
    ROOT / "docs" / "external-evaluation" / "WP2_V4FinBench_Protocol_Freeze_Proposal_draft5.md"
)


def load_script():
    previous, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec = importlib.util.spec_from_file_location("v4finbench_under_test", SCRIPT)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    return module


v4 = load_script()
HAS_PYARROW = importlib.util.find_spec("pyarrow") is not None
IS_PROTOCOL_PYTHON = bool(sys.flags.isolated) and (
    os.path.normcase(sys.executable) == os.path.normcase(v4.INTERPRETER)
)

# --- made-up data ----------------------------------------------------------------------------

FIRST_ID = 9_100_000_000_000  # long, so an identifier cannot be mistaken for a count or hash
NAME = "ZZMADEUPCOMPANY"

# (companies, report years, positive years, years absent from the task file)
GROUPS = {
    "A": (60, [2010, 2011, 2012], [2011], []),
    "B": (40, [2012, 2013, 2016, 2018, 2019], [], []),
    "C": (20, [2014, 2015, 2016], [], []),
    "D": (10, [2017, 2019], [2017], []),
    "E": (10, [2018, 2019, 2020], [], []),
    "F": (10, [2020, 2021], [], [2021]),
    "G": (5, [2013], [], []),
    "H": (8, [2008, 2012], [2008], []),
    "I": (3, [2010, 2011], [2010], [2011]),
}
C_POSITIVE = 5  # the first five companies of group C are positive in 2015


def made_up_frames():
    h2_rows, base_rows = [], []
    emis_id = FIRST_ID
    for group, (count, years, positive_years, absent) in GROUPS.items():
        for member in range(count):
            emis_id += 7
            positives = list(positive_years)
            if group == "C" and member < C_POSITIVE:
                positives.append(2015)
            for year in years:
                base_rows.append((emis_id, year))
                if year not in absent:
                    h2_rows.append((emis_id, year, int(year in positives)))
    h2 = pd.DataFrame(h2_rows, columns=["emis_id", "year", "main_label"])
    values = np.random.default_rng(1).normal(size=(len(h2), len(v4.FEATURE_COLUMNS)))
    h2 = pd.concat([h2, pd.DataFrame(values, columns=list(v4.FEATURE_COLUMNS))], axis=1)
    h2.loc[h2.index % 5 == 0, "Total_liabilities-cash/EBITDA"] = np.nan
    h2["country"] = "XX"
    h2["company_name"] = [f"{NAME}-{i}" for i in h2["emis_id"]]
    h2["link"] = [f"https://example.invalid/{i}" for i in h2["emis_id"]]
    base = pd.DataFrame(base_rows, columns=["emis_id", "year"])
    # Neither file order nor key order may matter.
    return h2, base.sample(frac=1.0, random_state=3).reset_index(drop=True)


def oracle_folds(ids, positive, seeds):
    """Section 6 written out one company at a time, independently of the script."""
    folds = {}
    for members, seed in (
        (sorted(i for i in ids if i in positive), seeds[0]),
        (sorted(i for i in ids if i not in positive), seeds[1]),
    ):
        order = np.random.default_rng(seed).permutation(len(members))
        for position, index in enumerate(order):
            folds[members[index]] = position % 5
    return folds


def oracle_units(h2, base):
    """Eligible rows as (company, year, next year, label), by plain loops."""
    timeline: dict[int, list[int]] = {}
    for company, year in zip(base["emis_id"].tolist(), base["year"].tolist(), strict=True):
        timeline.setdefault(company, []).append(year)
    units = []
    columns = (h2[name].tolist() for name in ("emis_id", "year", "main_label"))
    for company, year, label in zip(*columns, strict=True):
        later = [y for y in timeline[company] if y > year]
        if later and min(later) <= 2020:
            units.append((company, year, min(later), label))
    return units


BLOCK_RULES = {
    "train": (lambda y: y <= 2014, lambda n: n <= 2014),
    "validation": (lambda y: 2015 <= y <= 2016, lambda n: n <= 2016),
    "test": (lambda y: 2017 <= y <= 2019, lambda n: n <= 2020),
}


def oracle_tables(h2, base):
    units = oracle_units(h2, base)
    positive = {c for c, _, _, label in units if label == 1}
    folds = oracle_folds({u[0] for u in units}, positive, (42, 43))

    def select(block, wanted, purged=True):
        in_block, resolved = BLOCK_RULES[block]
        return [
            u
            for u in units
            if folds[u[0]] in wanted and in_block(u[1]) and (not purged or resolved(u[2]))
        ]

    def count(rows):
        return [len(rows), sum(r[3] for r in rows)]

    fold_table = [
        [
            sum(1 for c in folds if folds[c] == f),
            sum(1 for c in positive if folds[c] == f),
            len(select("train", {f}, purged=False)),
            *count(select("train", {f})),
            len(select("validation", {f}, purged=False)),
            *count(select("validation", {f})),
            *count(select("test", {f})),
        ]
        for f in range(5)
    ]
    rotation_table = []
    for r in range(1, 6):
        test, validation = r - 1, r % 5
        training = {0, 1, 2, 3, 4} - {test, validation}
        row: list[int] = []
        for block, wanted in (
            ("train", training),
            ("validation", {validation}),
            ("test", {test}),
        ):
            rows = select(block, wanted)
            row += [*count(rows), len({u[0] for u in rows})]
        rotation_table.append(row)
    return fold_table, rotation_table


def made_up_expected(h2, base):
    """Counts derived by hand from GROUPS; the fold tables come from the oracle."""
    fold_table, rotation_table = oracle_tables(h2, base)
    return {
        "stop": {
            "h2_rows": 524,
            "base_rows": 537,
            "eligible_rows": 361,
            "eligible_positives": 86,
            "blocks": {
                "train": [231, 71, 171, 71],
                "validation": [60, 5, 20, 5],
                "test": [70, 10, 70, 10],
            },
            "companies": [151, 86, 65],
            "fold_table": fold_table,
            "rotation_table": rotation_table,
        },
        "report": {
            "h2_last_rows": 153,
            "h2_next_report_2021": 10,
            "base_rows_not_in_h2": 13,
            "base_rows_not_in_h2_dated_2021": 10,
            "positives_with_gap_2_or_more": 18,
            "post_purge_gapped_positives": {"train": 8, "test": 10},
            "d3_rows_and_positives": {
                "train": [60, 60],
                "validation": [20, 5],
                "test": [10, 0],
            },
            "whole_file_columns_over_10pct_missing": ["Total_liabilities-cash/EBITDA"],
        },
    }


def fake_gate():
    return {"note": "made-up environment"}, lambda: {"note": "made-up recheck"}


def run_made_up(folder, h2, base, expected):
    return v4.run(str(folder), fake_gate, lambda: (h2, base, {}), expected)


def read_outputs(folder):
    summary = json.loads(Path(folder, "summary.json").read_text(encoding="utf-8"))
    return summary, Path(folder, "run.log").read_text(encoding="utf-8")


class Made(unittest.TestCase):
    def setUp(self):
        self.h2, self.base = made_up_frames()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)

    def assert_stops(self, text, call, *args):
        with self.assertRaises(v4.Stop) as caught:
            call(*args)
        self.assertIn(text, str(caught.exception))


# --- T1 - T3 ---------------------------------------------------------------------------------


class T1Timeline(Made):
    def test_next_prior_and_gap_including_last_and_single_reports(self):
        base = pd.DataFrame({"emis_id": [2, 1, 1, 1, 3], "year": [2013, 2016, 2010, 2011, 2009]})
        got = v4.timeline(base).fillna(-1).astype(int)
        self.assertEqual(
            got[["emis_id", "year", "next_year", "prior_year", "gap"]].values.tolist(),
            [
                [1, 2010, 2011, -1, 1],
                [1, 2011, 2016, 2010, 5],
                [1, 2016, -1, 2011, -1],
                [2, 2013, -1, -1, -1],
                [3, 2009, -1, -1, -1],
            ],
        )

    def test_join_keeps_task_row_order(self):
        joined = v4.join_timeline(self.h2, self.base)
        self.assertEqual(joined["emis_id"].tolist(), self.h2["emis_id"].tolist())
        self.assertEqual(joined["year"].tolist(), self.h2["year"].tolist())


class T2Population(Made):
    def test_eligibility_blocks_and_purge_boundaries(self):
        cases = [  # year, next year, eligible, block before purge, kept after purge
            (2013, 2014, True, "train", True),
            (2014, 2015, True, "train", False),
            (2015, 2016, True, "validation", True),
            (2016, 2017, True, "validation", False),
            (2017, 2020, True, "test", True),
            (2019, 2020, True, "test", True),
            (2020, 2021, False, None, False),
            (2019, 2021, False, None, False),
            (2012, np.nan, False, None, False),
        ]
        frame = pd.DataFrame(cases, columns=["year", "next_year", "e", "block", "kept"])
        eligible, masks = v4.block_masks(frame)
        for row, (_, _, is_eligible, block, kept) in enumerate(cases):
            self.assertEqual(bool(eligible[row]), is_eligible, row)
            for name, (before, after) in masks.items():
                self.assertEqual(bool(before[row]), name == block, (row, name))
                self.assertEqual(bool(after[row]), name == block and kept, (row, name))

    def test_censored_rows_never_count_as_negatives_or_positives(self):
        frame = pd.DataFrame({"main_label": [1, 0, 1, np.nan]})
        eligible = pd.Series([True, True, False, False])
        positive = v4.check_labels(frame, eligible)
        self.assertEqual(positive.tolist(), [True, False, False, False])
        self.assertEqual(int(eligible.sum()), 2)


class T3Rule(Made):
    def test_all_three_conditions_strict_and_missing_is_false(self):
        rows = [  # equity, EBITDA, current ratio, expected
            (-0.1, -0.1, 0.5999, True),
            (-0.1, -0.1, 0.6, False),
            (0.0, -0.1, 0.1, False),
            (-0.1, 0.0, 0.1, False),
            (np.nan, -0.1, 0.1, False),
            (-0.1, np.nan, 0.1, False),
            (-0.1, -0.1, np.nan, False),
        ]
        frame = pd.DataFrame(
            rows, columns=[v4.RATIO_EQUITY, v4.RATIO_EBITDA, v4.RATIO_CURRENT, "expected"]
        )
        self.assertEqual(v4.rule_true(frame).tolist(), frame["expected"].tolist())


# --- T4: the constants against the frozen document -------------------------------------------


@unittest.skipUnless(PROTOCOL.is_file(), "the frozen protocol document is not present")
class T4FeaturesAndRecordedFigures(Made):
    def setUp(self):
        super().setUp()
        self.text = PROTOCOL.read_text(encoding="utf-8")
        self.lines = self.text.splitlines()

    def line(self, start):
        return next(line for line in self.lines if line.startswith(start))

    def table(self, header):
        start = next(i for i, line in enumerate(self.lines) if line.startswith(header)) + 2
        rows: list[list[str]] = []
        for line in self.lines[start:]:
            if not line.startswith("|"):
                return rows
            rows.append([cell.strip() for cell in line.strip("|").split("|")])
        return rows

    @staticmethod
    def numbers(cells):
        return [int(cell.replace(",", "")) for cell in cells]

    def test_document_is_the_frozen_one(self):
        self.assertEqual(
            hashlib.sha256(PROTOCOL.read_bytes()).hexdigest(),
            "d4833ec07844082d859d3fd8969831b52f9140730ca972800b2fdebeb10db964",
        )

    def test_feature_lists_equal_the_protocol_text(self):
        primary = tuple(re.findall(r"`([^`]+)`", self.line("`Current_assets-inventories/")))
        self.assertEqual(v4.D1_FEATURES, primary)
        growth = re.findall(r"`([^`]+)`", self.line("- **D-3 (eight-growth-feature"))
        self.assertEqual(v4.GROWTH_FEATURES, tuple(growth))
        ratios = re.findall(r"`([^`]+)`", self.line("- **D-0 (reference only"))
        self.assertEqual(set(v4.LABEL_RATIOS), set(ratios))

    def test_sizes_and_exclusions(self):
        self.assertEqual(
            {name: len(set(cols)) for name, cols in v4.FEATURE_SETS.items()},
            {"D-0": 52, "D-1": 49, "D-3": 57},
        )
        self.assertEqual(len(v4.H2_COLUMNS), 64)
        never = {
            "emis_id", "year", "main_label", "country", "link", "num", "industry",
            "company_name", "operational_status", "Equity_ratio_classification",
            "Current_liabilities/current_assets", "Total_liabilities/total_assets",
            "Equity/total_liabilities",
        }
        for name, columns in v4.FEATURE_SETS.items():
            self.assertFalse(never & set(columns), name)
        for name in ("D-1", "D-3"):
            self.assertFalse(set(v4.LABEL_RATIOS) & set(v4.FEATURE_SETS[name]), name)

    def test_expected_counts_equal_the_protocol_tables(self):
        stop = v4.EXPECTED["stop"]
        blocks = self.table("| Block | Rows before purge")
        for name, row in zip(v4.BLOCKS, blocks, strict=False):
            self.assertEqual(stop["blocks"][name], self.numbers(row[1:]), name)
        folds = self.table("| Fold | Companies |")
        self.assertEqual(stop["fold_table"], [self.numbers(row[1:]) for row in folds[:5]])
        self.assertEqual(
            [sum(column) for column in zip(*stop["fold_table"], strict=True)],
            self.numbers(folds[5][1:]),
        )
        rotations = self.table("| Rotation | Test / validation")
        self.assertEqual(stop["rotation_table"], [self.numbers(row[2:]) for row in rotations])
        for rotation, row in enumerate(rotations, start=1):
            test, validation, training = v4.rotation_folds(rotation)
            names = " ".join(f"F{fold + 1}" for fold in training)
            self.assertEqual(row[1], f"F{test + 1} / F{validation + 1} / {names}")

    def test_input_sizes_and_hashes_equal_the_protocol(self):
        for role, (relative, size, digest) in v4.INPUTS.items():
            row = self.line(f"| `{relative.rsplit('/', 1)[1]}` |")
            self.assertIn(f"| {size:,} |", row, role)
            self.assertIn(digest, row, role)
            self.assertIn(f"`{relative}`", self.text)


# --- T5 - T7: columns and folds --------------------------------------------------------------


class T5D2(Made):
    def test_threshold_is_strictly_above_ten_percent(self):
        rows = pd.DataFrame(1.0, index=range(10), columns=list(v4.D1_FEATURES))
        ten, twenty = v4.D1_FEATURES[0], v4.D1_FEATURES[1]
        rows.loc[0, ten] = np.nan
        rows.loc[[0, 1], twenty] = np.nan
        kept = v4.d2_columns(rows)
        self.assertIn(ten, kept)
        self.assertNotIn(twenty, kept)
        self.assertEqual(len(kept), 48)

    def test_only_training_rows_decide_each_rotation(self):
        expected = made_up_expected(self.h2, self.base)
        changed = self.h2.copy()
        # Validation- and test-block years only; training rows are untouched.
        changed.loc[changed["year"] >= 2015, list(v4.D1_FEATURES)] = np.nan
        lists: list = []
        for frame in (self.h2, changed):
            summary: dict = {}
            v4.prepare(frame, self.base, expected, summary, lambda step: None)
            lists.append(summary["d2"])
        self.assertEqual(lists[0], lists[1])
        self.assertTrue(
            all(d["removed"] == ["Total_liabilities-cash/EBITDA"] for d in lists[0])
        )


class T6OuterFolds(Made):
    def test_equal_the_written_out_algorithm_in_any_input_order(self):
        ids = [FIRST_ID + 3 * i for i in range(503)]
        positive = set(ids[::7])
        wanted = oracle_folds(ids, positive, (42, 43))
        for order in (ids, ids[::-1]):
            repeated = order + order[:50]  # several rows per company
            got_ids, folds = v4.assign_folds(repeated, sorted(positive), v4.OUTER_SEEDS)
            self.assertEqual(dict(zip(got_ids.tolist(), folds.tolist(), strict=True)), wanted)
            v4.verify_assignment(got_ids, folds, repeated, "outer")

    def test_unassigned_or_shared_company_stops(self):
        ids, folds = v4.assign_folds([1, 2, 3, 4, 5], [1], v4.OUTER_SEEDS)
        self.assert_stops("unassigned", v4.verify_assignment, ids, folds, [1, 2, 3, 4, 5, 6], "x")
        broken = folds.copy()
        broken[0] = -1
        self.assert_stops("unassigned", v4.verify_assignment, ids, broken, [1, 2, 3, 4, 5], "x")
        self.assert_stops("both sides", v4.verify_disjoint, [1, 2], [2, 3], "x")

    def test_rows_inherit_the_company_fold(self):
        ids, folds = v4.assign_folds([10, 20, 30], [20], v4.OUTER_SEEDS)
        got = v4.row_folds([30, 10, 30, 99, 5], ids, folds).tolist()
        self.assertEqual(got, [folds[2], folds[0], folds[2], -1, -1])


class T7InnerFolds(Made):
    def test_seeds_per_rotation_and_no_overlap(self):
        h2, base = self.h2, self.base
        summary: dict = {}
        v4.prepare(h2, base, made_up_expected(h2, base), summary, lambda step: None)
        units = oracle_units(h2, base)
        positive = {c for c, _, _, label in units if label == 1}
        outer = oracle_folds({u[0] for u in units}, positive, (42, 43))
        for r in range(1, 6):
            training = {0, 1, 2, 3, 4} - {r - 1, r % 5}
            rows = [u for u in units if outer[u[0]] in training and u[1] <= 2014 and u[2] <= 2014]
            inner = oracle_folds(
                {u[0] for u in rows}, {u[0] for u in rows if u[3]}, (8800 + r, 8900 + r)
            )
            wanted = [
                {
                    "rows": sum(1 for u in rows if inner[u[0]] == i),
                    "positives": sum(u[3] for u in rows if inner[u[0]] == i),
                }
                for i in range(5)
            ]
            self.assertEqual(summary["inner_fold_sizes"][r - 1], wanted, r)

    def test_inner_fold_without_a_positive_stops(self):
        h2 = self.h2.copy()
        h2.loc[h2["year"] < 2015, "main_label"] = 0
        h2.loc[h2.index[(h2["year"] == 2011)][:2], "main_label"] = 1
        expected = made_up_expected(h2, self.base)
        units = oracle_units(h2, self.base)
        expected["stop"]["eligible_positives"] = sum(u[3] for u in units)
        expected["stop"]["blocks"]["train"][1] = 2
        expected["stop"]["blocks"]["train"][3] = 2
        positives = len({u[0] for u in units if u[3]})
        expected["stop"]["companies"] = [151, positives, 151 - positives]
        self.assert_stops(
            "has no positive", v4.prepare, h2, self.base, expected, {}, lambda step: None
        )


# --- T8: stop conditions ---------------------------------------------------------------------


class T8StopConditions(Made):
    def write_input(self, content=b"made-up"):
        Path(self.tmp, "input.bin").write_bytes(content)
        return ("input.bin", len(content), hashlib.sha256(content).hexdigest())

    def test_input_file(self):
        name, size, digest = self.write_input()
        root = str(self.tmp)
        self.assertEqual(v4.verify_input(root, "h2", (name, size, digest))[1]["sha256"], digest)
        self.assert_stops("missing", v4.verify_input, root, "h2", ("absent", size, digest))
        self.assert_stops("size", v4.verify_input, root, "h2", (name, size + 1, digest))
        self.assert_stops("SHA-256", v4.verify_input, root, "h2", (name, size, "0" * 64))

    def test_project_root(self):
        script = self.tmp / "scripts" / "x.py"
        script.parent.mkdir()
        script.write_text("")
        (self.tmp / "pyproject.toml").write_text("")
        self.assertTrue(os.path.samefile(v4.find_project_root(str(script)), self.tmp))
        self.assertTrue(os.path.samefile(v4.find_project_root(str(SCRIPT)), ROOT))

    def test_keys_and_join(self):
        duplicate = pd.concat([self.base, self.base.head(1)])
        self.assert_stops("duplicate", v4.join_timeline, self.h2, duplicate)
        self.assert_stops(
            "duplicate", v4.join_timeline, pd.concat([self.h2, self.h2.head(1)]), self.base
        )
        self.assert_stops(
            "integer", v4.join_timeline, self.h2.astype({"emis_id": "float64"}), self.base
        )
        first = self.h2.iloc[0]
        without = self.base[
            ~((self.base["emis_id"] == first["emis_id"]) & (self.base["year"] == first["year"]))
        ]
        self.assert_stops("do not match", v4.join_timeline, self.h2, without)

    def test_labels(self):
        eligible = pd.Series([True, True])
        for labels, text in (([1, np.nan], "no label"), ([1, 2], "other than 0 or 1")):
            frame = pd.DataFrame({"main_label": labels})
            self.assert_stops(text, v4.check_labels, frame, eligible)

    def test_columns_and_every_stop_count(self):
        expected = made_up_expected(self.h2, self.base)

        def prepare(h2, wanted):
            v4.prepare(h2, self.base, wanted, {}, lambda step: None)

        self.assert_stops("lacks columns", prepare, self.h2.drop(columns="country"), expected)
        text = self.h2.astype({v4.D1_FEATURES[0]: "object"})
        text.loc[0, v4.D1_FEATURES[0]] = "not a number"
        self.assert_stops("not numeric", prepare, text, expected)
        for name, value in expected["stop"].items():
            wrong = copy.deepcopy(expected)
            if isinstance(value, int):
                wrong["stop"][name] += 1
            elif isinstance(value, dict):
                wrong["stop"][name]["test"][0] += 1
            elif isinstance(value[0], list):
                wrong["stop"][name][4][-1] += 1
            else:
                wrong["stop"][name][0] += 1
            with self.subTest(name):
                self.assert_stops("differs", prepare, self.h2, wrong)

    def test_environment_checks(self):
        good: tuple = (1, v4.INTERPRETER, "C:/p", "C:/p", ["C:/p/Lib"])
        self.assertEqual(v4.interpreter_problems(*good), [])
        for position, bad in (
            (0, 0),
            (1, "C:/other/python.exe"),
            (2, "C:/venv"),
            (4, [v4.PROJECT_VENV + r"\Lib\site-packages"]),
        ):
            args: list = list(good)
            args[position] = bad
            self.assertTrue(v4.interpreter_problems(*args), position)
        self.assertEqual(v4.environment_problems({"OMP_NUM_THREADS": "16"}), [])
        self.assertTrue(v4.environment_problems({"OMP_NUM_THREADS": "4"}))
        for name in v4.MUST_BE_UNSET:
            self.assertTrue(v4.environment_problems({name: "1"}), name)
        self.assertEqual(v4.version_problems(dict(v4.VERSIONS)), [])
        self.assertTrue(v4.version_problems({**v4.VERSIONS, "sklearn": "1.9.1"}))
        pools = [{"user_api": "blas", "num_threads": 16}, {"user_api": "openmp", "num_threads": 16}]
        self.assertEqual(v4.thread_problems(16, pools, 16, 8, 16), [])
        bad_cases: tuple = (
            (8, pools, 16, 8, 16),
            (16, pools[:1], 16, 8, 16),
            (16, [pools[0], {"user_api": "openmp", "num_threads": 8}], 16, 8, 16),
            (16, pools, 8, 8, 16),
            (16, pools, 16, 4, 16),
            (16, pools, 16, 8, 8),
        )
        for case in bad_cases:
            self.assertTrue(v4.thread_problems(*case), case)

    @unittest.skipUnless(IS_PROTOCOL_PYTHON, "needs the protocol interpreter with -I")
    def test_real_environment_gate_without_any_data(self):
        code = (
            "import importlib.util, sys; sys.dont_write_bytecode = True\n"
            f"spec = importlib.util.spec_from_file_location('s', {str(SCRIPT)!r})\n"
            "s = importlib.util.module_from_spec(spec); spec.loader.exec_module(s)\n"
            "s.check_interpreter(); meta, recheck = s.environment_gate(); recheck()\n"
            "print('GATE-OK', meta['threads']['effective_openmp_threads'])\n"
        )
        environ = {
            k: v
            for k, v in os.environ.items()
            if k not in v4.MUST_BE_UNSET and k != "OMP_NUM_THREADS"
        }
        done = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", "-c", code],
            capture_output=True,
            text=True,
            env=environ,
            timeout=300,
        )
        self.assertEqual(done.stdout.strip(), "GATE-OK 16", done.stderr)


# --- T9 - T11 --------------------------------------------------------------------------------


class T9NoIdentifiersInOutput(Made):
    def assert_clean(self, *texts):
        for text in texts:
            self.assertNotIn(NAME, text)
            self.assertNotIn("example.invalid", text)
            self.assertNotRegex(text, r"91000000\d{5}")

    def check(self, h2, base, expected, status, load=None):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed), contextlib.redirect_stderr(printed):
            got, folder = v4.run(
                str(self.tmp), fake_gate, load or (lambda: (h2, base, {})), expected
            )
        self.assertEqual(got, status)
        self.assertEqual(sorted(os.listdir(folder)), ["run.log", "summary.json"])
        summary, log = read_outputs(folder)
        self.assert_clean(json.dumps(summary), log, printed.getvalue())
        return summary

    def test_every_status_is_free_of_identifiers(self):
        h2, base = self.h2, self.base
        self.assertRegex(str(h2["emis_id"].iloc[0]), r"91000000\d{5}")
        expected = made_up_expected(h2, base)
        done = self.check(h2, base, expected, "VERIFIED")
        self.assertEqual(done["last_completed_step"], "final thread check")
        self.check(h2, pd.concat([base, base.head(1)]), expected, "STOPPED")
        bad_label = h2.copy()
        bad_label["main_label"] = bad_label["emis_id"]
        self.check(bad_label, base, expected, "STOPPED")

    def test_library_errors_report_the_type_only(self):
        identifier = int(self.h2["emis_id"].iloc[0])
        for error in (
            KeyError(identifier),
            ValueError(f"bad value {NAME}-{identifier}"),
            MemoryError(str(identifier)),
        ):

            def load(failure=error):
                raise failure

            summary = self.check(None, None, {}, "INCOMPLETE", load)
            self.assertEqual(
                summary["reason"], f"{type(error).__name__} after the last completed step"
            )
            self.assertEqual(summary["last_completed_step"], "environment gate")

    def test_warning_text_is_not_written(self):
        import warnings

        def load():
            warnings.warn(f"{NAME}-{FIRST_ID + 7}", UserWarning, stacklevel=1)
            return self.h2, self.base, {}

        expected = made_up_expected(self.h2, self.base)
        summary = self.check(None, None, expected, "VERIFIED", load)
        self.assertEqual(summary["warning_categories"], ["UserWarning"])

    def test_earlier_runs_are_not_overwritten(self):
        expected = made_up_expected(self.h2, self.base)
        folders = {run_made_up(self.tmp, self.h2, self.base, expected)[1] for _ in range(2)}
        self.assertEqual(len(folders), 2)

    def test_a_reference_difference_is_reported_not_hidden(self):
        expected = made_up_expected(self.h2, self.base)
        expected["report"]["h2_last_rows"] += 1
        status, folder = run_made_up(self.tmp, self.h2, self.base, expected)
        self.assertEqual(status, "NOT_VERIFIED")
        figures = read_outputs(folder)[0]["reference_figures"]
        self.assertEqual([f["figure"] for f in figures if not f["match"]], ["h2_last_rows"])


    def test_summary_holds_only_the_planned_items(self):
        expected = made_up_expected(self.h2, self.base)
        status, folder = run_made_up(self.tmp, self.h2, self.base, expected)
        self.assertEqual(status, "VERIFIED")
        self.assertEqual(
            set(read_outputs(folder)[0]),
            {
                "status", "last_completed_step", "notes", "environment", "inputs", "rows",
                "stop_checks", "eligible", "blocks", "companies", "fold_table",
                "rotation_table", "inner_fold_sizes", "d2", "feature_sets",
                "reference_figures", "threads_at_end", "warning_categories",
            },
        )

    def test_stop_checks_record_expected_beside_actual(self):
        expected = made_up_expected(self.h2, self.base)
        checks = read_outputs(run_made_up(self.tmp, self.h2, self.base, expected)[1])[0][
            "stop_checks"
        ]
        stop = expected["stop"]
        self.assertEqual(
            {c["check"]: c["expected"] for c in checks},
            {
                "h2 rows": stop["h2_rows"],
                "base rows": stop["base_rows"],
                "eligible rows": stop["eligible_rows"],
                "eligible positives": stop["eligible_positives"],
                **{f"{name} block counts": counts for name, counts in stop["blocks"].items()},
                "companies": stop["companies"],
                "outer fold table": stop["fold_table"],
                "rotation table": stop["rotation_table"],
            },
        )
        self.assertTrue(all(c["match"] and c["actual"] == c["expected"] for c in checks))

        expected["stop"]["eligible_rows"] += 1
        status, folder = run_made_up(self.tmp, self.h2, self.base, expected)
        last = read_outputs(folder)[0]["stop_checks"][-1]
        self.assertEqual(status, "STOPPED")
        self.assertEqual(
            last, {"check": "eligible rows", "expected": 362, "actual": 361, "match": False}
        )


class KilledProcess(Made):
    """Section 12: an externally imposed stop leaves an INCOMPLETE record (part of T9)."""

    def kill_at(self, target):
        """Run in a child process that ends abruptly inside ``target``, with no cleanup."""
        code = (
            "import importlib.util, os, sys; sys.dont_write_bytecode = True\n"
            f"spec = importlib.util.spec_from_file_location('t', {str(Path(__file__))!r})\n"
            "t = importlib.util.module_from_spec(spec); spec.loader.exec_module(t)\n"
            "h2, base = t.made_up_frames()\n"
            "expected = t.made_up_expected(h2, base)\n"
            "die = lambda *args, **kwargs: os._exit(7)\n"
            "gate, load = t.fake_gate, lambda: (h2, base, {})\n"
            f"target = {target!r}\n"
            "if target == 'gate': gate = die\n"
            "elif target == 'load': load = die\n"
            "else: setattr(t.v4, target, die)\n"
            f"t.v4.run({str(self.tmp)!r}, gate, load, expected)\n"
        )
        flags = ["-I"] if sys.flags.isolated else []
        done = subprocess.run(
            [sys.executable, *flags, "-X", "utf8", "-c", code],
            capture_output=True,
            text=True,
            timeout=300,
        )
        self.assertEqual(done.returncode, 7, done.stderr)
        (folder,) = self.tmp.iterdir()
        self.assertEqual(sorted(os.listdir(folder)), ["run.log", "summary.json"])
        summary, log = read_outputs(folder)
        self.assertEqual(summary["status"], "INCOMPLETE")
        self.assertTrue(log.endswith("status: INCOMPLETE\n"))
        self.assertNotIn(NAME, json.dumps(summary) + log)
        return summary

    def test_killed_before_any_step(self):
        self.assertIsNone(self.kill_at("gate")["last_completed_step"])

    def test_killed_while_loading(self):
        self.assertEqual(self.kill_at("load")["last_completed_step"], "environment gate")

    def test_killed_during_preparation_keeps_completed_counts(self):
        summary = self.kill_at("d2_columns")
        self.assertEqual(summary["last_completed_step"], "outer folds")
        self.assertEqual(summary["eligible"], {"rows": 361, "positives": 86})
        self.assertNotIn("rotation_table", summary)


class T10NoModelling(unittest.TestCase):
    def setUp(self):
        self.tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))

    def test_no_estimator_is_imported_or_called(self):
        imported: set[str] = set()
        called: set[str] = set()
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.update(f"{node.module}.{alias.name}" for alias in node.names)
            elif isinstance(node, ast.Call):
                target = node.func
                called.add(getattr(target, "attr", getattr(target, "id", "")))
        allowed_sklearn = {
            "sklearn",
            "sklearn.utils._openmp_helpers._openmp_effective_n_threads",
        }
        self.assertEqual({n for n in imported if n.startswith("sklearn")}, allowed_sklearn)
        banned = re.compile(r"^(fit|fit_\w+|predict\w*|score|decision_function)$|Classifier")
        self.assertEqual(sorted(n for n in called if banned.search(n)), [])
        self.assertFalse(any(n.startswith("backend") or n == "scripts" for n in imported))

    def test_only_os_and_sys_are_imported_at_module_level(self):
        names = [
            alias.name
            for node in self.tree.body
            if isinstance(node, ast.Import)
            for alias in node.names
        ]
        self.assertEqual(names, ["os", "sys"])
        others = [n.module for n in self.tree.body if isinstance(n, ast.ImportFrom)]
        self.assertEqual(others, ["__future__"])


@unittest.skipUnless(HAS_PYARROW, "pyarrow is not installed in this environment")
class T11EndToEndParquet(Made):
    def test_made_up_parquet_pair(self):
        folder = self.tmp / "data" / "raw" / "v4finbench"
        folder.mkdir(parents=True)
        inputs = {}
        for role, frame in (("h2", self.h2), ("base", self.base)):
            path = folder / f"made_up_{role}.parquet"
            frame.to_parquet(path, index=False)
            content = path.read_bytes()
            inputs[role] = (
                f"data/raw/v4finbench/{path.name}",
                len(content),
                hashlib.sha256(content).hexdigest(),
            )
        loaded, _, _ = v4.load_inputs(str(self.tmp), inputs)
        self.assertEqual(list(loaded.columns), list(v4.H2_COLUMNS))  # names and links not read

        status, out = v4.run(
            str(self.tmp / "out"),
            fake_gate,
            lambda: v4.load_inputs(str(self.tmp), inputs),
            made_up_expected(self.h2, self.base),
        )
        summary, log = read_outputs(out)
        self.assertEqual(status, "VERIFIED", summary)
        self.assertEqual(summary["inputs"]["h2"]["sha256"], inputs["h2"][2])
        self.assertEqual(summary["eligible"], {"rows": 361, "positives": 86})
        self.assertNotIn(NAME, json.dumps(summary) + log)

        wrong = {**inputs, "base": (inputs["base"][0], inputs["base"][1], "0" * 64)}
        with self.assertRaises(v4.Stop):
            v4.load_inputs(str(self.tmp), wrong)
        self.h2.drop(columns=v4.D1_FEATURES[3]).to_parquet(folder / "short.parquet", index=False)
        with self.assertRaises(v4.Stop) as caught:
            v4.read_columns(str(folder / "short.parquet"), v4.H2_COLUMNS, "h2")
        self.assertIn(v4.D1_FEATURES[3], str(caught.exception))


if __name__ == "__main__":
    unittest.main()
