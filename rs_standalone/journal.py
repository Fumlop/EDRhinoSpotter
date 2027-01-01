r"""The journal feed EDMC hands to journal_entry, for standalone.py.

Follows EDMC 6.1.2 monitor.py (read from its bytecode):
- newest file: LOGFILE among the folder's names, max by ctime. With
  a commander (Settings, Follow commander): the newest one whose Commander or
  LoadGame names them, so a second commander logged in briefly (e.g. for a
  carrier jump) is not followed.
- start(): every line of the newest file parsed for state, none delivered; then
  one synthesised StartUp. EDMC sends it when the game process runs; here when
  the file's last event is not Shutdown.
- poll(), every POLL_MS: complete new lines parsed, then delivered as
  deliver(cmdr, is_beta, system, station, entry, state). A newer file: the old
  one read to its end first, then the new one from byte 0.

State kept: what main.journal_entry and bodies.Register read - cmdr, the system,
and the Body/BodyID/SystemAddress StartUp carries. is_beta and station are
always False and None: nothing reads them.

No tkinter.
"""

import json
import os
import re
import time

from rs_core.logging import logger

LOGFILE = re.compile(r"^Journal(Alpha|Beta)?\.[0-9]{2,4}(-)?[0-9]{2}(-)?[0-9]{2}(T)?"
                     r"[0-9]{2}[0-9]{2}[0-9]{2}\.[0-9]{2}\.log$")
POLL_MS = 1000                  # EDMC monitor._POLL, 1 s

SYSTEM_KEYS = ("SystemAddress", "SystemName", "Body", "BodyID")
HEAD_LINES = 50                 # Commander or LoadGame: seen as late as line 31

RECENT = 50                     # journals looked through for a commander, newest first

PART = re.compile(r"\.([0-9]{2})\.log$")     # Journal.<time>.NN.log: part NN of one session

_commanders = {}                # path -> commander as written, "" for a head without one
_unnamed = {}                   # path -> size when its head named none yet


def _name_in(entry, path):
    """The commander one head line of `path` names, None for a line naming none.
    A Fileheader with part 2+ (after Continued) names the commander of the part before."""
    event = entry.get("event")
    part = entry.get("part")
    if event == "Fileheader" and isinstance(part, int) and part > 1:
        return _earlier_part(path)

    name = (entry.get("Name") if event == "Commander"
            else entry.get("Commander") if event == "LoadGame" else None)
    return name if isinstance(name, str) and name else None


def _earlier_part(path):
    """The commander of part NN-1 of `path`'s session; "" when that file is gone or names none."""
    match = PART.search(path)
    if not match or int(match.group(1)) < 2:
        return ""

    earlier = f"{path[:match.start()]}.{int(match.group(1)) - 1:02d}.log"
    return commander_of(earlier) or ""


def commander_of(path):
    """The commander a journal is for, "" when its first HEAD_LINES lines name
    none, None while the game has not written them yet. An answer is kept; an
    unnamed file is read again only once it has grown."""
    if path in _commanders:
        return _commanders[path]

    try:
        size = os.path.getsize(path)
        if _unnamed.get(path) == size:
            return None

        with open(path, "rb") as handle:
            name, count = _head_name(handle, path)
    except OSError:
        return None

    if name is not None:
        _commanders[path] = name
        return name

    if count >= HEAD_LINES:
        _commanders[path] = ""
        return ""

    _unnamed[path] = size
    return None


def _head_name(handle, path):
    """(commander, lines read) from the first HEAD_LINES complete lines of `handle`;
    commander None when none names one."""
    count = 0
    for line in handle:
        if count == HEAD_LINES or not line.endswith(b"\n"):     # half written
            break

        count += 1
        try:
            entry = json.loads(line.decode("utf-8"))
        except ValueError:
            continue

        name = _name_in(entry, path) if isinstance(entry, dict) else None
        if name is not None:
            return name, count

    return None, count


def _by_age(folder):
    """The journals in `folder`, newest first; [] when it cannot be listed."""
    try:
        with os.scandir(folder) as entries:     # Windows gives the ctime with the name
            found = [(entry.stat().st_ctime, entry.path) for entry in entries
                     if LOGFILE.search(entry.name)]
        return [path for _, path in sorted(found, key=lambda item: item[0], reverse=True)]
    except OSError:                     # or one deleted before stat; the next poll asks again
        return []


def commanders(folder):
    """Yields (commander, their newest journal) of the RECENT newest journals in
    `folder`, last played first, each as soon as it is found. Not for the Tk
    thread: a cold disk is slow."""
    seen = set()                        # casefolded; the newest spelling is the one given
    for path in _by_age(folder)[:RECENT]:
        name = commander_of(path)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            yield name, path


