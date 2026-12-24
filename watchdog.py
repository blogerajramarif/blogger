#!/usr/bin/env python3
"""Schedule watchdog. GitHub often starts cron runs hours late or skips them. This checks every ~30 minutes
whether each publisher has started when it should, and if not, starts the EXISTING publisher workflow
(it never publishes anything itself). A run that started and failed counts as started, so there are no retry loops; a cancelled (replaced) one does not.
The publishers' own duplicate guards still apply."""
import datetime as dt
import json
import subprocess
import sys

REPO = "blogerajramarif/blogger"
# workflow file -> rule
RULES = {
    "pakistan-education.yml": {"kind": "every_n", "hours": 71, "retry_hours": 2, "window_utc": (5, 19)},  # every 3rd day
    "eb-articles.yml": {"kind": "every_n", "hours": 71, "retry_hours": 2, "window_utc": (4, 19)},         # every 3rd day
}


def decide(rule, last_created, now, last_success=None):
    """True when the workflow should be started now. last_created: datetime of newest run (any event) or None."""
    if rule.get("window_utc") and not (rule["window_utc"][0] <= now.hour < rule["window_utc"][1]):
        return False
    if rule["kind"] == "every_n":
        if last_success and (now - last_success) < dt.timedelta(hours=rule["hours"]):
            return False                  # published (or ran OK) less than ~3 days ago
        return last_created is None or (now - last_created) >= dt.timedelta(hours=rule["retry_hours"])
    if rule["kind"] == "every":
        return last_created is None or (now - last_created) >= dt.timedelta(hours=rule["hours"])
    h, m = rule["after_utc"]
    if (now.hour, now.minute) < (h, m):
        return False
    start_of_day = now.replace(hour=4, minute=0, second=0, microsecond=0)
    if last_success and last_success >= start_of_day:
        return False                      # today's article is done
    if last_created is None or last_created < start_of_day:
        return True                       # not attempted today
    # Attempted today but failed (typically the free Gemini daily quota, which resets ~08:00 UTC): retry every 2h
    return (now.hour, now.minute) >= (8, 10) and now.hour < 19 and (now - last_created) >= dt.timedelta(hours=2)


def runs(wf):
    out = subprocess.run(["gh", "run", "list", "--repo", REPO, "--workflow", wf, "--limit", "10",
                          "--json", "createdAt,conclusion"], capture_output=True, text=True, check=True).stdout
    return [(dt.datetime.fromisoformat(r["createdAt"].replace("Z", "+00:00")), r.get("conclusion")) for r in json.loads(out or "[]")]


def last_run(wf):
    """(newest run that really started, newest successful run). Cancelled runs (replaced in the queue) do not count."""
    rs = [r for r in runs(wf) if r[1] not in ("cancelled", "skipped")]
    ok = [r[0] for r in rs if r[1] == "success"]
    return (rs[0][0] if rs else None), (ok[0] if ok else None)


def main():
    now = dt.datetime.now(dt.timezone.utc)
    for wf, rule in RULES.items():
        last, ok = last_run(wf)
        go = decide(rule, last, now, ok)
        print(f"{wf}: last run {last}, start now: {go}")
        if go and "--dry" not in sys.argv:
            subprocess.run(["gh", "workflow", "run", wf, "--repo", REPO, "--ref", "main", "-f", "dry_run=false"], check=True)
            print(f"  started {wf}")


if __name__ == "__main__":
    main()
