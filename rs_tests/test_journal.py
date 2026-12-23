"""--commander: the standalone feed follows one commander's journals.

Real files in tmp_path, ctime set by writing them in order, so newest() picks
by the same clock the game's files are picked by.
"""

import json
import time

import pytest

from rs_standalone import journal


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    """The commander of a file is kept for the process; each test is a start."""
    monkeypatch.setattr(journal, "_commanders", {})


def write(folder, stamp, *events):
    """Journal.<stamp>.01.log holding `events` (dicts), one line each. A pause
    first, so each file's ctime is later than the one before."""
    time.sleep(0.02)
    path = folder / f"Journal.{stamp}.01.log"
    path.write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")
    return str(path)


def head(cmdr):
    return ({"event": "Fileheader"}, {"event": "Commander", "Name": cmdr},
            {"event": "LoadGame", "Commander": cmdr})


class TestNewest:

    def test_without_a_commander_the_newest_file(self, tmp_path):
        write(tmp_path, "2026-12-23T100000", *head("Miner"))
        hauler = write(tmp_path, "2026-12-23T110000", *head("Hauler"))
        assert journal.newest(str(tmp_path)) == hauler

    def test_the_commanders_newest_not_the_folders(self, tmp_path):
        miner = write(tmp_path, "2026-12-23T100000", *head("Miner"))
        write(tmp_path, "2026-12-23T110000", *head("Hauler"))
        assert journal.newest(str(tmp_path), "Miner") == miner

    def test_name_case_does_not_matter(self, tmp_path):
        miner = write(tmp_path, "2026-12-23T100000", *head("Miner"))
        assert journal.newest(str(tmp_path), "MINER") == miner

    def test_no_file_of_the_commander(self, tmp_path):
        write(tmp_path, "2026-12-23T100000", *head("Hauler"))
        assert journal.newest(str(tmp_path), "Miner") is None

    def test_a_new_file_counts_once_it_names_the_commander(self, tmp_path):
        """The game writes Fileheader first: until the Commander line, the old
        file is kept, and the new one is read again on the next call."""
        old = write(tmp_path, "2026-12-23T100000", *head("Miner"))
        new = write(tmp_path, "2026-12-23T110000", {"event": "Fileheader"})
        assert journal.newest(str(tmp_path), "Miner") == old
        with open(new, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"event": "Commander", "Name": "Miner"}) + "\n")
        assert journal.newest(str(tmp_path), "Miner") == new

    def test_a_half_written_line_is_not_read(self, tmp_path):
        path = write(tmp_path, "2026-12-23T100000", {"event": "Fileheader"})
        with open(path, "a", encoding="utf-8") as handle:
            handle.write('{"event": "Commander", "Name": "Mi')
        assert journal.commander_of(path) is None
        assert path not in journal._commanders

    def test_a_long_head_without_one_is_given_up(self, tmp_path):
        path = write(tmp_path, "2026-12-23T100000",
                     *({"event": "Music"} for _ in range(journal.HEAD_LINES)))
        assert journal.commander_of(path) == ""


class TestJournal:

    def test_another_commanders_session_is_not_followed(self, tmp_path):
        """Miner plays, Hauler logs in for a carrier jump and out again: the
        feed stays on Miner's file and keeps delivering what is written to it."""
        miner = write(tmp_path, "2026-12-23T100000", *head("Miner"))
        delivered = []
        feed = journal.Journal(str(tmp_path), lambda cmdr, *rest: delivered.append(cmdr),
                               commander="Miner")
        feed.start()
        write(tmp_path, "2026-12-23T110000", *head("Hauler"))
        with open(miner, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"event": "Music"}) + "\n")
        feed.poll()
        assert feed.path == miner
        assert delivered and set(delivered) == {"Miner"}
