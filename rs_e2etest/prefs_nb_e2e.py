"""E2E: the Settings tab in EDMC's real myNotebook. Checks and blind spots: prefs_nb.md.

Run: py -3.13 rs_e2etest/headless.py prefs_nb, or prefs_nb_e2e.py [library.zip]
Needs the Python of EDMC's library.zip (3.13): its .pyc is loaded with marshal.
"""
import marshal
import os
import sys
import tkinter as tk
import traceback
import types
import zipfile

import e2eout

DEFAULT_LIB = r'C:/Program Files (x86)/EDMarketConnector/library.zip'
LIB = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_LIB
PLUGIN = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = e2eout.fresh(__file__)
os.environ['LOCALAPPDATA'] = OUT
SECTIONS = ['Map', 'Rig radar', 'Keys', 'RhinoData', 'Team', 'VR']


class Config(dict):
    """EDMC's config in memory."""

    def get_str(self, key, default=None):
        return self.get(key, default)

    get_bool = get_int = get_list = get_str

    def set(self, key, value):
        self[key] = value

    def delete(self, key, suppress=False):
        self.pop(key, None)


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


config = Config()
nb = load_my_notebook()
sys.modules['myNotebook'] = nb
sys.modules['config'] = types.SimpleNamespace(config=config)
sys.path.insert(0, PLUGIN)

from rs_core import database, migrate, spotmark, upload       # noqa: E402
from rs_ui import hotkey, minimap                             # noqa: E402
import rs_ui.upload                                           # noqa: E402

assert database.PATH.startswith(OUT), database.PATH
results = []
root = tk.Tk()
book = nb.Notebook(root)            # as EDMC's Settings window has it
root.report_callback_exception = lambda *exc: results.append(
    ('Tk callback raised', False, ''.join(traceback.format_exception(*exc))))


def check(name, ok, detail=''):
    results.append((name, bool(ok), detail))


def walk(widget):
    yield widget
    for child in widget.winfo_children():
        yield from walk(child)


def find(widget, text):
    return next((w for w in walk(widget) if 'text' in w.keys() and str(w.cget('text')) == text), None)


def opened():
    """The tab, on screen."""
    tab = minimap.prefs(book, worth=('Platinum',),
                        team=lambda page: rs_ui.upload.prefs(page, None))
    book.add(tab, text='RhinoSpotter')
    root.update()
    tree = next(w for w in walk(tab) if w.winfo_class() == 'Treeview')
    # By its heading, the first text on it: winfo_children() is in stacking order.
    bold = {str(w.cget('text')): w.master for w in walk(tab)
            if w.winfo_class() in ('Label', 'TLabel') and 'bold' in str(w.cget('font'))}

    return tab, tree, [bold[name] for name in SECTIONS if name in bold]


def up(page):
    return bool(page.winfo_ismapped())


def clashes(page):
    taken, twice = set(), []
    for widget in page.winfo_children():
        info = widget.grid_info()
        if not info:
            continue
        for k in range(int(info['columnspan'])):
            cell = int(info['row']), int(info['column']) + k
            twice += [cell] if cell in taken else []
            taken.add(cell)

    return twice


def reached():
    """Every widget Tab goes to from the list, once round."""
    first = widget = tree.tk_focusNext()
    seen = []
    while widget is not None and widget not in seen:
        seen.append(widget)
        widget = widget.tk_focusNext()

    return first, seen


