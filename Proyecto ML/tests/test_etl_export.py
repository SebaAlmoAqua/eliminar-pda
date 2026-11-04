# -*- coding: utf-8 -*-
"""TDD tests for EtlExporter — RED phase first, then GREEN implementation."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from bot.color_detect import ColorProfile
from bot.etl_exporter import EtlExporter
from bot.logging_audit import AuditEvent
from bot.timing_profile import TimingProfile


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_audit_events() -> list[AuditEvent]:
    return [
        AuditEvent(ts_iso="2026-07-26T22:00:00Z", event="run_start", status="ok"),
        AuditEvent(
            ts_iso="2026-07-26T22:01:00Z",
            event="voided",
            op="ZPDA001",
            status="ok",
            fsm_state="LOG",
        ),
        AuditEvent(
            ts_iso="2026-07-26T22:01:30Z",
            event="run_end",
            status="stop",
            reason="batch_size",
        ),
    ]


@pytest.fixture
def sample_summary() -> dict:
    return {
        "voided": [{"op": "ZPDA001", "reason": None}],
        "skipped": [],
        "stopped": [{"op": None, "reason": "batch_size"}],
        "counts": {"voided": 1, "skipped": 0, "stopped": 1},
        "final_state": "STOP",
        "reason": "batch_size",
        "run_id": "20260726_220000",
    }


@pytest.fixture
def sample_color_profile(tmp_path: Path) -> ColorProfile:
    cp = ColorProfile(tmp_path / "color_test.json")
    cp.append_sample((200, 50, 50), "red")
    cp.append_sample((50, 200, 50), "green")
    cp.sample_count = 2
    return cp


@pytest.fixture
def sample_timing_profile() -> TimingProfile:
    tp = TimingProfile()
    tp.record("select", 0.3)
    tp.record("select", 0.5)
    tp.record("anular", 2.0)
    tp.record("anular", 3.0)
    return tp


@pytest.fixture
def sample_calibration() -> dict:
    return {
        "calib_id": "test-v1",
        "frac_xy": {"fx": 0.5, "fy": 0.5},
        "list_row": {"list_anchor_frac_xy": {"fx": 0.1917, "fy": 0.5954}},
        "sap_window": {"L": 0, "T": 0, "W": 960, "H": 1080},
    }


@pytest.fixture
def sample_runtime_config() -> dict:
    return {
        "config_id": "proyecto-ml-level0-v1",
        "controller": {"batch_size": 15},
        "etl": {"enabled": True, "endpoint_url": "http://localhost:8000/etl/ingest", "timeout": 10},
    }


# ---------------------------------------------------------------------------
# FS-ETL-001: Run Envelope Assembly — RED tests
# ---------------------------------------------------------------------------


class TestBuildEnvelope:
    """build_envelope() assembles a complete run envelope dict per FS-ETL-001."""

    def test_all_expected_keys_present(
        self,
        sample_audit_events,
        sample_summary,
        sample_color_profile,
        sample_timing_profile,
        sample_calibration,
        sample_runtime_config,
    ):
        """GIVEN all data sources WHEN build_envelope() THEN dict contains all expected keys."""
        exporter = EtlExporter(endpoint_url="http://localhost:8000/etl/ingest")
        envelope = exporter.build_envelope(
            audit_events=sample_audit_events,
            summary=sample_summary,
            color_profile=sample_color_profile,
            timing_profile=sample_timing_profile,
            calibration=sample_calibration,
            runtime_config=sample_runtime_config,
            config_id="proyecto-ml-level0-v1",
        )

        expected_keys = {
            "run_id", "config_id", "timestamp", "final_state", "reason",
            "counts", "voided", "skipped", "stopped",
            "audit_events", "color_profile", "timing_profile",
            "calibration", "runtime_config",
        }
        assert set(envelope.keys()) == expected_keys, (
            f"Missing keys: {expected_keys - set(envelope.keys())}"
        )
        # Verify non-empty where data exists
        assert envelope["run_id"] == "20260726_220000"
        assert envelope["config_id"] == "proyecto-ml-level0-v1"
        assert isinstance(envelope["timestamp"], str)
        assert envelope["final_state"] == "STOP"
        assert envelope["reason"] == "batch_size"
        assert envelope["counts"] == {"voided": 1, "skipped": 0, "stopped": 1}
        assert len(envelope["voided"]) == 1
        assert len(envelope["audit_events"]) == 3

    def test_null_profiles_when_no_color_or_timing(
        self,
        sample_audit_events,
        sample_summary,
        sample_calibration,
        sample_runtime_config,
    ):
        """GIVEN no ColorProfile or TimingProfile WHEN build_envelope() THEN null fields."""
        exporter = EtlExporter(endpoint_url="http://localhost:8000/etl/ingest")
        envelope = exporter.build_envelope(
            audit_events=sample_audit_events,
            summary=sample_summary,
            color_profile=None,
            timing_profile=None,
            calibration=sample_calibration,
            runtime_config=sample_runtime_config,
            config_id="proyecto-ml-level0-v1",
        )
        assert envelope["color_profile"] is None
        assert envelope["timing_profile"] is None

    def test_audit_events_serialized_via_to_dict(
        self,
        sample_audit_events,
        sample_summary,
        sample_calibration,
        sample_runtime_config,
    ):
        """GIVEN AuditEvent objects WHEN build_envelope() THEN serialized as dicts."""
        exporter = EtlExporter(endpoint_url="http://localhost:8000/etl/ingest")
        envelope = exporter.build_envelope(
            audit_events=sample_audit_events,
            summary=sample_summary,
            color_profile=None,
            timing_profile=None,
            calibration=sample_calibration,
            runtime_config=sample_runtime_config,
            config_id="proyecto-ml-level0-v1",
        )
        for ev in envelope["audit_events"]:
            assert isinstance(ev, dict)
            assert "ts_iso" in ev
            assert "event" in ev
        first = envelope["audit_events"][0]
        assert first["event"] == "run_start"
        assert first["status"] == "ok"

    def test_counts_extracted_from_summary(
        self,
        sample_audit_events,
        sample_summary,
        sample_calibration,
        sample_runtime_config,
    ):
        """GIVEN summary with counts WHEN build_envelope() THEN counts extracted correctly."""
        exporter = EtlExporter(endpoint_url="http://localhost:8000/etl/ingest")
        envelope = exporter.build_envelope(
            audit_events=sample_audit_events,
            summary=sample_summary,
            color_profile=None,
            timing_profile=None,
            calibration=sample_calibration,
            runtime_config=sample_runtime_config,
            config_id="proyecto-ml-level0-v1",
        )
        assert envelope["counts"]["voided"] == 1
        assert envelope["counts"]["skipped"] == 0
        assert envelope["counts"]["stopped"] == 1

    def test_empty_audit_returns_valid_shape(
        self,
        sample_summary,
        sample_calibration,
        sample_runtime_config,
    ):
        """GIVEN empty audit events WHEN build_envelope() THEN valid dict with no error."""
        exporter = EtlExporter(endpoint_url="http://localhost:8000/etl/ingest")
        envelope = exporter.build_envelope(
            audit_events=[],
            summary=sample_summary,
            color_profile=None,
            timing_profile=None,
            calibration=sample_calibration,
            runtime_config=sample_runtime_config,
            config_id="proyecto-ml-level0-v1",
        )
        assert envelope["audit_events"] == []
        assert envelope["color_profile"] is None
        assert envelope["timing_profile"] is None

    # ------------------------------------------------------------------
    # wa_data / we_data envelope extension
    # ------------------------------------------------------------------

    def test_wa_data_in_envelope_when_provided(
        self,
        sample_audit_events,
        sample_summary,
        sample_calibration,
        sample_runtime_config,
    ):
        """GIVEN wa_data provided WHEN build_envelope() THEN wa_data in envelope."""
        exporter = EtlExporter(endpoint_url="http://localhost:8000/etl/ingest")
        wa_data = [
            {"Codigo PDA": "123", "Monto": 1500},
            {"Codigo PDA": "456", "Monto": 2500},
        ]
        envelope = exporter.build_envelope(
            audit_events=sample_audit_events,
            summary=sample_summary,
            color_profile=None,
            timing_profile=None,
            calibration=sample_calibration,
            runtime_config=sample_runtime_config,
            config_id="proyecto-ml-level0-v1",
            wa_data=wa_data,
        )
        assert envelope["wa_data"] == wa_data
        assert len(envelope["wa_data"]) == 2

    def test_we_data_in_envelope_when_provided(
        self,
        sample_audit_events,
        sample_summary,
        sample_calibration,
        sample_runtime_config,
    ):
        """GIVEN we_data provided WHEN build_envelope() THEN we_data in envelope."""
        exporter = EtlExporter(endpoint_url="http://localhost:8000/etl/ingest")
        we_data = [
            {"Codigo PDA": "789", "Monto": 3500},
        ]
        envelope = exporter.build_envelope(
            audit_events=sample_audit_events,
            summary=sample_summary,
            color_profile=None,
            timing_profile=None,
            calibration=sample_calibration,
            runtime_config=sample_runtime_config,
            config_id="proyecto-ml-level0-v1",
            we_data=we_data,
        )
        assert envelope["we_data"] == we_data
        assert len(envelope["we_data"]) == 1

    def test_no_wa_we_when_not_provided(
        self,
        sample_audit_events,
        sample_summary,
        sample_calibration,
        sample_runtime_config,
    ):
        """GIVEN no wa_data/we_data WHEN build_envelope() THEN keys absent."""
        exporter = EtlExporter(endpoint_url="http://localhost:8000/etl/ingest")
        envelope = exporter.build_envelope(
            audit_events=sample_audit_events,
            summary=sample_summary,
            color_profile=None,
            timing_profile=None,
            calibration=sample_calibration,
            runtime_config=sample_runtime_config,
            config_id="proyecto-ml-level0-v1",
        )
        assert "wa_data" not in envelope
        assert "we_data" not in envelope

    def test_wa_we_does_not_break_existing_keys(
        self,
        sample_audit_events,
        sample_summary,
        sample_color_profile,
        sample_timing_profile,
        sample_calibration,
        sample_runtime_config,
    ):
        """GIVEN wa_data and we_data provided WHEN build_envelope() THEN existing keys intact."""
        exporter = EtlExporter(endpoint_url="http://localhost:8000/etl/ingest")
        wa_data = [{"op": "111"}]
        we_data = [{"op": "222"}]
        envelope = exporter.build_envelope(
            audit_events=sample_audit_events,
            summary=sample_summary,
            color_profile=sample_color_profile,
            timing_profile=sample_timing_profile,
            calibration=sample_calibration,
            runtime_config=sample_runtime_config,
            config_id="proyecto-ml-level0-v1",
            wa_data=wa_data,
            we_data=we_data,
        )
        assert envelope["wa_data"] == wa_data
        assert envelope["we_data"] == we_data
        assert envelope["run_id"] == "20260726_220000"
        assert envelope["config_id"] == "proyecto-ml-level0-v1"
        assert envelope["counts"]["voided"] == 1
        assert envelope["color_profile"] is not None
        assert envelope["calibration"] == sample_calibration


# ---------------------------------------------------------------------------
# FS-ETL-002 / FS-ETL-003: send() — RED tests
# ---------------------------------------------------------------------------


class TestSend:
    """send() performs HTTP POST or dry-run no-op per FS-ETL-002, -003."""

    def test_dry_run_returns_true_no_http(self):
        """GIVEN dry_run=True WHEN send() THEN no HTTP call and returns True."""
        exporter = EtlExporter(
            endpoint_url="http://localhost:8000/etl/ingest",
            dry_run=True,
        )
        result = exporter.send({"test": "data"})
        assert result is True

    @patch("bot.etl_exporter.urllib.request.urlopen")
    def test_connection_error_caught_gracefully(
        self, mock_urlopen, caplog
    ):
        """GIVEN unreachable endpoint WHEN send() THEN exception caught, warning logged, returns False."""
        mock_urlopen.side_effect = ConnectionError("ETL refused connection")

        exporter = EtlExporter(endpoint_url="http://localhost:8000/etl/ingest")
        result = exporter.send({"test": "data"})

        assert result is False
        assert any("ETL" in rec.message for rec in caplog.records)
        assert any(rec.levelname == "WARNING" for rec in caplog.records)

    @patch("bot.etl_exporter.urllib.request.urlopen")
    def test_http_500_returns_false(self, mock_urlopen):
        """GIVEN HTTP 500 response WHEN send() THEN returns False."""
        mock_response = MagicMock()
        mock_response.__enter__.return_value = mock_response
        mock_response.status = 500
        mock_urlopen.return_value = mock_response

        exporter = EtlExporter(endpoint_url="http://localhost:8000/etl/ingest")
        result = exporter.send({"test": "data"})
        assert result is False

    @patch("bot.etl_exporter.urllib.request.urlopen")
    def test_http_200_returns_true(self, mock_urlopen):
        """GIVEN HTTP 200 response WHEN send() THEN returns True."""
        mock_response = MagicMock()
        mock_response.__enter__.return_value = mock_response
        mock_response.status = 200
        mock_urlopen.return_value = mock_response

        exporter = EtlExporter(endpoint_url="http://localhost:8000/etl/ingest")
        result = exporter.send({"test": "data"})
        assert result is True

    @patch("bot.etl_exporter.urllib.request.urlopen")
    def test_send_sets_content_type_json(self, mock_urlopen):
        """GIVEN send() WHEN POST THEN Content-Type is application/json.

        This test verifies the full POST: headers, method, and JSON body.
        """
        mock_response = MagicMock()
        mock_response.__enter__.return_value = mock_response
        mock_response.status = 200
        mock_urlopen.return_value = mock_response

        exporter = EtlExporter(endpoint_url="http://localhost:9999/etl")
        exporter.send({"hello": "world"})

        # Verify the request had correct headers
        call_args, call_kwargs = mock_urlopen.call_args
        req = call_args[0]
        assert req.method == "POST"
        # req.data is bytes — verify it's valid JSON
        assert req.data is not None
        body = json.loads(req.data.decode("utf-8"))
        assert body["hello"] == "world"
        # Verify Content-Type header via type lookup (case-insensitive)
        assert any(
            k.lower() == "content-type" and v == "application/json"
            for k, v in req.headers.items()
        ), f"Content-Type not found in {list(req.headers.items())}"


# ---------------------------------------------------------------------------
# FS-ETL-005: JSON serialization
# ---------------------------------------------------------------------------


class TestJsonSerialization:
    """Envelope serializes to valid JSON per FS-ETL-005."""

    def test_envelope_serializes_to_valid_json(self, sample_audit_events, sample_summary, sample_calibration, sample_runtime_config):
        """GIVEN fully assembled envelope WHEN json.dumps THEN parseable by json.loads."""
        exporter = EtlExporter(endpoint_url="http://localhost:8000/etl/ingest")
        envelope = exporter.build_envelope(
            audit_events=sample_audit_events,
            summary=sample_summary,
            color_profile=None,
            timing_profile=None,
            calibration=sample_calibration,
            runtime_config=sample_runtime_config,
            config_id="proyecto-ml-level0-v1",
        )
        serialized = json.dumps(envelope, indent=2, ensure_ascii=False)
        parsed = json.loads(serialized)
        assert parsed["run_id"] == "20260726_220000"
        assert isinstance(parsed["timestamp"], str)


# ---------------------------------------------------------------------------
# FS-ETL-006: Profile data inclusion
# ---------------------------------------------------------------------------


class TestProfileInclusion:
    """Profile data is included correctly per FS-ETL-006."""

    def test_color_profile_data_included(
        self, sample_audit_events, sample_summary, sample_color_profile, sample_calibration, sample_runtime_config,
    ):
        """GIVEN ColorProfile with samples WHEN build_envelope() THEN profile data present."""
        exporter = EtlExporter(endpoint_url="http://localhost:8000/etl/ingest")
        envelope = exporter.build_envelope(
            audit_events=sample_audit_events,
            summary=sample_summary,
            color_profile=sample_color_profile,
            timing_profile=None,
            calibration=sample_calibration,
            runtime_config=sample_runtime_config,
            config_id="proyecto-ml-level0-v1",
        )
        cp = envelope["color_profile"]
        assert cp is not None
        assert "red_samples" in cp
        assert "green_samples" in cp
        assert "sample_count" in cp
        assert cp["sample_count"] == 2

    def test_timing_profile_data_included(
        self, sample_audit_events, sample_summary, sample_timing_profile, sample_calibration, sample_runtime_config,
    ):
        """GIVEN TimingProfile with samples WHEN build_envelope() THEN profile data present with p50/p90."""
        exporter = EtlExporter(endpoint_url="http://localhost:8000/etl/ingest")
        envelope = exporter.build_envelope(
            audit_events=sample_audit_events,
            summary=sample_summary,
            color_profile=None,
            timing_profile=sample_timing_profile,
            calibration=sample_calibration,
            runtime_config=sample_runtime_config,
            config_id="proyecto-ml-level0-v1",
        )
        tp = envelope["timing_profile"]
        assert tp is not None
        assert "samples" in tp
        assert "summary" in tp
        summary = tp["summary"]
        assert "select" in summary
        assert "anular" in summary
        assert summary["select"]["count"] == 2
        assert summary["anular"]["count"] == 2
        assert "p50" in summary["select"]
        assert "p90" in summary["select"]

    def test_calibration_data_included(
        self, sample_audit_events, sample_summary, sample_calibration, sample_runtime_config,
    ):
        """GIVEN calibration dict WHEN build_envelope() THEN full calibration mirrored."""
        exporter = EtlExporter(endpoint_url="http://localhost:8000/etl/ingest")
        envelope = exporter.build_envelope(
            audit_events=sample_audit_events,
            summary=sample_summary,
            color_profile=None,
            timing_profile=None,
            calibration=sample_calibration,
            runtime_config=sample_runtime_config,
            config_id="proyecto-ml-level0-v1",
        )
        assert envelope["calibration"] == sample_calibration


# ---------------------------------------------------------------------------
# FS-ETL-004: Config-driven enable/disable — integration test (RED)
# ---------------------------------------------------------------------------


class TestVoidRunnerIntegration:
    """Integration test: VoidRunner._finish() with etl enabled triggers export."""

    def test_finish_with_etl_enabled_and_dry_run(self, tmp_path):
        """GIVEN etl enabled + dry_run WHEN _finish() THEN export called without blocking."""
        from bot.run_void import RuntimeConfig, VoidRunner

        logs_dir = tmp_path / "logs"
        logs_dir.mkdir()
        calib_path = tmp_path / "calibration.json"
        calib_path.write_text(json.dumps({"calib_id": "test"}), encoding="utf-8")

        rt = RuntimeConfig(
            raw={
                "config_id": "test-config",
                "etl": {"enabled": True, "endpoint_url": "http://localhost:9999/etl", "timeout": 10},
            },
            repo_root=tmp_path,
            ml_root=tmp_path,
            config_id="test-config",
            batch_size=5,
            row_h=32,
            retries=2,
            confidence_floor=0.0,
            capture_enabled=False,
            capture_required=False,
            wa=tmp_path / "wa.xlsx",
            we=tmp_path / "we.xlsx",
            calibration=calib_path,
            captures=tmp_path / "captures",
            logs=logs_dir,
            title_must_contain="Test",
            detail_title_substr="Detail",
            go_to_list_frac=(0.12, 0.50),
            color_mode="pass_through",
            timing={},
            etl_enabled=True,
            etl_endpoint="http://localhost:9999/etl",
            etl_timeout_s=10,
        )

        runner = VoidRunner(
            rt=rt,
            allowlist=MagicMock(),
            calib={},
            dry_run=True,
            anchor=(0, 0),
        )

        summary = runner._finish()
        assert summary is not None
        assert "final_state" in summary
