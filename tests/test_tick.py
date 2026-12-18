"""The market-hours ticker (bot/tick.py): its time rules, its run loop and its gh calls."""
import json
import subprocess
from datetime import date, datetime, time as dtime, timedelta, timezone

from bot import tick
from bot.common import ET, ROOT

MON = date(2026, 12, 7)      # a Monday, winter time
SAT = date(2026, 12, 5)
JULY = date(2026, 7, 1)      # a Wednesday, summer time


def at(day, hour, minute, second=0):
    return datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=ET)


# ---- time rules ----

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


def test_no_tick_reason_tells_the_three_cases_apart():
    assert "weekend" in tick.no_tick_reason(at(SAT, 11, 0))
    assert "before 08:00 ET" in tick.no_tick_reason(at(MON, 3, 47))
    assert "last tick has passed" in tick.no_tick_reason(at(MON, 16, 27))


def test_needs_handover_only_when_the_last_tick_is_out_of_reach():
    assert tick.needs_handover(at(MON, 8, 0))
    assert tick.needs_handover(at(MON, 8, 50))
    assert tick.needs_handover(at(MON, 10, 32))         # limit 15:52, one minute short
    assert not tick.needs_handover(at(MON, 10, 33))     # limit 15:53: reaches the last tick
    assert not tick.needs_handover(at(MON, 12, 54))     # an afternoon successor
    assert not tick.needs_handover(at(SAT, 9, 0))


def test_plan_wait_limit_stop():
    started = at(MON, 8, 50)                            # time limit 14:10
    assert tick.plan(at(MON, 8, 50), started) == ("wait", at(MON, 9, 38))
    assert tick.plan(at(MON, 14, 0), started) == ("wait", at(MON, 14, 8))
    assert tick.plan(at(MON, 14, 8, 1), started) == ("limit", at(MON, 14, 23))
    assert tick.plan(at(MON, 16, 0), started) == ("stop", None)


def test_handover_due():
    started = at(MON, 8, 50)                            # tries from 12:50
    assert not tick.handover_due(at(MON, 12, 38, 1), started)
    assert tick.handover_due(at(MON, 12, 53, 1), started)
    assert tick.handover_due(at(MON, 14, 8, 1), started)
    assert not tick.handover_due(at(MON, 15, 53, 1), started)                 # no tick left
    assert not tick.handover_due(at(MON, 15, 8, 1), at(MON, 11, 0))           # reaches the close itself
    # Exactly four hours in is due; a second earlier is not.
    assert not tick.handover_due(at(MON, 12, 52, 59), at(MON, 8, 53))
    assert tick.handover_due(at(MON, 12, 53), at(MON, 8, 53))


# ---- the run loop ----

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


def run_with(start, cycle_result=None, handover_result=None):
    """Run the ticker on a fake clock. Returns (exit code, cycle tick times that were
    started, times a handover was tried, clock)."""
    clock = Clock(start)
    cycles, tried, handovers = [], [], []

    def cycle_fn():
        tried.append(clock.now)
        result = cycle_result(len(tried)) if cycle_result else "started"
        if result == "started":
            cycles.append(clock.now)
        return result

    def handover_fn():
        handovers.append(clock.now)
        return handover_result(len(handovers)) if handover_result else True

    code = tick.run(now_fn=clock, sleep_fn=clock.sleep, cycle_fn=cycle_fn, handover_fn=handover_fn)
    return code, cycles, handovers, clock


def test_run_starts_a_cycle_on_each_remaining_tick_then_stops():
    code, cycles, handovers, _ = run_with(at(MON, 15, 30))
    assert code == 0 and handovers == []
    assert [c.time() for c in cycles] == [dtime(15, 38), dtime(15, 53)]


def test_run_exits_at_once_outside_the_day():
    for start in (at(MON, 3, 47), at(MON, 16, 27), at(SAT, 11, 0)):
        code, cycles, handovers, clock = run_with(start)
        assert code == 0 and cycles == [] and handovers == [] and clock.slept == 0


def test_run_waits_for_the_open_from_a_morning_start():
    _, cycles, _, _ = run_with(at(MON, 8, 50))
    assert cycles[0].time() == dtime(9, 38)


def test_a_morning_run_hands_over_right_after_the_1253_tick():
    code, cycles, handovers, _ = run_with(at(MON, 8, 50))
    assert code == 0
    assert cycles[0].time() == dtime(9, 38) and cycles[-1].time() == dtime(12, 53)
    assert len(cycles) == 14
    assert [h.time() for h in handovers] == [dtime(12, 53)]       # the cycle first, then the handover


