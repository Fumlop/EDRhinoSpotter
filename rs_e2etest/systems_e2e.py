"""E2E harness: the systems list folded under the RhinoData totals line. Checks and blind spots: systems.md.

Run from the plugin folder:  python rs_e2etest/systems_e2e.py
Writes rs_e2etest/out/<harness>/report.txt. Exit code 1 on a failure, 2 without a live db.
LOCALAPPDATA points at the run folder before rs_core loads; the live db is
copied in with sqlite3's backup API, read only.
"""

import hashlib
import os
import e2eout
import sqlite3
import sys
import traceback

sys.stdout.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
LIVE_DB = os.path.join(os.environ["LOCALAPPDATA"], "RhinoSpotter", "db", "rhinospotter.db")
OUT = e2eout.fresh(__file__)
DATA = os.path.join(OUT, "localappdata")

if not os.path.exists(LIVE_DB):
    sys.exit(2)
live_before = hashlib.sha256(open(LIVE_DB, "rb").read()).hexdigest()
os.makedirs(os.path.join(DATA, "RhinoSpotter", "db"))
src = sqlite3.connect(f"file:{LIVE_DB}?mode=ro", uri=True)
dst = sqlite3.connect(os.path.join(DATA, "RhinoSpotter", "db", "rhinospotter.db"))
src.backup(dst)
src.close()
dst.close()
os.environ["LOCALAPPDATA"] = DATA
sys.path.insert(0, PLUGIN)

import tkinter as tk                                     # noqa: E402

from rs_core import cards, coverage, database            # noqa: E402
from rs_ui import main, scan                             # noqa: E402

assert database.PATH.startswith(DATA), database.PATH

LONG = "Systems E2E Sector With A Name Far Too Long For The Rail AB-C d12-345"
NOWHERE = "Systems E2E Nowhere"       # no bodies cached, no bookmarks
results = []
dumps = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))


def expected(focus=None):
    """[(system, bookmarks)] newest mark first, counted in Python from the scratch db rows; passive
    ones (passive_e2e.py) left out."""
    passive = cards.passive_ids()
    with sqlite3.connect(database.PATH) as conn:
        rows = conn.execute("SELECT id, system, commodity FROM bookmarks "
                            "WHERE system IS NOT NULL").fetchall()
    newest, counts = {}, {}
    for row_id, system, commodity in rows:
        if row_id in passive:
            continue
        newest[system] = max(newest.get(system, 0), row_id)
        hit = not focus or (commodity or "").lower() == focus.lower()
        counts[system] = counts.get(system, 0) + (1 if hit else 0)
    return [(system, counts[system]) for system in sorted(newest, key=newest.get, reverse=True)]


def descend(widget):
    found = []
    for child in widget.winfo_children():
        found.append(child)
        found.extend(descend(child))
    return found


def fold():
    """The 'N bookmarks' label of the totals row, arrow first."""
    return next(w for w in descend(scan._panes["rail"]) if isinstance(w, tk.Label)
                and str(w.cget("text"))[:2] in ("▶ ", "▼ ") and " bookmark" in str(w.cget("text")))


def unfolded():
    return str(fold().cget("text")).startswith("▼")


def rows():
    """[(name label, count label, row frame)] of the systems list, top to bottom."""
    found = []
    for frame in descend(scan._panes["rail"]):
        kids = frame.winfo_children()
        inner = kids[0].winfo_children() if len(kids) == 1 and isinstance(kids[0], tk.Frame) else []
        if len(inner) == 2 and all(isinstance(w, tk.Label) for w in inner):
            count = next(w for w in inner if w.pack_info()["side"] == "right")
            found.append((next(w for w in inner if w is not count), count, frame))
    return found


def body_rows():
    """Row frames of the rail's bodies: row -> inner -> name, medal, distance, count (scan._rail_body)."""
    found = []
    for frame in descend(scan._panes["rail"]):
        kids = frame.winfo_children()
        inner = kids[0].winfo_children() if len(kids) == 1 and isinstance(kids[0], tk.Frame) else []
        labels = [str(w.cget("text")) for w in inner if isinstance(w, tk.Label)]
        if len(inner) == 4 and any(t.endswith(" Ls") or t == "-" for t in labels):
            found.append(frame)
    return found


