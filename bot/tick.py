"""Market-hours ticker (tick.yml): starts a trade cycle every 15 minutes.

GitHub fires this repository's cron about once a day and hours late, so trade.yml's own
15-minute schedule cannot be relied on for the stop checks or for the core's 15:35-15:58 ET
window. This module is one long, cheap job that sleeps to each quarter-hour tick and asks
GitHub to start trade.yml (command=cycle) on main. It holds no keys and never trades: the
trade workflow decides everything, including "market is closed" on a holiday or after an
early close.

Two things it is careful about:
- trade.yml and scan.yml share one concurrency group that keeps a single waiting run, so a
  new start would cancel a run already waiting there (a `flatten`, a scan). A tick holds
  its cycle back while it can see a trade or scan run waiting, starts it once that run is
  under way, and gives the tick up after two minutes.
- GitHub ends a job after six hours and the day's ticks span 6 h 15 min, so a morning run
  hands over to a fresh run in the early afternoon. It leaves only when GitHub shows the
  next run waiting behind it, keeps ticking and retries after every tick when that fails,
  and ends red (exit 1) if it reaches its own time limit with no successor.
A run also ends red when any tick's cycle could not be started, so a green run means every
tick either started a cycle or stood back for a run that was already waiting.

Every time rule is a pure function below (ticks_for, next_tick, plan, handover_due) and is
tested in tests/test_tick.py; the rest sleeps and shells out to `gh`.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, time as dtime, timedelta

from .common import ET, log

# Minutes of each hour, New York time. Two ticks land inside the core's window on a normal
# day (15:38, 15:53) and on an early-close day (12:38, 12:53), and none lands at :50, when
# the hourly scan is started.
TICK_MINUTES = (8, 23, 38, 53)
FIRST_TICK = dtime(9, 38)
LAST_TICK = dtime(15, 53)
# A start before this exits at once instead of holding a runner until the open.
EARLIEST_START = dtime(8, 0)
# A run that cannot reach the day's last tick starts trying to hand over this long after it
# started, right after a tick, so the next run has a quarter of an hour to come up.
HANDOVER_AFTER = timedelta(minutes=240)
# No tick is waited for beyond this. tick.yml caps the job at 340 minutes; the last tick's
# cycle and two handover attempts can take about 14 minutes when every gh call hangs to its
# timeout (tests/test_tick.py runs that worst case against the cap).
HARD_LIMIT = timedelta(minutes=320)
JOB_CAP = timedelta(minutes=340)

TRADE_WORKFLOW = "trade.yml"
TICK_WORKFLOW = "tick.yml"
# The workflows in trade.yml's concurrency group ("trading").
TRADING_GROUP = ("trade.yml", "scan.yml")

# Kept short so the 15:53 tick's cycle is always started inside the core's window (by
# 15:58): three tries of (list 10 s + start 20 s) with 10 s pauses is under two minutes at
# worst, after at most two minutes of standing back for a waiting run.
GH_TIMEOUT = 20
LIST_TIMEOUT = 10
TRIES = 3
RETRY_WAIT = 10
WAIT_CHECKS = 6
WAIT_STEP = 20
CONFIRM_CHECKS = 4
CONFIRM_WAIT = 5


# ---- time rules (pure) ----

def ticks_for(day):
    """Every tick of one calendar day as New York datetimes; none at the weekend."""
    if day.weekday() >= 5:
        return []
    out = []
    for hour in range(FIRST_TICK.hour, LAST_TICK.hour + 1):
        for minute in TICK_MINUTES:
            at = dtime(hour, minute)
            if FIRST_TICK <= at <= LAST_TICK:
                out.append(datetime.combine(day, at, tzinfo=ET))
    return out


def next_tick(now):
    """The first tick at or after `now` on the same New York day, or None when the day's
    ticks are over, it is the weekend, or it is too early to wait for the open."""
    now = now.astimezone(ET)
    if now.time() < EARLIEST_START:
        return None
    for tick in ticks_for(now.date()):
        if tick >= now:
            return tick
    return None


def no_tick_reason(now):
    """Why next_tick(now) is None, in words for the run log."""
    now = now.astimezone(ET)
    if now.weekday() >= 5:
        return "it is the weekend"
    if now.time() < EARLIEST_START:
        return (f"it is before {EARLIEST_START.strftime('%H:%M')} ET, too early to wait for the "
                "open; start the ticker again after that")
    return "the day's last tick has passed"


def needs_handover(started):
    """True when a run started at `started` cannot reach the day's last tick in its limit."""
    started = started.astimezone(ET)
    ticks = ticks_for(started.date())
    return bool(ticks) and ticks[-1] > started + HARD_LIMIT