def test_two_runs_cover_every_tick_exactly_once():
    for start in (at(MON, 8, 0), at(MON, 8, 50), at(MON, 9, 45), at(MON, 10, 22)):
        _, first, _, clock = run_with(start)
        _, second, handovers, _ = run_with(clock.now + timedelta(seconds=40))   # the successor's start
        expected = [t for t in tick.ticks_for(MON) if t >= start]
        assert first + second == expected
        assert handovers == []                                    # the successor finishes the day


def test_a_late_morning_run_finishes_the_day_by_itself():
    code, cycles, handovers, _ = run_with(at(MON, 10, 33))
    assert code == 0 and handovers == []
    assert cycles[-1].time() == dtime(15, 53)


def test_a_failed_handover_keeps_ticking_and_retries_after_every_tick():
    code, cycles, handovers, _ = run_with(at(MON, 8, 50), handover_result=lambda n: n == 3)
    assert code == 0
    assert [h.time() for h in handovers] == [dtime(12, 53), dtime(13, 8), dtime(13, 23)]
    assert cycles[-1].time() == dtime(13, 23)                     # nothing skipped on the way


def test_no_successor_by_the_time_limit_ends_red_and_never_overruns():
    code, cycles, handovers, clock = run_with(at(MON, 8, 50), handover_result=lambda n: False)
    assert code == 1                                              # a visible failure, not a silent gap
    assert cycles == [t for t in tick.ticks_for(MON) if t <= at(MON, 14, 8)]
    # After each tick from 12:53 to 14:08, and once more at the limit.
    assert len(handovers) == 7
    assert clock.now - at(MON, 8, 50) <= tick.HARD_LIMIT          # inside tick.yml's 340-minute cap


def test_the_time_limit_try_can_still_hand_over():
    code, _, handovers, _ = run_with(at(MON, 8, 50), handover_result=lambda n: n == 7)
    assert code == 0 and len(handovers) == 7


def test_a_skipped_tick_does_not_stop_the_ticker_or_turn_it_red():
    code, cycles, _, _ = run_with(at(MON, 15, 0), cycle_result=lambda n: "skipped" if n == 1 else "started")
    assert code == 0
    assert [c.time() for c in cycles] == [dtime(15, 23), dtime(15, 38), dtime(15, 53)]


def test_a_tick_that_could_not_start_its_cycle_turns_the_run_red_but_does_not_stop_it():
    code, cycles, _, _ = run_with(at(MON, 15, 0), cycle_result=lambda n: "failed" if n == 1 else "started")
    assert code == 1                                              # green means no tick was lost
    assert [c.time() for c in cycles] == [dtime(15, 23), dtime(15, 38), dtime(15, 53)]


def test_a_run_with_a_lost_tick_still_hands_over_and_ends_red():
    code, cycles, handovers, _ = run_with(at(MON, 8, 50), cycle_result=lambda n: "failed" if n == 2 else "started")
    assert code == 1 and len(handovers) == 1
    assert cycles[-1].time() == dtime(12, 53) and len(cycles) == 13


# ---- gh calls ----

class FakeGh:
    """Stands in for tick._gh: answers run listings from `runs` and records starts."""
    def __init__(self, runs=(), start_ok=True, list_ok=True, appear_after=None):
        self.runs = runs if callable(runs) else list(runs)
        self.start_ok = start_ok          # True, False or a list of results, one per start
        self.list_ok = list_ok
        self.appear_after = appear_after  # (listing number, run) that shows up from that listing on
        self.starts, self.lists = [], 0

    def __call__(self, args, timeout=None):
        if args[0] == "api":
            self.lists += 1
            if not self.list_ok:
                return False, "HTTP 502"
            runs = list(self.runs(self.lists) if callable(self.runs) else self.runs)
            if self.appear_after and self.starts and self.lists >= self.appear_after[0]:
                runs.append(self.appear_after[1])
            wanted = args[1].split("/actions/workflows/")[1].split("/")[0] if "/actions/workflows/" in args[1] else None
            if wanted:
                runs = [r for r in runs if r["path"].endswith("/" + wanted)]
            return True, json.dumps({"workflow_runs": runs})
        self.starts.append(args)
        ok = self.start_ok.pop(0) if isinstance(self.start_ok, list) else self.start_ok
        return (True, "") if ok else (False, "HTTP 500")


def a_run(workflow, status, run_id=1):
    return {"path": f".github/workflows/{workflow}", "status": status, "id": run_id}


def no_sleep(_seconds):
    pass


