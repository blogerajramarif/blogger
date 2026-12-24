import argparse, datetime, io, os, re, sys, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import agent, editorial, education_agent as ed, visuals  # noqa: E402

PARA = ("<p>Billing teams know this moment well: a claim goes out, and the payer sends it back because "
        "another plan should have been billed first. The fix is rarely glamorous. It is evidence, order and "
        "a clear next step for the person at the desk, repeated every single day without fatigue.</p>")


def article(n=9, links=True):
    out = [PARA]
    for i in range(n):
        out.append(f"<h2>Section {i}</h2>" + PARA + PARA)
    if links:
        out.append('<p>About: <a href="https://e-and-b-the-payer-order-engine.vercel.app/">E&amp;B</a>.</p>')
    return "".join(out)


def fake_ai(prompt, seed, palette="eb"):
    return visuals.generated_art(seed, palette), "ai"


class Titles(unittest.TestCase):
    def test_problems(self):
        self.assertTrue(editorial.title_problems("Understanding payer order in billing workflows today", []))
        self.assertTrue(editorial.title_problems("Short", []))
        good = "7 payer-order mistakes that quietly cost clinics money"
        self.assertEqual(editorial.title_problems(good, []), [])
        self.assertTrue(editorial.title_problems(good, ["7 payer-order mistakes that quietly cost clinics"]))

    def test_accept_edit(self):
        orig = article()
        self.assertTrue(editorial.accept_edit(orig, orig.replace("Billing teams", "Billing staff")))
        self.assertFalse(editorial.accept_edit(orig, "<p>tiny</p>"))
        self.assertFalse(editorial.accept_edit(orig, "<h1>x</h1>" + orig))
        self.assertFalse(editorial.accept_edit(orig, orig.replace("vercel.app", "example.com")))
        self.assertFalse(editorial.accept_edit(orig, orig.replace("<p>", '<p class="x">', 3)))

    def test_polish_falls_back_on_quota(self):
        with mock.patch.object(agent, "gemini_json", side_effect=agent.QuotaExhausted()):
            t, b, ch = editorial.polish("Old title here that is long enough", article(), "en", [])
        self.assertFalse(ch)
        self.assertEqual(t, "Old title here that is long enough")

    def test_polish_applies_good_edit_and_rejects_bad_title(self):
        orig = article()
        out = {"title": "Understanding payer order for everyone", "body_html": orig.replace("glamorous", "glamorous, ever")}
        with mock.patch.object(agent, "gemini_json", return_value=out):
            t, b, ch = editorial.polish("Original headline that is fine and long", orig, "en", [])
        self.assertTrue(ch)
        self.assertEqual(t, "Original headline that is fine and long")  # bad new title refused
        self.assertIn("glamorous, ever", b)


class Images(unittest.TestCase):
    def test_thumbnail_sizes_and_urdu(self):
        bg = visuals.generated_art(1, "edu")
        en = visuals.make_thumbnail(bg, "Wrong payer, denied claim", "en", "Billing", "Brand", "eb")
        self.assertEqual(en.size, (1280, 720))
        if visuals.can_render_urdu():
            ur = visuals.make_thumbnail(bg, "اسکول جا رہے ہیں، سیکھ کیا رہے ہیں؟", "ur", "Pakistan", "Brand", "edu")
            self.assertEqual(ur.size, (1280, 720))

    def test_fallback_when_services_fail(self):
        with mock.patch.object(visuals, "_pollinations", side_effect=RuntimeError("down")), \
             mock.patch.object(visuals.time, "sleep"):
            im, src = visuals.ai_image("x", 3)
        self.assertEqual(src, "generated")
        self.assertEqual(im.size, (1280, 720))

    def test_distribute_figures(self):
        out = visuals.distribute_figures(article(), ["<figure>A</figure>", "<figure>B</figure>", "<figure>C</figure>"])
        self.assertLess(out.index("<figure>A"), out.index("<figure>B"))
        self.assertLess(out.index("<figure>B"), out.index("<figure>C"))
        self.assertTrue(out.startswith("<p>"))
        self.assertGreater(out.index("<figure>A"), out.index("</p>"))


