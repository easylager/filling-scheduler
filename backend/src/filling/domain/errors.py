"""Errors a caller can explain to a planner."""


class InfeasibleError(Exception):
    """The file cannot be scheduled, and the message says why."""

    def __init__(
        self,
        message: str,
        code: str = "no_plan",
        details: list[dict[str, object]] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.details = details


class ProvenInfeasibleError(Exception):
    """CP-SAT proved no feasible assignment exists under the current capacity model."""


class NoSolutionError(Exception):
    """The search stopped before it found a plan."""