def test_list_runs_reads_file_status_and_id():
    gh = FakeGh([a_run("trade.yml", "queued", 7), a_run("learn.yml", "completed", 8)])
    assert tick.list_runs(gh=gh) == [("trade.yml", "queued", "7"), ("learn.yml", "completed", "8")]


def test_list_runs_is_none_when_github_cannot_be_asked():
    assert tick.list_runs(gh=FakeGh(list_ok=False)) is None
    assert tick.list_runs(gh=lambda args, timeout=None: (True, "not json")) is None
    assert tick.list_runs(gh=lambda args, timeout=None: (True, "{}")) is None


def test_a_waiting_trade_or_scan_run_is_seen():
    for workflow in ("trade.yml", "scan.yml"):
        for status in ("queued", "pending", "waiting", "requested"):
            assert tick.trading_run_waiting(FakeGh([a_run(workflow, status, 5)])) == f"{workflow} run 5 ({status})"


def test_running_finished_and_other_workflows_are_not_waiting_trading_runs():
    runs = [a_run("trade.yml", "in_progress"), a_run("scan.yml", "completed"),
            a_run("tick.yml", "pending"), a_run("learn.yml", "queued")]
    assert tick.trading_run_waiting(FakeGh(runs)) is None
    assert tick.trading_run_waiting(FakeGh(list_ok=False)) is None  # cannot tell: start the cycle


def test_list_runs_reads_a_path_with_a_ref_after_it():
    gh = FakeGh([{"path": ".github/workflows/scan.yml@main", "status": "pending", "id": 3}])
    assert tick.list_runs(gh=gh) == [("scan.yml", "pending", "3")]
    assert tick.trading_run_waiting(gh) == "scan.yml run 3 (pending)"


def test_a_tick_never_starts_on_top_of_a_waiting_run():
    pauses = []
    gh = FakeGh([a_run("trade.yml", "in_progress"), a_run("trade.yml", "pending", 2)])   # e.g. a flatten
    assert tick.start_cycle(pauses.append, gh) == "skipped"
    assert gh.starts == []                                          # nothing sent that could cancel it
    assert pauses == [tick.WAIT_STEP] * tick.WAIT_CHECKS            # it stood back for two minutes first


def test_a_held_back_cycle_is_started_once_the_waiting_run_is_under_way():
    # A scan (which may not trade at all) waits at the first two looks, then runs.
    def runs(listing):
        return [a_run("scan.yml", "pending" if listing <= 2 else "in_progress", 4)]

    pauses = []
    gh = FakeGh(runs)
    assert tick.start_cycle(pauses.append, gh) == "started"
    assert len(gh.starts) == 1 and pauses == [tick.WAIT_STEP, tick.WAIT_STEP]


