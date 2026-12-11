"""On-demand readability check: RhinoData and the minimap grabbed at EDMC UI scale 100/150/200 %.

Run from the plugin folder, screen clear, hands off ~1 min:
    python rs_uicheck/run.py
Writes rs_uicheck/out/<timestamp>/: one PNG per screen with problems boxed red, index.html
(contact sheet), report.txt. Exit code 0 always: a report, not a test.

Per text item (Tk Label/Button, minimap canvas text):
  cut       needed size, or single-line text measured in its font, over shown size by > 2 px
  outside   past the window's edge
  overlap   two minimap text boxes intersect
  contrast  text colour vs median screen colour of its box < 4.5:1 (WCAG AA)
  small     font line height < 11 physical px
  align     left-anchored texts 1-3 px apart in one pane: a column that should line up does not
  covered   part of the window under another window or off screen
One child process per scale: `scan` reads its px constants at import. Live db copied in read only.
"""

import json
import math
import os
import sqlite3
import statistics
import subprocess
import sys
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
SCALES = (100, 150, 200)
SYSTEM, BODY, LOC = "Aramo", "Aramo AB 1 a", 11
CONTRAST_MIN = 4.5
LINE_MIN_PX = 11
GRID_N = 7               # foreign-window probes per side of a grab box


def luminance(rgb):
    def lin(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def foreign_windows(x0, y0, x1, y1):
    """Probe points of the box (Tk logical px) covered by a window of another process."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    found = []
    for i in range(GRID_N):
        for j in range(GRID_N):
            x = x0 + (x1 - 1 - x0) * i // (GRID_N - 1)
            y = y0 + (y1 - 1 - y0) * j // (GRID_N - 1)
            hwnd = user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(x, y)), 2)   # GA_ROOT
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if hwnd and pid.value != os.getpid():
                found.append((x, y))
    return found


def child(out, scale):
    os.environ["LOCALAPPDATA"] = os.path.join(out, "localappdata")
    sys.path.insert(0, PLUGIN)
    import tkinter as tk
    import tkinter.font as tkfont
    from PIL import ImageDraw, ImageGrab

    root = tk.Tk()
    root.withdraw()
    default = float(root.tk.call("tk", "scaling"))
    root.tk.call("tk", "scaling", default * scale / 100.0)
    sys.modules["theme"] = types.SimpleNamespace(theme=types.SimpleNamespace(
        default_ui_scale=default, startup_ui_scale=scale))

    from rs_core import cards, coverage, database
    from rs_ui import main, minimap, scan
    assert database.PATH.startswith(out), database.PATH
    ratio = ImageGrab.grab().width / root.winfo_screenwidth()     # physical px per Tk px
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.WinDLL("user32")
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]

    def settle(window, ticks=40):
        for _ in range(ticks):
            window.update_idletasks()
            window.update()
            time.sleep(0.03)

    def grab(window):
        """(image, (x, y, w, h), covered): covered = probe points under another process's window,
        in window px; off-screen parts count as covered."""
        x, y, w, h = window.winfo_rootx(), window.winfo_rooty(), window.winfo_width(), window.winfo_height()
        sw, sh = window.winfo_screenwidth(), window.winfo_screenheight()
        covered = [(px - x, py - y) for px, py in foreign_windows(max(0, x), max(0, y), min(sw, x + w),
                                                                     min(sh, y + h))]
        if y + h > sh or x + w > sw:
            covered.append((min(w, sw - x), min(h, sh - y)))
        box = tuple(int(v * ratio) for v in (x, y, min(sw, x + w), min(sh, y + h)))
        return ImageGrab.grab(bbox=box).convert("RGB"), (x, y, w, h), covered

    def cut_of(w):
        """Text wider/taller than the widget shows. A `width=` in chars sets reqwidth, not the text's
        width: single-line text is measured with the widget's font instead."""
        if w.winfo_reqwidth() - w.winfo_width() > 2 or w.winfo_reqheight() - w.winfo_height() > 2:
            return True
        if int(str(w.cget("wraplength")) or 0):
            return False
        font = tkfont.Font(root=root, font=w.cget("font"))
        pad = 2 * (int(str(w.cget("padx"))) + int(str(w.cget("borderwidth"))) + int(str(w.cget("highlightthickness"))))
        need = max(font.measure(line) for line in str(w.cget("text")).split("\n")) + pad
        return need - w.winfo_width() > 2

    def judge(image, origin, items, covered, overlap=False):
        """items: (text, (x0, y0, x1, y1) window px, fg rgb, line px, cut?, pane, left-aligned?) -> problems."""
        problems = []
        ox, oy, ow, oh = origin
        if covered:
            xs, ys = [p[0] for p in covered], [p[1] for p in covered]
            problems.append(("covered", f"{len(covered)} probe points under another window or off screen",
                             [min(xs) - 4, min(ys) - 4, max(xs) + 4, max(ys) + 4]))
        for text, (x0, y0, x1, y1), fg, line, cut, pane, _ in items:
            where = [x0, y0, x1, y1]
            if cut:
                problems.append(("cut", text, where))
            if x0 < -1 or y0 < -1 or x1 > ow + 1 or y1 > oh + 1:
                problems.append(("outside", text, where))
            if line * ratio < LINE_MIN_PX:
                problems.append(("small", f"{text} ({line * ratio:.0f} px)", where))
            if image is not None and x1 > x0 + 1 and y1 > y0 + 1:
                px = [image.getpixel((min(image.width - 1, int(x * ratio)), min(image.height - 1, int(y * ratio))))
                      for x in range(max(0, x0), min(ow, x1), max(1, (x1 - x0) // 12))
                      for y in range(max(0, y0), min(oh, y1), max(1, (y1 - y0) // 6))]
                if px:
                    bg = tuple(statistics.median(p[k] for p in px) for k in range(3))
                    ratio_c = contrast(fg, bg)
                    if ratio_c < CONTRAST_MIN:
                        problems.append(("contrast", f"{text} ({ratio_c:.1f}:1)", where))
        if overlap:
            for n, a in enumerate(items):
                for b in items[n + 1:]:
                    (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) = a[1], b[1]
                    if ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1:
                        problems.append(("overlap", f"{a[0]} x {b[0]}",
                                         [min(ax0, bx0), min(ay0, by0), max(ax1, bx1), max(ay1, by1)]))
        by_pane = {}
        for text, (x0, *_), _, _, _, pane, left in items:
            if left:
                by_pane.setdefault(pane, []).append((x0, text))
        for pane, lefts in by_pane.items():
            xs = sorted({x for x, _ in lefts})
            for a, b in zip(xs, xs[1:]):
                if 1 <= b - a <= 3:
                    names = [t for x, t in lefts if x in (a, b)][:2]
                    problems.append(("align", f"{pane}: x {a} vs {b}: {names}", None))
        return problems

    def save(image, problems, name):
        if image is None:
            return None
        marked = image.copy()
        draw = ImageDraw.Draw(marked)
        for kind, _, where in problems:
            if where and kind != "align":
                draw.rectangle([int(v * ratio) for v in where], outline=(255, 0, 0), width=2)
        path = os.path.join(out, f"{name}.png")
        marked.save(path)
        return os.path.basename(path)

    states = []
    main.start(PLUGIN)
    coverage.clear_old_textures = lambda: None
    scan.spotmark.read_status = lambda: {}
    main.journal_entry("CMDR Check", False, SYSTEM, None, {"event": "FSDJump", "StarSystem": SYSTEM}, {})
    record = next((r for r in cards.for_system(SYSTEM)
                   if r.get("planet_name") == BODY and r.get("location_index") == LOC), None)
    if record is None:
        sys.exit(f"the live db has no bookmark on {BODY} loc {LOC}: set BODY/LOC in rs_uicheck/run.py")

    # RhinoData, a bookmark picked.
    window = scan.show(root, main._register, main._sheet, None, variable=tk.StringVar(),
                       materials=(main.ALL_MATERIALS,), here=BODY, location=LOC)
    window.geometry("+0+0")
    scan._pick_record(record)
    window.lift()
    settle(window)
    image, origin, covered = grab(window)
    wx, wy = origin[0], origin[1]
    rail, card = scan._panes["rail"], scan._panes["card"]
    middle = next(c for c in rail.master.winfo_children() if c not in (rail, card))
    items = []
    for pane, frame in (("rail", rail), ("middle", middle), ("card", card)):
        def walk(widget):
            for w in widget.winfo_children():
                if not w.winfo_ismapped():
                    continue
                try:
                    text = str(w.cget("text")).strip()
                except tk.TclError:
                    text = ""
                if text and isinstance(w, (tk.Label, tk.Button)):
                    x0, y0 = w.winfo_rootx() - wx, w.winfo_rooty() - wy
                    rgb = tuple(v // 257 for v in w.winfo_rgb(w.cget("fg")))
                    line = tkfont.Font(root=root, font=w.cget("font")).metrics("linespace")
                    cut = cut_of(w)
                    left = isinstance(w, tk.Label) and str(w.cget("anchor")) in ("w", "nw", "sw")
                    items.append((text[:40], (x0, y0, x0 + w.winfo_width(), y0 + w.winfo_height()), rgb, line, cut,
                                  pane, left))
                walk(w)
        walk(frame)
    problems = judge(image, origin, items, covered)
    states.append({"name": f"rhinodata-{scale}", "png": save(image, problems, f"rhinodata-{scale}"),
                   "size": origin[2:], "texts": len(items), "grabbed": image is not None,
                   "problems": problems})
    window.destroy()

    # Control, 100 % only: one planted fault per check; each must be reported or the checks are blind.
    if scale == 100:
        box = tk.Toplevel(root, bg="#222222")
        box.geometry("+0+0")
        tk.Label(box, text="low contrast text here", fg="#333333", bg="#222222", anchor="w",
                 font=("Segoe UI", 11)).pack(fill="x", padx=10, pady=4)
        tk.Label(box, text="this label is far too long for its width", width=8, anchor="w", fg="#ffffff",
                 bg="#222222", font=("Segoe UI", 11)).pack(anchor="w", padx=10, pady=4)
        tk.Label(box, text="tiny text", fg="#ffffff", bg="#222222", anchor="w",
                 font=("Segoe UI", 4)).pack(anchor="w", padx=12, pady=4)
        canvas = tk.Canvas(box, width=260, height=60, bg="#222222", highlightthickness=0)
        canvas.pack(padx=10, pady=4)
        canvas.create_text(10, 30, text="first text", fill="#ffffff", anchor="w", font=("Segoe UI", 11))
        canvas.create_text(40, 32, text="second text", fill="#ffffff", anchor="w", font=("Segoe UI", 11))
        box.lift()
        settle(box)
        image, origin, covered = grab(box)
        items = []
        for w in box.winfo_children():
            if isinstance(w, tk.Label):
                x0, y0 = w.winfo_rootx() - origin[0], w.winfo_rooty() - origin[1]
                items.append((w.cget("text")[:40], (x0, y0, x0 + w.winfo_width(), y0 + w.winfo_height()),
                              tuple(v // 257 for v in w.winfo_rgb(w.cget("fg"))),
                              tkfont.Font(root=root, font=w.cget("font")).metrics("linespace"),
                              cut_of(w), "control", True))
        cx, cy = canvas.winfo_rootx() - origin[0], canvas.winfo_rooty() - origin[1]
        for i in canvas.find_all():
            x0, y0, x1, y1 = canvas.bbox(i)
            items.append((canvas.itemcget(i, "text"), (cx + x0, cy + y0, cx + x1, cy + y1), (255, 255, 255),
                          tkfont.Font(root=root, font=canvas.itemcget(i, "font")).metrics("linespace"), False,
                          "control-canvas", False))
        problems = judge(image, origin, items, covered, overlap=True)
        kinds = {k for k, _, _ in problems}
        missing = sorted({"contrast", "cut", "small", "overlap", "align"} - kinds)
        if missing:
            problems.append(("BLIND", f"planted fault not found: {missing}", None))
        states.append({"name": "control-100", "png": save(image, problems, "control-100"), "size": origin[2:],
                       "texts": len(items), "grabbed": True, "problems": problems})
        box.destroy()

    # Minimap as in the #41 screenshot: centre set 4.2 km east, three-digit km2.
    minimap.MAP_ALPHA = 1.0
    minimap._build(root)
    lat0, lon0 = record["latitude"], record["longitude"]
    cover = coverage.Coverage(BODY, lat0, lon0, 1_500_000.0)
    cover.launched(lat0, lon0)
    k = math.degrees(1 / 1_500_000.0)
    for e in range(-8000, 8001, 2000):
        for n in range(-8000, 8001, 2000):
            cover.add(lat0 + n * k, lon0 + e * k / math.cos(math.radians(lat0)))
    cover.recenter(lat0, lon0)
    minimap._coverage = cover
    for label, side in (("180px", coverage.MAP_MIN_PX), ("1080p", coverage.map_side(1080)),
                        ("2160p", coverage.map_side(2160))):
        minimap._draw(side, -4200.0, 0.0, 90, True, f"loc {LOC}  AB 1 a", base=side)
        _, _, _, width, height = minimap._layout(side, side)
        win = minimap._window
        win.geometry(f"{width}x{height}+40+40")
        minimap._canvas.config(width=width, height=height)
        win.deiconify()
        win.lift()
        settle(win)
        # Click-through (WS_EX_TRANSPARENT) hides it from WindowFromPoint: off for the grab.
        handle = minimap._handle or win.winfo_id()
        style = user32.GetWindowLongW(handle, -20)
        user32.SetWindowLongW(handle, -20, style & ~0x20)
        image, origin, covered = grab(win)
        user32.SetWindowLongW(handle, -20, style)
        c = minimap._canvas
        items = []
        for i in c.find_all():
            if c.type(i) != "text":
                continue
            x0, y0, x1, y1 = c.bbox(i)
            rgb = tuple(v // 257 for v in c.winfo_rgb(c.itemcget(i, "fill")))
            line = tkfont.Font(root=root, font=c.itemcget(i, "font")).metrics("linespace")
            left = c.itemcget(i, "anchor") in ("w", "nw", "sw")
            items.append((c.itemcget(i, "text")[:40], (x0, y0, x1, y1), rgb, line, False, "minimap", left))
        problems = judge(image, origin, items, covered, overlap=True)
        name = f"minimap-{label}-{scale}"
        states.append({"name": name, "png": save(image, problems, name), "size": origin[2:],
                       "texts": len(items), "grabbed": image is not None, "problems": problems})
        win.withdraw()
    root.destroy()
    with open(os.path.join(out, f"states-{scale}.json"), "w", encoding="utf-8") as f:
        json.dump(states, f, indent=1)


def parent():
    out = os.path.join(HERE, "out", time.strftime("%Y%m%d-%H%M%S"))
    live = os.path.join(os.environ["LOCALAPPDATA"], "RhinoSpotter", "db", "rhinospotter.db")
    states = []
    for scale in SCALES:
        os.makedirs(os.path.join(out, "localappdata", "RhinoSpotter", "db"), exist_ok=True)
        db = os.path.join(out, "localappdata", "RhinoSpotter", "db", "rhinospotter.db")
        src = sqlite3.connect(f"file:{live}?mode=ro", uri=True)
        dst = sqlite3.connect(db)
        src.backup(dst)
        src.close()
        dst.close()
        run = subprocess.run([sys.executable, __file__, out, str(scale)], capture_output=True, text=True,
                             timeout=300)
        path = os.path.join(out, f"states-{scale}.json")
        if os.path.exists(path):
            states += json.load(open(path, encoding="utf-8"))
        else:
            states.append({"name": f"scale-{scale}", "png": None, "grabbed": False,
                           "problems": [("error", run.stderr.strip()[-400:], None)]})

    lines, html = [], ["<html><body style='background:#222;color:#ddd;font-family:Segoe UI'>",
                       "<h1>RhinoSpotter readability</h1>"]
    for s in states:
        kinds = {}
        for kind, _, _ in s["problems"]:
            kinds[kind] = kinds.get(kind, 0) + 1
        head = (f"{s['name']}: {s.get('texts', 0)} texts, "
                + (", ".join(f"{n} {k}" for k, n in sorted(kinds.items())) or "no problems")
                )
        lines.append(head)
        lines += [f"    {kind:<8} {text}" for kind, text, _ in s["problems"]]
        html.append(f"<h2>{head}</h2>")
        if s["png"]:
            html.append(f"<img src='{s['png']}' style='max-width:100%;border:1px solid #555'>")
        if s["problems"]:
            html.append("<ul>" + "".join(f"<li><b>{k}</b> {t}</li>" for k, t, _ in s["problems"]) + "</ul>")
    html.append("</body></html>")
    with open(os.path.join(out, "report.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write("\n".join(html))
    print("\n".join(line for line in lines if not line.startswith("    ")))
    print(os.path.relpath(os.path.join(out, "index.html"), PLUGIN))


if __name__ == "__main__":
    if len(sys.argv) == 3:
        child(sys.argv[1], int(sys.argv[2]))
    else:
        parent()
