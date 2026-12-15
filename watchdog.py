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
    "world-environment-news.yml": {"kind": "every", "hours": 5, "window_utc": (3, 19)},   # 08:00-00:30 Pakistan time
    "pakistan-education.yml": {"kind": "daily", "after_utc": (5, 30)},                      # 10:30 Pakistan time
    "eb-articles.yml": {"kind": "every", "hours": 50, "window_utc": (3, 19)},
}


def decide(rule, last_created, now):
    """True when the workflow should be started now. last_created: datetime of newest run (any event) or None."""
    if rule.get("window_utc") and not (rule["window_utc"][0] <= now.hour < rule["window_utc"][1]):
        return False
    if rule["kind"] == "every":
        return last_created is None or (now - last_created) >= dt.timedelta(hours=rule["hours"])
    h, m = rule["after_utc"]
    if (now.hour, now.minute) < (h, m):
        return False
    start_of_day = now.replace(hour=4, minute=0, second=0, microsecond=0)
    return last_created is None or last_created < start_of_day


def last_run(wf):
    """Newest run that really started. Cancelled runs (a queued run replaced by a newer one) do not count."""
    out = subprocess.run(["gh", "run", "list", "--repo", REPO, "--workflow", wf, "--limit", "10",
                          "--json", "createdAt,conclusion"], capture_output=True, text=True, check=True).stdout
    for row in json.loads(out or "[]"):
        if row.get("conclusion") not in ("cancelled", "skipped"):
            return dt.datetime.fromisoformat(row["createdAt"].replace("Z", "+00:00"))
    return None


def main():
    now = dt.datetime.now(dt.timezone.utc)
    for wf, rule in RULES.items():
        last = last_run(wf)
        go = decide(rule, last, now)
        print(f"{wf}: last run {last}, start now: {go}")
        if go and "--dry" not in sys.argv:
            subprocess.run(["gh", "workflow", "run", wf, "--repo", REPO, "--ref", "main", "-f", "dry_run=false"], check=True)
            print(f"  started {wf}")


if __name__ == "__main__":
    main()
