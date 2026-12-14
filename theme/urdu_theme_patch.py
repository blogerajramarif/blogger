"""Patch a Blogger 'Picture Window' theme backup so Urdu posts use Jameel Noori Nastaleeq.
Usage: python theme/urdu_theme_patch.py theme-backup.xml theme/theme-urdu-fixed.xml [font_url]
Adds (1) @font-face + Urdu CSS at the end of <b:skin>, (2) a small script before </body> that marks
Urdu posts (title/body contain Arabic-script text) with class 'urdu-post' and dir='rtl'."""
import re, sys

FONT_URL = "https://cdn.jsdelivr.net/gh/blogerajramarif/blogger@main/fonts/JameelNooriNastaleeq-subset.woff2"
MARK = "/* URDU-NOORI-PATCH */"

CSS = """
%(mark)s
@font-face {
  font-family: 'Jameel Noori Nastaleeq';
  src: local('Jameel Noori Nastaleeq'), local('JameelNooriNastaleeq'), url('%(url)s') format('woff2'),
       url('https://cdn.jsdelivr.net/gh/tariq-abdullah/urdu-web-font-CDN/JameelNooriNastaleeq.woff') format('woff');
  font-style: normal;
  font-weight: 400;
  font-display: swap;
}
.urdu-post h3.post-title,
.urdu-post h3.post-title a,
.urdu-post .mobile-index-title,
.urdu-post .mobile-index-title a,
.urdu-post .post-body,
.urdu-post .post-body p,
.urdu-post .post-body li,
.urdu-post .post-body ul,
.urdu-post .post-body ol,
.urdu-post .post-body h1,
.urdu-post .post-body h2,
.urdu-post .post-body h3,
.urdu-post .post-body h4,
.urdu-post .post-body strong,
.urdu-post .post-body em,
.urdu-post .post-body a,
.urdu-post .post-body blockquote,
.urdu-post .post-body figcaption {
  font-family: 'Jameel Noori Nastaleeq', 'Nafees Nastaleeq', 'Alvi Nastaleeq', 'Urdu Typesetting', serif !important;
}
.urdu-post h3.post-title,
.urdu-post .mobile-index-title { line-height: 1.9 !important; letter-spacing: 0 !important; text-align: right; direction: rtl; }
.urdu-post .post-body { direction: rtl; text-align: right; line-height: 2.2 !important; font-size: 150%% !important; }
.urdu-post .post-body h2 { font-size: 1.35em; line-height: 2; margin: 1.2em 0 .4em; }
.urdu-post .post-body h3 { font-size: 1.2em; line-height: 2; margin: 1em 0 .4em; }
.urdu-post .post-body ul, .urdu-post .post-body ol { padding-right: 1.4em; padding-left: 0; margin-right: 0; }
.urdu-post .post-body img { max-width: 100%%; height: auto; }
@media (max-width: 600px) {
  .urdu-post .post-body { font-size: 135%% !important; }
  .urdu-post h3.post-title, .urdu-post .mobile-index-title { font-size: 1.25em; }
}
""" 

JS = """
  <script type='text/javascript'>
  //<![CDATA[
  (function () {
    var AR = /[\\u0600-\\u06FF]/g;
    function isUrdu(t) {
      t = (t || '').replace(/\\s+/g, '');
      var m = t.match(AR);
      return !!m && m.length >= 3 && m.length / Math.max(t.length, 1) > 0.3;
    }
    function mark() {
      var posts = document.querySelectorAll('.post, .mobile-post-outer');
      for (var i = 0; i < posts.length; i++) {
        var p = posts[i];
        if (p.className.indexOf('urdu-post') > -1) continue;
        var t = p.querySelector('.post-title, .mobile-index-title');
        var b = p.querySelector('.post-body');
        var sample = ((t && t.textContent) || '') + ' ' + ((b && b.textContent) || '').slice(0, 600);
        if (!isUrdu(sample)) continue;
        p.className += ' urdu-post';
        if (t) { t.setAttribute('dir', 'rtl'); t.setAttribute('lang', 'ur'); }
        if (b) { b.setAttribute('dir', 'rtl'); b.setAttribute('lang', 'ur'); }
      }
    }
    mark();
    if (document.readyState !== 'complete') window.addEventListener('load', mark);
  })();
  //]]>
  </script>
"""

def patch(xml, url=FONT_URL):
    if MARK in xml:
        raise SystemExit("Theme already patched.")
    css = CSS % {"mark": MARK, "url": url}
    if "]]></b:skin>" not in xml or xml.count("</body>") != 1:
        raise SystemExit("Unexpected theme structure.")
    xml = xml.replace("]]></b:skin>", css + "]]></b:skin>", 1)
    return xml.replace("</body>", JS + "</body>", 1)

if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    url = sys.argv[3] if len(sys.argv) > 3 else FONT_URL
    out = patch(open(src, encoding="utf-8").read(), url)
    open(dst, "w", encoding="utf-8").write(out)
    print("written", dst)
