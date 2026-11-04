# -*- coding: utf-8 -*-
"""Phase C: Unit tests for _error() and _stop_from_error().

RED → GREEN → REFACTOR: helpers already exist; tests verify contract.
"""
from __future__ import annotations

import pytest

from bot.controller.fsm import (
    FsmContext,
    State,
    _error,
    _stop_from_error,
    initial_context,
)


class TestError:
    """_error(ctx, reason, status) sets ERROR state and pushes history."""

    @pytest.fixture
    def ctx(self) -> FsmContext:
        return initial_context()

    def test_sets_state_to_error(self, ctx: FsmContext) -> None:
        result = _error(ctx, "test_reason")
        assert result.state == State.ERROR

    def test_sets_reason(self, ctx: FsmContext) -> None:
        result = _error(ctx, "connection_lost")
        assert result.reason == "connection_lost"

    def test_default_status_is_stop(self, ctx: FsmContext) -> None:
        result = _error(ctx, "reason")
        assert result.status == "stop"

    def test_custom_status(self, ctx: FsmContext) -> None:
        result = _error(ctx, "reason", status="fail")
        assert result.status == "fail"

    def test_clears_anular_armed(self, ctx: FsmContext) -> None:
        ctx.anular_armed = True
        result = _error(ctx, "reason")
        assert result.anular_armed is False

    def test_pushes_error_to_history(self, ctx: FsmContext) -> None:
        result = _error(ctx, "crash")
        assert "ERROR:crash" in result.history
        assert len(result.history) == 1

    def test_preserves_existing_history(self, ctx: FsmContext) -> None:
        ctx.push("PREVIOUS")
        result = _error(ctx, "new_error")
        assert len(result.history) >= 2
        assert "PREVIOUS" in result.history
        assert "ERROR:new_error" in result.history

    def test_returns_different_object(self, ctx: FsmContext) -> None:
        """_error returns a new FsmContext (it uses replace internally)."""
        result = _error(ctx, "reason")
        assert result is not ctx


class TestStopFromError:
    """_stop_from_error(ctx) transitions from ERROR to STOP."""

    @pytest.fixture
    def error_ctx(self) -> FsmContext:
        """Start from an ERROR state for realistic transition."""
        ctx = initial_context()
        return _error(ctx, "some_error")

    def test_sets_state_to_stop(self, error_ctx: FsmContext) -> None:
        result = _stop_from_error(error_ctx)
        assert result.state == State.STOP

    def test_clears_anular_armed(self, error_ctx: FsmContext) -> None:
        """anular_armed is cleared during transition."""
        ctx = error_ctx
        ctx.anular_armed = True
        result = _stop_from_error(ctx)
        assert result.anular_armed is False

    def test_pushes_stop_to_history(self, error_ctx: FsmContext) -> None:
        result = _stop_from_error(error_ctx)
        assert "STOP" in result.history

    def test_preserves_existing_error_history(self, error_ctx: FsmContext) -> None:
        result = _stop_from_error(error_ctx)
        assert "ERROR:some_error" in result.history
        assert "STOP" in result.history

    def test_returns_different_object(self, error_ctx: FsmContext) -> None:
        result = _stop_from_error(error_ctx)
        assert result is not error_ctx