def listed():
    """[(system, bookmarks)] as drawn; an empty count cell is 0."""
    return [(str(name.cget("text")), int((str(count.cget("text")) or "0 bm").split()[0]))
            for name, count, _ in rows()]


def click(widget):
    widget.event_generate("<Button-1>")
    root.update()


def click_system(system):
    click(next(frame for name, _, frame in rows() if str(name.cget("text")) == system))


def texts():
    return [str(w.cget("text")) for w in descend(scan._window) if isinstance(w, (tk.Label, tk.Button))]


def named(system):
    """Rail labels reading `system`: the heading while folded, its row while unfolded."""
    return [w for w in descend(scan._panes["rail"]) if isinstance(w, tk.Label)
            and str(w.cget("text")) == system]


def dump(title):
    dumps.append(f"--- {title}: {str(fold().cget('text'))!r}")
    dumps.extend(f"  {system}  {n}" for system, n in listed())


def jump(system):
    main.journal_entry("CMDR Test", False, system, None,
                       {"event": "FSDJump", "StarSystem": system}, {})
    root.update()


def reopen(focus=None):
    if scan.is_open():
        scan._window.destroy()
        root.update()
    scan.show(root, main._register, main._sheet, focus, variable=var,
              materials=(main.ALL_MATERIALS,) + ((focus,) if focus else ()))
    root.update()


coverage.clear_old_textures = lambda: None               # plugin folder, not under test
scan.spotmark.read_status = lambda: {}
main.start(PLUGIN)
root = tk.Tk()
root.withdraw()
var = tk.StringVar()

