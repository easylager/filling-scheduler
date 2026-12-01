"""Two-stage CP-SAT assignment.

Stage 1 minimizes changeover minutes, then the number of split products.
Stage 2 freezes both and minimizes the busiest line as a tie-breaker.
Each line uses `AddCircuit` with a dummy depot 0 so every product is visited
at most once (preventing A-B-A fragmentation) and the first product has no
incoming changeover cost.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Literal

from ortools.sat.python import cp_model

from filling.domain.errors import NoSolutionError, ProvenInfeasibleError
from filling.domain.model import Campaign, CampaignsByLine, Week

MIN_CAMPAIGN_MINUTES = 30
STAGE2_MAX_SECONDS = 4.0
# Stage 1 has to prove the changeover bound, so it keeps 75% of the time limit.
STAGE1_BUDGET_SHARE = 0.75
# A shorter slice cannot return a useful incumbent, so the ladder stops and the heuristic takes over.
MIN_SEARCH_SECONDS = 0.05

type _Mode = Literal["changeover", "balance"]
type _LineArcs = tuple[list[str], dict[tuple[int, int], cp_model.IntVar]]


@dataclass(frozen=True, slots=True)
class SolverStats:
    """Result of one two-stage search.

    `status_stage2` may fail while stage 1 succeeded; the stage 1 plan is kept then.
    `changeover_bound` is the proved lower bound, not the minutes found.
    """

    status: str
    status_stage2: str
    changeover_minutes: int
    changeover_bound: int
    changeovers_may_use_breaks: bool
    unused_working_time_fraction: float
    min_campaign_relaxed: bool
    seconds: float


@dataclass(frozen=True, slots=True)
class _CircuitSpec:
    """Per-line circuit variables, and the upper bounds that size the objective variables."""

    arcs: dict[str, _LineArcs]
    changeover_terms: list[Any]
    line_load: dict[str, cp_model.IntVar]
    changeover_upper: int
    busiest_upper: int


@dataclass(frozen=True, slots=True)
class _ModelVars:
    """Variables read back after the search and passed to stage 2 as hints."""

    assign: dict[tuple[str, str], cp_model.IntVar]
    quantity: dict[tuple[str, str], cp_model.IntVar]
    arcs: dict[str, _LineArcs]
    changeover_minutes: cp_model.IntVar
    split_count: cp_model.IntVar


def assign_products_to_lines(
    week: Week,
    *,
    time_limit: float,
    unused_working_time_fraction: float = 0.0,
    changeovers_may_use_breaks: bool = False,
    min_campaign_minutes: int = MIN_CAMPAIGN_MINUTES,
) -> tuple[CampaignsByLine, SolverStats]:
    """Choose the lines for each product and the order on each line.

    Raises ProvenInfeasibleError when CP-SAT proves the model infeasible, and NoSolutionError
    when it stops without a plan.
    """
    started = time.perf_counter()
    changeover_weight = _changeover_weight(week)
    stage1_limit = max(MIN_SEARCH_SECONDS, time_limit * STAGE1_BUDGET_SHARE)

    model, variables = _build_model(
        week,
        unused_working_time_fraction=unused_working_time_fraction,
        changeovers_may_use_breaks=changeovers_may_use_breaks,
        min_campaign_minutes=min_campaign_minutes,
        changeover_weight=changeover_weight,
        mode="changeover",
    )
    solver, status = _search(model, stage1_limit)
    status_name = solver.StatusName(status)
    if status == cp_model.INFEASIBLE:
        raise ProvenInfeasibleError("CP-SAT: model proven INFEASIBLE (capacity incl. changeovers)")
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise NoSolutionError(f"CP-SAT stage 1 found no solution ({status_name})")

    stage1_changeover_minutes = int(solver.Value(variables.changeover_minutes))
    changeover_lower_bound = max(0, int(solver.BestObjectiveBound()) // changeover_weight)
    plan = _read_plan(solver, variables)
    split_count = int(solver.Value(variables.split_count))

    remaining = time_limit - (time.perf_counter() - started)
    stage2_limit = max(MIN_SEARCH_SECONDS, min(remaining, STAGE2_MAX_SECONDS))
    stage2, stage2_vars = _build_model(
        week,
        unused_working_time_fraction=unused_working_time_fraction,
        changeovers_may_use_breaks=changeovers_may_use_breaks,
        min_campaign_minutes=min_campaign_minutes,
        changeover_weight=changeover_weight,
        mode="balance",
        changeover_cap=stage1_changeover_minutes,
        split_cap=split_count,
    )
    _hint_stage2(stage2, stage2_vars, solver, variables)
    solver2, status2 = _search(stage2, stage2_limit)
    status2_name = solver2.StatusName(status2)
    if status2 in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        plan = _read_plan(solver2, stage2_vars)

    return plan, SolverStats(
        status=status_name,
        status_stage2=status2_name,
        changeover_minutes=stage1_changeover_minutes,
        changeover_bound=changeover_lower_bound,
        changeovers_may_use_breaks=changeovers_may_use_breaks,
        unused_working_time_fraction=unused_working_time_fraction,
        min_campaign_relaxed=min_campaign_minutes == 0,
        seconds=time.perf_counter() - started,
    )


def _changeover_weight(week: Week) -> int:
    """One more than the most splits the model can make, so a changeover minute outweighs all splits together."""
    max_splits = sum(max(0, len(week.lines_that_can_make(product)) - 1) for product in week.products_to_make())
    return max_splits + 1


def _campaign_floor(units_per_hour: int, demand: int, min_campaign_minutes: int) -> int:
    """Smallest quantity an assigned campaign may take. Capped at demand, so a small order fits one campaign."""
    if min_campaign_minutes <= 0:
        return 1
    return min(demand, max(1, units_per_hour * min_campaign_minutes // 60))


def _search(model: Any, time_limit_seconds: float) -> tuple[cp_model.CpSolver, cp_model.CpSolverStatus]:
    """One worker and a fixed seed make the search repeatable on one platform."""
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_seconds
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = 1
    return solver, solver.Solve(model)


def _build_model(
    week: Week,
    *,
    unused_working_time_fraction: float,
    changeovers_may_use_breaks: bool,
    min_campaign_minutes: int,
    changeover_weight: int,
    mode: _Mode,
    changeover_cap: int | None = None,
    split_cap: int | None = None,
) -> tuple[Any, _ModelVars]:
    # OR-Tools ships incomplete stubs for CpModel methods.
    model: Any = cp_model.CpModel()
    assign, quantity, minutes = _add_production_vars(model, week, min_campaign_minutes=min_campaign_minutes)
    circuit = _add_line_circuits(
        model,
        week,
        assign=assign,
        minutes=minutes,
        unused_working_time_fraction=unused_working_time_fraction,
        changeovers_may_use_breaks=changeovers_may_use_breaks,
    )
    changeover_minutes, split_count = _set_objective(
        model,
        week,
        assign=assign,
        circuit=circuit,
        changeover_weight=changeover_weight,
        mode=mode,
        changeover_cap=changeover_cap,
        split_cap=split_cap,
    )
    return model, _ModelVars(
        assign=assign,
        quantity=quantity,
        arcs=circuit.arcs,
        changeover_minutes=changeover_minutes,
        split_count=split_count,
    )


def _add_production_vars(
    model: Any,
    week: Week,
    *,
    min_campaign_minutes: int,
) -> tuple[
    dict[tuple[str, str], cp_model.IntVar],
    dict[tuple[str, str], cp_model.IntVar],
    dict[tuple[str, str], cp_model.IntVar],
]:
    assign: dict[tuple[str, str], cp_model.IntVar] = {}
    quantity: dict[tuple[str, str], cp_model.IntVar] = {}
    minutes: dict[tuple[str, str], cp_model.IntVar] = {}
    for line in week.lines:
        for product, units_each_hour in line.units_per_hour.items():
            if week.demand_of(product) <= 0:
                continue
            working_minutes_on_line = line.working_minutes
            assign[line.id, product] = model.NewBoolVar(f"assigned_{line.id}_{product}")
            quantity[line.id, product] = model.NewIntVar(0, week.demand_of(product), f"quantity_{line.id}_{product}")
            minutes[line.id, product] = model.NewIntVar(0, working_minutes_on_line, f"minutes_{line.id}_{product}")
            # Exact integer encoding of `minutes == ceil(quantity * 60 / units_each_hour)`.
            model.Add(quantity[line.id, product] * 60 <= minutes[line.id, product] * units_each_hour)
            model.Add(minutes[line.id, product] * units_each_hour < quantity[line.id, product] * 60 + units_each_hour)
            model.Add(quantity[line.id, product] <= week.demand_of(product) * assign[line.id, product])
            minimum_quantity = _campaign_floor(units_each_hour, week.demand_of(product), min_campaign_minutes)
            model.Add(quantity[line.id, product] >= minimum_quantity * assign[line.id, product])
    for product in week.products_to_make():
        model.Add(
            sum(quantity[line.id, product] for line in week.lines_that_can_make(product)) == week.demand_of(product)
        )
    return assign, quantity, minutes


def _add_line_circuits(
    model: Any,
    week: Week,
    *,
    assign: dict[tuple[str, str], cp_model.IntVar],
    minutes: dict[tuple[str, str], cp_model.IntVar],
    unused_working_time_fraction: float,
    changeovers_may_use_breaks: bool,
) -> _CircuitSpec:
    """One circuit per line, and its load limit.

    With changeovers in breaks, production must fit working time and the whole load the changeover
    windows. Otherwise both fit working time, minus the share held back for the packer.
    """
    circuits: dict[str, _LineArcs] = {}
    changeover_terms: list[Any] = []
    line_load: dict[str, cp_model.IntVar] = {}
    changeover_span = sum(window.minutes for window in week.changeover_windows)
    longest_changeover = _longest_changeover(week)
    changeover_upper = 0
    busiest_upper = 0

    for line in week.lines:
        products = [product for product in week.products_to_make() if (line.id, product) in assign]
        if not products:
            continue
        chosen_arcs, line_changeovers = _line_circuit(model, week, line.id, products, assign)
        circuits[line.id] = (products, chosen_arcs)

        # At most one changeover between each consecutive pair, so len-1 steps bound the cost.
        line_changeover_upper = max(0, len(products) - 1) * longest_changeover
        line_load_upper = line.working_minutes + line_changeover_upper
        changeover_upper += line_changeover_upper
        busiest_upper = max(busiest_upper, line_load_upper)
        line_load[line.id] = model.NewIntVar(0, line_load_upper, f"load_{line.id}")
        production_minutes = sum(minutes[line.id, product] for product in products)
        model.Add(line_load[line.id] == production_minutes + sum(line_changeovers))
        if changeovers_may_use_breaks:
            model.Add(production_minutes <= line.working_minutes)
            model.Add(line_load[line.id] <= changeover_span)
        else:
            model.Add(line_load[line.id] <= int(line.working_minutes * (1 - unused_working_time_fraction)))
        changeover_terms.extend(line_changeovers)

    return _CircuitSpec(
        arcs=circuits,
        changeover_terms=changeover_terms,
        line_load=line_load,
        changeover_upper=changeover_upper,
        busiest_upper=busiest_upper,
    )


def _line_circuit(
    model: Any,
    week: Week,
    line: str,
    products: list[str],
    assign: dict[tuple[str, str], cp_model.IntVar],
) -> tuple[dict[tuple[int, int], cp_model.IntVar], list[Any]]:
    """Arcs for one line. Node 0 is a free depot, so the first product pays no changeover.

    An unassigned product takes a self-loop. Each assigned product is visited once, which rules out A-B-A.
    """
    arcs: list[tuple[int, int, Any]] = []
    chosen: dict[tuple[int, int], cp_model.IntVar] = {}
    changeovers: list[Any] = []

    line_is_used = model.NewBoolVar(f"line_used_{line}")
    arcs.append((0, 0, line_is_used.Not()))
    for index, product in enumerate(products, start=1):
        assigned = assign[line, product]
        arcs.append((index, index, assigned.Not()))
        model.AddImplication(assigned, line_is_used)

        starts_here = model.NewBoolVar(f"starts_{line}_{product}")
        ends_here = model.NewBoolVar(f"ends_{line}_{product}")
        arcs.append((0, index, starts_here))
        arcs.append((index, 0, ends_here))
        chosen[0, index] = starts_here

        for other_index, following_product in enumerate(products, start=1):
            if index == other_index:
                continue
            follows = model.NewBoolVar(f"then_{line}_{product}_{following_product}")
            arcs.append((index, other_index, follows))
            chosen[index, other_index] = follows
            changeover_minutes = week.changeover_minutes(product, following_product)
            if changeover_minutes:
                changeovers.append(changeover_minutes * follows)

    model.AddCircuit(arcs)
    return chosen, changeovers


def _set_objective(
    model: Any,
    week: Week,
    *,
    assign: dict[tuple[str, str], cp_model.IntVar],
    circuit: _CircuitSpec,
    changeover_weight: int,
    mode: _Mode,
    changeover_cap: int | None,
    split_cap: int | None,
) -> tuple[cp_model.IntVar, cp_model.IntVar]:
    changeover_minutes = model.NewIntVar(0, circuit.changeover_upper, "changeover_minutes")
    model.Add(changeover_minutes == (sum(circuit.changeover_terms) if circuit.changeover_terms else 0))
    max_splits = max(0, len(assign) - len(week.products_to_make()))
    split_count = model.NewIntVar(0, max_splits, "splits")
    model.Add(split_count == sum(assign.values()) - len(week.products_to_make()))
    busiest_line = model.NewIntVar(0, circuit.busiest_upper, "busiest_line")
    model.AddMaxEquality(busiest_line, list(circuit.line_load.values()) or [model.NewConstant(0)])
    if changeover_cap is not None:
        model.Add(changeover_minutes <= changeover_cap)
    if split_cap is not None:
        model.Add(split_count <= split_cap)
    if mode == "changeover":
        model.Minimize(changeover_minutes * changeover_weight + split_count)
    else:
        model.Minimize(busiest_line)
    return changeover_minutes, split_count


def _hint_stage2(stage2: Any, stage2_variables: _ModelVars, solver: cp_model.CpSolver, stage1: _ModelVars) -> None:
    """Start stage 2 from the stage 1 plan, which already meets its caps."""
    for line_and_product, assigned in stage1.assign.items():
        stage2.AddHint(stage2_variables.assign[line_and_product], int(solver.Value(assigned)))
    for line_and_product, quantity_var in stage1.quantity.items():
        stage2.AddHint(stage2_variables.quantity[line_and_product], int(solver.Value(quantity_var)))
    for line, (_, chosen_arcs) in stage1.arcs.items():
        _, stage2_arcs = stage2_variables.arcs[line]
        for edge, chosen in chosen_arcs.items():
            stage2.AddHint(stage2_arcs[edge], int(solver.Value(chosen)))


def _longest_changeover(week: Week) -> int:
    return max(
        (
            week.changeover_minutes(from_product, to_product)
            for from_product in week.products
            for to_product in week.products
        ),
        default=0,
    )


def _read_plan(solver: cp_model.CpSolver, variables: _ModelVars) -> CampaignsByLine:
    """Campaigns in circuit order, walked from the depot."""
    plan: CampaignsByLine = {}
    for line, (products, chosen_arcs) in variables.arcs.items():
        order: list[str] = []
        current_node = 0
        seen_nodes: set[int] = set()
        while True:
            next_node = next(
                (
                    to_node
                    for (from_node, to_node), chosen in chosen_arcs.items()
                    if from_node == current_node and solver.Value(chosen)
                ),
                0,
            )
            if next_node == 0 or next_node in seen_nodes:
                break
            seen_nodes.add(next_node)
            order.append(products[next_node - 1])
            current_node = next_node
        plan[line] = tuple(Campaign(product, int(solver.Value(variables.quantity[line, product]))) for product in order)
    return plan
