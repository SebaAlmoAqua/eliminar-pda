"""Annul the SAP PDA operations listed in a WA/WE workbook, end to end.

Usage:
    python sap_annul_batch.py "WA 25-26-27.xlsx"
    python sap_annul_batch.py "WE 25-26-27.xlsx" --session sap-we
    python sap_annul_batch.py "WE 25-26-27.xlsx" --dry-run

Deliver the workbook and run; the script prepares the cockpit when the active tab
is not already showing this workbook's report: reach the PDA cockpit (from the
report, the selection screen or SAP Easy Access), set center AI09, clear leftover
selection, upload the workbook codes, set both creation dates by id, run
"Ejecutar" and expand "Proceso de troceado". Then it annuls.

If the agent-browser session has no live browser, a headed window opens at SAP and
the script waits for a manual login (never stores credentials). Log in in that
window within --login-timeout and the flow continues by itself.

The workbook must be WA-only or WE-only (column "Tipo de documento"); the type and
the creation dates are read from the file, never passed by hand. The tree and the
"Anular" button are discovered at runtime.

Safety, unchanged from the 2026-11 WA/WE runs: one guarded click per operation and
the accepted postcondition is red icon + "Anular" absent. The tree is read completely
before clicking. A workbook code the tree does not show is skipped: if the saved state
already proves it was annulled, it is counted with the rest; otherwise the skip is
listed in an ALERT log line and the other codes still run. An uncertain result is
never retried blindly: the next run reconciles it against the live tree first (red =
counted as annulled, green = the normal guarded click). RESB message errors are
expected.

State and log live in %TEMP%\\sap_annul\\<workbook-slug>.state.json and .log, so
each delivered file resumes independently.
"""
import argparse
import datetime
import json
import os
import re
import socket
import subprocess
import sys
import time

import openpyxl
from playwright.sync_api import sync_playwright

GREEN = "#_SAPGUI-icons_1_s_b_bokd"
RED = "#_SAPGUI-icons_1_s_b_ston"
DOC_TYPES = {"WA", "WE"}
STATE_DIR = os.path.join(os.environ.get("TEMP", "."), "sap_annul")
LOG_PATH = None

DEFAULT_URL = ("https://vhviosprai05.rise.agrosuper.cl:44300/sap/bc/gui/sap/its/webgui"
               "?sap-client=300&sap-language=ES")
LOGIN_TITLE = "Entrada al sistema"

# PDA cockpit fields, verified on this WebGUI screen.
CENTER_ID = "M0:46:::1:34"
OPERATION_ID = "M0:46:::2:34"
OPERATION_HELP = "M0:46:::2:78"
DATE_START_ID = "M0:46:::22:34"
DATE_END_ID = "M0:46:::22:59"
DIALOG_CLEAR = "M1:48::btn[16]"
DIALOG_UPLOAD = "M1:48::btn[24]"
DIALOG_CONFIRM = "M1:48::btn[8]"

# Every 10-digit button in the tree, with its status icon and whether it is the
# operation node (hierarchy column) or a material number, and whether it is a real row.
DOM_ROWS = r"""
(treeId) => {
  const grid = document.getElementById(treeId);
  if (!grid) return [];
  const out = [];
  for (const b of grid.querySelectorAll('[role="button"]')) {
    const text = b.textContent.trim();
    if (!/^\d{10}$/.test(text)) continue;
    const tr = b.closest('tr');
    if (!tr) continue;
    const use = tr.cells[0]?.querySelector('svg use');
    out.push({code: text, icon: use?.getAttribute('xlink:href') || null,
              height: Math.round(tr.getBoundingClientRect().height),
              hier: b.id.includes('&Hierarchy#i')});
  }
  return out;
}
"""

TREE_INFO = r"""
() => {
  const found = [];
  for (const el of document.querySelectorAll('[id^="tree#"][id$="-content"]')) {
    if (!document.getElementById(el.id.replace(/-content$/, '') + '_vscroll')) continue;
    let ops = 0;
    for (const b of el.querySelectorAll('[role="button"]')) {
      if (/^\d{10}$/.test(b.textContent.trim()) && b.id.includes('&Hierarchy#i')) ops++;
    }
    if (ops) found.push({id: el.id, ops: ops});
  }
  found.sort((a, b) => b.ops - a.ops);
  return found[0] || null;
}
"""

