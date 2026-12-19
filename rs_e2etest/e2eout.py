"""Run folder of an E2E harness: out/<harness>/, emptied before each run; only the last run stays."""
import faulthandler
import os
import shutil
import sys
from tkinter import messagebox

HERE = os.path.dirname(os.path.abspath(__file__))
STUCK_S = 45

# Where every thread is, into the log, if the harness still runs then.
faulthandler.dump_traceback_later(STUCK_S)

# On the hidden desktop nobody can press OK: compact and gear hung behind "key taken" while an
# EDMC held the hotkeys.
if "RS_HEADLESS" in os.environ:
    messagebox.showwarning = lambda title, text, **_: print(f"popup not shown: {title}: {text}")


def fresh(harness):
    """out/<file name of `harness` without .py>/, emptied and created; returns its path.
    A `--child` process of the harness gets the path as is: the parent's run is in it."""
    out = os.path.join(HERE, "out", os.path.splitext(os.path.basename(harness))[0])
    if "--child" not in sys.argv:
        if os.path.exists(out):
            shutil.rmtree(out)
        os.makedirs(out)
    return out
