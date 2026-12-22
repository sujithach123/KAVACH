import csv
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path
from kavach_simulation import export, simulate, rate
import argparse

ROOT = Path(__file__).resolve().parents[1]


class SimulationTests(unittest.TestCase):
    def test_default_matches_workbook(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            data = export(out, D("0.5"), D("0.5"))
            self.assertEqual(
                data["totals"],
                {
                    "registered": 77924,
                    "paid": 73252,
                    "reported_distributed": 69481,
                    "gap": 3771,
                    "simulated_additions": 1884,
                    "simulated_distributed": 71365,
                    "remaining_gap": 1887,
                },
            )
            self.assertEqual(
                [d["added"] for d in data["districts"]],
                [0, 38, 261, 64, 761, 21, 1, 91, 638, 0, 0, 9],
            )
            self.assertEqual(
                [r[1] for r in data["sensitivity"]], [0, 939, 1884, 1884, 1884]
            )
            self.assertEqual(
                data["historical_benchmark"]["distributed_count_change"], 13023
            )
            for supplied in (ROOT / "data").glob("*.csv"):
                with (
                    supplied.open(newline="") as a,
                    (out / supplied.name).open(newline="") as b,
                ):
                    self.assertEqual(list(csv.reader(a)), list(csv.reader(b)))

    def test_rate_bounds_and_rounding(self):
        self.assertEqual(simulate(100, 97, D(".5"), D("1")), 1)
        self.assertEqual(simulate(100, 0, D(".9"), D(".2")), 20)
        self.assertEqual(simulate(100, 0, D("0"), D("1")), 0)
        self.assertEqual(simulate(100, 0, D("1"), D("1")), 100)
        self.assertEqual(simulate(100, 100, D("1"), D("1")), 0)
        for value in ("-0.1", "1.1", "NaN", "Infinity", "abc"):
            with self.assertRaises(argparse.ArgumentTypeError):
                rate(value)
        with self.assertRaises(ValueError):
            simulate(10, 11, D(".5"), D(".5"))

    def test_capacity_matrix(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            export(out, D(".5"), D(".5"))
            with (out / "capacity_diagnostic.csv").open(newline="") as f:
                matrix = list(csv.reader(f))[1:]
            self.assertEqual(
                [[int(x) for x in row[1:]] for row in matrix],
                [
                    [0, 0, 0, 0],
                    [939, 939, 939, 939],
                    [939, 1884, 1884, 1884],
                    [939, 1884, 2825, 2825],
                    [939, 1884, 2825, 3771],
                ],
            )


if __name__ == "__main__":
    unittest.main()