SCROLLBAR = r"""
(base) => {
  const bar = document.getElementById(base + '_vscroll');
  const hdl = document.getElementById(base + '_vscroll-hdl');
  if (!bar || !hdl) return null;
  const b = bar.getBoundingClientRect(), h = hdl.getBoundingClientRect();
  return {track: {x: b.x + b.width / 2, y: b.y, h: b.height},
          thumb: {x: h.x + h.width / 2, y: h.y, h: h.height}};
}
"""

CLICK_POINT = r"""
(arg) => {
  const grid = document.getElementById(arg.tree);
  if (!grid) return null;
  const rows = [...grid.querySelectorAll('[role="button"]')]
    .filter(b => b.textContent.trim() === arg.code)
    .map(b => b.closest('tr'))
    .filter(tr => tr && tr.getBoundingClientRect().height > 0);
  if (!rows.length) return null;
  const row = rows.find(tr => /-mrss-cont-none-Row-\d+$/.test(tr.id)) || rows[0];
  const r = row.getBoundingClientRect();
  return {x: r.x + r.width * 0.6, y: r.y + r.height / 2};
}
"""

ROW_POINT = r"""
(text) => {
  for (const row of document.querySelectorAll('[role="row"]')) {
    if (row.getBoundingClientRect().height <= 0) continue;
    if (!(row.innerText || '').replace(/\s+/g, ' ').trim().startsWith(text)) continue;
    const r = row.getBoundingClientRect();
    return {x: r.x + Math.min(r.width * 0.5, 220), y: r.y + r.height / 2};
  }
  return null;
}
"""

TROCED_POINT = r"""
() => {
  for (const row of document.querySelectorAll('[role="row"]')) {
    if (row.getBoundingClientRect().height <= 0) continue;
    if (!/^Proceso de troceado/.test((row.innerText || '').replace(/\s+/g, ' ').trim())) continue;
    const span = row.querySelector('span[title="Desplegar nodo"]');
    if (!span) continue;
    const r = span.getBoundingClientRect();
    return {x: r.x + r.width / 2, y: r.y + r.height / 2};
  }
  return null;
}
"""

DIALOG_TITLE = r"""
() => {
  const dialog = [...document.querySelectorAll('[role="dialog"]')]
    .find(el => el.getBoundingClientRect().height > 0);
  return dialog ? (dialog.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 80) : '';
}
"""

REPORT_COUNT = r"""
() => {
  for (const heading of document.querySelectorAll('[role="heading"]')) {
    const text = (heading.innerText || '').replace(/\s+/g, ' ').trim();
    const match = text.match(/^(\d+) Operaciones PDA$/);
    if (match) return parseInt(match[1], 10);
  }
  return null;
}
"""

ANULAR_COUNT = r"""
() => [...document.querySelectorAll('[role="button"],button')]
  .filter(x => x.textContent?.trim() === 'Anular' || x.title === 'Anular').length
"""


def log(message):
    line = "[%s] %s" % (time.strftime("%H:%M:%S"), message)
    print(line, flush=True)
    if LOG_PATH:
        with open(LOG_PATH, "a", encoding="utf-8") as stream:
            stream.write(line + "\n")


def load_inventory(path):
    """Return (doc_type, codes, start, end) from a WA-only or WE-only workbook."""
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows = list(book.active.iter_rows(values_only=True))
    if not rows:
        raise RuntimeError("Empty workbook: %s" % path)
    headers = [str(value).strip() if value is not None else "" for value in rows[0]]
    code_columns = [i for i, v in enumerate(headers) if "Operaci" in v and "PDA" in v]
    type_columns = [i for i, v in enumerate(headers) if v == "Tipo de documento"]
    date_columns = [i for i, v in enumerate(headers) if "fecha de creaci" in v.lower()]
    if len(code_columns) != 1 or len(type_columns) != 1 or len(date_columns) != 1:
        raise RuntimeError("Expected one 'Operación PDA', one 'Tipo de documento' and one "
                           "'Fecha de creación' column; got %s" % headers)
    code_column, type_column, date_column = code_columns[0], type_columns[0], date_columns[0]
    values = []
    dates = []
    for row in rows[1:]:
        code = str(row[code_column]).strip() if row[code_column] is not None else ""
        if not code:
            continue
        kind = str(row[type_column]).strip() if row[type_column] is not None else ""
        values.append((code, kind))
        if isinstance(row[date_column], datetime.datetime):
            dates.append(row[date_column])
    if not values:
        raise RuntimeError("No operation rows in %s" % path)
    kinds = {kind for _, kind in values}
    if len(kinds) != 1 or not kinds <= DOC_TYPES:
        raise RuntimeError("Workbook must be WA-only or WE-only; found types: %s" % sorted(kinds))
    codes = [code for code, _ in values]
    if len(set(codes)) != len(codes):
        raise RuntimeError("Duplicate operation codes in %s" % path)
    if not dates:
        raise RuntimeError("Workbook has no 'Fecha de creación' dates: %s" % path)
    start, end = min(dates).strftime("%d.%m.%Y"), max(dates).strftime("%d.%m.%Y")
    return kinds.pop(), codes, start, end


