"""Settings rows for bookmark upload."""

import tkinter as tk
from tkinter import messagebox, ttk

import rs_core.upload
from rs_core import team

try:
    import myNotebook as nb
    from config import config
except ImportError:      # running outside EDMC
    nb = config = None


_upload_enabled = None
_upload_include_cmdr_name = None
_upload_url = None
_upload_access_key = None

_data_warning_shown = False

SHARE = "Share my bookmarks with my team's server"
RELOAD = 'Load team bookmarks again'
REMOVE = 'Remove those deleted on the server'
DOT = '\u2022'


def prefs(page, core=None):
    """The Team page's rows on `page`, a pages.Page. `core`: the UploadCore the reload button
    resets."""
    global _upload_enabled, _upload_include_cmdr_name, _upload_url, _upload_access_key

    if nb is None:          # outside EDMC: no myNotebook
        return

    def stored(key):
        return config.get_str(key, default='') if config is not None else ''

    def ticked(key, default):
        return config.get_bool(key, default=default) if config is not None else False

    _upload_enabled = tk.BooleanVar(value=ticked(rs_core.upload.UPLOAD_ENABLED_KEY, False))
    _upload_url = tk.StringVar(value=stored(rs_core.upload.UPLOAD_URL_KEY))
    _upload_access_key = tk.StringVar(value=stored(rs_core.upload.UPLOAD_ACCESS_KEY_KEY))
    _upload_include_cmdr_name = tk.BooleanVar(
        value=ticked(rs_core.upload.UPLOAD_INCLUDE_CMDR_NAME_KEY, True))

    page.tick(SHARE, _upload_enabled, command=lambda: _upload_enabled_changed(page.frame))
    page.row('Server URL (https)', lambda f: ttk.Entry(f, textvariable=_upload_url, width=40))
    key, show = page.row(
        'Access Key', lambda f: ttk.Entry(f, textvariable=_upload_access_key, width=28, show=DOT),
        lambda f: nb.Button(f, text='Show'))
    show.config(command=lambda: _show_key(key, show))
    page.tick('Send my CMDR name', _upload_include_cmdr_name)
    page.buttons(
        lambda f: nb.Button(f, text=RELOAD, command=lambda: _reload(page.frame, core)),
        lambda f: nb.Button(f, text=REMOVE, command=lambda: _remove_deleted(page.frame)))


def _show_key(entry, button):
    """The Access Key in dots or readable: dots each time Settings opens, for screenshots."""
    hidden = str(entry.cget('show')) == DOT
    entry.config(show='' if hidden else DOT)
    button.config(text='Hide' if hidden else 'Show')


def _remove_deleted(parent):
    """Ask, then delete every team bookmark the server reported deleted."""
    count = len(team.deleted_on_server())
    window = parent.winfo_toplevel()
    if not count:
        messagebox.showinfo('Team bookmarks', 'No team bookmarks are deleted on the server.', parent=window)
        return
    if messagebox.askyesno('Team bookmarks', f'Remove {count} bookmark{"s" if count != 1 else ""} deleted on the team server?',
                           default='no', parent=window):
        removed = team.remove_deleted()
        messagebox.showinfo('Team bookmarks', f'{removed} removed.', parent=window)


def _reload(parent, core):
    """Empty the hide list; the next check downloads every team bookmark again."""
    (core.reload_team if core else team.unhide_all)()
    messagebox.showinfo('Team bookmarks', 'Team bookmarks download again after you press OK here, '
                        f'while "{SHARE}" is on.', parent=parent.winfo_toplevel())


def prefs_changed() -> None:
    """Settings OK: the four rows to EDMC config."""
    if config is None:
        return
    if _upload_enabled is not None:
        config.set(rs_core.upload.UPLOAD_ENABLED_KEY, bool(_upload_enabled.get()))
    if _upload_include_cmdr_name is not None:
        config.set(rs_core.upload.UPLOAD_INCLUDE_CMDR_NAME_KEY, bool(_upload_include_cmdr_name.get()))
    if _upload_url is not None:
        config.set(rs_core.upload.UPLOAD_URL_KEY, str(_upload_url.get()))
    if _upload_access_key is not None:
        config.set(rs_core.upload.UPLOAD_ACCESS_KEY_KEY, str(_upload_access_key.get()))
    if _upload_enabled is not None and _upload_enabled.get():
        missing = rs_core.upload.missing_settings()
        if missing:
            messagebox.showwarning('Upload bookmarks', f'Upload is on, but nothing is sent yet.\n\n{missing}.')


def _upload_enabled_changed(parent):
    """Data notice, once per session."""
    global _data_warning_shown

    if _upload_enabled.get() and not _data_warning_shown:
        msg = (f"Every bookmark is uploaded to your team server, checked every {rs_core.upload.NEW_BOOKMARKS_CHECK_INTERVAL // 60} minutes. Data sent includes:\n\n"
               "  system, body, location number, latitude, longitude, heading,\n"
               "  planet radius, material, rigs, density, amount, terrain,\n"
               "  when it was marked, edited and marked depleted.\n\n"
               "  Seen materials (Add location): system, body, location number,\n"
               "  materials, when saved. Your note is not sent.\n\n"
               "  Maps: the drive points of your minimaps (latitude, longitude),\n"
               "  their centre and border. The map pictures are not sent.\n\n"
               "  Your CMDR name included if you enabled that option.\n\n"
               "The person running the server manages the shared data. Please ask them for info on how it is used.")
        messagebox.showinfo('Data Sharing Notice', msg, parent=parent.winfo_toplevel())
        _data_warning_shown = True
