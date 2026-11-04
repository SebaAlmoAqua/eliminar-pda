"""Integration tests for VoidRunner — FSM + chrome + capture end-to-end."""

import json
from unittest.mock import MagicMock, patch

import pytest
from bot.run_void import VoidRunner
from bot.controller.actions import NullDriver
from bot.controller.allowlist import Allowlist, ExcelData
from bot.sap_window import Rect


_DETAIL = "Operaci\u00f3n PDA 123456 - Softproviding Core"
_LIST = "Softproviding Core - list"


def _rect_fn() -> Rect:
    return Rect(L=0, T=0, W=960, H=1080)


def _detail_title(op: str = "123456") -> str:
    return f"Operaci\u00f3n PDA {op} - Softproviding Core"


def _always_detail(title: str = _DETAIL):
    """Closure that always returns the given title (detail-level works for both list and detail checks)."""
    return lambda: title


def _sequence(titles: list[str]):
    """Closure that returns next title from a list on each call."""
    it = iter(titles)
    return lambda: next(it)


class TestMultiRowBatch:
    """Test 1: process multiple rows in one batch."""

    @pytest.mark.parametrize("batch_size,max_rows,expected", [(100, 3, 3)])
    def test_processes_all_rows(
        self, batch_size, max_rows, expected, mini_runtime, sample_calibration_dict
    ):
        rt = mini_runtime(
            batch_size=batch_size,
            retries=0,
            capture_enabled=False,
            capture_required=False,
            color_mode="pass_through",
        )
        calib = sample_calibration_dict
        allowlist = Allowlist(ops=["123456"])
        runner = VoidRunner(
            rt,
            allowlist,
            calib,
            driver=NullDriver(),
            title_fn=_always_detail(_DETAIL),
            rect_fn=_rect_fn,
            max_rows=max_rows,
            dry_run=True,
        )
        result = runner.run()
        assert result["counts"]["voided"] == expected, f"voided={result['counts']}"
        assert result["final_state"] != "STOP"


class TestReAnchor:
    """Test 2: auto-re-anchor resumes after batch exhaustion."""

    @pytest.mark.parametrize("batch_size,max_rows,expected", [(1, 2, 2)])
    def test_re_anchor_continues(
        self, batch_size, max_rows, expected, mini_runtime, sample_calibration_dict
    ):
        rt = mini_runtime(
            batch_size=batch_size,
            retries=0,
            capture_enabled=False,
            capture_required=False,
            color_mode="pass_through",
        )
        calib = sample_calibration_dict
        allowlist = Allowlist(ops=["123456"])
        runner = VoidRunner(
            rt,
            allowlist,
            calib,
            driver=NullDriver(),
            title_fn=_always_detail(_DETAIL),
            rect_fn=_rect_fn,
            max_rows=max_rows,
            dry_run=True,
            auto_reanchor=True,
        )
        result = runner.run()
        assert result["counts"]["voided"] == expected, f"voided={result['counts']}"
        assert result["final_state"] == "RE_ANCHOR_PAUSE"


class TestRetryLogic:
    """Test 3: retry on non-detail title eventually succeeds."""

    @pytest.mark.parametrize("retries,max_rows,expected", [(2, 1, 1)])
    def test_retry_succeeds(
        self, retries, max_rows, expected, mini_runtime, sample_calibration_dict
    ):
        rt = mini_runtime(
            batch_size=100,
            retries=retries,
            capture_enabled=False,
            capture_required=False,
            color_mode="pass_through",
        )
        calib = sample_calibration_dict
        allowlist = Allowlist(ops=["123456"])

        idx = [0]
        retry_seq = [_LIST, _LIST, _DETAIL]  # line 486, retry 1, retry 2

        def title_fn():
            i = idx[0]
            idx[0] += 1
            if i == 0:
                return _LIST
            ri = i - 1
            if ri < len(retry_seq):
                return retry_seq[ri]
            return _DETAIL

        runner = VoidRunner(
            rt,
            allowlist,
            calib,
            driver=NullDriver(),
            title_fn=title_fn,
            rect_fn=_rect_fn,
            max_rows=max_rows,
            dry_run=True,
        )
        result = runner.run()
        assert result["counts"]["voided"] == expected, f"voided={result['counts']}"
        assert result["final_state"] != "STOP"