def test_a_tick_starts_one_cycle_on_main(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", "someone/investor-bot")
    gh = FakeGh([a_run("trade.yml", "in_progress")])                # a running cycle is no obstacle
    assert tick.start_cycle(no_sleep, gh) == "started"
    assert gh.starts == [["workflow", "run", "trade.yml", "--ref", "main", "-R", "someone/investor-bot",
                          "-f", "command=cycle"]]


def test_a_failed_start_is_retried_after_a_pause():
    pauses = []
    gh = FakeGh(start_ok=[False, True])
    assert tick.start_cycle(pauses.append, gh) == "started"
    assert len(gh.starts) == 2 and pauses == [tick.RETRY_WAIT]


def test_repeated_failed_starts_give_up_until_the_next_tick():
    pauses = []
    gh = FakeGh(start_ok=False)
    assert tick.start_cycle(pauses.append, gh) == "failed"
    assert len(gh.starts) == tick.TRIES and pauses == [tick.RETRY_WAIT] * (tick.TRIES - 1)


def test_a_start_that_is_seen_in_the_queue_after_all_is_not_sent_twice():
    # gh reported a failure (a timeout), but the run is in the queue at the retry's check.
    gh = FakeGh(start_ok=False, appear_after=(2, a_run("trade.yml", "queued", 9)))
    assert tick.start_cycle(no_sleep, gh) == "skipped"
    assert len(gh.starts) == 1


def test_successor_waiting_ignores_this_run_and_finished_runs(monkeypatch):
    monkeypatch.setenv("GITHUB_RUN_ID", "100")
    mine = a_run("tick.yml", "in_progress", 100)
    assert not tick.successor_waiting(FakeGh([mine, a_run("tick.yml", "completed", 90)]))
    assert tick.successor_waiting(FakeGh([mine, a_run("tick.yml", "pending", 101)]))
    assert not tick.successor_waiting(FakeGh([mine, a_run("trade.yml", "pending", 102)]))
    assert not tick.successor_waiting(FakeGh(list_ok=False))


def test_hand_over_uses_a_run_that_is_already_waiting(monkeypatch):
    monkeypatch.setenv("GITHUB_RUN_ID", "100")
    gh = FakeGh([a_run("tick.yml", "in_progress", 100), a_run("tick.yml", "pending", 101)])
    assert tick.hand_over(no_sleep, gh) is True
    assert gh.starts == []


def test_hand_over_starts_the_next_run_and_waits_to_see_it(monkeypatch):
    monkeypatch.setenv("GITHUB_RUN_ID", "100")
    pauses = []
    gh = FakeGh([a_run("tick.yml", "in_progress", 100)], appear_after=(3, a_run("tick.yml", "pending", 101)))
    assert tick.hand_over(pauses.append, gh) is True
    assert [s[:3] for s in gh.starts] == [["workflow", "run", "tick.yml"]]
    assert pauses == [tick.CONFIRM_WAIT, tick.CONFIRM_WAIT]         # seen at the second look


def test_hand_over_is_not_done_when_the_next_run_never_shows(monkeypatch):
    monkeypatch.setenv("GITHUB_RUN_ID", "100")
    gh = FakeGh([a_run("tick.yml", "in_progress", 100)])            # accepted, but never listed
    assert tick.hand_over(no_sleep, gh) is False
    assert len(gh.starts) == tick.TRIES


def test_hand_over_fails_when_the_start_is_refused(monkeypatch):
    monkeypatch.setenv("GITHUB_RUN_ID", "100")
    gh = FakeGh([a_run("tick.yml", "in_progress", 100)], start_ok=False)
    assert tick.hand_over(no_sleep, gh) is False


def test_gh_reports_a_timeout_as_a_failure(monkeypatch):
    def hang(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout"))

    monkeypatch.setattr(tick.subprocess, "run", hang)
    ok, reason = tick._gh(["workflow", "run", "trade.yml"])
    assert ok is False and "timed out" in reason


def test_dry_run_calls_no_gh(monkeypatch):
    monkeypatch.setenv("TICK_DRY_RUN", "1")
    monkeypatch.setattr(tick.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("gh called")))
    assert tick.start_cycle(no_sleep) == "started"
    assert tick.hand_over(no_sleep) is True


# ---- the worst case against GitHub's clock ----

def worst_case_run(start):
    """Run the real tick and handover code with every gh call hanging to its timeout:
    each tick first stands back for a waiting run as long as it may, then has every start
    refused; the next ticker run is accepted but never shows up. Returns (exit code,
    clock, times a trade start was attempted)."""
    clock = Clock(start)
    plain_lists, attempts = [0], []

    def gh(args, timeout=None):
        if args[0] != "api" and args[2] == "trade.yml":
            attempts.append(clock.now)
        clock.sleep(timeout or tick.GH_TIMEOUT)
        if args[0] != "api":
            return (False, "HTTP 500") if args[2] == "trade.yml" else (True, "")
        if "/actions/workflows/" in args[1]:
            return True, json.dumps({"workflow_runs": []})
        n = plain_lists[0]
        plain_lists[0] += 1
        waiting = n % (tick.WAIT_CHECKS + tick.TRIES) < tick.WAIT_CHECKS
        return True, json.dumps({"workflow_runs": [a_run("trade.yml", "pending", 2)] if waiting else []})

    code = tick.run(now_fn=clock, sleep_fn=clock.sleep,
                    cycle_fn=lambda: tick.start_cycle(clock.sleep, gh),
                    handover_fn=lambda: tick.hand_over(clock.sleep, gh))
    return code, clock, attempts


def test_no_start_time_can_overrun_the_job_cap_even_when_every_gh_call_hangs():
    setup = timedelta(minutes=2)                                    # checkout before the script starts
    start = at(MON, 8, 0)
    while start <= at(MON, 15, 53):
        code, clock, _ = worst_case_run(start)
        assert code == 1
        assert clock.now - start <= tick.JOB_CAP - setup, start
        start += timedelta(minutes=1)


def test_the_last_ticks_cycle_is_always_tried_inside_the_core_window():
    _, _, attempts = worst_case_run(at(MON, 15, 50))
    assert len(attempts) == tick.TRIES
    assert all(at(MON, 15, 53) <= a < at(MON, 15, 58) for a in attempts)


def test_tick_yml_caps_the_job_where_the_code_expects():
    text = (ROOT / ".github" / "workflows" / "tick.yml").read_text()
    assert f"timeout-minutes: {int(tick.JOB_CAP.total_seconds() // 60)}" in text
