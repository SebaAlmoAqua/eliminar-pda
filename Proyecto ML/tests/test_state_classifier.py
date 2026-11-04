# -*- coding: utf-8 -*-
"""RED tests for StateClassifier — popup, state classification, unknown handling, FSM integration."""
from __future__ import annotations

import logging

from bot.state_classifier import SapState, StateClassifier


# ── Popup detection ──────────────────────────────────────────────────────────


def test_detect_popup_by_region():
    """Popup detected when screen text contains popup keywords."""
    classifier = StateClassifier()
    regions = {
        "title": "Softproviding Core — Mensaje",
        "body": "¿Desea confirmar la operación?",
    }
    assert classifier.classify(regions) == SapState.POPUP


def test_is_popup_returns_true_for_popup():
    """is_popup() returns True when classify returns POPUP."""
    classifier = StateClassifier()
    regions = {
        "title": "Softproviding Core — Aviso",
        "body": "Mensaje del sistema: ¿Anular?",
    }
    assert classifier.is_popup(regions) is True


def test_is_popup_returns_false_for_lista():
    """is_popup() returns False for a Lista screen."""
    classifier = StateClassifier()
    regions = {"title": "Softproviding Core", "body": "Lista de operaciones"}
    assert classifier.is_popup(regions) is False


def test_popup_keyword_config_override():
    """Popup keywords can be overridden via config."""
    classifier = StateClassifier(config={"popup_keywords": ["alerta", "confirmar"]})
    regions = {"title": "Alerta del sistema", "body": "¿Desea continuar?"}
    assert classifier.classify(regions) == SapState.POPUP

    regions2 = {"title": "Softproviding Core", "body": "Contenido normal"}
    assert classifier.classify(regions2) == SapState.LISTA


# ── State classification (lista, detalle, error) ────────────────────────────


def test_detect_lista_default():
    """Lista detected when title contains Softproviding and no other markers."""
    classifier = StateClassifier()
    regions = {"title": "Softproviding Core", "body": "Lista de operaciones"}
    assert classifier.classify(regions) == SapState.LISTA


def test_detect_lista_body_only():
    """Lista detected even when only body contains softproviding."""
    classifier = StateClassifier()
    regions = {"title": "SAP", "body": "Softproviding Core — Lista"}
    assert classifier.classify(regions) == SapState.LISTA


def test_detect_detalle_by_title():
    """Detalle detected when title contains Operación PDA."""
    classifier = StateClassifier()
    regions = {"title": "Operación PDA 12345", "body": "Datos de la operación"}
    assert classifier.classify(regions) == SapState.DETALLE


def test_detect_detalle_by_body():
    """Detalle detected when body mentions Operación PDA."""
    classifier = StateClassifier()
    regions = {"title": "SAP", "body": "Operación PDA — Detalle de registro"}
    assert classifier.classify(regions) == SapState.DETALLE


def test_detect_detalle_accent_tolerant():
    """Detalle detection is tolerant of missing accent (Operacion vs Operación)."""
    classifier = StateClassifier()
    regions = {"title": "Operacion PDA 999", "body": ""}
    assert classifier.classify(regions) == SapState.DETALLE


def test_detect_error_in_title():
    """Error detected when title contains 'error'."""
    classifier = StateClassifier()
    regions = {"title": "Error", "body": "No se pudo completar la operación"}
    assert classifier.classify(regions) == SapState.ERROR


def test_detect_error_in_body():
    """Error detected when body contains 'error'."""
    classifier = StateClassifier()
    regions = {"title": "Softproviding Core", "body": "Error: timeout en la conexión"}
    assert classifier.classify(regions) == SapState.ERROR


def test_is_error_delegates_to_classify():
    """is_error() returns True when classify returns ERROR."""
    classifier = StateClassifier()
    regions = {"title": "Softproviding Core", "body": "Error de sistema"}
    assert classifier.is_error(regions) is True
    assert classifier.is_error({"title": "Softproviding Core", "body": "normal"}) is False


# ── Unknown state → log + continue behavior ─────────────────────────────────


def test_unknown_state_does_not_crash():
    """Unrecognizable screen returns UNKNOWN without raising."""
    classifier = StateClassifier()
    regions = {"title": "", "body": ""}
    result = classifier.classify(regions)
    assert result == SapState.UNKNOWN


def test_unknown_state_logs_warning(caplog):
    """Unknown state logs a warning (continue, not stop)."""
    classifier = StateClassifier()
    regions = {"title": "garbage_title_x99", "body": "unrecognizable_content"}
    with caplog.at_level(logging.WARNING):
        result = classifier.classify(regions)
    assert result == SapState.UNKNOWN
    assert any("UNKNOWN" in r.message for r in caplog.records)


def test_none_regions_returns_unknown():
    """Passing None for regions returns UNKNOWN (graceful degradation)."""
    classifier = StateClassifier()
    assert classifier.classify(None) == SapState.UNKNOWN


def test_none_regions_logs_warning(caplog):
    """None regions also logs a warning."""
    classifier = StateClassifier()
    with caplog.at_level(logging.WARNING):
        classifier.classify(None)
    assert any("no region data" in r.message for r in caplog.records)


# ── SapState enum ───────────────────────────────────────────────────────────


def test_sap_state_enum_values():
    """SapState has the expected 5 enum values."""
    assert SapState.LISTA.value == "lista"
    assert SapState.DETALLE.value == "detalle"
    assert SapState.POPUP.value == "popup"
    assert SapState.ERROR.value == "error"
    assert SapState.UNKNOWN.value == "unknown"


# ── Integration with FSM ────────────────────────────────────────────────────


def test_classifier_feeds_fsm_verify_screen():
    """Classifier 'lista' result drives FSM TITLE_OK → BUSCAR_FILA transition."""
    from bot.controller.fsm import Event, FsmConfig, State, initial_context, transition

    cfg = FsmConfig()
    ctx = initial_context(cfg)
    ctx = transition(ctx, Event.START, cfg=cfg).context
    assert ctx.state == State.VERIFY_SCREEN

    classifier = StateClassifier()
    regions = {"title": "Softproviding Core", "body": "Lista de operaciones"}
    state = classifier.classify(regions)

    if state == SapState.LISTA:
        res = transition(ctx, Event.TITLE_OK, cfg=cfg)
    else:
        res = transition(ctx, Event.TITLE_BAD, cfg=cfg, title=regions["title"])

    assert res.context.state == State.BUSCAR_FILA
    assert res.context.reason is None


def test_classifier_unknown_does_not_block_fsm():
    """Classifier 'UNKNOWN' logs warning but FSM can continue (no crash)."""
    from bot.controller.fsm import Event, FsmConfig, State, initial_context, transition

    cfg = FsmConfig()
    ctx = initial_context(cfg)
    ctx = transition(ctx, Event.START, cfg=cfg).context

    classifier = StateClassifier()
    state = classifier.classify({"title": "", "body": ""})

    # UNKNOWN does not crash — caller decides how to handle it
    assert state == SapState.UNKNOWN
    # FSM is still usable
    res = transition(ctx, Event.TITLE_OK, cfg=cfg)
    assert res.context.state == State.BUSCAR_FILA
