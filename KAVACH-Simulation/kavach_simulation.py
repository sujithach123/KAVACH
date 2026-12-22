"""Cyclone Nivar historical-data scenario model. Python 3.10+.

Run: python kavach_simulation.py --out results
Requires matplotlib for PNG output. No internet access or farmer-level data required.
"""

from __future__ import annotations

import argparse
import csv
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

SOURCE_05 = "https://apagrisnet.gov.in/2020/weekly/June/weekly_report_%28Rabi%29_12_06-01-2021.pdf"
SOURCE_12 = "https://apagrisnet.gov.in/2020/weekly/June/weekly_report_%28Rabi%29_13_12-01-2021.pdf"
# AP Commissionerate of Agriculture, Nivar district-wise tables, transcribed.
# Jan 5: indent qtl, registered qtl/farmers, distributed qtl/farmers, subsidy lakh.
# Jan 12: indent qtl, registered qtl/farmers, paid qtl/farmers,
# non-subsidy payment lakh, distributed qtl/farmers, subsidy lakh.
RAW = [
    ("Vizianagaram", (15, 0, 0, 0, 0, 0), (15, 0, 0, 0, 0, 0, 0, 0, 0)),
    (
        "Visakhapatnam",
        (116, 27, 418, 12, 214, 0.96),
        (116, 28, 427, 25, 405, 0, 21, 328, 1.64),
    ),
    (
        "East Godavari",
        (3650, 1012, 1835, 250, 480, 6.61),
        (3650, 1227, 2206, 1097, 1998, 7, 807, 1476, 21.35),
    ),
    (
        "West Godavari",
        (3841, 1589, 2558, 878, 1450, 23.23),
        (3841, 1717, 2729, 1694, 2691, 11, 1611, 2563, 42.62),
    ),
    (
        "Krishna",
        (5490, 2478, 4548, 439, 618, 11.61),
        (5490, 3646, 6268, 2914, 5045, 21, 2032, 3523, 57.66),
    ),
    ("Guntur", (6062, 20, 43, 0, 0, 0), (6062, 20, 43, 20, 42, 0, 0, 0, 0)),
    (
        "Prakasam",
        (11549, 5176, 7006, 5169, 6996, 276.61),
        (11549, 5177, 7010, 5172, 7002, 69, 5171, 6999, 276.69),
    ),
    (
        "SPSR Nellore",
        (15840, 7759, 10867, 7099, 9919, 186.16),
        (15840, 8020, 11208, 7745, 10832, 51, 7617, 10650, 199.81),
    ),
    (
        "YSR Kadapa",
        (50041, 32647, 43575, 27300, 35502, 1462.21),
        (54585, 34671, 46574, 32774, 43787, 440, 31873, 42511, 1709.79),
    ),
    ("Kurnool", (150, 0, 0, 0, 0, 0), (150, 0, 0, 0, 0, 0, 0, 0, 0)),
    ("Anantapuramu", (157, 0, 0, 0, 0, 0), (157, 0, 0, 0, 0, 0, 0, 0, 0)),
    (
        "Chittoor",
        (1674, 735, 1449, 661, 1279, 16.94),
        (1674, 740, 1459, 735, 1450, 5, 724, 1431, 18.63),
    ),
]
FIELDS_05 = [
    "Indent qtl",
    "Registered qtl",
    "Registered farmers",
    "Distributed qtl",
    "Distributed farmers",
    "Subsidy INR lakh",
]
FIELDS_12 = [
    "Indent qtl",
    "Registered qtl",
    "Registered farmers",
    "Paid qtl",
    "Paid farmers",
    "Non-subsidy payment INR lakh",
    "Distributed qtl",
    "Distributed farmers",
    "Subsidy INR lakh",
]
PUBLISHED_05 = [98585, 51442, 72299, 41807, 56458, 1984.34]
PUBLISHED_12 = [103129, 55245, 77924, 52176, 73252, 605, 49854, 69481, 2328.20]


def rate(value: str) -> Decimal:
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise argparse.ArgumentTypeError("Enter a decimal rate from 0 to 1.") from exc
    if not number.is_finite() or not 0 <= number <= 1:
        raise argparse.ArgumentTypeError("Rates must be in [0, 1].")
    return number


