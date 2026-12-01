from itertools import pairwise, permutations

from filling.solver.sequence import changeover_minutes_for_order, cheapest_product_order
from tests.support import sample_week


def test_asymmetric_matrix_keeps_direction() -> None:
    from dataclasses import replace

    week = sample_week()
    matrix = dict(week._changeover_minutes)
    matrix["A", "B"] = 10
    matrix["B", "A"] = 90
    directed = replace(week, _changeover_minutes=matrix)
    order = cheapest_product_order(directed, ["A", "B"])
    assert changeover_minutes_for_order(directed, order) == 10
    assert order == ["A", "B"]


def test_twelve_products_returns_a_permutation() -> None:
    week = sample_week()
    products = list(week.products[:12])
    order = cheapest_product_order(week, products)
    assert sorted(order) == sorted(products)


def test_cheapest_order_keeps_the_cheap_enost_pairs() -> None:
    week = sample_week()
    family = ["E", "N", "O", "S", "T"]
    order = cheapest_product_order(week, family)
    cost = changeover_minutes_for_order(week, order)
    assert cost == min(changeover_minutes_for_order(week, list(candidate)) for candidate in permutations(family))
    cheap_pairs = {frozenset(pair) for pair in (("E", "T"), ("N", "O"), ("O", "S"), ("N", "S"))}
    hops = [frozenset((before, after)) for before, after in pairwise(order)]
    assert sum(hop in cheap_pairs for hop in hops) == 3