def plan(now, started):
    """What a run does next: ("stop", None) when no tick is left today, ("limit", tick) when
    the next tick falls after this run's time limit, else ("wait", tick)."""
    tick = next_tick(now)
    if tick is None:
        return "stop", None
    if tick > started.astimezone(ET) + HARD_LIMIT:
        return "limit", tick
    return "wait", tick


def handover_due(now, started):
    """After a tick: True when a tick is still left today, this run cannot reach the last
    one, and it has run long enough to hand over."""
    if next_tick(now) is None or not needs_handover(started):
        return False
    return now.astimezone(ET) - started.astimezone(ET) >= HANDOVER_AFTER


# ---- GitHub (through the gh CLI) ----

def _dry_run():
    return bool(os.environ.get("TICK_DRY_RUN"))


def _gh(args, timeout=GH_TIMEOUT):
    """Run one gh command. (True, its output) or (False, a short reason)."""
    try:
        done = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)[:200]
    if done.returncode == 0:
        return True, done.stdout
    return False, (done.stderr or done.stdout).strip()[:200]


def dispatch(workflow, fields=(), gh=_gh):
    """Ask GitHub to start a workflow on main. True when GitHub accepted the request."""
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    cmd = ["workflow", "run", workflow, "--ref", "main"]
    if repo:
        cmd += ["-R", repo]
    for field in fields:
        cmd += ["-f", field]
    if _dry_run():
        log(f"dry run: gh {' '.join(cmd)}")
        return True
    ok, out = gh(cmd)
    if not ok:
        log(f"could not start {workflow}: {out}")
    return ok


def list_runs(workflow=None, gh=_gh):
    """Recent runs as (workflow file, status, run id), or None when GitHub could not be
    asked. With `workflow`, that workflow's last 10 runs; without, the repository's last 40."""
    base = "repos/" + (os.environ.get("GITHUB_REPOSITORY") or "{owner}/{repo}")
    path = (f"{base}/actions/workflows/{workflow}/runs?per_page=10" if workflow
            else f"{base}/actions/runs?per_page=40")
    ok, out = gh(["api", path], timeout=LIST_TIMEOUT)
    if not ok:
        return None
    try:
        # "path" is ".github/workflows/trade.yml", in some API answers with "@ref" after it.
        return [(str(r.get("path") or "").split("@")[0].rsplit("/", 1)[-1],
                 str(r.get("status") or ""), str(r.get("id") or ""))
                for r in json.loads(out)["workflow_runs"]]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def trading_run_waiting(gh=_gh):
    """The trade or scan run that is already waiting to start, as "trade.yml run 123
    (pending)", or None. Starting another would cancel it (the group keeps one waiting
    run). When GitHub cannot be asked the answer is None and the cycle is started blind:
    the stop check matters more than the rare clash, as it does for a run that joins the
    queue in the second between this check and the start."""
    if _dry_run():
        return None
    for wf, status, run_id in list_runs(gh=gh) or ():
        if wf in TRADING_GROUP and status not in ("completed", "in_progress"):
            return f"{wf} run {run_id} ({status})"
    return None


def successor_waiting(gh=_gh):
    """True when GitHub shows another ticker run that has not finished: it is waiting behind
    this one (tick.yml allows one ticker at a time) and starts when this run ends."""
    if _dry_run():
        return True
    runs = list_runs(TICK_WORKFLOW, gh=gh)
    if runs is None:
        return False
    me = os.environ.get("GITHUB_RUN_ID", "")
    return any(status != "completed" and run_id != me for _, status, run_id in runs)


