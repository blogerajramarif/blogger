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

META_MARK = "<!-- META-DESCRIPTION-PATCH -->"
META_JS = META_MARK + """
  <script type='text/javascript'>
  //<![CDATA[
  (function () {
    // Blogger cannot give posts a search description through its API and the theme has no post-snippet tag in <head>.
    // On a single-post page with no meta description, build one from the opening paragraph (Google renders JavaScript).
    function set(attr, name, text) {
      var el = document.querySelector('meta[' + attr + '="' + name + '"]');
      if (el) { if (!el.getAttribute('content')) el.setAttribute('content', text); return; }
      el = document.createElement('meta'); el.setAttribute(attr, name); el.setAttribute('content', text);
      document.head.appendChild(el);
    }
    function run() {
      var bodies = document.querySelectorAll('.post-body');
      if (bodies.length !== 1 || !document.querySelector('link[rel="canonical"]')) return;
      var ps = bodies[0].querySelectorAll('p'), text = '';
      for (var i = 0; i < ps.length; i++) {
        var t = (ps[i].textContent || '').replace(/\\s+/g, ' ').trim();
        if (t.length >= 60) { text = t; break; }
      }
      if (!text) text = (bodies[0].textContent || '').replace(/\\s+/g, ' ').trim();
      if (text.length > 155) text = text.slice(0, 154).replace(/\\s+\\S*$/, '') + '\\u2026';
      if (!text) return;
      set('name', 'description', text);
      set('property', 'og:description', text);
      set('name', 'twitter:description', text);
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', run); else run();
  })();
  //]]>
  </script>
"""


def patch(xml, url=FONT_URL):
    if "]]></b:skin>" not in xml or xml.count("</body>") != 1:
        raise SystemExit("Unexpected theme structure.")
    if MARK in xml and META_MARK in xml:
        raise SystemExit("Theme already fully patched.")
    if MARK not in xml:
        css = CSS % {"mark": MARK, "url": url}
        xml = xml.replace("]]></b:skin>", css + "]]></b:skin>", 1)
        xml = xml.replace("</body>", JS + "</body>", 1)
    if META_MARK not in xml:
        xml = xml.replace("</body>", META_JS + "</body>", 1)
    return xml

if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    url = sys.argv[3] if len(sys.argv) > 3 else FONT_URL
    out = patch(open(src, encoding="utf-8").read(), url)
    open(dst, "w", encoding="utf-8").write(out)
    print("written", dst)