class Streams(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.patches = [mock.patch.object(visuals, "IMAGES_DIR", t / "images"),
                        mock.patch.object(visuals, "BASE", t),
                        mock.patch.object(visuals, "ai_image", fake_ai),
                        mock.patch.object(ed, "OUT", t / "out"),
                        mock.patch.object(ed, "STATE", t / "edu.json")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_education_dry_run(self):
        briefs = [{"prompt": f"scene {i}", "caption_en": f"Cap {i}", "caption_ur": f"عنوان {i}"} for i in range(4)]
        data = {"en": {"title": "52% can read a story, so what are they learning?", "description": "d", "thumb_headline": "Schools open, learning shut", "html": article(links=False)},
                "ur": {"title": "اسکول جا رہے ہیں، سیکھ کیا رہے ہیں؟", "description": "d", "thumb_headline": "سیکھنا کہاں ہے؟", "html": article(links=False).replace("Billing", "ب")},
                "images": briefs}
        with mock.patch.object(agent, "gemini_json", side_effect=[data, QuotaOut(), QuotaOut()]), \
             mock.patch.object(editorial.agent, "QuotaExhausted", agent.QuotaExhausted), \
             mock.patch.object(sys, "argv", ["x", "--dry-run"]), redirect_stdout(io.StringIO()):
            ed.main()
        for lang in ("en", "ur"):
            page = (Path(self.tmp.name) / "out" / f"{datetime.date.today()}-{lang}.html").read_text(encoding="utf-8")
            body = re.search(r"<body>(.*)</body>", page, re.S).group(1)
            self.assertGreaterEqual(len(re.findall(r"<img\b", body)), 4)
            self.assertNotRegex(body, r"<h1|font-family(?!.*edu-article)" if lang == "ur" else r"<h1")
            self.assertEqual(body.count("<figure"), 4)
            self.assertIn("data:image/jpeg", body)
            if lang == "ur":
                self.assertNotIn('class="', body)

    def test_eb_dry_run(self):
        data = {"title": "7 payer-order mistakes that quietly cost clinics money", "meta_description": "x" * 120,
                "body_html": article(), "labels": ["a"], "social_post": "s", "thumb_headline": "WRONG PAYER, DENIED CLAIM",
                "thumb_kicker": "Billing", "images": [{"prompt": f"p{i}", "caption": f"c{i}"} for i in range(3)]}
        t = Path(self.tmp.name)
        with mock.patch.object(agent, "gemini_json", side_effect=[data, QuotaOut()]), \
             mock.patch.object(agent, "BASE", t), \
             mock.patch.object(agent, "load_state", return_value={"eb_articles": [
                 {"date": "2020-01-01", "n": 41, "title": "Old title about something different entirely"}]}), \
             redirect_stdout(io.StringIO()):
            agent.cmd_eb_article(argparse.Namespace(dry_run=True, publish=False, force=False))
        f = next((t / "preview").glob("eb-*.html"))
        page = f.read_text(encoding="utf-8")
        self.assertIn("data:image/jpeg", page)
        self.assertEqual(page.count('class="ai-figure"'), 2)
        self.assertNotIn("unsplash", page)

    def test_eb_every_third_day_guard(self):
        today = datetime.date.today()
        def run(days_ago):
            d = (today - datetime.timedelta(days=days_ago)).isoformat()
            st = {"eb_articles": [{"date": d, "n": 0, "title": "Old"}]}
            called = []
            def boom(*a, **k):
                called.append(1); raise RuntimeError("reached AI")
            with mock.patch.object(agent, "load_state", return_value=st), \
                 mock.patch.object(agent, "gemini_json", side_effect=boom), redirect_stdout(io.StringIO()):
                try:
                    agent.cmd_eb_article(argparse.Namespace(dry_run=False, publish=True, force=False))
                except RuntimeError:
                    pass
            return bool(called)
        self.assertFalse(run(1))
        self.assertFalse(run(2))   # 2 days ago still blocks
        self.assertTrue(run(3))    # 3 days ago publishes

    def test_eb_same_day_is_clean_exit(self):
        st = {"eb_articles": [{"date": datetime.date.today().isoformat(), "n": 0, "title": "Today"}]}
        with mock.patch.object(agent, "load_state", return_value=st), redirect_stdout(io.StringIO()):
            self.assertIsNone(agent.cmd_eb_article(argparse.Namespace(dry_run=False, publish=True, force=False)))


def QuotaOut():
    return agent.QuotaExhausted()


if __name__ == "__main__":
    unittest.main()


class RichSchema(unittest.TestCase):
    def test_new_posts_get_rich_schema_old_do_not(self):
        import growth_engine as g
        blog = {"name": "B", "url": "https://b.example/", "id": "1"}
        base = {"title": "T" * 30, "url": "https://b.example/p.html", "labels": ["Urdu Novel", "True Story"],
                "content": "<p>" + "word " * 120 + "</p><img src='https://x/y.jpg'>", "updated": "2026-12-19T00:00:00Z"}
        new = g.jsonld({**base, "published": "2026-12-19T01:00:00Z"}, blog, None, [], {"policy_url": "https://b.example/p/policy.html"})
        old = g.jsonld({**base, "published": "2026-11-01T01:00:00Z"}, blog, None, [])
        for k in ("BreadcrumbList", "WebSite", "speakable", "ImageObject", "publishingPrinciples", "SearchAction"):
            self.assertIn(k, new)
            self.assertNotIn(k, old)
        self.assertEqual(old.count("application/ld+json"), 1)
