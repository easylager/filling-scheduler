"""Generate stress-test inputs in the same schema as the sample. Deterministic by seed.

The random calls stay in the original order. Renaming a variable must not change which
number the generator draws next, or the named stress cases stop being the same weeks.
"""

import copy
import json
import random
import string
from pathlib import Path

SAMPLE = json.loads(
    (Path(__file__).resolve().parents[2] / "examples" / "filling_only_20_product_assignment_input.json").read_text()
)
LINE_SPEEDS = [4320, 5760, 9600, 11520]
# Working minutes of one line in the sample week. High-load cases fill a fraction of this.
SAMPLE_LINE_WORKING_MINUTES = 6840


def product_names(count: int) -> list[str]:
    if count <= 26:
        return list(string.ascii_uppercase[:count])
    return [f"P{index:03d}" for index in range(1, count + 1)]


def changeover_matrix(
    generator: random.Random,
    products: list[str],
    minute_choices: tuple[int, ...] = (30, 60, 90),
    weights: tuple[float, ...] = (0.6, 0.3, 0.1),
) -> dict[str, dict[str, int]]:
    return {
        from_product: {
            to_product: 0 if from_product == to_product else generator.choices(minute_choices, weights)[0]
            for to_product in products
        }
        for from_product in products
    }


def assignment_from_sample(
    generator: random.Random,
    products: list[str],
    line_count: int,
    demand: dict[str, int],
    eligible_by_line: list[list[str]],
    speeds: list[int] | None = None,
    matrix: dict[str, dict[str, int]] | None = None,
) -> dict[str, object]:
    document = copy.deepcopy(SAMPLE)
    document["id"] = "generated"
    document["description"] = "generated stress-test input"
    document["demand"] = [{"product": product, "quantityUnits": int(demand[product])} for product in products]
    line_names = [f"L{index}" for index in range(1, line_count + 1)]
    document["lines"] = []
    for index, line_name in enumerate(line_names):
        speed = speeds[index] if speeds else generator.choice(LINE_SPEEDS)
        document["lines"].append(
            {
                "line": line_name,
                "eligibleProducts": [
                    {"product": product, "capacityUnitsPerHour": speed} for product in eligible_by_line[index]
                ],
            }
        )
    document["calendar"]["appliesToLines"] = line_names
    document["changeoverMatrixMinutes"] = matrix or changeover_matrix(generator, products)
    return document


def eligible_by_family(
    generator: random.Random,
    products: list[str],
    line_count: int,
    family_count: int,
) -> list[list[str]]:
    """Give each line a family of products, and occasionally a product from another family.

    Every product is then placed on at least one line, so a generated week is not refused
    for having nowhere to run.
    """
    family_of_product = {product: generator.randrange(family_count) for product in products}
    family_of_line = [index % family_count for index in range(line_count)]
    generator.shuffle(family_of_line)
    eligible: list[list[str]] = []
    for line_family in family_of_line:
        pool = [product for product in products if family_of_product[product] == line_family]
        if generator.random() < 0.2:
            pool += [product for product in products if family_of_product[product] == generator.randrange(family_count)]
        take = max(1, int(len(pool) * generator.uniform(0.6, 1.0)))
        eligible.append(sorted(set(generator.sample(pool, min(take, len(pool))))) if pool else [])
    for product in products:
        if any(product in line_products for line_products in eligible):
            continue
        lines_of_same_family = [
            line_products
            for index, line_products in enumerate(eligible)
            if family_of_line[index] == family_of_product[product]
        ]
        generator.choice(lines_of_same_family or eligible).append(product)
    return [sorted(set(line_products)) for line_products in eligible]


def sample_shaped_week(seed: int) -> dict[str, object]:
    generator = random.Random(seed)
    products = product_names(20)
    line_count = 13
    eligible = eligible_by_family(generator, products, line_count, 4)
    demand = {product: generator.randrange(40_000, 76_000, 24) for product in products}
    return assignment_from_sample(generator, products, line_count, demand, eligible)


def high_load_week(seed: int, load: float) -> dict[str, object]:
    """Fill about `load` of each line with a hidden feasible plan, then set demand to the sum of those pieces."""
    generator = random.Random(seed)
    products = product_names(generator.choice([12, 16, 20]))
    line_count = generator.choice([8, 10, 13])
    eligible = eligible_by_family(generator, products, line_count, 3)
    speeds = [generator.choice(LINE_SPEEDS) for _ in range(line_count)]
    demand = {product: 0 for product in products}
    for index in range(line_count):
        if not eligible[index]:
            continue
        chosen = generator.sample(eligible[index], min(len(eligible[index]), generator.randint(1, 3)))
        budget = int(SAMPLE_LINE_WORKING_MINUTES * load) - 90 * (len(chosen) - 1)
        cuts = sorted(generator.sample(range(1, budget), len(chosen) - 1)) if len(chosen) > 1 else []
        piece_minutes = [end - start for start, end in zip([0, *cuts], [*cuts, budget], strict=True)]
        for product, minutes in zip(chosen, piece_minutes, strict=True):
            demand[product] += minutes * speeds[index] // 60
    for product in products:
        if demand[product] == 0:
            demand[product] = 1200
    return assignment_from_sample(generator, products, line_count, demand, eligible, speeds)


