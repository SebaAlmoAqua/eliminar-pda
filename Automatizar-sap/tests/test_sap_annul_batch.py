"""Focused checks for the uncertain-result reconciliation in the PDA runner."""
import os
import sys

import pytest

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


def test_load_state_defaults_blocked_for_new_and_old_files(tmp_path):
    path = tmp_path / "state.json"
    assert batch.load_state(str(path))["blocked"] == {}
    path.write_text('{"done": {}, "uncertain": []}', encoding="utf-8")
    assert batch.load_state(str(path))["blocked"] == {}


class FakeLocator:
    def __init__(self, count):
        self._count = count

    def count(self):
        return self._count

    def dblclick(self, timeout=None):
        pass


class DetailWithoutAnular:
    """A verified detail whose page exposes code rows but no Anular action."""

    def __init__(self, code):
        self.code = code

    def get_by_role(self, role, name, exact):
        return FakeLocator(1 if name == self.code else 0)

    def wait_for_function(self, script, arg=None, timeout=None):
        pass

    def wait_for_timeout(self, milliseconds):
        pass

    def title(self):
        return "Softproviding Core - Operación PDA %s - Los campos están bloqu" % self.code


def test_detail_without_anular_is_blocked_not_uncertain(monkeypatch):
    monkeypatch.setattr(batch, "position_code", lambda *args: None)
    monkeypatch.setattr(batch, "status_icon", lambda *args: batch.GREEN)
    state = {"done": {}, "uncertain": [], "blocked": {}}
    with pytest.raises(batch.NotAnnullable):
        batch.annul_one(DetailWithoutAnular(CODE), {}, CODE, [CODE], state, "unused")
    assert state["uncertain"] == []
    assert state["done"] == {}
    assert state["blocked"] == {}