try:
    config[upload.UPLOAD_ACCESS_KEY_KEY] = 'made-up-key'
    config[minimap.FREE_KEY] = True
    config[minimap.CORNER_KEY] = 'bottom left'
    tab, tree, pages = opened()
    check('1 built in the real nb.Frame', True)
    names = [tree.item(row, 'text') for row in tree.get_children()]
    check('2 the list: six sections in order', names == SECTIONS and len(pages) == 6,
          f'{names}, {len(pages)} pages')
    size = tab.winfo_reqwidth(), tab.winfo_reqheight()
    check('3 at most 600 x 330 px', size[0] <= 600 and size[1] <= 330, size)
    check('4 every widget in a cell of its own', not any(clashes(page) for page in pages),
          [clashes(page) for page in pages])

    shown, sizes, strays = [], [], []
    tree.focus_force()
    root.update()
    for step, name in enumerate(SECTIONS):
        if step:
            tree.event_generate('<Down>')
            root.update()
        shown.append([SECTIONS[at] for at, page in enumerate(pages) if up(page)])
        sizes.append((tab.winfo_width(), tab.winfo_height()))
        strays += [str(w) for w in reached()[1]
                   for at, page in enumerate(pages) if at != step and str(w).startswith(f'{page}.')]
    check('5 arrow down: that page up and no other', shown == [[name] for name in SECTIONS], shown)
    check('5 one size for all pages', len(set(sizes)) == 1, sizes)
    check('6 Tab stays off the pages not shown', not strays, strays)
    tree.selection_set('Team')
    root.update()
    check('6 control: Tab reaches the Access Key on the Team page',
          any(w.winfo_class() == 'TEntry' for w in reached()[1]))

    button = find(tab, 'Show')
    key = next(w for w in walk(tab) if w.winfo_class() == 'TEntry' and w.get() == 'made-up-key')
    states = [(key.cget('show'), button.cget('text'))]
    for _ in range(2):
        button.invoke()
        states.append((key.cget('show'), button.cget('text')))
    check('7 Access Key: dots, readable after Show, dots after Hide',
          [(str(dots) != '', str(text)) for dots, text in states]
          == [(True, 'Show'), (False, 'Hide'), (True, 'Show')], states)

    check('8 a dragged map reads so', minimap._spot.get() == minimap.DRAGGED, minimap._spot.get())
    minimap._spot.set('top right')
    minimap.prefs_changed()
    got = config[minimap.FREE_KEY], config[minimap.CORNER_KEY]
    check('8 a corner, OK: stored, free move off', got == (False, 'top right'), got)
    minimap._spot.set(minimap.DRAGGED)
    minimap.prefs_changed()
    got = config[minimap.FREE_KEY], config[minimap.CORNER_KEY]
    check('8 where I dragged it, OK: free move on, the corner kept', got == (True, 'top right'), got)

    stored = dict(config)
    for mods, letter in minimap._hotkeys.values():
        mods.set('Alt+Shift')
        letter.set('F5')
    find(tab, 'Back to the defaults').invoke()
    combos = ['+'.join(var.get() for var in pair) for pair in minimap._hotkeys.values()]
    check('9 Back to the defaults: all seven', combos == [row[2] for row in hotkey.ACTIONS], combos)
    check('9 nothing stored before OK', dict(config) == stored)

    before = [str(w.cget('text')) for w in walk(tab) if 'text' in w.keys() and 'shown' in str(w.cget('text'))]
    find(tab, 'Choose...').invoke()
    root.update()
    box = next(w for w in walk(root) if isinstance(w, tk.Toplevel))
    find(box, 'All').invoke()
    find(box, 'OK').invoke()
    root.update()
    after = [str(w.cget('text')) for w in walk(tab) if 'text' in w.keys() and 'shown' in str(w.cget('text'))]
    total = len(spotmark.MATERIALS)
    check('10 materials: the count follows Choose...', before == [f'1 of {total} shown']
          and after == [f'{total} of {total} shown'], (before, after))

    check('11 no old files: no button', find(tab, 'Delete migrated JSON') is None)
    tab.destroy()
    migrate.leftovers = lambda: ['made-up.json']
    tab, tree, pages = opened()
    check('11 old files: the button', find(tab, 'Delete migrated JSON') is not None)
    tab.destroy()
except Exception:
    check('ran without an exception', False, traceback.format_exc())
finally:
    root.destroy()

for name, ok, detail in results:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f'  [{detail}]' if detail != '' else ''))
failed = sum(not ok for _, ok, _ in results)
print(f'{len(results) - failed}/{len(results)} passed')
sys.exit(1 if failed else 0)
