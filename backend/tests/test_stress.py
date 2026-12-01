import pytest

from filling.api.schemas import AssignmentInput
from filling.domain.calendar import week_from_input
from filling.domain.errors import InfeasibleError
from filling.domain.output import ValidationBlock
from filling.solver.pipeline import plan_week
from tests.fixturegen import cases

INFEASIBLE = {
    "c3_infeasible_no_line": "Demand does not fit",
    "c3_infeasible_over_total": "Demand does not fit",
    "c3_infeasible_single_line_over": "Demand does not fit",
    "c3_infeasible_changeover_bound": "Demand and changeovers",
}


def _rule(name: str) -> str:
    named = {
        "c3_infeasible_no_line": "a product with no line is refused by name",
        "c3_infeasible_over_total": "demand above every eligible line together is refused",
        "c3_infeasible_single_line_over": "demand above the only eligible line is refused",
        "c3_infeasible_changeover_bound": "demand that cannot fit once changeovers are counted is refused",
        "c4_edge_changeovers_need_gaps": "changeovers that need the gap between shifts use the optimistic model",
        "c4_edge_one_product": "a single-product week stays valid",
        "c4_edge_zero_demand": "a week that includes a zero-demand product stays valid",
        "c4_edge_berlin": "a Berlin week stays valid",
        "c4_edge_berlin_dst": "a Berlin week across the autumn clock change stays valid",
        "c4_edge_three_shifts_mon_fri": "three weekday shifts stay valid",
        "c4_edge_odd_rates_midshift_start": "a rate not divisible by 60 with a mid-shift start stays valid",
    }
    if name in named:
        return named[name]
    if name.startswith("c1_like_orig_"):
        return f"sample-shaped week {name.removeprefix('c1_like_orig_')} proves a zero changeover gap"
    if name.startswith("c2_highload_"):
        return f"high-load week {name.removeprefix('c2_highload_')} proves a zero changeover gap"
    if name.startswith("c5_large_"):
        return f"week of {name.removeprefix('c5_large_')} proves the changeover total"
    raise KeyError(name)


@pytest.mark.parametrize("name", [pytest.param(name, id=_rule(name)) for name in cases() if not name.startswith("c5_")])
def test_generated_week_obeys_its_named_rule(name: str) -> None:
    week = week_from_input(AssignmentInput.model_validate(cases()[name]))
    if name in INFEASIBLE:
        with pytest.raises(InfeasibleError, match=INFEASIBLE[name]):
            plan_week(week, time_limit_seconds=15)
        return
    solved = plan_week(week, time_limit_seconds=15)
    assert solved.report.validation == ValidationBlock(ok=True, errors=[])
    assert solved.report.changeover_gap == 0
    if name == "c4_edge_changeovers_need_gaps":
        assert solved.report.capacity_mode == "optimistic"


@pytest.mark.slow
@pytest.mark.parametrize("name", [pytest.param(name, id=_rule(name)) for name in cases() if name.startswith("c5_")])
def test_large_case_proves_the_changeover_total(name: str) -> None:
    solved = plan_week(week_from_input(AssignmentInput.model_validate(cases()[name])), time_limit_seconds=30)
    assert solved.report.validation.ok is True
    assert solved.report.changeover_gap == 0
    assert solved.report.solver_status in {"OPTIMAL", "FEASIBLE"}