def newest(folder, commander=None):
    """Path of the newest journal in `folder`, or None. With `commander`, the
    newest of that commander's among the RECENT newest; a file not yet naming one
    is passed over."""
    found = _by_age(folder)
    if not commander:
        return found[0] if found else None
    wanted = commander.casefold()
    return next((path for path in found[:RECENT]
                 if (commander_of(path) or "").casefold() == wanted), None)


class Journal:
    """The newest Journal.*.log in `folder`, tailed into `deliver`; only
    `commander`'s when one is given."""

    def __init__(self, folder, deliver, commander=None):
        self.folder = folder
        self.deliver = deliver
        self.commander = commander
        self.path = None
        self.pos = 0
        self.partial = b""          # a line without its newline yet
        self.cmdr = None
        self.running = False        # the last event read was not Shutdown
        self.state = dict.fromkeys(SYSTEM_KEYS)
        self._error = None

    def start(self):
        """Catch up on the newest file without delivering, then send StartUp.
        Returns the entries caught up on."""
        self.path = newest(self.folder, self.commander)
        logger.info(f"journal: {self.folder}, starting on {self.path}"
                    + (f", commander {self.commander}" if self.commander else ""))
        entries = self._read()
        for entry in entries:
            self._parse(entry)
        if self.cmdr is None and self.path:         # part 02+: no Commander, its part 01 has it
            self.cmdr = commander_of(self.path) or None
        if self.running:
            self._send(self._startup())
        return entries

    def poll(self):
        """Deliver what was written since the last poll, following a new file."""
        for entry in self._read():
            self._parse(entry)
            self._send(entry)
        latest = newest(self.folder, self.commander)
        if latest and (self.path is None
                       or os.path.normcase(latest) != os.path.normcase(self.path)):
            # Lines written to the old file between the read above and newest().
            for entry in self._read():
                self._parse(entry)
                self._send(entry)
            logger.info(f"journal: new file {latest}, was {self.path}")
            self.path, self.pos, self.partial = latest, 0, b""
            for entry in self._read():
                self._parse(entry)
                self._send(entry)

    def _read(self):
        """Entries from the complete lines after self.pos. A line that is not
        JSON is logged at debug and skipped."""
        if not self.path:
            return []
        try:
            with open(self.path, "rb") as handle:
                if os.fstat(handle.fileno()).st_size < self.pos:     # replaced, read again
                    self.pos, self.partial = 0, b""
                handle.seek(self.pos)
                data = handle.read()
        except OSError as err:
            if repr(err) != self._error:
                logger.warning(f"journal: cannot read {self.path}: {err}")
                self._error = repr(err)
            return []
        self._error = None
        self.pos += len(data)
        lines = (self.partial + data).split(b"\n")
        self.partial = lines.pop()
        entries = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line.decode("utf-8"))
            except ValueError as err:
                logger.debug(f"journal: skipped a line of {self.path}: {err}")
                continue
            if isinstance(entry, dict):
                entries.append(entry)
        return entries

    def _reset_system(self):
        for key in SYSTEM_KEYS:
            self.state[key] = None

    def _parse(self, entry):
        """monitor.parse_entry, for the fields journal_entry and StartUp carry."""
        event = entry.get("event")
        state = self.state
        if event == "Fileheader":
            self.cmdr = None
            self._reset_system()
        elif event == "Commander":
            self.cmdr = entry.get("Name")
        elif event == "LoadGame":
            self.cmdr = entry.get("Commander")
            self._reset_system()
        elif event in ("JoinACrew", "QuitACrew"):
            self._reset_system()
        elif event == "SupercruiseExit":
            station = entry.get("BodyType") == "Station"
            state["Body"] = None if station else entry.get("Body")
            state["BodyID"] = None if station else entry.get("BodyID")
        elif event in ("Location", "FSDJump", "CarrierJump"):
            state["Body"] = entry.get("Body") if event != "FSDJump" else None
            state["BodyID"] = entry.get("BodyID") if event != "FSDJump" else None
            state["SystemAddress"] = entry.get("SystemAddress")
            state["SystemName"] = entry.get("StarSystem")
        if event:
            self.running = event != "Shutdown"

    def _startup(self):
        """monitor.synthesize_startup_event, with the fields the plugin reads."""
        state = self.state
        entry = {"timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                 "event": "StartUp", "StarSystem": state["SystemName"],
                 "SystemAddress": state["SystemAddress"]}
        if state["Body"]:
            entry["Body"] = state["Body"]
            entry["BodyID"] = state["BodyID"]
        return entry

    def _send(self, entry):
        """One entry to `deliver`; a raise is logged, as EDMC does per plugin."""
        try:
            self.deliver(self.cmdr, False, self.state["SystemName"], None, entry, self.state)
        except Exception:
            logger.exception(f"journal: journal_entry raised on {entry.get('event')}")
