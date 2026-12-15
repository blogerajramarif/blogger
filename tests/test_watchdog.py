import datetime as dt, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import watchdog as w

U = lambda d, h, m=0: dt.datetime(2026, 12, d, h, m, tzinfo=dt.timezone.utc)


class Watchdog(unittest.TestCase):
    def test_world_overdue_inside_window(self):
        self.assertTrue(w.decide(w.RULES["world-environment-news.yml"], U(14, 18), U(15, 5)))

    def test_world_recent_run_is_left_alone(self):
        self.assertFalse(w.decide(w.RULES["world-environment-news.yml"], U(15, 2), U(15, 5)))

    def test_world_not_started_at_night_pakistan_time(self):
        self.assertFalse(w.decide(w.RULES["world-environment-news.yml"], U(14, 10), U(15, 21)))

    def test_education_waits_until_slot_then_starts_once(self):
        r = w.RULES["pakistan-education.yml"]
        self.assertFalse(w.decide(r, U(14, 5), U(15, 5, 0)))      # too early (before 05:30 UTC)
        self.assertTrue(w.decide(r, U(14, 5), U(15, 5, 47)))      # overdue
        self.assertFalse(w.decide(r, U(15, 5, 30), U(15, 6, 17)))  # already started today
        self.assertTrue(w.decide(r, None, U(15, 6)))

    def test_failed_run_still_counts_as_started(self):
        self.assertFalse(w.decide(w.RULES["pakistan-education.yml"], U(15, 4, 50), U(15, 9)))


if __name__ == "__main__":
    unittest.main()
