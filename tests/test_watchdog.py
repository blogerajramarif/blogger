import datetime as dt, sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import watchdog as w

U = lambda d, h, m=0: dt.datetime(2026, 12, d, h, m, tzinfo=dt.timezone.utc)


class Watchdog(unittest.TestCase):
    def test_eb_every_second_day(self):
        r = w.RULES["eb-articles.yml"]
        self.assertFalse(w.decide(r, U(14, 3), U(15, 7), U(14, 3, 40)))   # done yesterday
        self.assertTrue(w.decide(r, U(14, 3), U(17, 7), U(14, 3, 40)))    # 3 days passed
        self.assertFalse(w.decide(r, U(17, 6), U(17, 7), U(14, 3, 40)))   # attempted 1h ago
        self.assertTrue(w.decide(r, U(17, 3), U(17, 7), U(14, 3, 40)))    # failed attempt, retry after 2h
        self.assertFalse(w.decide(r, U(14, 3), U(17, 21), U(14, 3, 40)))  # not at night

    def test_news_workflow_is_gone(self):
        self.assertNotIn("world-environment-news.yml", w.RULES)

    def test_education_every_second_day_with_retry(self):
        r = w.RULES["pakistan-education.yml"]
        self.assertFalse(w.decide(r, U(15, 5), U(17, 8), U(15, 5, 40)))   # 2 days ago: not yet
        self.assertTrue(w.decide(r, U(15, 5), U(18, 6), U(15, 5, 40)))    # due
        self.assertFalse(w.decide(r, U(18, 5, 30), U(18, 6), U(15, 5, 40)))  # just tried
        self.assertTrue(w.decide(r, U(18, 5, 30), U(18, 8), U(15, 5, 40)))   # retry
        self.assertTrue(w.decide(r, None, U(17, 6)))


if __name__ == "__main__":
    unittest.main()