def start_cycle(sleep_fn=time.sleep, gh=_gh):
    """One tick: start a trade cycle, but never on top of a waiting trade or scan run.
    While one is waiting the cycle is held back (the run list cannot tell a waiting cycle
    from a `flatten`, a status check or a scan that will not trade, so this tick's own
    cycle is still started once that run is under way); after WAIT_CHECKS looks the tick
    is given up. Returns "started", "skipped" or "failed" (GitHub refused TRIES starts).
    A start that GitHub accepted but answered too slowly may be sent again: two cycles
    back to back are harmless."""
    waits = failures = 0
    while True:
        waiting = trading_run_waiting(gh)
        if waiting:
            if waits >= WAIT_CHECKS:
                log(f"Giving this tick up: {waiting} is still waiting to start.")
                return "skipped"
            if waits == 0:
                log(f"Holding this tick's cycle back: {waiting} is waiting to start.")
            waits += 1
            sleep_fn(WAIT_STEP)
            continue
        if dispatch(TRADE_WORKFLOW, ("command=cycle",), gh):
            return "started"
        failures += 1
        if failures >= TRIES:
            return "failed"
        sleep_fn(RETRY_WAIT)


def hand_over(sleep_fn=time.sleep, gh=_gh):
    """Put the next ticker run in the queue behind this one. True only when GitHub shows it
    there; "the request was accepted" is not enough to stop ticking."""
    if successor_waiting(gh):
        return True
    for attempt in range(TRIES):
        if dispatch(TICK_WORKFLOW, (), gh):
            for _ in range(CONFIRM_CHECKS):
                sleep_fn(CONFIRM_WAIT)
                if successor_waiting(gh):
                    return True
            log("GitHub accepted the next ticker run but does not show it waiting.")
        if attempt + 1 < TRIES:
            sleep_fn(RETRY_WAIT)
    return False


# ---- the run ----

def _sleep_until(when, now_fn, sleep_fn):
    while True:
        left = (when - now_fn()).total_seconds()
        if left <= 0:
            return
        sleep_fn(min(left, 30))


def run(now_fn=None, sleep_fn=time.sleep, cycle_fn=None, handover_fn=None):
    """Tick until the day's last tick or until this run hands over. Returns an exit code:
    1 when the run reached its time limit and no next run could be queued, or when any
    tick's cycle could not be started; else 0."""
    now_fn = now_fn or (lambda: datetime.now(ET))
    cycle_fn = cycle_fn or (lambda: start_cycle(sleep_fn))
    handover_fn = handover_fn or (lambda: hand_over(sleep_fn))
    started = now_fn()
    now = started
    ticks = cycles = failed = 0

    def leave(how):
        missed = f"; {failed} tick(s) could NOT start a cycle" if failed else ""
        log(f"{how}; this run started {cycles} trade cycle(s){missed}.")
        return 1 if failed else 0

    while True:
        action, tick = plan(now, started)
        if action == "stop":
            if ticks:
                return leave("The day's last tick is done")
            log(f"Nothing to do: {no_tick_reason(now)}.")
            return 0
        if action == "limit":
            if handover_fn():
                return leave("Handed over to the next ticker run")
            log("This run is at its time limit and the next ticker run could not be queued: "
                "NO TICKER IS RUNNING. Start one with `gh workflow run tick.yml --ref main`.")
            return 1
        log(f"Next trade cycle at {tick.strftime('%H:%M')} ET.")
        _sleep_until(tick, now_fn, sleep_fn)
        ticks += 1
        result = cycle_fn()
        label = tick.strftime("%H:%M")
        if result == "started":
            cycles += 1
            log(f"Started trade cycle {cycles} ({label} ET tick).")
        elif result == "skipped":
            log(f"{label} ET tick skipped.")
        else:
            failed += 1
            log(f"The {label} ET trade cycle could not be started; the next tick tries again.")
        now = max(now_fn(), tick + timedelta(seconds=1))
        if handover_due(now, started):
            if handover_fn():
                return leave("Handed over to the next ticker run")
            log("The next ticker run is not queued yet; carrying on here and trying again "
                "after the next tick.")


def main(argv):
    if argv[1:] == ["plan"]:
        today = datetime.now(ET)
        print(" ".join(t.strftime("%H:%M") for t in ticks_for(today.date())) or "no ticks today")
        return 0
    return run()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
