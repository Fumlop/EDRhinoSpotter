r"""The journal feed EDMC hands to journal_entry, for standalone.py.

Follows EDMC 6.1.2 monitor.py (read from its bytecode):
- newest file: LOGFILE among the folder's names, max by ctime. Started with
  --commander NAME: the newest one whose Commander or LoadGame names NAME, so a
  second commander logged in briefly (e.g. for a carrier jump) is not followed.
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
HEAD_LINES = 20                 # Commander and LoadGame come right after Fileheader

_commanders = {}                # path -> casefolded commander, "" for a head without one


def commander_of(path):
    """The casefolded commander a journal is for, "" when its first HEAD_LINES
    lines name none, None while the game has not written them yet. Only an
    answer is kept: an unknown file is read again on the next poll."""
    if path in _commanders:
        return _commanders[path]
    try:
        with open(path, "rb") as handle:
            lines = handle.read(64 * 1024).split(b"\n")[:-1]   # the last one may be half
    except OSError:
        return None
    for line in lines[:HEAD_LINES]:
        try:
            entry = json.loads(line.decode("utf-8"))
        except ValueError:
            continue
        if not isinstance(entry, dict):
            continue
        name = (entry.get("Name") if entry.get("event") == "Commander"
                else entry.get("Commander") if entry.get("event") == "LoadGame" else None)
        if isinstance(name, str):
            _commanders[path] = name.casefold()
            return _commanders[path]
    if len(lines) >= HEAD_LINES:
        _commanders[path] = ""
        return ""
    return None


def newest(folder, commander=None):
    """Path of the newest journal in `folder`, or None. With `commander`, the
    newest of that commander's; a file not yet naming one is passed over."""
    try:
        names = [name for name in os.listdir(folder) if LOGFILE.search(name)]
    except OSError:
        return None
    if not names:
        return None
    try:
        found = sorted((os.path.join(folder, name) for name in names),
                       key=os.path.getctime, reverse=True)
    except OSError:                     # deleted between listdir and getctime; the next poll asks again
        return None
    if not commander:
        return found[0]
    return next((path for path in found if commander_of(path) == commander.casefold()), None)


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
        """Catch up on the newest file without delivering, then send StartUp."""
        self.path = newest(self.folder, self.commander)
        logger.info(f"journal: {self.folder}, starting on {self.path}"
                    + (f", commander {self.commander}" if self.commander else ""))
        for entry in self._read():
            self._parse(entry)
        if self.running:
            self._send(self._startup())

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
