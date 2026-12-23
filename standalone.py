r"""RhinoSpotter without EDMC:  python standalone.py [--commander NAME]

The RhinoData window is the main window; the panel EDMC hosts (Bookmark, Material, Location,
Rigs, Amount, Density, Terrain) sits on its Bookmarks tab, Settings is a button at the foot of
the left list. Same data as the plugin, %LOCALAPPDATA%\RhinoSpotter;
the plugin and this never run together (rs_core/instance.py). Settings go to
%LOCALAPPDATA%\RhinoSpotter\standalone.json, the log to log\rhinospotter.log.
Needs Pillow and requests.

EDMC's modules are stood in for before rs_ui loads: `config` is
rs_standalone/config.py, `myNotebook` is tkinter (the five widgets minimap.py
takes from it have the same names there). The journal feed is
rs_standalone/journal.py. Update check in the installed exe only (sys.frozen):
Update runs the release's Setup.exe and closes the app (update.run_setup_async).
From source: no check.
"""

import argparse
import logging
import logging.handlers
import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

OWNER = "RhinoSpotter standalone"
REDRAW_MS = 1000                # how often a register or bookmark change is looked for
LOG_BYTES = 1 << 20             # 1 MiB a log file, LOG_KEPT old ones kept
LOG_KEPT = 2

from rs_standalone import config as _config        # noqa: E402

sys.modules["config"] = _config
sys.modules["myNotebook"] = tk

from rs_core import database, paths                # noqa: E402
from rs_core.logging import logger                 # noqa: E402
from rs_standalone.journal import POLL_MS, Journal, newest  # noqa: E402
from rs_ui import main, scan, widgets              # noqa: E402

LOG_PATH = os.path.join(database.ROOT, "log", "rhinospotter.log")


def _log_to_file():
    """rs_core.logging's logger into LOG_PATH, rotated at LOG_BYTES."""
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(LOG_PATH, maxBytes=LOG_BYTES,
                                                   backupCount=LOG_KEPT, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(threadName)s %(message)s"))
    logger.addHandler(handler)


class App:
    """The root window, the panel docked in it, the journal and the Settings window."""

    def __init__(self, root, commander=None):
        self.root = root
        self.commander = commander
        self.settings = None
        self.redraw_key = None
        self.after_ids = {}
        frozen = getattr(sys, "frozen", False)      # PyInstaller exe from the Setup.exe
        self.dock = main.build(root, updates=frozen, docked=True,
                               exit_for_setup=self.close if frozen else None)
        widgets.restyle(self.dock)
        widgets.restyle(self.dock.line)
        scan.host(root, self.dock, on_settings=self.open_settings)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.journal = Journal(paths.journal_dir(), main.journal_entry, commander)
        self.journal.start()
        main.open_scan()
        self._schedule("journal", POLL_MS, self._poll_journal)
        self._schedule("redraw", REDRAW_MS, self._redraw_on_change)

    def _schedule(self, name, ms, function):
        self.after_ids[name] = self.root.after(ms, function)

    def _poll_journal(self):
        self._schedule("journal", POLL_MS, self._poll_journal)
        try:
            self.journal.poll()
        except Exception:
            logger.exception("journal poll failed")

    def _redraw_on_change(self):
        """Draw the window again when the register's system or body count, or the
        bookmark revision, moved."""
        self._schedule("redraw", REDRAW_MS, self._redraw_on_change)
        register = main._register
        key = (register.system, len(register), database.revision())
        if key != self.redraw_key:
            if self.redraw_key is not None:
                scan.refresh()
            self.redraw_key = key

    def open_settings(self):
        """main.prefs in a window with OK and Cancel; OK is EDMC's prefs_changed.
        Above it the journal folder, `journaldir` in standalone.json."""
        if self.settings is not None and self.settings.winfo_exists():
            self.settings.lift()
            return
        window = self.settings = tk.Toplevel(self.root)
        window.title("RhinoSpotter settings")
        folder = tk.StringVar(value=_config.config.get_str("journaldir") or "")
        row = tk.Frame(window)
        row.pack(fill="x", padx=10, pady=(10, 0))
        tk.Label(row, text="Journal folder").pack(side="left")

        def browse():
            picked = filedialog.askdirectory(parent=window, mustexist=True,
                                             initialdir=folder.get() or paths.journal_dir())
            if picked:
                folder.set(os.path.normpath(picked))
        tk.Button(row, text="Default", command=lambda: folder.set("")).pack(side="right")
        tk.Button(row, text="Browse...", command=browse).pack(side="right", padx=(0, 6))
        found = tk.Label(window, anchor="w", justify="left", wraplength=520)
        found.pack(fill="x", padx=10)

        def describe(*_):
            path = folder.get()
            if not path:
                found.config(text=r"Default: Saved Games\Frontier Developments\Elite Dangerous")
                return
            latest = newest(path, self.commander)
            found.config(text=f"{path}\nNewest journal: {os.path.basename(latest)}" if latest
                         else f"{path}\nNo Journal.*.log in this folder")
        folder.trace_add("write", describe)
        describe()
        main.prefs(window).pack(fill="both", expand=True)
        buttons = tk.Frame(window)
        buttons.pack(fill="x", padx=10, pady=10)

        def ok():
            main.prefs_changed()
            chosen = folder.get().strip()
            if chosen != (_config.config.get_str("journaldir") or ""):
                if chosen:
                    _config.config.set("journaldir", chosen)
                else:
                    _config.config.delete("journaldir")
                self.move_journal()
            window.destroy()
        tk.Button(buttons, text="OK", width=10, command=ok).pack(side="right")
        tk.Button(buttons, text="Cancel", width=10, command=window.destroy).pack(
            side="right", padx=(0, 6))
        window.bind("<Escape>", lambda event: window.destroy())

    def move_journal(self):
        """Tail the newest journal of paths.journal_dir() again: the folder setting moved."""
        paths.forget()
        self.journal = Journal(paths.journal_dir(), main.journal_entry, self.commander)
        self.journal.start()

    def close(self):
        for after_id in self.after_ids.values():
            try:
                self.root.after_cancel(after_id)
            except (ValueError, tk.TclError):
                pass
        try:
            main.stop()
        finally:
            self.root.destroy()


def open_app(commander=None):
    """The running App, or None after the refusal dialog when another
    RhinoSpotter holds the data folder. `commander`: --commander, see run()."""
    _log_to_file()
    root = tk.Tk()
    root.withdraw()
    root.report_callback_exception = lambda *exc: logger.error("Tk callback raised",
                                                               exc_info=exc)
    main.start(HERE, owner=OWNER)
    refusal = main.refused()
    if refusal:
        print(refusal, file=sys.stderr)
        messagebox.showerror("RhinoSpotter", refusal, parent=root)
        root.destroy()
        return None
    logger.info(f"standalone: started, data in {database.ROOT}")
    root.deiconify()
    return App(root, commander)


def run():
    """--commander NAME follows only NAME's journals: another commander logged in
    briefly is not followed. Unknown arguments are left alone."""
    parser = argparse.ArgumentParser(description="RhinoSpotter standalone")
    parser.add_argument("--commander", metavar="NAME",
                        help="follow only this commander's journals")
    args, _ = parser.parse_known_args()
    app = open_app(args.commander)
    if app is None:
        return 1
    app.root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(run())
