"""Errors a caller can explain to a planner."""


class InfeasibleError(Exception):
    """The file cannot be scheduled, and the message says why."""


class ProvenInfeasibleError(InfeasibleError):
    """CP-SAT proved no feasible assignment exists under the current capacity model."""


class NoSolutionError(Exception):
    """The search stopped before it found a plan."""
