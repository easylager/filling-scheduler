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


def test_enost_family_prefers_the_cheap_pairs() -> None:
    week = sample_week()
    assert changeover_minutes_for_order(week, ["E", "T"]) == 30
    assert changeover_minutes_for_order(week, ["N", "O", "S"]) == 60
    assert changeover_minutes_for_order(week, ["E", "N"]) == 60
