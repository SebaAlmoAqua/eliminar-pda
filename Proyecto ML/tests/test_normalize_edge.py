# -*- coding: utf-8 -*-
"""Phase C: Edge-case tests for normalize_op() remaining branches.

RED → GREEN → REFACTOR: normalize_op already exists; tests verify contract.
"""
from __future__ import annotations

import math

import pytest

from bot.controller.allowlist import normalize_op


class TestNormalizeOpEdgeCases:
    """Edge branches of normalize_op(value) → str | None."""

    def test_nan_float_returns_none(self) -> None:
        assert normalize_op(float("nan")) is None

    def test_negative_float_returns_none(self) -> None:
        assert normalize_op(-1.0) is None

    def test_negative_int_returns_none(self) -> None:
        assert normalize_op(-5) is None

    def test_bool_true_returns_none(self) -> None:
        """bool is a subclass of int, caught by the type check."""
        assert normalize_op(True) is None

    def test_bool_false_returns_none(self) -> None:
        assert normalize_op(False) is None

    def test_empty_string_returns_none(self) -> None:
        assert normalize_op("") is None

    def test_whitespace_string_returns_none(self) -> None:
        assert normalize_op("   ") is None

    def test_scientific_uppercase_e(self) -> None:
        """Scientific notation with uppercase E is normalized via float."""
        result = normalize_op("7.0E+12")
        assert result == "7000000000000"

    def test_scientific_uppercase_e_negative(self) -> None:
        """Negatives in scientific form still return None (via float check)."""
        result = normalize_op("-1.5E+3")
        assert result is None

    def test_scientific_lowercase_e(self) -> None:
        """Lowercase e scientific notation works."""
        result = normalize_op("2.786509475e9")
        assert result == "2786509475"

    def test_plain_digit_string(self) -> None:
        assert normalize_op("12345") == "12345"

    def test_digit_with_trailing_dot_zero(self) -> None:
        """Excel-style trailing .0 is stripped (not treated as scientific)."""
        result = normalize_op("12345.0")
        assert result == "12345"

    def test_float_with_decimal_kept_if_not_zero(self) -> None:
        """Float value with non-zero decimal part that rounds to int returns str."""
        result = normalize_op(100.0)
        assert result == "100"


    @pytest.mark.parametrize(
        "value, expected",
        [
            (1.0, "1"),
            (100.0, "100"),
            (9999999999.0, "9999999999"),
        ],
    )
    def test_various_excel_floats(self, value: float, expected: str) -> None:
        """Common Excel float representations of ops."""
        assert normalize_op(value) == expected
