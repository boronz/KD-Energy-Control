from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import cvxpy as cp
import pytest

from hems.core.optimizer.milp import MilpFailure, _solve_problem


class _FakeConstraint:
    def __init__(self, violation: float) -> None:
        self._violation = violation

    def violation(self) -> float:
        return self._violation


class _FakeProblem:
    def __init__(self, *, value: float | None, violation: float = 0.0) -> None:
        self.status: str | None = None
        self.value = value
        self.constraints = [_FakeConstraint(violation)] if violation else []
        self._variables: list[Any] = []

    def variables(self) -> list[Any]:
        return self._variables

    def solve(self, **_: Any) -> None:
        self.status = cp.USER_LIMIT


def _params() -> SimpleNamespace:
    return SimpleNamespace(time_limit_s=1.0, mip_gap=0.005)


def test_timeout_uses_feasible_incumbent() -> None:
    problem = _FakeProblem(value=1.25)

    warnings = _solve_problem(problem, _params())

    assert warnings
    assert "Tijdslimiet" in warnings[0]


def test_timeout_without_incumbent_raises() -> None:
    problem = _FakeProblem(value=None)

    with pytest.raises(MilpFailure, match="zonder haalbare oplossing"):
        _solve_problem(problem, _params())


def test_timeout_with_infeasible_incumbent_raises() -> None:
    problem = _FakeProblem(value=1.25, violation=0.1)

    with pytest.raises(MilpFailure, match="zonder haalbare oplossing"):
        _solve_problem(problem, _params())
