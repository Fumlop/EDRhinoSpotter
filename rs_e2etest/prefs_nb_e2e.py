"""E2E: rs_ui.upload.prefs inside EDMC's real myNotebook.Frame; exit 1 on TclError.

Run: py -3.13 rs_e2etest/prefs_nb_e2e.py [library.zip] [plugin dir]
Needs the Python of EDMC's library.zip (3.13): its .pyc is loaded with marshal.
"""
import marshal
import os
import sys
import tkinter as tk
import types
import zipfile

DEFAULT_LIB = r'C:/Program Files (x86)/EDMarketConnector/library.zip'
LIB = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_LIB
DEFAULT_PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_PLUGIN
EXPECTED = ['Remove bookmarks deleted on server', 'Reload team bookmarks']


class _Config:
    """EDMC config stand-in: every key at its default, set() ignored."""

    def get_bool(self, key, default=False):
        return default

    def get_str(self, key, default=''):
        return default

    def set(self, key, value):
        pass


def load_my_notebook():
    """EDMC's myNotebook module from library.zip; l10n stubbed."""
    l10n = types.ModuleType('l10n')
    l10n.__getattr__ = lambda name: (lambda *args, **kwargs: None)
    sys.modules['l10n'] = l10n

    archive = zipfile.ZipFile(LIB)
    name = [n for n in archive.namelist() if n.endswith('myNotebook.pyc')][0]

    module = types.ModuleType('myNotebook')
    exec(marshal.loads(archive.read(name)[16:]), module.__dict__)     # 16 bytes: .pyc header

    return module


nb = load_my_notebook()
sys.modules['myNotebook'] = nb
sys.modules['config'] = types.SimpleNamespace(config=_Config())
sys.path.insert(0, PLUGIN)

import rs_ui.upload     # noqa: E402  (needs the stubs above)

root = tk.Tk()
frame = nb.Frame(root)
frame.grid()

try:
    rs_ui.upload.prefs(frame, None)
except tk.TclError as exc:
    print('FAIL TclError:', exc)
    sys.exit(1)

root.update()

# The last child is the buttons frame; its first child is nb.Frame's own ttk.Frame (no text).
children = frame.winfo_children()[-1].winfo_children()
buttons = [widget for widget in children if 'text' in widget.keys()]
names = [widget.cget('text') for widget in buttons]
managers = {widget.winfo_manager() for widget in buttons}
root.destroy()

if names != EXPECTED or managers != {'grid'}:
    print('FAIL buttons:', names, 'managers:', sorted(managers))
    sys.exit(1)

print('PASS upload rows built in real nb.Frame; buttons:', names, 'managers:', sorted(managers))
