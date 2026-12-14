import unittest
from growth_engine import PageParser, findings, norm_url, link_suggestions

class GrowthEngineTests(unittest.TestCase):
    def test_parser(self):
        p=PageParser()
        p.feed('''<title>Example article</title><meta name="description" content="A useful description">
        <link rel="canonical" href="https://example.com/a"><script type="application/ld+json">{"@type":"BlogPosting"}</script>
        <h2>Section</h2><img src="/a.jpg" alt="A photo"><a href="/related">Related</a>''')
        self.assertEqual("".join(p.title),"Example article")
        self.assertEqual(p.canonical,"https://example.com/a")
        self.assertIn("BlogPosting",p.schema)
        self.assertEqual(p.h2,1)
        self.assertEqual(len(p.images),1)
    def test_normalise_url(self):
        self.assertEqual(norm_url("https://www.example.com/a/?utm_source=x"),"https://example.com/a")
    def test_internal_suggestions(self):
        posts=[{"id":"1","title":"Climate change and ocean health","url":"https://example.com/1"},
               {"id":"2","title":"Ocean health and climate policy","url":"https://example.com/2"},
               {"id":"3","title":"Local school funding reform","url":"https://example.com/3"}]
        suggestions=link_suggestions(posts)
        self.assertTrue(any(x["source_url"].endswith("/1") and x["suggested_url"].endswith("/2") for x in suggestions))
        self.assertFalse(any(x["suggested_url"].endswith("/3") for x in suggestions))
    def test_description_finding(self):
        result=findings({"title":"Example"},{"title_tag":"Example","description":"","canonical":"",
          "robots":"","h2_count":0,"word_count":10,"image_count":0,"images_missing_alt":0,"schema_types":[]})
        self.assertTrue(any("meta description" in x.lower() for x in result))

if __name__=="__main__": unittest.main()
