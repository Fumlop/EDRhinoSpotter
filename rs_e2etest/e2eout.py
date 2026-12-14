"""Run folder of an E2E harness: out/<harness>/, emptied before each run; only the last run stays."""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def fresh(harness):
    """out/<file name of `harness` without .py>/, emptied and created; returns its path.
    A `--child` process of the harness gets the path as is: the parent's run is in it."""
    out = os.path.join(HERE, "out", os.path.splitext(os.path.basename(harness))[0])
    if "--child" not in sys.argv:
        if os.path.exists(out):
            shutil.rmtree(out)
        os.makedirs(out)
    return out
