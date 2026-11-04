# -*- coding: utf-8 -*-
"""Pure Level 0 void FSM — no I/O. Gates Anular; Excel/context decides."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any

__all__ = [
    "State",
    "Event",
    "FsmConfig",
    "FsmContext",
    "FsmResult",
    "transition",
    "can_anular",
    "initial_context",
]


class State(str, Enum):
    INICIO = "INICIO"
    VERIFY_SCREEN = "VERIFY_SCREEN"
    BUSCAR_FILA = "BUSCAR_FILA"
    VERIFICAR_COLOR = "VERIFICAR_COLOR"
    VALIDAR_ALLOWLIST = "VALIDAR_ALLOWLIST"
    CLICK_ANULAR = "CLICK_ANULAR"
    CONFIRMAR = "CONFIRMAR"
    LOG = "LOG"
    SIGUIENTE = "SIGUIENTE"
    RE_ANCHOR_PAUSE = "RE_ANCHOR_PAUSE"
    ERROR = "ERROR"
    STOP = "STOP"


class Event(str, Enum):
    START = "START"
    TITLE_OK = "TITLE_OK"
    TITLE_BAD = "TITLE_BAD"
    ROW_READY = "ROW_READY"
    DETAIL_OK = "DETAIL_OK"
    DETAIL_FAIL = "DETAIL_FAIL"
    COLOR_OK = "COLOR_OK"
    COLOR_SKIP = "COLOR_SKIP"  # red stub skip — no Anular
    ALLOWLIST_OK = "ALLOWLIST_OK"
    ALLOWLIST_FAIL = "ALLOWLIST_FAIL"
    CONFIDENCE_LOW = "CONFIDENCE_LOW"
    ANULAR_DONE = "ANULAR_DONE"
    CONFIRM_DONE = "CONFIRM_DONE"
    POPUP_UNEXPECTED = "POPUP_UNEXPECTED"
    CAPTURE_FAIL = "CAPTURE_FAIL"
    LOG_DONE = "LOG_DONE"
    NEXT_ROW = "NEXT_ROW"
    BATCH_EXHAUSTED = "BATCH_EXHAUSTED"
    RE_ANCHOR_DONE = "RE_ANCHOR_DONE"
    ABORT = "ABORT"


@dataclass(frozen=True)
class FsmConfig:
    batch_size: int = 15
    confidence_floor: float = 0.0
    capture_required: bool = True


@dataclass
class FsmContext:
    state: State = State.INICIO
    batch_index: int = 0  # completed row attempts in current batch
    voids_in_batch: int = 0
    op: str | None = None
    title: str | None = None
    confidence: float = 1.0
    allowlisted: bool = False
    reason: str | None = None
    status: str | None = None  # ok | skip | stop
    anular_armed: bool = False
    history: list[str] = field(default_factory=list)

    def push(self, note: str) -> None:
        self.history.append(note)


@dataclass(frozen=True)
class FsmResult:
    context: FsmContext
    allowed_actions: tuple[str, ...] = ()
    stop: bool = False
    pause_reanchor: bool = False


def initial_context(cfg: FsmConfig | None = None) -> FsmContext:
    return FsmContext(state=State.INICIO)


def can_anular(ctx: FsmContext) -> bool:
    """Anular is only legal in CLICK_ANULAR with arm flag and allowlisted op."""
    return (
        ctx.state == State.CLICK_ANULAR
        and ctx.anular_armed
        and ctx.allowlisted
        and ctx.status != "stop"
        and ctx.reason not in {
            "off_allowlist",
            "title_mismatch",
            "confidence_below_floor",
            "capture_required_fail",
            "unexpected_popup",
            "no_detail",
        }
    )


def _error(ctx: FsmContext, reason: str, status: str = "stop") -> FsmContext:
    ctx = replace(
        ctx,
        state=State.ERROR,
        reason=reason,
        status=status,
        anular_armed=False,
    )
    ctx.push(f"ERROR:{reason}")
    return ctx


def _stop_from_error(ctx: FsmContext) -> FsmContext:
    ctx = replace(ctx, state=State.STOP, anular_armed=False)
    ctx.push("STOP")
    return ctx


def transition(
    ctx: FsmContext,
    event: Event,
    *,
    cfg: FsmConfig | None = None,
    op: str | None = None,
    title: str | None = None,
    confidence: float | None = None,
    allowlisted: bool | None = None,
) -> FsmResult:
    """Advance pure FSM. Returns new context + chrome actions permitted this step."""
    cfg = cfg or FsmConfig()
    ctx = replace(
        ctx,
        op=op if op is not None else ctx.op,
        title=title if title is not None else ctx.title,
        confidence=confidence if confidence is not None else ctx.confidence,
        allowlisted=allowlisted if allowlisted is not None else ctx.allowlisted,
    )

    # Global abort
    if event == Event.ABORT:
        ctx = _error(ctx, "abort")
        ctx = _stop_from_error(ctx)
        return FsmResult(context=ctx, stop=True)

    state = ctx.state

    # Terminal
    if state == State.STOP:
        return FsmResult(context=ctx, stop=True)

    if state == State.ERROR:
        ctx = _stop_from_error(ctx)
        return FsmResult(context=ctx, stop=True, allowed_actions=())

    # Capture fail is always fail-closed before Anular
    if event == Event.CAPTURE_FAIL:
        ctx = _error(ctx, "capture_required_fail")
        ctx = _stop_from_error(ctx)
        return FsmResult(context=ctx, stop=True)

    if event == Event.POPUP_UNEXPECTED:
        ctx = _error(ctx, "unexpected_popup")
        ctx = _stop_from_error(ctx)
        return FsmResult(context=ctx, stop=True)

    if event == Event.CONFIDENCE_LOW or (
        confidence is not None and confidence < cfg.confidence_floor
    ):
        if event == Event.CONFIDENCE_LOW or (
            state
            in {
                State.VERIFY_SCREEN,
                State.BUSCAR_FILA,
                State.VERIFICAR_COLOR,
                State.VALIDAR_ALLOWLIST,
                State.CLICK_ANULAR,
            }
        ):
            ctx = _error(ctx, "confidence_below_floor")
            ctx = _stop_from_error(ctx)
            return FsmResult(context=ctx, stop=True)

    # --- state machine ---
    if state == State.INICIO:
        if event == Event.START:
            ctx = replace(ctx, state=State.VERIFY_SCREEN)
            ctx.push("INICIO->VERIFY_SCREEN")
            return FsmResult(context=ctx, allowed_actions=())
        return FsmResult(context=ctx)

    if state == State.VERIFY_SCREEN:
        if event == Event.TITLE_OK:
            ctx = replace(ctx, state=State.BUSCAR_FILA, reason=None)
            ctx.push("VERIFY_SCREEN->BUSCAR_FILA")
            return FsmResult(context=ctx, allowed_actions=())
        if event == Event.TITLE_BAD:
            ctx = _error(ctx, "title_mismatch")
            ctx = _stop_from_error(ctx)
            return FsmResult(context=ctx, stop=True)
        return FsmResult(context=ctx)

    if state == State.BUSCAR_FILA:
        if event == Event.ROW_READY:
            # open detail chrome
            return FsmResult(
                context=ctx,
                allowed_actions=("select", "dblclick"),
            )
        if event == Event.DETAIL_OK:
            ctx = replace(ctx, state=State.VERIFICAR_COLOR)
            ctx.push("BUSCAR_FILA->VERIFICAR_COLOR")
            return FsmResult(context=ctx, allowed_actions=())
        if event == Event.DETAIL_FAIL:
            # skip row without Anular; go log/siguiente path
            ctx = replace(
                ctx,
                state=State.LOG,
                status="skip",
                reason="no_detail",
                anular_armed=False,
            )
            ctx.push("BUSCAR_FILA->LOG:no_detail")
            return FsmResult(context=ctx, allowed_actions=("go_to_list",))
        return FsmResult(context=ctx)

    if state == State.VERIFICAR_COLOR:
        if event == Event.COLOR_SKIP:
            ctx = replace(
                ctx,
                state=State.LOG,
                status="skip",
                reason="red_skip",
                anular_armed=False,
            )
            ctx.push("VERIFICAR_COLOR->LOG:red_skip")
            return FsmResult(context=ctx, allowed_actions=("go_to_list",))
        if event == Event.COLOR_OK:
            ctx = replace(ctx, state=State.VALIDAR_ALLOWLIST)
            ctx.push("VERIFICAR_COLOR->VALIDAR_ALLOWLIST")
            return FsmResult(context=ctx, allowed_actions=())
        return FsmResult(context=ctx)

    if state == State.VALIDAR_ALLOWLIST:
        if event == Event.ALLOWLIST_FAIL or allowlisted is False:
            ctx = _error(ctx, "off_allowlist")
            ctx = _stop_from_error(ctx)
            # chrome may return to list but never Anular
            return FsmResult(context=ctx, stop=True, allowed_actions=("go_to_list",))
        if event == Event.ALLOWLIST_OK or allowlisted is True:
            ctx = replace(
                ctx,
                state=State.CLICK_ANULAR,
                allowlisted=True,
                anular_armed=True,
                status="ok",
            )
            ctx.push("VALIDAR_ALLOWLIST->CLICK_ANULAR")
            return FsmResult(context=ctx, allowed_actions=("anular",))
        return FsmResult(context=ctx)

    if state == State.CLICK_ANULAR:
        if event == Event.ALLOWLIST_FAIL:
            ctx = _error(ctx, "off_allowlist")
            ctx = _stop_from_error(ctx)
            return FsmResult(context=ctx, stop=True)
        if event == Event.ANULAR_DONE:
            ctx = replace(ctx, state=State.CONFIRMAR, anular_armed=False)
            ctx.push("CLICK_ANULAR->CONFIRMAR")
            return FsmResult(context=ctx, allowed_actions=("enter",))
        # still armed — only anular allowed
        return FsmResult(
            context=ctx,
            allowed_actions=("anular",) if can_anular(ctx) else (),
        )

    if state == State.CONFIRMAR:
        if event == Event.CONFIRM_DONE:
            ctx = replace(ctx, state=State.LOG, status=ctx.status or "ok")
            ctx.push("CONFIRMAR->LOG")
            return FsmResult(context=ctx, allowed_actions=("go_to_list",))
        return FsmResult(context=ctx, allowed_actions=("enter",))

    if state == State.LOG:
        if event == Event.LOG_DONE:
            ctx = replace(ctx, state=State.SIGUIENTE)
            ctx.push("LOG->SIGUIENTE")
            return FsmResult(context=ctx, allowed_actions=())
        return FsmResult(context=ctx)

    if state == State.SIGUIENTE:
        if event == Event.BATCH_EXHAUSTED or (
            event == Event.NEXT_ROW and (ctx.batch_index + 1) >= cfg.batch_size
        ):
            ctx = replace(
                ctx,
                state=State.RE_ANCHOR_PAUSE,
                batch_index=ctx.batch_index + 1,
                voids_in_batch=ctx.voids_in_batch
                + (1 if ctx.status == "ok" else 0),
                anular_armed=False,
                op=None,
                allowlisted=False,
            )
            ctx.push("SIGUIENTE->RE_ANCHOR_PAUSE")
            return FsmResult(context=ctx, pause_reanchor=True, allowed_actions=())
        if event == Event.NEXT_ROW:
            ctx = replace(
                ctx,
                state=State.BUSCAR_FILA,
                batch_index=ctx.batch_index + 1,
                voids_in_batch=ctx.voids_in_batch
                + (1 if ctx.status == "ok" else 0),
                anular_armed=False,
                op=None,
                allowlisted=False,
                reason=None,
                status=None,
            )
            ctx.push("SIGUIENTE->BUSCAR_FILA")
            return FsmResult(context=ctx, allowed_actions=())
        return FsmResult(context=ctx)

    if state == State.RE_ANCHOR_PAUSE:
        if event == Event.RE_ANCHOR_DONE:
            ctx = replace(
                ctx,
                state=State.BUSCAR_FILA,
                batch_index=0,
                voids_in_batch=0,
                anular_armed=False,
            )
            ctx.push("RE_ANCHOR_PAUSE->BUSCAR_FILA")
            return FsmResult(context=ctx, allowed_actions=())
        return FsmResult(context=ctx, pause_reanchor=True)

    return FsmResult(context=ctx)


def happy_path_events() -> list[Event]:
    """Documented happy-path event sequence for one void (tests)."""
    return [
        Event.START,
        Event.TITLE_OK,
        Event.ROW_READY,
        Event.DETAIL_OK,
        Event.COLOR_OK,
        Event.ALLOWLIST_OK,
        Event.ANULAR_DONE,
        Event.CONFIRM_DONE,
        Event.LOG_DONE,
        Event.NEXT_ROW,
    ]
