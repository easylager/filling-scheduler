"""Order the products on one line. No changeover before the first product.

Held-Karp is exact up to 11 products. Beyond that, nearest neighbour plus 2-opt.
"""

from __future__ import annotations

from itertools import pairwise

from filling.domain.model import Week

# Subset and last product: about 2^11 * 11 states. Past 11 products the bitset loses to nearest neighbour plus 2-opt.
EXACT_ORDER_MAX_PRODUCTS = 11
# Larger than any changeover total, so an unfinished path never beats a complete one.
IMPOSSIBLE_PATH_COST = 10**9


def changeover_minutes_for_order(week: Week, order: list[str]) -> int:
    return sum(week.changeover_minutes(from_product, to_product) for from_product, to_product in pairwise(order))


def cheapest_product_order(week: Week, products: list[str]) -> list[str]:
    """Product order with the least changeover minutes. The first product pays no changeover.

    Eleven products or fewer use exact Held-Karp. More than that uses nearest neighbour
    and 2-opt, which can miss the true minimum.
    """
    count = len(products)
    if count <= 1:
        return list(products)
    if count > EXACT_ORDER_MAX_PRODUCTS:
        return _nearest_neighbor(week, products)
    return _held_karp(week, products)


def _held_karp(week: Week, products: list[str]) -> list[str]:
    """Exact open path: which products are already visited, and which one was last."""
    count = len(products)
    best: dict[tuple[int, int], tuple[int, int | None]] = {(1 << index, index): (0, None) for index in range(count)}
    for visited in range(1, 1 << count):
        for last_index in range(count):
            state = best.get((visited, last_index))
            if state is None:
                continue
            changeover_so_far, _ = state
            for next_index in range(count):
                if visited & (1 << next_index):
                    continue
                added = changeover_so_far + week.changeover_minutes(products[last_index], products[next_index])
                key = (visited | (1 << next_index), next_index)
                if added < best.get(key, (IMPOSSIBLE_PATH_COST, None))[0]:
                    best[key] = (added, last_index)
    every_product_visited = (1 << count) - 1
    last_index = min(range(count), key=lambda index: best[(every_product_visited, index)][0])
    order: list[str] = []
    visited = every_product_visited
    while True:
        order.append(products[last_index])
        previous_index = best[(visited, last_index)][1]
        if previous_index is None:
            break
        visited ^= 1 << last_index
        last_index = previous_index
    order.reverse()
    return order


def _nearest_neighbor(week: Week, products: list[str]) -> list[str]:
    """A complete order from every possible first product, then reversals that cut the changeover total.

    Each start is finished before the next one is tried, and the cheapest complete order
    is kept. An empty product list returns an empty order.
    """
    cheapest_order: list[str] | None = None
    for first_product in products:
        order = [first_product]
        products_still_to_place = set(products) - {first_product}
        while products_still_to_place:
            next_product = min(
                products_still_to_place,
                key=lambda product: (week.changeover_minutes(order[-1], product), product),
            )
            order.append(next_product)
            products_still_to_place.remove(next_product)
        reversal_cut_changeovers = True
        while reversal_cut_changeovers:
            reversal_cut_changeovers = False
            for segment_start in range(len(order) - 1):
                for segment_end in range(segment_start + 1, len(order)):
                    reversed_segment = (
                        order[:segment_start] + order[segment_start : segment_end + 1][::-1] + order[segment_end + 1 :]
                    )
                    if changeover_minutes_for_order(week, reversed_segment) < changeover_minutes_for_order(week, order):
                        order = reversed_segment
                        reversal_cut_changeovers = True
        if cheapest_order is None or changeover_minutes_for_order(week, order) < changeover_minutes_for_order(
            week, cheapest_order
        ):
            cheapest_order = order
    return cheapest_order or []