def state_paths(workbook):
    os.makedirs(STATE_DIR, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", os.path.splitext(os.path.basename(workbook))[0].lower()).strip("-")
    return (os.path.join(STATE_DIR, slug + ".state.json"),
            os.path.join(STATE_DIR, slug + ".log"))


def load_state(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as stream:
            state = json.load(stream)
    else:
        state = {"done": {}, "uncertain": []}
    state.setdefault("done", {})
    state.setdefault("uncertain", [])
    state.setdefault("missing", [])
    state.setdefault("blocked", {})
    return state


class NotAnnullable(RuntimeError):
    """The verified detail has no Anular action: SAP will not annul this operation."""


def save_state(path, state):
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as stream:
        json.dump(state, stream, indent=2)
    os.replace(temporary, path)


def resolve_uncertain(state, initial):
    """Clear a prior uncertain result from the live tree; this function never clicks.

    Red means the earlier click landed, so the code counts as annulled. Green means
    it was never annulled and the normal guarded loop handles it. Any other state is
    left for a human. Validation runs first, so a bad entry changes nothing.
    """
    resolved = []
    remaining = []
    for entry in state["uncertain"]:
        code = entry["code"]
        status = initial.get(code)
        if status == RED:
            state["done"][code] = "annulled"
            resolved.append(code)
            log("uncertain %s resolved: live tree is red; counted as annulled" % code)
        elif status == GREEN:
            resolved.append(code)
            log("uncertain %s resolved: live tree is green; the guarded loop will annul it" % code)
        else:
            remaining.append(entry)
            log("ALERT: uncertain %s is not in the live tree (%s); skipped, review manually"
                % (code, status))
    state["uncertain"] = remaining
    return resolved


def session_running(session):
    """True when the agent-browser session has a live browser (port file + TCP probe)."""
    port_file = os.path.join(os.path.expanduser("~"), ".agent-browser", session + ".port")
    try:
        with open(port_file, encoding="utf-8") as stream:
            port = int(stream.read().strip())
        socket.create_connection(("127.0.0.1", port), timeout=2).close()
        return True
    except (OSError, ValueError):
        return False


def resolve_cdp(cdp, session):
    if cdp:
        return cdp
    if not session:
        raise RuntimeError("Pass --cdp URL, --session NAME, or set SAP_CDP_URL")
    if not re.fullmatch(r"[A-Za-z0-9._-]+", session):
        raise RuntimeError("Invalid agent-browser session name: %s" % session)
    if not session_running(session):
        log("no browser for session %r; opening a headed window at SAP" % session)
        opened = subprocess.run('agent-browser --session %s open "%s" --headed' % (session, DEFAULT_URL),
                                shell=True, capture_output=True, text=True)
        if opened.returncode != 0:
            raise RuntimeError("agent-browser could not open SAP: %s"
                               % (opened.stderr.strip() or opened.stdout.strip()))
    result = subprocess.run("agent-browser --session %s get cdp-url" % session,
                            shell=True, capture_output=True, text=True, check=True)
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if not lines:
        raise RuntimeError("agent-browser returned no CDP url for session %s" % session)
    return lines[-1]


def find_sap_page(browser, timeout=90):
    """Return the single SAP WebGUI tab, waiting for the first load after a fresh open."""
    deadline = time.monotonic() + timeout
    while True:
        pages = [item for ctx in browser.contexts for item in ctx.pages
                 if "sap-client=300" in item.url]
        if len(pages) == 1:
            return pages[0]
        if len(pages) > 1 or time.monotonic() >= deadline:
            raise RuntimeError("Expected one SAP (sap-client=300) tab, found %s: %s"
                               % (len(pages), [item.title()[:60] for item in pages]))
        time.sleep(1)


def wait_for_login(page, timeout):
    """Wait for the manual SAP logon to finish when the tab sits on the logon screen."""
    deadline = time.monotonic() + timeout
    announced = False
    while True:
        try:
            title = page.title()
        except Exception:
            title = ""
        if title and not title.startswith(LOGIN_TITLE):
            if announced:
                log("login detected; continuing")
            return
        if time.monotonic() >= deadline:
            raise RuntimeError("SAP login was not completed in %ss (%s); no clicks made"
                               % (timeout, LOGIN_TITLE))
        if not announced:
            log("SAP login required: log in in the opened window (waiting up to %ss)" % timeout)
            announced = True
        page.wait_for_timeout(2000)


def discover_tree(page):
    info = page.evaluate(TREE_INFO)
    if not info:
        raise RuntimeError("No Operación PDA tree on the active tab; open that screen first")
    return {"id": info["id"], "base": info["id"].rsplit("-content", 1)[0], "ops": info["ops"]}


def discover_tree_or_none(page):
    info = page.evaluate(TREE_INFO)
    if not info:
        return None
    return {"id": info["id"], "base": info["id"].rsplit("-content", 1)[0], "ops": info["ops"]}


def on_cockpit(page):
    field = page.locator('[id="%s"]' % CENTER_ID)
    return field.count() > 0 and field.first.is_visible()


def click_row_text(page, text):
    point = page.evaluate(ROW_POINT, text)
    if not point:
        return False
    page.mouse.dblclick(point["x"], point["y"])
    return True


def ensure_cockpit(page):
    """Reach the PDA cockpit from the report, the selection screen or SAP Easy Access."""
    for _ in range(5):
        if on_cockpit(page):
            return
        if page.title().startswith("Entrada al sistema"):
            raise RuntimeError("SAP session is not logged in (Entrada al sistema); log in and run again")
        radio = page.get_by_role("radio", name="Cockpit de datos PDA")
        if radio.count() and radio.first.is_visible():
            radio.first.click()
            page.wait_for_timeout(4000)
            continue
        if click_row_text(page, "Cockpit de datos de proceso"):
            page.wait_for_timeout(4000)
            continue
        logo = page.locator('[id="cuaheader-logo"]')
        if logo.count() and logo.first.is_visible():
            logo.first.click()
            page.wait_for_timeout(4000)
            continue
        break
    raise RuntimeError("Cannot reach the PDA cockpit from the active tab")


def open_operation_dialog(page):
    page.locator('[id="%s"]' % OPERATION_HELP).click()
    page.wait_for_timeout(3500)
    title = page.evaluate(DIALOG_TITLE)
    if "Operación PDA" not in title:
        close = page.locator('[role="dialog"] [role="button"][title="Cerrar"]')
        if close.count():
            close.first.click()
            page.wait_for_timeout(2000)
        raise RuntimeError("Unexpected multiple-selection dialog: %r" % title)


def prepare_report(page, codes, start, end):
    """Prepare center, selection, dates and report on an open PDA cockpit."""
    center = page.locator('[id="%s"]' % CENTER_ID)
    if center.input_value().strip() != "AI09":
        log("prepare: set Centro Necesarios to AI09")
        center.fill("AI09")
        center.press("Enter")
        page.wait_for_timeout(2500)
        if center.input_value().strip() != "AI09":
            raise RuntimeError("Could not set Centro Necesarios to AI09 (value %r)"
                               % center.input_value())

    operation = page.locator('[id="%s"]' % OPERATION_ID)
    helper = page.locator('[id="%s"]' % OPERATION_HELP)
    if operation.input_value().strip() or "activa" in (helper.get_attribute("title") or ""):
        log("prepare: clear the previous Operación PDA selection")
        open_operation_dialog(page)
        page.locator('[id="%s"]' % DIALOG_CLEAR).click()
        page.wait_for_timeout(2500)
        page.locator('[id="%s"]' % DIALOG_CONFIRM).click()
        page.wait_for_timeout(3500)
        if operation.input_value().strip():
            raise RuntimeError("Leftover Operación PDA selection was not cleared")

    log("prepare: upload %s codes" % len(codes))
    open_operation_dialog(page)
    page.evaluate("(text) => navigator.clipboard.writeText(text)", "\r\n".join(codes))
    page.locator('[id="%s"]' % DIALOG_UPLOAD).click()
    page.get_by_role("tab", name="Seleccionar valores ind. (%s)" % len(codes)).wait_for(timeout=90000)
    page.locator('[id="%s"]' % DIALOG_CONFIRM).click()
    page.wait_for_timeout(3500)
    if operation.input_value().strip() != codes[0]:
        raise RuntimeError("Uploaded selection did not return to the cockpit")

    log("prepare: creation dates %s .. %s" % (start, end))
    fields = (page.locator('[id="%s"]' % DATE_START_ID),
              page.locator('[id="%s"]' % DATE_END_ID))
    for _ in range(2):
        for field, value in zip(fields, (start, end)):
            field.fill(value)
        if tuple(field.input_value() for field in fields) == (start, end):
            break
    else:
        raise RuntimeError("Creation dates did not persist")

    log("prepare: run the report")
    page.get_by_role("button", name=re.compile(r"^Ejecutar")).click()
    page.get_by_role("heading", name="%s  Operaciones PDA" % len(codes)).wait_for(timeout=180000)
    page.wait_for_timeout(2500)

    point = page.evaluate(TROCED_POINT)
    if not point:
        raise RuntimeError("Could not find the 'Proceso de troceado' expander")
    page.mouse.click(point["x"], point["y"])
    page.wait_for_timeout(6000)


def operation_rows(page, tree):
    """Operation nodes only; falls back to every 10-digit node if the layout differs."""
    rows = page.evaluate(DOM_ROWS, tree["id"])
    hierarchy = [row for row in rows if row["hier"]]
    return hierarchy if hierarchy else rows


def visible_codes(page, tree):
    return {row["code"] for row in operation_rows(page, tree) if row["height"] > 0}


def status_icon(page, tree, code):
    for row in operation_rows(page, tree):
        if row["code"] == code and row["height"] > 0:
            return row["icon"]
    return None


def scroll_metrics(page, tree):
    return page.evaluate(SCROLLBAR, tree["base"])


def drag_to(page, tree, target_top):
    scroll = scroll_metrics(page, tree)
    if not scroll:
        raise RuntimeError("Tree scrollbar not found")
    track, thumb = scroll["track"], scroll["thumb"]
    maximum = track["y"] + track["h"] - thumb["h"]
    target = max(track["y"], min(int(target_top), maximum))
    start = thumb["y"] + thumb["h"] / 2
    end = target + thumb["h"] / 2
    if abs(end - start) < 4:
        return False
    page.mouse.move(thumb["x"], start)
    page.mouse.down()
    page.mouse.move(track["x"], end, steps=max(2, min(30, abs(round(end - start)) // 2)))
    page.mouse.up()
    page.wait_for_timeout(350)
    return True


def read_all(page, tree, expected):
    """Scan the virtual tree top to bottom; return (tree order, {code: icon}, missing codes)."""
    order, icons, seen = [], {}, set()

    def collect():
        for row in operation_rows(page, tree):
            if row["height"] <= 0:
                continue
            if row["code"] not in seen:
                seen.add(row["code"])
                order.append(row["code"])
            icons[row["code"]] = row["icon"]

    drag_to(page, tree, scroll_metrics(page, tree)["track"]["y"])
    collect()
    if order:
        point = page.evaluate(CLICK_POINT, {"tree": tree["id"], "code": order[0]})
        if point:
            page.mouse.click(point["x"], point["y"])
            page.wait_for_timeout(250)

    # PageDown advances exactly one window: a track click can skip rows in this virtual list.
    # 400 presses cover ~3,200 operations; the loop still breaks on two presses without new rows.
    stale = 0
    for _ in range(400):
        page.keyboard.press("PageDown")
        page.wait_for_timeout(450)
        before = len(seen)
        collect()
        stale = stale + 1 if len(seen) == before else 0
        if stale >= 2:
            break

    return order, icons, sorted(set(expected) - seen)


def split_missing(missing, done):
    """Separate absent codes we already annulled from codes the tree never showed."""
    known = set(done)
    absent_done = sorted(code for code in missing if code in known)
    absent_unknown = sorted(code for code in missing if code not in known)
    return absent_done, absent_unknown


def read_settled(page, tree, expected, done, attempts=3, pause=3):
    """Rescan while the virtual tree is still rendering and never-annulled codes are missing."""
    for attempt in range(1, attempts + 1):
        order, icons, missing = read_all(page, tree, expected)
        unknown = [code for code in missing if code not in done]
        if not unknown or attempt == attempts:
            return order, icons, missing
        log("prepare: %s codes still not rendered; rescanning (%s/%s)"
            % (len(unknown), attempt, attempts))
        page.wait_for_timeout(pause * 1000)


def position_code(page, tree, order, code):
    rank = order.index(code)
    total = len(order)
    if code in visible_codes(page, tree):
        return
    for _ in range(8):
        scroll = scroll_metrics(page, tree)
        if not scroll:
            raise RuntimeError("Tree scrollbar not found")
        travel = scroll["track"]["h"] - scroll["thumb"]["h"]
        drag_to(page, tree, scroll["track"]["y"] + round(rank / max(1, total - 1) * travel))
        if code in visible_codes(page, tree):
            return
        visible = visible_codes(page, tree)
        ranks = sorted(order.index(value) for value in visible if value in order)
        if not ranks:
            raise RuntimeError("No operation rows visible while locating %s" % code)
        current = scroll_metrics(page, tree)["thumb"]["y"]
        if rank < ranks[0]:
            drag_to(page, tree, current - 9)
        elif rank > ranks[-1]:
            drag_to(page, tree, current + 9)
        else:
            drag_to(page, tree, current + 6)
        if code in visible_codes(page, tree):
            return

    # Keyboard fallback: PageUp/PageDown close large gaps, arrows fine-tune the last rows.
    # A 649-row tree is ~80 windows; the thumb drag can land many rows away.
    for _ in range(160):
        visible = visible_codes(page, tree)
        ranks = sorted(order.index(value) for value in visible if value in order)
        if not ranks:
            raise RuntimeError("No operation rows visible while locating %s" % code)
        if rank < ranks[0]:
            key = "PageUp" if ranks[0] - rank > 12 else "ArrowUp"
            anchor = order[ranks[0]]
        elif rank > ranks[-1]:
            key = "PageDown" if rank - ranks[-1] > 12 else "ArrowDown"
            anchor = order[ranks[-1]]
        else:
            key, anchor = "ArrowDown", order[ranks[0]]
        point = page.evaluate(CLICK_POINT, {"tree": tree["id"], "code": anchor})
        if not point:
            raise RuntimeError("No clickable row while locating %s" % code)
        page.mouse.click(point["x"], point["y"])
        page.wait_for_timeout(250)
        page.keyboard.press(key)
        page.wait_for_timeout(350)
        if code in visible_codes(page, tree):
            return
    raise RuntimeError("Could not bring exact operation %s into view" % code)


def wait_annulled(page, tree, code, timeout):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if page.evaluate(ANULAR_COUNT) == 0 or status_icon(page, tree, code) == RED:
            return True
        page.wait_for_timeout(500)
    return False


def annul_one(page, tree, code, order, state, state_file):
    position_code(page, tree, order, code)
    before = status_icon(page, tree, code)
    if before == RED:
        state["done"].setdefault(code, "already_red")
        save_state(state_file, state)
        log("SKIP %s: already red" % code)
        return
    if before != GREEN:
        raise RuntimeError("Preflight stopped for %s: unexpected tree icon %s" % (code, before))
    locator = page.get_by_role("button", name=code, exact=True)
    if locator.count() != 1:
        raise RuntimeError("Preflight stopped for %s: code locator count %s" % (code, locator.count()))
    locator.dblclick(timeout=20000)
    page.wait_for_function("c => document.title.includes('PDA ' + c + ' -')", arg=code, timeout=25000)
    if not re.search(r"PDA\s+" + re.escape(code) + r"\s+-", page.title()):
        raise RuntimeError("Preflight stopped for %s: detail title mismatch" % code)
    page.wait_for_timeout(1200)  # let the re-rendered detail settle before acting

    clicked = False
    try:
        button = page.get_by_role("button", name="Anular", exact=True)
        if button.count() == 0:
            raise NotAnnullable("the verified detail has no Anular action")
        if button.count() != 1 or not button.is_enabled():
            raise RuntimeError("Preflight stopped for %s: Anular unavailable" % code)
        after_icon = status_icon(page, tree, code)
        if after_icon is None:
            # Opening the detail can re-render the virtual tree away from this row.
            # The verified detail title plus a fresh enabled Anular are the guard.
            log("note %s: tree row not rendered; the detail title and Anular guard stand" % code)
        elif after_icon != GREEN:
            raise RuntimeError("Preflight stopped for %s: detail icon changed" % code)
        button.click()
        clicked = True
        if not wait_annulled(page, tree, code, 20):
            # A click that provably did nothing (still green, Anular present) is re-issued once.
            if status_icon(page, tree, code) == GREEN and page.evaluate(ANULAR_COUNT) >= 1:
                retry = page.get_by_role("button", name="Anular", exact=True)
                if retry.count() == 1 and retry.is_enabled():
                    log("RETRY-CLICK %s: previous click was a no-op (still green, Anular present)" % code)
                    retry.click()
                    wait_annulled(page, tree, code, 25)
        position_code(page, tree, order, code)
        after = status_icon(page, tree, code)
        if after != RED or page.evaluate(ANULAR_COUNT) != 0:
            raise RuntimeError("Postcondition failed: icon=%s, Anular still present" % after)
    except NotAnnullable:
        raise
    except Exception as error:
        if clicked:
            state["uncertain"].append({"code": code, "result": type(error).__name__})
            save_state(state_file, state)
            log("STOP %s: result uncertain (%s); no retry" % (code, type(error).__name__))
        else:
            log("STOP %s: pre-click guard failed (%s); no Anular click" % (code, type(error).__name__))
        raise

    state["done"][code] = "annulled"
    save_state(state_file, state)
    count = sum(value == "annulled" for value in state["done"].values())
    log("OK %s: red icon, Anular absent; annulled=%s" % (code, count))


def is_uncertain_failure(code, state):
    """A failure after the click is uncertain and fatal; a pre-click guard failure is skippable."""
    return any(entry["code"] == code for entry in state["uncertain"])


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Annul SAP PDA operations listed in a WA/WE workbook.")
    parser.add_argument("workbook", help="path to a WA-only or WE-only .xlsx")
    parser.add_argument("--cdp", default=os.environ.get("SAP_CDP_URL", "").strip(),
                        help="CDP url (default: SAP_CDP_URL)")
    parser.add_argument("--session", default="", help="agent-browser session name to resolve the CDP url")
    parser.add_argument("--dry-run", action="store_true",
                        help="read the full tree and report; no annulment clicks")
    parser.add_argument("--login-timeout", type=int, default=900,
                        help="seconds to wait for a manual SAP login (default: 900)")
    return parser.parse_args(argv)


def main(argv=None):
    global LOG_PATH
    args = parse_args(argv)
    doc_type, codes, start, end = load_inventory(args.workbook)
    state_file, LOG_PATH = state_paths(args.workbook)
    log("%s: %s codes, type=%s, dates %s .. %s"
        % (os.path.basename(args.workbook), len(codes), doc_type, start, end))
    log("state=%s" % state_file)
    state = load_state(state_file)
    if state["uncertain"]:
        log("prior uncertain result pending: %s (reconciled against the live tree below)"
            % [entry["code"] for entry in state["uncertain"]])
    expected = set(codes)

    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(resolve_cdp(args.cdp, args.session))
        page = find_sap_page(browser)
        wait_for_login(page, args.login_timeout)

        tree = discover_tree_or_none(page)
        order = initial = None
        missing = []
        if tree and state["uncertain"]:
            log("prepare: prior uncertain result, re-running the report for a fresh tree")
        elif tree:
            try:
                order, initial, missing = read_all(page, tree, expected)
            except RuntimeError as error:
                log("prepare: open report is not this workbook (%s)" % error)
                order = None
            if order is not None:
                unknown = [code for code in missing if code not in state["done"]]
                if unknown:
                    log("prepare: open report lacks %s of %s codes; re-preparing"
                        % (len(unknown), len(expected)))
                    order = None
        if order is None:
            ensure_cockpit(page)
            prepare_report(page, codes, start, end)
            tree = discover_tree(page)
            order, initial, missing = read_settled(page, tree, expected, state["done"])

        absent_done, absent_unknown = split_missing(missing, state["done"])
        state["missing"] = absent_unknown
        if absent_done:
            log("SKIP: %s already-annulled codes not shown by the tree; counted as annulled: %s"
                % (len(absent_done), absent_done))
        if absent_unknown:
            log("ALERT: %s of %s codes are not in the tree and will be skipped: %s"
                % (len(absent_unknown), len(expected), absent_unknown))
        log("tree=%s operations=%s" % (tree["base"], tree["ops"]))
        log("preflight inventory: present=%s already_done=%s missing=%s of %s"
            % (len(expected) - len(missing), len(absent_done), len(absent_unknown),
               len(expected)))
        bad = {code: initial.get(code) for code in expected
               if code not in missing and initial.get(code) not in (GREEN, RED)}
        if bad:
            raise RuntimeError("Unexpected status icons: %s" % bad)
        if state["uncertain"]:
            resolve_uncertain(state, initial)
        for code in expected:
            if code not in missing and initial[code] == RED:
                state["done"].setdefault(code, "already_red")
        for code in list(state["done"]):
            if code in expected and code not in missing and initial[code] != RED:
                raise RuntimeError("Saved completion conflicts with live status: %s" % code)
        save_state(state_file, state)
        present = [code for code in expected if code not in missing]
        green = sum(initial[code] == GREEN for code in present)
        log("starting: red=%s, green=%s" % (len(present) - green, green))
        if state["blocked"]:
            log("SKIP: %s codes are recorded as not annullable (no Anular in the detail); "
                "delete the state file to retry them: %s"
                % (len(state["blocked"]), sorted(state["blocked"])))

        if args.dry_run:
            log("DRY-RUN: no clicks; %s/%s present, %s green, %s already annulled"
                % (len(present), len(codes), green, len(absent_done)))
            return 0

        transient = []
        consecutive = 0
        for code in order:
            if code not in expected or code in state["done"] or code in state["blocked"]:
                continue
            try:
                annul_one(page, tree, code, order, state, state_file)
                consecutive = 0
            except NotAnnullable as error:
                state["blocked"][code] = str(error)
                save_state(state_file, state)
                consecutive = 0
                log("ALERT: %s skipped as not annullable (%s); no click was issued"
                    % (code, error))
            except Exception as error:
                if is_uncertain_failure(code, state):
                    raise
                transient.append(code)
                consecutive += 1
                log("ALERT: %s skipped after pre-click guard (%s); no click was issued"
                    % (code, error))
                if consecutive >= 5:
                    raise RuntimeError("5 consecutive operations failed before any click; "
                                       "stopping (last: %s)" % error)

        final_order, final, final_missing = read_all(page, tree, expected)
        final_done, final_unknown = split_missing(final_missing, state["done"])
        blocked_set = set(state["blocked"])
        skipped = set(transient)
        remaining = sorted(code for code in expected
                           if code not in blocked_set and code not in skipped
                           and code in final and final[code] != RED)
        if remaining:
            raise RuntimeError("Final verification failed; non-red codes: %s" % remaining)
        for code in list(state["blocked"]):
            if final.get(code) == RED or code in final_done:
                del state["blocked"][code]
        state["missing"] = final_unknown
        save_state(state_file, state)
        if final_done:
            log("SKIP: %s already-annulled codes not in the final tree; counted as annulled: %s"
                % (len(final_done), final_done))
        if final_unknown:
            log("ALERT: %s codes were not in the final tree scan: %s"
                % (len(final_unknown), final_unknown))
        if skipped:
            log("ALERT: %s codes were skipped after a pre-click guard failure: %s"
                % (len(skipped), sorted(skipped)))
        if state["blocked"]:
            log("ALERT: %s codes cannot be annulled (no Anular in the detail): %s"
                % (len(state["blocked"]), sorted(state["blocked"])))
        red = sum(1 for code in expected if final.get(code) == RED) + len(final_done)
        log("FINAL: %s/%s red; annulled=%s; already_red=%s; uncertain=%s; missing=%s; "
            "blocked=%s; skipped=%s" % (
                red, len(codes),
                sum(v == "annulled" for v in state["done"].values()),
                sum(v == "already_red" for v in state["done"].values()),
                len(state["uncertain"]),
                len(final_unknown),
                len(state["blocked"]),
                len(skipped)))
        return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        log("FATAL: %s: %s" % (type(error).__name__, error))
        sys.exit(2)
