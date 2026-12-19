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


def prefs(frame: tk.Frame, core=None) -> tk.Frame:
    """Add the upload rows under the rows already in `frame`; returns `frame`. `core`: the UploadCore
    the Reload button resets."""
    global _upload_enabled, _upload_include_cmdr_name, _upload_url, _upload_access_key

    if nb is None:          # outside EDMC: no myNotebook
        return frame
    cur_row = frame.grid_size()[1] + 1

    ttk.Separator(frame, orient='horizontal').grid(row=cur_row, column=0, columnspan=2, sticky='ew', padx=5, pady=2)

    val = config.get_bool(rs_core.upload.UPLOAD_ENABLED_KEY, default=False) if config is not None else False
    _upload_enabled = tk.BooleanVar(value=val)
    nb.Label(frame, text='Your team', font=('Segoe UI', 10, 'bold')).grid(
        row=cur_row+1, column=0, sticky='w', padx=10, pady=(6, 2))
    cur_row += 1
    nb.Checkbutton(frame, text=f'Upload bookmarks to a team server', variable=_upload_enabled, command=lambda: _upload_enabled_changed(frame)).grid(row=cur_row+1, column=0, sticky='w', padx=5, pady=2)

    val = config.get_str(rs_core.upload.UPLOAD_URL_KEY, default='') if config is not None else ''
    _upload_url = tk.StringVar(value=val)
    nb.Label(frame, text='Server URL (https required)').grid(row=cur_row+2, column=0, sticky='w', padx=25, pady=2)
    ttk.Entry(frame, textvariable=_upload_url, width=40).grid(row=cur_row+2, column=1, sticky='w', padx=5, pady=2)

    val = config.get_str(rs_core.upload.UPLOAD_ACCESS_KEY_KEY, default='') if config is not None else ''
    _upload_access_key = tk.StringVar(value=val)
    nb.Label(frame, text='Access Key').grid(row=cur_row+3, column=0, sticky='w', padx=25, pady=2)
    ttk.Entry(frame, textvariable=_upload_access_key, width=40).grid(row=cur_row+3, column=1, sticky='w', padx=5, pady=2)

    val = config.get_bool(rs_core.upload.UPLOAD_INCLUDE_CMDR_NAME_KEY, default=True) if config is not None else False
    _upload_include_cmdr_name = tk.BooleanVar(value=val)
    nb.Checkbutton(frame, text='Send my CMDR name', variable=_upload_include_cmdr_name).grid(row=cur_row+4, column=0, sticky='w', padx=25, pady=2)

    buttons = nb.Frame(frame)
    buttons.grid(row=cur_row+5, column=0, columnspan=2, sticky='w', padx=25, pady=2)
    # nb.Frame grids a child of its own: pack in it raises TclError and EDMC drops the tab.
    remove = nb.Button(buttons, text='Remove bookmarks deleted on server',
                       command=lambda: _remove_deleted(frame))
    remove.grid(row=0, column=0)

    reload = nb.Button(buttons, text='Reload team bookmarks', command=lambda: _reload(frame, core))
    reload.grid(row=0, column=1, padx=(8, 0))

    return frame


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
                        'while "Upload bookmarks to a team server" is on.', parent=parent.winfo_toplevel())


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
               "  Your CMDR name included if you enabled that option.\n\n"
               "The person running the server manages the shared data. Please ask them for info on how it is used.")
        messagebox.showinfo('Data Sharing Notice', msg, parent=parent.winfo_toplevel())
        _data_warning_shown = True