def simulate(paid: int, distributed: int, recovery: Decimal, capacity: Decimal) -> int:
    """Bound added completions by the scenario's follow-up and capacity limits."""
    if not (0 <= distributed <= paid):
        raise ValueError("Counts must satisfy 0 <= distributed <= paid.")
    if any(not r.is_finite() or not 0 <= r <= 1 for r in (recovery, capacity)):
        raise ValueError("Rates must be in [0, 1].")
    gap = paid - distributed
    return min(int(gap * recovery), int(gap * capacity))


def write_csv(path: Path, header, rows) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)


def export(out: Path, recovery: Decimal, capacity: Decimal) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    districts = []
    for name, first, last in RAW:
        registered, paid, distributed = last[2], last[4], last[7]
        if not 0 <= distributed <= paid <= registered:
            raise ValueError(f"Inconsistent counts for {name}")
        gap = paid - distributed
        add = simulate(paid, distributed, recovery, capacity)
        districts.append(
            dict(
                name=name,
                first=list(first),
                last=list(last),
                unpaid=registered - paid,
                gap=gap,
                added=add,
                simulated=distributed + add,
            )
        )
    rates = [Decimal(x) for x in ("0", ".25", ".5", ".75", "1")]
    sensitivity = [
        [
            float(r),
            sum(simulate(d["last"][4], d["last"][7], r, capacity) for d in districts),
        ]
        for r in rates
    ]
    result = dict(
        districts=districts,
        recovery=float(recovery),
        capacity=float(capacity),
        sensitivity=sensitivity,
        fields05=FIELDS_05,
        fields12=FIELDS_12,
        published05=PUBLISHED_05,
        published12=PUBLISHED_12,
        source05=SOURCE_05,
        source12=SOURCE_12,
    )
    for day, fields, index in ((5, FIELDS_05, 1), (12, FIELDS_12, 2)):
        write_csv(
            out / f"Nivar_2021-01-{day:02d}_Official.csv",
            ["District", *fields],
            [[r[0], *r[index]] for r in RAW]
            + [["Published total", *(PUBLISHED_05 if day == 5 else PUBLISHED_12)]],
        )
    write_csv(
        out / "district_simulation.csv",
        [
            "District",
            "Registered",
            "Paid",
            "Reported distributed",
            "Registered less paid",
            "Paid less distributed",
            "Simulated additions",
            "Simulated distributed",
            "Remaining gap",
        ],
        [
            [
                d["name"],
                d["last"][2],
                d["last"][4],
                d["last"][7],
                d["unpaid"],
                d["gap"],
                d["added"],
                d["simulated"],
                d["gap"] - d["added"],
            ]
            for d in districts
        ],
    )
    write_csv(
        out / "registration_coverage.csv",
        [
            "District",
            "Indent qtl",
            "Registered qtl",
            "Registered farmers",
            "Quantity coverage (fraction)",
            "Indent less registered qtl",
            "Paid count gap",
        ],
        [
            [
                d["name"],
                d["last"][0],
                d["last"][1],
                d["last"][2],
                d["last"][1] / d["last"][0] if d["last"][0] else None,
                d["last"][0] - d["last"][1],
                d["gap"],
            ]
            for d in districts
        ]
        + [
            [
                "Published statewide totals",
                PUBLISHED_12[0],
                PUBLISHED_12[1],
                PUBLISHED_12[2],
                PUBLISHED_12[1] / PUBLISHED_12[0],
                PUBLISHED_12[0] - PUBLISHED_12[1],
                PUBLISHED_12[4] - PUBLISHED_12[7],
            ]
        ],
    )
    write_csv(
        out / "capacity_diagnostic.csv",
        ["Recovery / capacity", "25% cap", "50% cap", "75% cap", "100% cap"],
        [
            [
                str(r),
                *[
                    sum(simulate(d["last"][4], d["last"][7], r, c) for d in districts)
                    for c in rates[1:]
                ],
            ]
            for r in rates
        ],
    )
    opening_gap = PUBLISHED_05[2] - PUBLISHED_05[4]
    distribution_change = PUBLISHED_12[7] - PUBLISHED_05[4]
    result["historical_benchmark"] = {
        "opening_registration_distribution_gap": opening_gap,
        "registered_count_change": PUBLISHED_12[2] - PUBLISHED_05[2],
        "distributed_count_change": distribution_change,
        "change_divided_by_opening_gap": distribution_change / opening_gap,
        "interpretation": "Descriptive snapshot changes; not linked cohorts or KAVACH effects.",
    }
    result["totals"] = {
        "registered": sum(d["last"][2] for d in districts),
        "paid": sum(d["last"][4] for d in districts),
        "reported_distributed": sum(d["last"][7] for d in districts),
        "gap": sum(d["gap"] for d in districts),
        "simulated_additions": sum(d["added"] for d in districts),
        "simulated_distributed": sum(d["simulated"] for d in districts),
        "remaining_gap": sum(d["gap"] - d["added"] for d in districts),
    }
    (out / "model.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def plot(out: Path, data: dict) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.titleweight": "bold",
            "font.size": 11,
        }
    )
    items = sorted(data["districts"], key=lambda d: d["gap"])
    names = [d["name"] for d in items]

    def finish(fig, file, note):
        fig.text(0.02, 0.018, note, fontsize=9, color="#46576A")
        fig.tight_layout(rect=(0, 0.065, 1, 1))
        fig.savefig(out / file, dpi=165, facecolor="white")
        plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 6.3))
    ax.barh(
        names,
        [d["last"][7] for d in items],
        color="#176B59",
        label="Reported distributed",
    )
    ax.barh(
        names,
        [d["gap"] for d in items],
        left=[d["last"][7] for d in items],
        color="#E1A44E",
        label="Paid count minus distributed count",
    )
    ax.barh(
        names,
        [d["unpaid"] for d in items],
        left=[d["last"][4] for d in items],
        color="#A9BACB",
        label="Registered count minus paid count",
    )
    ax.set(
        title="Observed registration, payment and distribution by district",
        xlabel="Reported farmer counts",
    )
    ax.legend(loc="lower right", frameon=False)
    finish(
        fig,
        "KAVACH_Observed_Funnel.png",
        "Source: AP Commissionerate of Agriculture, Cyclone Nivar district table, 12 Jan 2021. Differences are aggregate proxies.",
    )

    fig, ax = plt.subplots(figsize=(10, 6.3))
    remaining = [d["gap"] - d["added"] for d in items]
    ax.barh(
        names, [d["added"] for d in items], color="#176B59", label="Simulated additions"
    )
    ax.barh(
        names,
        remaining,
        left=[d["added"] for d in items],
        color="#DDE6EF",
        label="Remaining reported paid gap",
    )
    ax.set(
        title=f"Simulated follow-up by district | {data['recovery']:.0%} recovery, {data['capacity']:.0%} capacity cap",
        xlabel="Farmer-count equivalents",
    )
    ax.legend(loc="lower right", frameon=False)
    finish(
        fig,
        "KAVACH_District_Simulation.png",
        "Scenario only. Capacity and recovery assumptions are editable. Historical records cannot verify stock or tenant status.",
    )

    fig, ax = plt.subplots(figsize=(9, 5))
    xs = [r[0] * 100 for r in data["sensitivity"]]
    ys = [r[1] for r in data["sensitivity"]]
    ax.plot(xs, ys, color="#176B59", marker="o", linewidth=2.5)
    ax.set(
        title=f"Recovery sensitivity | {data['capacity']:.0%} capacity cap",
        xlabel="Assumed share recoverable in each district (%)",
        ylabel="Simulated additions",
    )
    ax.set_xticks(xs)
    ax.set_ylim(0, max(ys + [1]) * 1.18)
    for x, y in zip(xs, ys):
        ax.annotate(
            f"{y:,}", (x, y), xytext=(0, 8), textcoords="offset points", ha="center"
        )
    ax.grid(axis="y", alpha=0.25)
    finish(
        fig,
        "KAVACH_Sensitivity.png",
        "Additional completions are capped by assumed capacity and rounded down separately in each district.",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("results"))
    parser.add_argument("--recovery", type=rate, default=Decimal(".50"))
    parser.add_argument("--capacity", type=rate, default=Decimal(".50"))
    args = parser.parse_args()
    data = export(args.out, args.recovery, args.capacity)
    plot(args.out, data)
    print("District-summed paid gap:", sum(d["gap"] for d in data["districts"]))
    print("Simulated additions:", sum(d["added"] for d in data["districts"]))
    for key, total in (("first", PUBLISHED_05), ("last", PUBLISHED_12)):
        print(
            key,
            "sum of districts minus printed total:",
            [
                round(sum(d[key][i] for d in data["districts"]) - v, 2)
                for i, v in enumerate(total)
            ],
        )
