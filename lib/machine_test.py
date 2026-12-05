#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""The machine functions' parsers (run by fk verify), on real log shapes that broke them before."""
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))
import machine

EPOCH = datetime(2026, 1, 1).astimezone()


def test_battery_readings_skip_a_cut_off_line():
    # pmset sometimes cuts a line after "Charge:"; the next line's year must not become a charge
    log = ("2026-12-02 20:29:09 -0500 DarkWake  due to wifibt Using BATT (Charge:41%) 6 secs\n"
           "2026-12-02 20:29:11 -0500 Assertions  Summary- [System: PrevIdle] Using Batt(Charge:          \n"
           "2026-12-02 20:29:15 -0500 Sleep  Entering Sleep Using Batt (Charge:40%) 48 secs\n"
           "2026-12-02 20:40:00 -0500 Assertions  Summary- [System: PrevIdle] Using AC(Charge: 40)\n")
    assert [(c, s) for _, c, s in machine.readings(log, EPOCH)] == [(41, "battery"), (40, "battery"), (40, "ac")]


def test_battery_readings_start_and_repeats():
    log = "".join(f"2026-12-0{d} 10:00:00 -0500 X Using Batt(Charge: 50)\n" for d in (1, 2, 3))
    assert len(machine.readings(log, EPOCH)) == 1
    assert machine.readings(log, datetime(2027, 1, 1).astimezone()) == []


def test_ps_times():
    assert machine.secs("05:07") == 307
    assert machine.secs("1:00:00") == 3600
    assert machine.secs("2-03:00:00") == 2 * 86400 + 3 * 3600
    assert machine.secs("75:58.33") == 75 * 60 + 58.33


def test_windows():
    assert abs((datetime.now().astimezone() - machine.since("24h")) - timedelta(hours=24)) < timedelta(seconds=5)
    assert machine.since("today").hour == 0


def test_call_cost():
    u = {"input_tokens": 1_000_000, "output_tokens": 1_000_000}
    assert machine.call_cost("claude-opus-5-5", u) == 24
    assert machine.call_cost("claude-opus-5-5", {**u, "speed": "fast"}) == 48
    assert machine.call_cost("claude-opus-5-5", {"cache_read_input_tokens": 1_000_000,
                                                 "cache_creation": {"ephemeral_5m_input_tokens": 1_000_000}}) == 0.2 + 5
    assert machine.call_cost("some-other-model", u) is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("pass ", name)