def infeasible_week(kind: str, seed: int = 300) -> dict[str, object]:
    generator = random.Random(seed)
    document = sample_shaped_week(seed)
    if kind == "over_total":
        for item in document["demand"]:
            item["quantityUnits"] *= 25
    elif kind == "no_line":
        document["demand"].append({"product": "U", "quantityUnits": 10000})
        for row in document["changeoverMatrixMinutes"].values():
            row["U"] = 30
        known_products = list(document["changeoverMatrixMinutes"]) + ["U"]
        document["changeoverMatrixMinutes"]["U"] = {product: 0 if product == "U" else 30 for product in known_products}
    elif kind == "single_line_over":
        # One slow line is the only place this product can run, and the demand exceeds that week.
        product = document["demand"][0]["product"]
        for line in document["lines"]:
            line["eligibleProducts"] = [entry for entry in line["eligibleProducts"] if entry["product"] != product]
        document["lines"][0]["eligibleProducts"].append({"product": product, "capacityUnitsPerHour": 4320})
        document["demand"][0]["quantityUnits"] = 4320 * 114 + 1000
    elif kind in ("changeover_bound", "changeovers_need_gaps"):
        # Production minutes fit. Changeovers do not, unless they may use breaks and gaps.
        # 26 minutes of production. 25 changeovers of 400 minutes exceed the whole allowed window.
        # 25 changeovers of 300 minutes exceed working time but fit if breaks and gaps count.
        products = product_names(26)
        changeover_minutes = (400,) if kind == "changeover_bound" else (300,)
        document = assignment_from_sample(
            generator,
            products,
            1,
            {product: 1 for product in products},
            [products],
            speeds=[60],
            matrix=changeover_matrix(generator, products, changeover_minutes, (1,)),
        )
        for item in document["demand"]:
            item["quantityUnits"] = 1
    return document


def edge_week(kind: str) -> dict[str, object]:
    generator = random.Random(400)
    if kind == "one_product":
        return assignment_from_sample(generator, ["A"], 2, {"A": 50000}, [["A"], ["A"]])
    if kind == "zero_demand":
        document = sample_shaped_week(401)
        for item in document["demand"][::3]:
            item["quantityUnits"] = 0
        return document
    if kind == "berlin":
        document = sample_shaped_week(402)
        document["planningHorizon"] = {
            "start": "2026-08-17T08:30:00+02:00",
            "end": "2026-08-24T08:30:00+02:00",
            "timeZone": "Europe/Berlin",
            "precisionMinutes": 1,
        }
        return document
    if kind == "berlin_dst":
        document = high_load_week(403, 0.6)
        document["planningHorizon"] = {
            "start": "2026-10-19T08:30:00+02:00",
            "end": "2026-10-26T08:30:00+01:00",
            "timeZone": "Europe/Berlin",
            "precisionMinutes": 1,
        }
        # Sunday 25 October is the night the Berlin clock falls back. It has to be a working night.
        document["calendar"]["workingDays"].append("SUNDAY")
        return document
    if kind == "three_shifts_mon_fri":
        document = high_load_week(404, 0.7)
        document["calendar"]["workingDays"] = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY"]
        document["calendar"]["shifts"] = [
            {
                "code": "S1",
                "startTime": "06:00",
                "endTime": "14:00",
                "breaks": [{"startTime": "10:00", "endTime": "10:30"}],
            },
            {
                "code": "S2",
                "startTime": "14:00",
                "endTime": "22:00",
                "breaks": [{"startTime": "18:00", "endTime": "18:30"}],
            },
            {
                "code": "S3",
                "startTime": "22:00",
                "endTime": "06:00",
                "endsNextDay": True,
                "breaks": [{"startTime": "02:00", "endTime": "02:30", "startsNextDay": True}],
            },
        ]
        document["planningHorizon"]["start"] = "2026-08-17T06:00:00+07:00"
        document["planningHorizon"]["end"] = "2026-08-24T06:00:00+07:00"
        return document
    if kind == "odd_rates_midshift_start":
        document = sample_shaped_week(405)
        for line in document["lines"]:
            for entry in line["eligibleProducts"]:
                entry["capacityUnitsPerHour"] = 7001
        document["planningHorizon"]["start"] = "2026-08-17T10:15:00+07:00"
        return document
    raise ValueError(kind)


def large_week(seed: int, product_count: int, line_count: int) -> dict[str, object]:
    generator = random.Random(seed)
    products = product_names(product_count)
    eligible = eligible_by_family(generator, products, line_count, max(3, line_count // 4))
    demand = {product: generator.randrange(20_000, 60_000, 24) for product in products}
    return assignment_from_sample(generator, products, line_count, demand, eligible)


CASES: dict[str, dict[str, object]] = {}
for index, seed in enumerate([101, 102, 103, 104, 105, 106]):
    CASES[f"c1_like_orig_{index + 1}"] = sample_shaped_week(seed)
for index, (seed, load) in enumerate([(201, 0.80), (202, 0.85), (203, 0.88), (204, 0.90), (205, 0.93), (206, 0.95)]):
    CASES[f"c2_highload_{index + 1}_{int(load * 100)}"] = high_load_week(seed, load)
for kind in ["over_total", "no_line", "single_line_over", "changeover_bound"]:
    CASES[f"c3_infeasible_{kind}"] = infeasible_week(kind)
CASES["c4_edge_changeovers_need_gaps"] = infeasible_week("changeovers_need_gaps")
for kind in [
    "one_product",
    "zero_demand",
    "berlin",
    "berlin_dst",
    "three_shifts_mon_fri",
    "odd_rates_midshift_start",
]:
    CASES[f"c4_edge_{kind}"] = edge_week(kind)
for seed, product_count, line_count in [(501, 60, 20), (502, 80, 25), (503, 100, 30)]:
    CASES[f"c5_large_{product_count}x{line_count}"] = large_week(seed, product_count, line_count)


def cases() -> dict[str, dict[str, object]]:
    return CASES