try:
    want = expected()
    assert len(want) >= 2, "live db needs bookmarks in 2+ systems"
    with sqlite3.connect(database.PATH) as conn:
        materials = [row[0] for row in conn.execute(
            "SELECT DISTINCT commodity FROM bookmarks "
            "WHERE system IS NOT NULL AND commodity IS NOT NULL ORDER BY commodity")]
    # home: its body pane is drawn (a fold then rebuilds nothing) and its rail has body rows.
    home = None
    for system, _ in want:
        jump(system)
        reopen()
        if scan._panes.get("body") is not None and body_rows():
            home = system
            break
    assert home, "live db needs a bookmarked system whose rail lists a body"
    away = next(system for system, _ in want if system != home)
    partial = [material for material in materials
               if any(not n and system != home for system, n in expected(material))]
    assert partial, "live db needs a material that a system other than home does not hold"
    # First the materials home itself lacks: its row is then gold where the rule alone would dim it.
    partial.sort(key=lambda material: dict(expected(material))[home] != 0)
    dumps.append(f"home={home} away={away} focus={partial[0]}")

    # 1: folded on open
    check("1 open: folded, the system heading and its bodies listed",
          not unfolded() and rows() == [] and body_rows() and len(named(home)) == 1
          and any("landable" in t for t in texts()),
          f"{fold().cget('text')!r} {len(body_rows())} body rows, {len(named(home))} heading")
    check("1 fold fits the rail", fold().master.winfo_reqwidth() <= scan.RAIL_WIDTH - 26,
          f"{fold().master.winfo_reqwidth()} px of {scan.RAIL_WIDTH - 26}")

    # 2: unfold
    outer = scan._window.winfo_children()[0]
    middle_card = [w for w in outer.winfo_children() if w is not scan._panes.get("rail")]
    draws, real_draw = [], scan._draw
    scan._draw = lambda: (draws.append(1), real_draw())
    click(fold())
    dump("2 unfolded")
    check("2 click unfolds: every system, newest mark first, its bookmarks",
          unfolded() and listed() == want, f"{listed()} vs {want}")
    check("2 the list replaces the system heading and the bodies; the material picker stays",
          body_rows() == [] and not any("landable" in t for t in texts())
          and len(named(home)) == 1 and "MATERIAL FILTER" in texts(),
          f"{len(body_rows())} body rows, {len(named(home))} labels read {home}")
    check("2 only the rail rebuilt: no _draw, middle and card the same widgets",
          not draws and all(w.winfo_exists() for w in middle_card), f"{len(draws)} draws")

    # 3: the shown system's row
    lit = [str(name.cget("text")) for name, _, _ in rows() if str(name.cget("fg")) == scan.GOLD]
    check("3 only the shown system's row is gold", lit == [home], repr(lit))
    click_system(home)
    check("3 its row clicked, not browsing: folded, no _draw",
          not unfolded() and rows() == [] and not draws and scan._state["system"] is None,
          f"{len(draws)} draws")
    scan._draw = real_draw
    click(fold())

    # 4: survives a full redraw
    scan.refresh()
    root.update()
    check("4 unfolded survives scan.refresh()", unfolded() and listed() == want, repr(listed()))

    # 5: control, toggle a no-op (the binding holds the function: rebind by a redraw)
    click(fold())
    real_toggle = scan._toggle_systems
    scan._toggle_systems = lambda: None
    scan._panes.clear()             # from nothing: a redraw keeps a rail that says the same
    scan.refresh()
    root.update()
    click(fold())
    check("5 control: with _toggle_systems a no-op the click unfolds nothing",
          not unfolded() and rows() == [], repr(listed()))
    scan._toggle_systems = real_toggle
    scan._panes.clear()
    scan.refresh()
    root.update()

    # 6: second click folds
    click(fold())
    opened = unfolded()
    click(fold())
    check("6 second click folds it: bodies back",
          opened and not unfolded() and rows() == [] and body_rows())

    # 7: pick another system
    click(fold())
    click_system(away)
    check("7 row of another system: shown, list folded, Back offered",
          scan._state["system"] == away and not unfolded() and rows() == []
          and f"RhinoData - {away}" in scan._window.title()
          and any(t.endswith(f"Back to {home}") for t in texts()),
          f"system={scan._state['system']!r} title={scan._window.title()!r}")

    # 8: pick the shown system
    click(fold())
    lit = [str(name.cget("text")) for name, _, _ in rows() if str(name.cget("fg")) == scan.GOLD]
    click_system(away)
    check("8 row of the shown system: gold, folds only",
          lit == [away] and scan._state["system"] == away and not unfolded(), repr(lit))

    # 9: pick the ship's system
    click(fold())
    click_system(home)
    check("9 row of the ship's system: back to live, no Back button",
          scan._state["system"] is None and not unfolded()
          and f"RhinoData - {home}" in scan._window.title()
          and not any("Back to " in t for t in texts()),
          f"system={scan._state['system']!r} title={scan._window.title()!r}")

    # 10: a search hit folds the list
    def search_hit():
        text = f"{away[:24]:<24} {dict(want)[away]:>2} bm"
        return next(w for w in descend(scan._panes["rail"]) if isinstance(w, tk.Label)
                    and str(w.cget("text")) == text)

    click(fold())
    opened = unfolded()
    search = next(w for w in descend(scan._panes["rail"]) if isinstance(w, tk.Entry))
    search.insert(0, away)
    root.update()
    click(search_hit())
    check("10 search hit with the list unfolded: shown, list folded",
          opened and scan._state["system"] == away and not unfolded() and rows() == [],
          f"system={scan._state['system']!r}")
    click(fold())
    opened = unfolded()
    click(search_hit())
    check("10 search hit on the system already shown: list folded",
          opened and scan._state["system"] == away and not unfolded() and rows() == [],
          f"opened={opened} system={scan._state['system']!r}")
    scan._back_to_live()
    root.update()

    # 11: closed while unfolded
    click(fold())
    opened = unfolded()
    reopen()
    check("11 reopened after a close while unfolded: folded",
          opened and not unfolded() and rows() == [])

    # 15: a system with no body to show: the fold goes through _draw
    jump(NOWHERE)
    reopen()
    none_shown = scan._panes.get("body") is None and body_rows() == []
    draws, scan._draw = [], lambda: (draws.append(1), real_draw())
    click(fold())
    check("15 no body shown: the click unfolds through one _draw",
          none_shown and unfolded() and listed() == want and len(draws) == 1,
          f"none_shown={none_shown} {len(draws)} draws {listed()}")
    click(fold())
    check("15 and folds again", not unfolded() and rows() == [])
    scan._draw = real_draw
    jump(home)

    # 12: material filter
    for focus in partial[:2]:
        reopen(focus)
        click(fold())
        dump(f"12 focus {focus}")
        want_focus = expected(focus)
        dim = sorted(str(name.cget("text")) for name, _, _ in rows()
                     if str(name.cget("fg")) == scan.DIM)
        blank = sorted(str(name.cget("text")) for name, count, _ in rows()
                       if not str(count.cget("text")))
        without = sorted(system for system, n in want_focus if not n and system != home)
        lit = [str(name.cget("text")) for name, _, _ in rows() if str(name.cget("fg")) == scan.GOLD]
        check(f"12 {focus}: only its bookmarks counted, every system listed",
              listed() == want_focus and any(not n for _, n in want_focus),
              f"{listed()} vs {want_focus}")
        check(f"12 {focus}: the systems without it dimmed, no count; the shown one stays gold",
              without and dim == without and set(without) <= set(blank) and lit == [home],
              f"dim={dim} blank={blank} gold={lit}")

    # 13: a name longer than the rail
    with sqlite3.connect(database.PATH) as conn:
        conn.execute("INSERT INTO bookmarks (system, planet_name, commodity, data) "
                     "SELECT ?, planet_name, commodity, data FROM bookmarks LIMIT 1", (LONG,))
    reopen()
    click(fold())
    name, count, frame = rows()[0]
    inner = count.master
    check("13 long name: listed first, its count inside the row",
          str(name.cget("text")) == LONG and str(count.cget("text")) == "1 bm"
          and count.winfo_ismapped()
          and count.winfo_x() + count.winfo_width() <= inner.winfo_width()
          and frame.winfo_width() <= scan.RAIL_WIDTH,
          f"count x={count.winfo_x()} w={count.winfo_width()} of {inner.winfo_width()}, "
          f"row {frame.winfo_width()} of {scan.RAIL_WIDTH}")

    # 14: the last bookmark deleted while unfolded
    opened = unfolded()
    with sqlite3.connect(database.PATH) as conn:
        conn.execute("DELETE FROM bookmarks")
        maps = conn.execute("SELECT count(*) FROM maps").fetchone()[0]
    scan.refresh()
    root.update()
    rail = [w for w in descend(scan._panes["rail"]) if isinstance(w, tk.Label)]
    plain = [w for w in rail if str(w.cget("text")) == "0 bookmarks"]
    arrows = [w for w in rail if str(w.cget("text"))[:2] in ("▶ ", "▼ ")
              and " bookmark" in str(w.cget("text"))]
    for label in plain:
        click(label)
    check("14 every bookmark deleted while unfolded: folded, heading back, no fold to click",
          opened and not scan._state["systems"] and rows() == [] and arrows == []
          and any("landable" in t for t in texts()) and len(plain) == (1 if maps else 0),
          f"systems={scan._state['systems']} arrows={len(arrows)} plain={len(plain)} maps={maps}")
except Exception:
    check("harness ran without an exception", False, traceback.format_exc())
finally:
    root.destroy()

check("0 live db unchanged", hashlib.sha256(open(LIVE_DB, "rb").read()).hexdigest() == live_before)

lines = [f"{'PASS' if ok else 'FAIL'} {name}" + (f"  [{detail}]" if detail else "")
         for name, ok, detail in results]
lines += [""] + dumps
passed = sum(ok for _, ok, _ in results)
lines.append(f"{passed}/{len(results)} passed  ->  {OUT}")
open(os.path.join(OUT, "report.txt"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
print("\n".join(lines))
sys.exit(0 if passed == len(results) else 1)
