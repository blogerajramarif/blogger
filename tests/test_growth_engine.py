"""Offline tests for growth_engine.py (no network, no Blogger writes). Run: python -m unittest discover -s tests"""
import json, os, sys, tempfile, types, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import growth_engine as g

BLOG = {"name": "Test Blog", "url": "https://test.blogspot.com/", "id": "1"}
LONG = " ".join(["word"] * 700)


def post(i, title, lang_body, published, labels=("a", "b", "c"), extra=""):
    return {"id": str(i), "title": title, "url": f"https://test.blogspot.com/2026/12/p{i}.html", "labels": list(labels),
            "published": published, "updated": published, "content": lang_body + extra}


EN_BODY = ('<div class="gcard"><p>' + "Quick answer about school learning in Pakistan and why it matters now. " * 2 + "</p>"
           '<h2>One</h2><p>' + LONG + '</p><h2>Two</h2><p>x</p><h2>Three</h2><p>y</p>'
           '<img src="https://img/x.jpg"><h2>Frequently asked questions</h2>'
           '<h3 class="gq">Is learning poor?</h3><div>Yes, many children cannot read a simple story.</div>'
           '<p><a href="https://aserpakistan.org/r">ASER</a> <a href="https://dawn.com/a">Dawn</a></p></div>')
UR_BODY = ('<div dir="rtl"><p>' + "یہ ایک مختصر جواب ہے جو اسکول اور سیکھنے کے بارے میں ہے اور بہت اہم ہے۔ " * 2 + "</p>"
           "<h2>ایک</h2><p>" + " ".join(["لفظ"] * 600) + "</p><h2>دو</h2><p>x</p><h2>تین</h2><p>y</p></div>")


def fixtures():
    return [
        post(1, "Pakistan school learning crisis explained", EN_BODY, "2026-12-14T04:00:00+00:00", ("Pakistan", "education", "learning")),
        post(2, "پاکستان میں اسکول اور سیکھنے کا بحران", UR_BODY, "2026-12-14T04:03:00+00:00", ("Urdu", "تعلیم", "پاکستان")),
        post(3, "Pakistan school learning gap: what ASER shows", EN_BODY, "2026-12-10T04:00:00+00:00", ("Pakistan", "education", "learning")),
        post(4, "Floods hit northern villages", "<p>" + "Flood news today. " * 10 + "</p>", "2026-12-01T04:00:00+00:00"),
    ]


class Fixes(unittest.TestCase):
    def setUp(self):
        self.posts = fixtures()
        self.pairs = g.find_pairs(self.posts)
        self.st = g.load_state()

    def test_pairs(self):
        self.assertEqual(self.pairs["1"]["id"], "2")
        self.assertEqual(self.pairs["2"]["id"], "1")
        self.assertNotIn("3", self.pairs)

    def test_fix_adds_block_schema_alt_links_and_is_idempotent(self):
        p = self.posts[0]
        new = g.plan_fix(p, self.posts, BLOG, self.pairs, self.st)
        self.assertIn("<!--growth:start-->", new)
        self.assertIn('alt="Pakistan school learning crisis explained"', new)        # alt text added
        self.assertIn("اردو میں پڑھیں", new)                                          # EN -> UR link
        self.assertIn("p3.html", new)                                                # related internal link
        self.assertIn("Related reading", new)
        blocks = [json.loads(x) for x in __import__("re").findall(r'<script type="application/ld\+json">(.*?)</script>', new)]
        self.assertEqual([b["@type"] for b in blocks], ["BlogPosting", "FAQPage"])
        self.assertEqual(blocks[0]["inLanguage"], "en")
        self.assertEqual(blocks[1]["mainEntity"][0]["name"], "Is learning poor?")
        p2 = {**p, "content": new, "updated": "2026-12-15T00:00:00+00:00"}
        self.assertIsNone(g.plan_fix(p2, self.posts, BLOG, self.pairs, self.st), "second pass must change nothing")

    def test_urdu_post_gets_english_link_and_urdu_related_heading(self):
        new = g.plan_fix(self.posts[1], self.posts, BLOG, self.pairs, self.st)
        self.assertIn("Read in English", new)
        self.assertIn('dir="rtl"', new)
        self.assertNotIn("p3.html", new)   # English post must never be a related link on an Urdu page

    def test_existing_related_block_is_not_duplicated(self):
        p = {**self.posts[0], "content": self.posts[0]["content"] + "<h2>Related reading</h2>"}
        new = g.plan_fix(p, self.posts, BLOG, self.pairs, self.st)
        self.assertEqual(new.count("Related reading"), 1)

    def test_schema_disabled_flag(self):
        st = {**self.st, "schema_stripped": True}
        new = g.plan_fix(self.posts[0], self.posts, BLOG, self.pairs, st)
        self.assertNotIn("ld+json", new)

    def test_audit_scores(self):
        a = {x["id"]: x for x in (g.audit_post(p, self.posts, self.pairs) for p in self.posts)}
        self.assertGreater(a["1"]["score"], a["4"]["score"])
        self.assertTrue(any("sources" in i for i in a["4"]["issues"]))


