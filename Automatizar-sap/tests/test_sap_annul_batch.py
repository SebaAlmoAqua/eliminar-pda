"""Focused checks for the uncertain-result reconciliation in the PDA runner."""
import os
import sys

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "eliminacion-sap")
sys.path.insert(0, APP)

import sap_annul_batch as batch  # noqa: E402

CODE = "2890660126"


def pending(result="RuntimeError"):
    return {"done": {}, "uncertain": [{"code": CODE, "result": result}]}


def test_red_live_row_counts_as_annulled():
    state = pending()
    assert batch.resolve_uncertain(state, {CODE: batch.RED}) == [CODE]
    assert state["done"] == {CODE: "annulled"}
    assert state["uncertain"] == []


def test_green_live_row_is_left_to_the_guarded_loop():
    state = pending()
    assert batch.resolve_uncertain(state, {CODE: batch.GREEN}) == [CODE]
    assert state["done"] == {}
    assert state["uncertain"] == []


def test_absent_code_is_kept_for_review_without_blocking():
    state = pending()
    assert batch.resolve_uncertain(state, {}) == []
    assert state["done"] == {}
    assert state["uncertain"] == [{"code": CODE, "result": "RuntimeError"}]


def test_unexpected_icon_is_kept_for_review():
    state = pending()
    assert batch.resolve_uncertain(state, {CODE: "#_SAPGUI-icons_1_s_b_other"}) == []
    assert state["done"] == {}
    assert len(state["uncertain"]) == 1


def test_each_entry_resolves_on_its_own():
    state = pending()
    state["uncertain"].append({"code": "2890660199", "result": "RuntimeError"})
    resolved = batch.resolve_uncertain(state, {CODE: batch.RED})
    assert resolved == [CODE]
    assert state["done"] == {CODE: "annulled"}
    assert [entry["code"] for entry in state["uncertain"]] == ["2890660199"]


def test_absent_code_already_annulled_is_counted_not_alerted():
    absent_done, absent_unknown = batch.split_missing([CODE, "2890660199"],
                                                      {CODE: "annulled"})
    assert absent_done == [CODE]
    assert absent_unknown == ["2890660199"]


def test_absent_codes_with_empty_state_are_all_unknown():
    assert batch.split_missing([CODE], {}) == ([], [CODE])


class FakePage:
    def __init__(self):
        self.waits = 0

    def wait_for_timeout(self, milliseconds):
        self.waits += 1


def test_read_settled_rescans_until_unknown_missing_is_gone(monkeypatch):
    calls = []

    def fake_read_all(page, tree, expected):
        calls.append(1)
        if len(calls) < 3:
            return [], {}, [CODE]
        return [CODE], {CODE: batch.GREEN}, []

    monkeypatch.setattr(batch, "read_all", fake_read_all)
    page = FakePage()
    assert batch.read_settled(page, {}, {CODE}, {}) == ([CODE], {CODE: batch.GREEN}, [])
    assert len(calls) == 3
    assert page.waits == 2


def test_read_settled_accepts_absent_already_annulled_without_rescanning(monkeypatch):
    calls = []

    def fake_read_all(page, tree, expected):
        calls.append(1)
        return [], {}, [CODE]

    monkeypatch.setattr(batch, "read_all", fake_read_all)
    assert batch.read_settled(FakePage(), {}, {CODE}, {CODE: "annulled"}) == ([], {}, [CODE])
    assert len(calls) == 1


def test_uncertain_failure_is_fatal_but_pre_click_failure_is_skippable():
    state = {"done": {}, "uncertain": []}
    assert batch.is_uncertain_failure(CODE, state) is False
    state["uncertain"].append({"code": CODE, "result": "RuntimeError"})
    assert batch.is_uncertain_failure(CODE, state) is True
    assert batch.is_uncertain_failure("2890660199", state) is False
