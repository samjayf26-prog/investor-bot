"""The market-hours ticker's time rules (bot/tick.py)."""
from datetime import date, datetime, time as dtime, timedelta, timezone

from bot import tick
from bot.common import ET

MON = date(2026, 12, 7)      # a Monday, winter time
SAT = date(2026, 12, 5)
JULY = date(2026, 7, 1)      # a Wednesday, summer time


def at(day, hour, minute, second=0):
    return datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=ET)


def test_ticks_cover_the_session_every_15_minutes():
    ticks = tick.ticks_for(MON)
    assert ticks[0] == at(MON, 9, 38) and ticks[-1] == at(MON, 15, 53)
    assert len(ticks) == 26
    gaps = {(b - a) for a, b in zip(ticks, ticks[1:])}
    assert gaps == {timedelta(minutes=15)}


def test_no_ticks_at_the_weekend():
    assert tick.ticks_for(SAT) == []
    assert tick.next_tick(at(SAT, 10, 0)) is None


def test_two_ticks_inside_the_core_window_on_normal_and_early_close_days():
    times = [t.time() for t in tick.ticks_for(MON)]
    assert [t for t in times if dtime(15, 35) <= t <= dtime(15, 58)] == [dtime(15, 38), dtime(15, 53)]
    assert [t for t in times if dtime(12, 35) <= t <= dtime(12, 58)] == [dtime(12, 38), dtime(12, 53)]


def test_no_tick_when_the_hourly_scan_starts():
    assert all(t.minute != 50 for t in tick.ticks_for(MON))


def test_ticks_follow_new_york_time_in_both_seasons():
    assert tick.ticks_for(MON)[0].astimezone(timezone.utc).hour == 14     # EST
    assert tick.ticks_for(JULY)[0].astimezone(timezone.utc).hour == 13    # EDT


def test_next_tick():
    assert tick.next_tick(at(MON, 7, 59)) is None                 # too early: do not hold a runner
    assert tick.next_tick(at(MON, 8, 50)) == at(MON, 9, 38)
    assert tick.next_tick(at(MON, 9, 38)) == at(MON, 9, 38)       # exactly on a tick
    assert tick.next_tick(at(MON, 9, 38, 1)) == at(MON, 9, 53)
    assert tick.next_tick(at(MON, 15, 53, 1)) is None             # the day is over


def test_next_tick_accepts_utc_input():
    utc = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)      # 10:00 ET
    assert tick.next_tick(utc) == at(MON, 10, 8)


def test_plan_wait_handoff_stop():
    started = at(MON, 8, 50)
    assert tick.plan(at(MON, 8, 50), started) == ("wait", at(MON, 9, 38))
    # The limit is 300 minutes from the start (13:50): the 13:38 tick is this run's last.
    assert tick.plan(at(MON, 13, 30), started) == ("wait", at(MON, 13, 38))
    assert tick.plan(at(MON, 13, 38, 1), started) == ("handoff", at(MON, 13, 53))
    assert tick.plan(at(MON, 16, 0), started) == ("stop", None)


class Clock:
    """A fake clock: sleeping moves it forward."""
    def __init__(self, start):
        self.now = start
        self.slept = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.slept += seconds
        self.now += timedelta(seconds=seconds)


def run_with(start, start_results=None):
    clock = Clock(start)
    calls = []

    def start_fn(workflow, fields=()):
        calls.append((workflow, tuple(fields), clock.now))
        if start_results is None:
            return True
        return start_results(workflow, len(calls))

    code = tick.run(now_fn=clock, sleep_fn=clock.sleep, start_fn=start_fn)
    return code, calls, clock


def test_run_starts_a_cycle_on_each_remaining_tick_then_stops():
    code, calls, clock = run_with(at(MON, 15, 30))
    assert code == 0
    assert [(w, f) for w, f, _ in calls] == [("trade.yml", ("command=cycle",))] * 2
    assert [when.time() for _, _, when in calls] == [dtime(15, 38), dtime(15, 53)]


def test_run_exits_at_once_outside_the_day():
    for start in (at(MON, 3, 47), at(MON, 16, 27), at(SAT, 11, 0)):
        code, calls, clock = run_with(start)
        assert code == 0 and calls == [] and clock.slept == 0


def test_run_waits_for_the_open_from_a_morning_start():
    code, calls, _ = run_with(at(MON, 8, 50))
    first = calls[0]
    assert first[0] == "trade.yml" and first[2].time() == dtime(9, 38)


def test_run_hands_over_before_the_time_limit():
    code, calls, _ = run_with(at(MON, 8, 50))
    assert code == 0
    assert calls[-1][0] == "tick.yml" and calls[-1][1] == ()
    cycles = [when.time() for w, _, when in calls if w == "trade.yml"]
    assert cycles[0] == dtime(9, 38) and cycles[-1] == dtime(13, 38)
    assert len(cycles) == 17


def test_two_runs_cover_every_tick_exactly_once():
    _, first, clock = run_with(at(MON, 8, 50))
    _, second, _ = run_with(clock.now + timedelta(seconds=40))      # the successor's start
    cycles = [when for w, _, when in first + second if w == "trade.yml"]
    assert cycles == tick.ticks_for(MON)
    assert second[-1][0] == "trade.yml"                             # no further handover needed


def test_run_keeps_ticking_when_the_handover_cannot_be_started():
    def results(workflow, _n):
        return workflow != "tick.yml"

    code, calls, _ = run_with(at(MON, 8, 50), results)
    cycles = [when for w, _, when in calls if w == "trade.yml"]
    assert cycles == tick.ticks_for(MON)                            # nothing skipped
    assert sum(1 for w, _, _ in calls if w == "tick.yml") >= 1


def test_a_failed_cycle_start_does_not_stop_the_ticker():
    def results(workflow, n):
        return n != 1                                               # the first start fails

    code, calls, _ = run_with(at(MON, 15, 30), results)
    assert code == 0 and len(calls) == 2


def test_dry_run_starts_nothing(monkeypatch):
    monkeypatch.setenv("TICK_DRY_RUN", "1")
    monkeypatch.setattr(tick.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("gh called")))
    assert tick.start_workflow("trade.yml", ("command=cycle",)) is True