class TestColorModeSkipRed:
    """Test 4: color_mode=skip_red_stub — _is_red_stub is a no-op."""

    @pytest.mark.parametrize("color_mode,max_rows,expected", [("skip_red_stub", 1, 1)])
    def test_skip_red_stub_is_noop(
        self, color_mode, max_rows, expected, mini_runtime, sample_calibration_dict
    ):
        assert hasattr(VoidRunner, "_is_red_stub")
        runner_stub = VoidRunner.__new__(VoidRunner)
        assert runner_stub._is_red_stub("any") is False

        rt = mini_runtime(
            batch_size=100,
            retries=0,
            capture_enabled=False,
            capture_required=False,
            color_mode=color_mode,
        )
        calib = sample_calibration_dict
        allowlist = Allowlist(ops=["123456"])
        runner = VoidRunner(
            rt,
            allowlist,
            calib,
            driver=NullDriver(),
            title_fn=_always_detail(_DETAIL),
            rect_fn=_rect_fn,
            max_rows=max_rows,
            dry_run=True,
        )
        result = runner.run()
        assert result["counts"]["voided"] == expected, f"voided={result['counts']}"
        assert result["final_state"] != "STOP"
        assert result["final_state"] == "BUSCAR_FILA"


class TestDryRunEndToEnd:
    """Test 5: full FSM cycle with dry_run captures audit events and summary."""

    @pytest.mark.parametrize("max_rows,expected", [(1, 1)])
    def test_full_cycle(
        self, max_rows, expected, mini_runtime, sample_calibration_dict
    ):
        rt = mini_runtime(
            batch_size=100,
            retries=0,
            capture_enabled=False,
            capture_required=False,
            color_mode="pass_through",
        )
        calib = sample_calibration_dict
        allowlist = Allowlist(ops=["123456"])
        runner = VoidRunner(
            rt,
            allowlist,
            calib,
            driver=NullDriver(),
            title_fn=_always_detail(_DETAIL),
            rect_fn=_rect_fn,
            max_rows=max_rows,
            dry_run=True,
        )
        result = runner.run()
        assert result["counts"]["voided"] == expected, f"voided={result['counts']}"
        assert result["final_state"] != "STOP"
        assert len(runner.audit.events) > 0
        assert result["counts"]["skipped"] == 0
        assert result["counts"]["stopped"] == 0


# ---------------------------------------------------------------------------
# T4: wa_data / we_data wiring through VoidRunner._finish()
# ---------------------------------------------------------------------------


class TestWaWeDataWiring:
    """VoidRunner._finish() passes wa_data/we_data to build_envelope()."""

    def test_finish_passes_wa_data_to_build_envelope(
        self, mini_runtime, tmp_path,
    ):
        """GIVEN wa_data on runner WHEN _finish() THEN build_envelope receives wa_data."""
        rt = mini_runtime(
            batch_size=5,
            etl_enabled=True,
            etl_endpoint="http://localhost:9999/etl",
            etl_timeout_s=10,
        )
        calib = {"calib_id": "test"}
        allowlist = Allowlist(ops=["123"])
        runner = VoidRunner(
            rt, allowlist, calib,
            driver=NullDriver(),
            dry_run=True,
        )

        wa_data = ExcelData(
            rows=[{"op": "123", "monto": 100}],
            date_min="2026-07-01",
            date_max="2026-07-15",
            path=tmp_path / "wa.xlsx",
        )
        runner.wa_data = wa_data
        runner.we_data = None

        with patch.object(runner, "rt") as mock_rt:
            mock_rt.etl_enabled = True
            mock_rt.etl_endpoint = "http://localhost:9999/etl"
            mock_rt.etl_timeout_s = 10

            with patch("bot.run_void.EtlExporter") as MockExporter:
                mock_instance = MagicMock()
                MockExporter.return_value = mock_instance
                mock_instance.build_envelope.return_value = {"test": True}
                mock_instance.send.return_value = True

                runner._finish()

                # Verify build_envelope was called with wa_data rows
                call_kwargs = mock_instance.build_envelope.call_args.kwargs
                assert "wa_data" in call_kwargs
                assert call_kwargs["wa_data"] == wa_data.rows

    def test_finish_skips_wa_we_when_not_set(
        self, mini_runtime,
    ):
        """GIVEN no wa_data/we_data on runner WHEN _finish() THEN build_envelope without them."""
        rt = mini_runtime(
            batch_size=5,
            etl_enabled=True,
            etl_endpoint="http://localhost:9999/etl",
            etl_timeout_s=10,
        )
        calib = {"calib_id": "test"}
        allowlist = Allowlist(ops=["123"])
        runner = VoidRunner(
            rt, allowlist, calib,
            driver=NullDriver(),
            dry_run=True,
        )

        with patch.object(runner, "rt") as mock_rt:
            mock_rt.etl_enabled = True
            mock_rt.etl_endpoint = "http://localhost:9999/etl"
            mock_rt.etl_timeout_s = 10

            with patch("bot.run_void.EtlExporter") as MockExporter:
                mock_instance = MagicMock()
                MockExporter.return_value = mock_instance
                mock_instance.build_envelope.return_value = {"test": True}
                mock_instance.send.return_value = True

                runner._finish()

                call_kwargs = mock_instance.build_envelope.call_args.kwargs
                assert "wa_data" not in call_kwargs
                assert "we_data" not in call_kwargs