class PageParsing(unittest.TestCase):
    def test_blogger_style_tags_any_order_and_quotes(self):
        page = "<head><link href='https://x/p.html' rel='canonical'/><meta content='A good summary' name='description'/></head>"
        link = next(a for a in g.tag_attrs(page, "link") if a["rel"] == "canonical")
        meta = next(a for a in g.tag_attrs(page, "meta") if a["name"] == "description")
        self.assertEqual(link["href"], "https://x/p.html")
        self.assertEqual(meta["content"], "A good summary")


class Distribution(unittest.TestCase):
    def setUp(self):
        self.posts = fixtures()
        for p in self.posts:
            p["published"] = g.now().isoformat()
        self.env = {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "c", "BLUESKY_HANDLE": "h", "BLUESKY_APP_PASSWORD": "p",
                    "MASTODON_BASE_URL": "https://m.example", "MASTODON_TOKEN": "x"}

    def fake_post(self, calls):
        def fp(url, **kw):
            calls.append((url, kw))
            r = mock.Mock(); r.raise_for_status = lambda: None
            r.json = lambda: ({"accessJwt": "j", "did": "did:1"} if "createSession" in url else
                              {"result": {"message_id": 7}, "uri": "at://x", "url": "https://m.example/1"})
            return r
        return fp

    def test_posts_once_per_platform_and_never_twice(self):
        calls, st = [], g.load_state()
        with mock.patch.dict(os.environ, self.env), mock.patch("requests.post", self.fake_post(calls)):
            log1 = g.distribute(self.posts, st, apply=True, max_posts=2)
            n1 = len(calls)
            log2 = g.distribute(self.posts, st, apply=True, max_posts=2)
        self.assertEqual(len(calls), n1, "second run must not post again")
        self.assertEqual(sum("posted" in l for l in log1), 6)
        self.assertFalse(any("posted" in l for l in log2))

    def test_dry_run_posts_nothing_and_records_nothing(self):
        calls, st = [], g.load_state()
        with mock.patch.dict(os.environ, self.env), mock.patch("requests.post", self.fake_post(calls)):
            log = g.distribute(self.posts, st, apply=False)
        self.assertEqual(calls, [])
        self.assertEqual(st["distributed"], {})
        self.assertTrue(any("WOULD post" in l for l in log))

    def test_unconfigured_platforms_are_reported_not_faked(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            log = g.distribute(self.posts, g.load_state(), apply=True)
        self.assertEqual(len([l for l in log if "not configured" in l]), 3)

    def test_bluesky_facet_offsets_with_urdu_text(self):
        calls = []
        urdu = self.posts[1]
        with mock.patch.dict(os.environ, self.env), mock.patch("requests.post", self.fake_post(calls)):
            g.post_bluesky(urdu)
        rec = calls[1][1]["json"]["record"]
        raw = rec["text"].encode("utf-8")
        f = rec["facets"][0]["index"]
        self.assertEqual(raw[f["byteStart"]:f["byteEnd"]].decode(), urdu["url"])
        self.assertLessEqual(len(rec["text"]), 300)


class Gsc(unittest.TestCase):
    def test_not_configured_message(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            out = g.run_gsc(BLOG, fixtures(), False, {})
        self.assertIn("NOT CONFIGURED", out[0])

    def test_configured_flow_submits_sitemap_and_inspects(self):
        svc = mock.MagicMock()
        svc.sites().list().execute.return_value = {"siteEntry": [{"siteUrl": "https://test.blogspot.com/"}]}
        svc.sitemaps().list().execute.return_value = {"sitemap": []}
        svc.searchanalytics().query().execute.return_value = {"rows": [{"keys": ["x"], "clicks": 3, "impressions": 30, "position": 4.2}]}
        svc.urlInspection().index().inspect().execute.return_value = {"inspectionResult": {"indexStatusResult": {"coverageState": "Submitted and indexed"}}}
        m = {}
        with mock.patch.object(g, "gsc_service", return_value=svc):
            out = g.run_gsc(BLOG, fixtures(), True, m)
        text = "\n".join(out)
        self.assertIn("sitemap submitted", text)
        self.assertIn("Submitted and indexed", text)
        self.assertEqual(m["gsc"]["clicks_28d"], 3)
        svc.sitemaps().submit.assert_called()


class Outreach(unittest.TestCase):
    def test_kit_lists_cited_sources_and_never_sends(self):
        posts = fixtures()
        for p in posts:
            p["published"] = g.now().isoformat()
        st = g.load_state()
        lines, kit = g.outreach_kit(posts, st, apply=True)
        self.assertIn("aserpakistan.org", kit)
        self.assertIn("Nothing here is sent automatically", kit)
        self.assertIn(posts[0]["id"], st["outreach"])
        self.assertEqual(g.outreach_kit(posts, st, apply=True)[1], None, "no repeat kits")


class EndToEnd(unittest.TestCase):
    def test_full_run_apply(self):
        posts = fixtures()
        store = {p["id"]: dict(p) for p in posts}
        patches = []

        class P:
            def list(s, **kw): return mock.Mock(execute=lambda: {"items": list(store.values())})
            def patch(s, blogId, postId, body):
                patches.append(postId); store[postId]["content"] = body["content"]
                return mock.Mock(execute=lambda: {})
            def get(s, blogId, postId): return mock.Mock(execute=lambda: dict(store[postId]))
        svc = mock.Mock()
        svc.posts = lambda: P()
        svc.blogs = lambda: mock.Mock(get=lambda blogId: mock.Mock(execute=lambda: {"name": "Test Blog", "url": "https://test.blogspot.com/"}))
        svc.pageViews = lambda: mock.Mock(get=lambda **k: mock.Mock(execute=lambda: {"counts": [{"timeRange": "30DAYS", "count": "42"}]}))
        fake_agent = types.SimpleNamespace(blogger_service=lambda: svc, BLOG_ID="1")
        tmp = Path(tempfile.mkdtemp())
        with mock.patch.dict(sys.modules, {"agent": fake_agent}), mock.patch.object(g, "OUT", tmp / "growth"), \
             mock.patch.object(g, "STATE_FILE", tmp / "state.json"), mock.patch.object(g, "get", side_effect=Exception("offline")), \
             mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(sys, "argv", ["g", "--apply"]):
            g.main()
            first = len(patches)
            self.assertGreaterEqual(first, 3)
            g.main()
            self.assertEqual(len(patches), first, "second run must not rewrite anything")
        self.assertTrue((tmp / "growth" / "latest.md").exists())
        self.assertIn("42", (tmp / "growth" / "latest.md").read_text(encoding="utf-8"))
        self.assertTrue((tmp / "state.json").exists())

    def test_report_only_writes_nothing_to_blogger(self):
        patches = []
        svc = mock.Mock()
        svc.posts = lambda: mock.Mock(list=lambda **k: mock.Mock(execute=lambda: {"items": fixtures()}),
                                      patch=lambda **k: patches.append(k))
        svc.blogs = lambda: mock.Mock(get=lambda blogId: mock.Mock(execute=lambda: {"name": "B", "url": "https://test.blogspot.com/"}))
        svc.pageViews = lambda: mock.Mock(get=lambda **k: mock.Mock(execute=lambda: {"counts": []}))
        tmp = Path(tempfile.mkdtemp())
        with mock.patch.dict(sys.modules, {"agent": types.SimpleNamespace(blogger_service=lambda: svc, BLOG_ID="1")}), \
             mock.patch.object(g, "OUT", tmp / "growth"), mock.patch.object(g, "STATE_FILE", tmp / "state.json"), \
             mock.patch.object(g, "get", side_effect=Exception("offline")), mock.patch.dict(os.environ, {}, clear=True), \
             mock.patch.object(sys, "argv", ["g"]):
            g.main()
        self.assertEqual(patches, [])
        self.assertFalse((tmp / "state.json").exists())


if __name__ == "__main__":
    unittest.main()
