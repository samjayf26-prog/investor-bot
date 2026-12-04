"""Market-hours ticker (tick.yml): starts a trade cycle every 15 minutes.

GitHub fires this repository's cron about once a day and hours late, so trade.yml's own
15-minute schedule cannot be relied on for the stop checks or for the core's 15:35-15:58 ET
window. This module is one long, cheap job that sleeps to each quarter-hour tick and asks
GitHub to start trade.yml (command=cycle) on main. It holds no keys and never trades: the
trade workflow decides everything, including "market is closed" on a holiday or after an
early close. Before GitHub's six-hour job limit it starts a fresh run of itself and exits.

Every time rule is a pure function below (ticks_for, next_tick, plan) and is tested in
tests/test_tick.py; run() only sleeps and shells out to `gh`.
"""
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
# After this long a run hands over to a fresh one (the job itself is capped in tick.yml).
MAX_RUN = timedelta(minutes=300)

TRADE_WORKFLOW = "trade.yml"
TICK_WORKFLOW = "tick.yml"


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


def plan(now, started):
    """What a run does next: ("stop", None) when no tick is left today, ("handoff", tick)
    when the next tick falls after this run's time limit, else ("wait", tick)."""
    tick = next_tick(now)
    if tick is None:
        return "stop", None
    if tick > started.astimezone(ET) + MAX_RUN:
        return "handoff", tick
    return "wait", tick


def start_workflow(workflow, fields=(), tries=3):
    """Ask GitHub to start a workflow on main. True when GitHub accepted the request."""
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    cmd = ["gh", "workflow", "run", workflow, "--ref", "main"]
    if repo:
        cmd += ["-R", repo]
    for field in fields:
        cmd += ["-f", field]
    if os.environ.get("TICK_DRY_RUN"):
        log(f"dry run: {' '.join(cmd)}")
        return True
    for attempt in range(tries):
        try:
            done = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if done.returncode == 0:
                return True
            problem = (done.stderr or done.stdout).strip()[:200]
        except (OSError, subprocess.SubprocessError) as exc:
            problem = str(exc)[:200]
        log(f"could not start {workflow} (try {attempt + 1} of {tries}): {problem}")
        if attempt + 1 < tries:
            time.sleep(10 * (attempt + 1))
    return False


def _sleep_until(when, now_fn, sleep_fn):
    while True:
        left = (when - now_fn()).total_seconds()
        if left <= 0:
            return
        sleep_fn(min(left, 30))


def run(now_fn=None, sleep_fn=time.sleep, start_fn=start_workflow):
    """Tick until the day's last tick or until this run hands over. Returns an exit code."""
    now_fn = now_fn or (lambda: datetime.now(ET))
    started = now_fn()
    now = started
    cycles = 0
    while True:
        action, tick = plan(now, started)
        if action == "stop":
            log(f"No tick left today; this run started {cycles} trade cycle(s).")
            return 0
        if action == "handoff":
            if start_fn(TICK_WORKFLOW):
                log(f"Handing over to a fresh run after {cycles} trade cycle(s).")
                return 0
            # The next run could not be started: keep ticking here. tick.yml's job timeout
            # is the hard stop, and a later tick tries the handover again.
            log("Could not start the next ticker run; carrying on in this one.")
        log(f"Next trade cycle at {tick.strftime('%H:%M')} ET.")
        _sleep_until(tick, now_fn, sleep_fn)
        if start_fn(TRADE_WORKFLOW, ("command=cycle",)):
            cycles += 1
            log(f"Started trade cycle {cycles} ({tick.strftime('%H:%M')} ET tick).")
        else:
            log(f"The {tick.strftime('%H:%M')} ET trade cycle was not started; the next tick tries again.")
        now = max(now_fn(), tick + timedelta(seconds=1))


def main(argv):
    if argv[1:] == ["plan"]:
        today = datetime.now(ET)
        print(" ".join(t.strftime("%H:%M") for t in ticks_for(today.date())) or "no ticks today")
        return 0
    return run()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
