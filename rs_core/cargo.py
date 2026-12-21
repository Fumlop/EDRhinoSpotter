"""Tons in the Rhino and in the ship's hold, from the journal.

Journal 2026-09-21T211951: `Cargo` Vessel "SRV" Count is the Rhino's load after each ton;
`CargoTransfer` Direction "toship" moves tons into the hold and is followed by SRV Count 0;
DockSRV with 15 t aboard is followed by `Loadout` and `Cargo` Vessel "Ship" Count 171
(56 + 56 + 44 + 15 t). `Loadout` `CargoCapacity` is the hold. A login in the SRV writes neither
until DockSRV, so the hold is kept in config by rs_ui/minimap.py.

No tkinter - rs_ui/minimap.py feeds it.
"""

# The Rhino's cargo rack, t (user, 2026-12-21).
RHINO_T = 72


class Hold:
    """rhino: t in the SRV. used, capacity: t in the ship's hold and its size, None until read."""

    def __init__(self, used=None, capacity=None):
        self.rhino = 0
        self.used = used
        self.capacity = capacity

    def event(self, entry):
        """One journal entry. True when the hold (used, capacity) changed: the caller saves it."""
        event = entry.get("event")
        before = (self.used, self.capacity)
        if event == "Cargo" and isinstance(entry.get("Count"), int):
            if entry.get("Vessel") == "SRV":
                self.rhino = entry["Count"]
            elif entry.get("Vessel") == "Ship":
                self.used = entry["Count"]
        elif event == "Loadout" and isinstance(entry.get("CargoCapacity"), int):
            if entry["CargoCapacity"] != self.capacity:
                self.used = None         # another ship: unread until its Cargo Vessel "Ship"
            self.capacity = entry["CargoCapacity"]
        elif event == "CargoTransfer" and self.used is not None:
            for move in entry.get("Transfers") or ():
                count = move.get("Count") if isinstance(move, dict) else None
                if isinstance(count, int):
                    self.used += count if move.get("Direction") == "toship" else -count
            self.used = max(0, self.used)
        return (self.used, self.capacity) != before

    def free(self):
        """t free in the hold, or None while the hold is unread."""
        if self.used is None or not self.capacity:
            return None
        return max(0, self.capacity - self.used)
