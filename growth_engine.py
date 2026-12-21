#!/usr/bin/env python3
"""Blog Growth & Discoverability Engine.

Runs AFTER publishing and never creates posts. It works from what is actually live on Blogger:

  audit      SEO/GEO audit of every live post (title, headings, alt text, schema, FAQ, links, length)
  fix        idempotent, additive fixes inside one marked block per post: image alt text, JSON-LD schema
             (BlogPosting + FAQPage), EN<->UR cross links, related-reading internal links
  distribute posts new live articles to Telegram / Bluesky / Mastodon (only platforms with secrets set)
  gsc        Google Search Console: sitemap submit, indexing status per URL, search performance
  analytics  Blogger page views + public-page health (robots.txt, sitemap.xml, canonical, meta, rendered JSON-LD)
  outreach   legitimate backlink kit (source notification drafts, editorial/community targets). Never auto-sent.

Without --apply nothing is written to Blogger and nothing is posted anywhere (report only).
"""
import argparse
import datetime
import html
import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

import requests

BASE = Path(__file__).resolve().parent
STATE_FILE = BASE / "growth_state.json"
OUT = BASE / "growth"
UA = {"User-Agent": "Mozilla/5.0 (compatible; BlogGrowthEngine/1.0)"}
BLOCK_RE = re.compile(r"<!--growth:start-->.*?<!--growth:end-->", re.S)
ARABIC = re.compile(r"[؀-ۿ]")
STOP = set("the and for with from that this have has had will was were are not but its into over after about what when who "
           "how why new says said say amid more than their they them his her out one two all can could would year years "
           "today now news live latest update updates first last your you our can does did".split())
RICH_FROM = "2026-12-18"  # richer schema/E-E-A-T block only for posts published from this date; older posts keep their current block
POLICY_TITLE = "About this blog and editorial policy"
T = {
    "en": {"related": "Related reading", "alt": "اردو میں پڑھیں", "altlang": "ur"},
    "ur": {"related": "مزید پڑھیں", "alt": "Read in English", "altlang": "en"},
}


# ------------------------------------------------------------------ small helpers
def now():
    return datetime.datetime.now(datetime.timezone.utc)


def load_state():
    base = {"distributed": {}, "outreach": {}, "schema_stripped": False, "last_run": None}
    if STATE_FILE.exists():
        try:
            base.update(json.loads(STATE_FILE.read_text(encoding="utf-8")))
        except Exception:
            pass
    return base


def save_state(st):
    STATE_FILE.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")


def strip_tags(t):
    t = re.sub(r"<(script|style)\b.*?</\1>", " ", t or "", flags=re.S | re.I)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()


def toks(s):
    return {w for w in re.findall(r"\w{3,}", (s or "").lower()) if w not in STOP}


def lang_of(post):
    t = post.get("title", "")
    letters = re.findall(r"\w", t)
    return "ur" if letters and len(ARABIC.findall(t)) / len(letters) > 0.3 else "en"


def parse_time(s):
    try:
        return datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return now()


def host(u):
    return urlparse(u).netloc.replace("www.", "")


def get(url, **kw):
    return requests.get(url, headers=UA, timeout=kw.pop("timeout", 25), **kw)


# ------------------------------------------------------------------ Blogger access (reuses the existing token)
def fetch_live_posts(service, blog_id):
    posts, token = [], None
    while True:
        r = service.posts().list(blogId=blog_id, status=["LIVE"], fetchBodies=True, maxResults=100,
                                 orderBy="PUBLISHED", pageToken=token).execute()
        posts += r.get("items", [])
        token = r.get("nextPageToken")
        if not token:
            return posts


def blog_info(service, blog_id):
    try:
        b = service.blogs().get(blogId=blog_id).execute()
        return {"name": b.get("name", "Blog"), "url": b.get("url", "").rstrip("/") + "/", "id": blog_id}
    except Exception as ex:
        print("  ! blogs.get failed:", ex)
        return {"name": "Blog", "url": "", "id": blog_id}


# ------------------------------------------------------------------ text extraction
def description_of(content, limit=158):
    c = BLOCK_RE.sub("", content or "")
    for m in re.finditer(r"<p\b[^>]*>(.*?)</p\s*>", c, flags=re.S | re.I):
        t = strip_tags(m.group(1))
        if len(t) >= 60:
            return (t[:limit - 1].rsplit(" ", 1)[0] + "…") if len(t) > limit else t
    t = strip_tags(c)
    return (t[:limit - 1].rsplit(" ", 1)[0] + "…") if len(t) > limit else t


def first_image(content):
    m = re.search(r"<img\b[^>]*\bsrc=[\"']([^\"']+)", content or "", re.I)
    return m.group(1) if m else ""


def extract_faq(content):
    c = BLOCK_RE.sub("", content or "")
    pairs = [(strip_tags(q), strip_tags(a)) for q, a in re.findall(
        r"<h3\b[^>]*class=\"gq\"[^>]*>(.*?)</h3>\s*<div\b[^>]*>(.*?)</div>", c, flags=re.S | re.I)]
    if pairs:
        return [p for p in pairs if p[0] and len(p[1]) > 10]
    m = re.search(r"<h2\b[^>]*>[^<]*(faq|frequently asked|سوالات)[^<]*</h2>(.*?)(?=<h2\b|$)", c, flags=re.S | re.I)
    if m:
        return [(strip_tags(q), strip_tags(a)) for q, a in re.findall(
            r"<h3\b[^>]*>(.*?)</h3>\s*<(?:p|div)\b[^>]*>(.*?)</(?:p|div)>", m.group(2), flags=re.S | re.I)
            if len(strip_tags(a)) > 10]
    return []


# ------------------------------------------------------------------ audit
def audit_post(post, all_posts, pairs=None):
    twin = (pairs or {}).get(post["id"])
    c = BLOCK_RE.sub("", post.get("content", ""))
    lang = lang_of(post)
    title = post.get("title", "")
    words = len(strip_tags(c).split())
    imgs = re.findall(r"<img\b[^>]*>", c, flags=re.I)
    no_alt = [i for i in imgs if not re.search(r"\balt=[\"'][^\"']+[\"']", i, re.I)]
    ext = {host(u) for u in re.findall(r"href=[\"'](https?://[^\"']+)", c) if host(u) != host(post.get("url", ""))}
    internal = [u for u in re.findall(r"href=[\"'](https?://[^\"']+)", c) if host(u) == host(post.get("url", ""))]
    h2 = len(re.findall(r"<h2\b", c, re.I))
    has_schema = "application/ld+json" in post.get("content", "")
    checks = [  # (name, passed, weight, advice)
        ("title length", 25 <= len(title) <= (80 if lang == "ur" else 65), 10, "keep the title between 25 and 65 characters"),
        ("no H1 in body", not re.search(r"<h1\b", c, re.I), 8, "remove H1 from the body"),
        ("structured headings (3+ H2)", h2 >= 3, 10, "add more H2 sections"),
        ("opening answer paragraph", len(description_of(c)) >= 60, 8, "open with a clear 40-60 word answer"),
        ("substance (words)", words >= (450 if lang == "ur" else 600), 10, "add depth (600+ words)"),
        ("image alt text", not no_alt, 8, f"{len(no_alt)} image(s) without alt text"),
        ("has an image", bool(imgs), 4, "add a relevant, licensed image"),
        ("cites sources (2+ outside sites)", len(ext) >= 2, 12, "link to 2+ primary sources"),
        ("internal links", len(internal) >= 1 or len(all_posts) < 3, 8, "link to related articles"),
        ("FAQ block", bool(extract_faq(c)), 6, "add Q&A for AI answer engines"),
        ("schema markup", has_schema, 8, "add JSON-LD schema"),
        ("labels (3+)", len(post.get("labels", [])) >= 3, 4, "add 3+ labels"),
        ("language counterpart linked", twin is None or twin.get("url") in post.get("content", ""), 4,
         "link the English and Urdu versions"),
    ]
    score = sum(w for _, ok, w, _ in checks if ok)
    issues = [f"{n}: {a}" for n, ok, w, a in checks if not ok]
    return {"id": post["id"], "title": title, "url": post.get("url"), "lang": lang, "score": score,
            "words": words, "issues": issues}


# ------------------------------------------------------------------ fixes (one marked block per post)
def find_pairs(posts, window_min=45):
    """EN<->UR twins: the agents publish both languages within minutes of each other."""
    pairs, used = {}, set()
    items = sorted(posts, key=lambda p: p.get("published", ""))
    for p in items:
        if p["id"] in used:
            continue
        lp, tp = lang_of(p), parse_time(p.get("published", ""))
        best = None
        for q in items:
            if q["id"] == p["id"] or q["id"] in used or lang_of(q) == lp:
                continue
            d = abs((parse_time(q.get("published", "")) - tp).total_seconds()) / 60
            if d <= window_min and (best is None or d < best[0]):
                best = (d, q)
        if best:
            q = best[1]
            pairs[p["id"]], pairs[q["id"]] = q, p
            used.update({p["id"], q["id"]})
    return pairs


def related_for(post, posts, limit=3):
    lang = lang_of(post)
    want = toks(post["title"] + " " + " ".join(post.get("labels", [])))
    scored = []
    for q in posts:
        if q["id"] == post["id"] or lang_of(q) != lang:
            continue
        have = toks(q["title"] + " " + " ".join(q.get("labels", [])))
        k = len(want & have)
        if k >= 2:
            scored.append((k, q.get("published", ""), q))
    scored.sort(key=lambda x: x[1], reverse=True)   # newest first ...
    scored.sort(key=lambda x: -x[0])                # ... then best overlap first (stable)
    return [q for _, _, q in scored[:limit]]


def is_rich(post):
    return (post.get("published") or "")[:10] >= RICH_FROM


def jsonld(post, blog, twin, faq, st=None):
    lang = lang_of(post)
    desc = description_of(post["content"])
    art = {"@context": "https://schema.org", "@type": "BlogPosting", "headline": post["title"][:110],
           "description": desc, "inLanguage": lang, "url": post["url"],
           "mainEntityOfPage": {"@type": "WebPage", "@id": post["url"]},
           "datePublished": post.get("published"), "dateModified": post.get("updated") or post.get("published"),
           "author": {"@type": "Organization", "name": blog["name"], "url": blog["url"]},
           "publisher": {"@type": "Organization", "name": blog["name"], "url": blog["url"]}}
    img = first_image(post["content"])
    if img:
        art["image"] = [img]
    if post.get("labels"):
        art["keywords"] = ", ".join(l for l in post["labels"] if not l.isupper() or len(l) < 4)[:200]
    if twin:
        art["workTranslation"] = {"@type": "BlogPosting", "url": twin["url"], "inLanguage": lang_of(twin),
                                  "headline": twin["title"][:110]}
    docs = [art]
    if is_rich(post):  # entity / AI-retrieval / breadcrumb / E-E-A-T signals (new posts only)
        text = strip_tags(BLOCK_RE.sub("", post["content"]))
        words = len(text.split())
        labels = [l for l in (post.get("labels") or []) if l]
        art.update({"isAccessibleForFree": True, "wordCount": words,
                    "timeRequired": f"PT{max(1, round(words / 200))}M",
                    "speakable": {"@type": "SpeakableSpecification", "cssSelector": [".post-title", ".post-body p:first-of-type"]},
                    "copyrightHolder": {"@type": "Organization", "name": blog["name"]},
                    "abstract": desc})
        if labels:
            art["articleSection"] = labels[0]
            art["about"] = [{"@type": "Thing", "name": l} for l in labels[:5]]
        if img:
            art["thumbnailUrl"] = img
            art["image"] = [{"@type": "ImageObject", "url": img, "caption": post["title"][:110]}]
        if st and st.get("policy_url"):
            art["publishingPrinciples"] = st["policy_url"]
        if any(l.lower() == "australia" for l in labels):  # regional targeting signals
            art["inLanguage"] = "en-AU"
            art["contentLocation"] = {"@type": "Country", "name": "Australia"}
            art["audience"] = {"@type": "Audience", "geographicArea": {"@type": "Country", "name": "Australia"}}
        ents = {"TGA": ("Therapeutic Goods Administration", "https://www.tga.gov.au/"),
                "OAIC": ("Office of the Australian Information Commissioner", "https://www.oaic.gov.au/"),
                "Australian Digital Health Agency": ("Australian Digital Health Agency", "https://www.digitalhealth.gov.au/"),
                "Digital Rights Watch": ("Digital Rights Watch", "https://digitalrightswatch.org.au/")}
        ment = [{"@type": "Organization", "name": n, "url": u} for k, (n, u) in ents.items() if k in text]
        if ment:
            art["mentions"] = ment
        if any(l.lower() in ("true story", "urdu novel", "urdu stories") for l in labels):
            art["genre"] = "Urdu literary fiction inspired by a true story"
        crumbs = [{"@type": "ListItem", "position": 1, "name": blog["name"], "item": blog["url"]}]
        if labels:
            crumbs.append({"@type": "ListItem", "position": 2, "name": labels[0],
                           "item": blog["url"] + "search/label/" + requests.utils.quote(labels[0])})
        crumbs.append({"@type": "ListItem", "position": len(crumbs) + 1, "name": post["title"][:110], "item": post["url"]})
        docs.append({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": crumbs})
        docs.append({"@context": "https://schema.org", "@type": "WebSite", "name": blog["name"], "url": blog["url"],
                     "inLanguage": ["en", "ur"],
                     "potentialAction": {"@type": "SearchAction", "target": blog["url"] + "search?q={search_term_string}",
                                         "query-input": "required name=search_term_string"}})
    if faq:
        docs.append({"@context": "https://schema.org", "@type": "FAQPage", "inLanguage": lang,
                     "mainEntity": [{"@type": "Question", "name": q,
                                     "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq[:8]]})
    out = ""
    for d in docs:
        s = json.dumps(d, ensure_ascii=False).replace("</", "<\\/")
        out += '<script type="application/ld+json">' + s + "</script>"
    return out


def fix_alt(content, title):
    def repl(m):
        tag = m.group(0)
        if re.search(r"\balt=[\"'][^\"']+[\"']", tag, re.I):
            return tag
        tag = re.sub(r"\salt=[\"']\s*[\"']", "", tag, flags=re.I)
        return tag.replace("<img", '<img alt="%s"' % html.escape(title, quote=True)[:125], 1)
    return re.sub(r"<img\b[^>]*>", repl, content, flags=re.I)


def build_block(post, posts, blog, pairs, st):
    lang = lang_of(post)
    c = BLOCK_RE.sub("", post["content"])
    parts = []
    twin = pairs.get(post["id"])
    if twin and twin.get("url") and twin["url"] not in c:
        a = f'<a href="{html.escape(twin["url"], quote=True)}" hreflang="{T[lang]["altlang"]}" lang="{T[lang]["altlang"]}">{html.escape(T[lang]["alt"])}</a>'
        parts.append(f'<p dir="{"ltr" if lang == "en" else "rtl"}">{a}</p>')
    already_related = re.search(r"Related reading|مزید پڑھیں", c)
    rel = [] if already_related else related_for(post, posts)
    if rel:
        lis = "".join(f'<li><a href="{html.escape(q["url"], quote=True)}">{html.escape(q["title"])}</a></li>' for q in rel)
        parts.append(f'<h2>{T[lang]["related"]}</h2><ul>{lis}</ul>')
    if is_rich(post) and st.get("policy_url"):
        lab = "ادارتی پالیسی اور اس بلاگ کے بارے میں" if lang == "ur" else "About this blog and editorial policy"
        parts.append(f'<p><small><a href="{html.escape(st["policy_url"], quote=True)}">{lab}</a></small></p>')
    if not st.get("schema_stripped"):
        parts.append(jsonld({**post, "content": c}, blog, twin, extract_faq(c), st))
    if not parts:
        return ""
    wrap = f'<div dir="{"ltr" if lang == "en" else "rtl"}">' + "".join(parts) + "</div>"
    return "<!--growth:start-->" + wrap + "<!--growth:end-->"


def plan_fix(post, posts, blog, pairs, st):
    old = post["content"]
    new = fix_alt(BLOCK_RE.sub("", old), post["title"])
    block = build_block({**post, "content": new}, posts, blog, pairs, st)
    new = new.rstrip() + ("\n" + block if block else "")
    # ignore the dateModified-only difference so an unchanged post is never rewritten
    norm = lambda s: re.sub(r'"dateModified": ?"[^"]*"', "", s)
    return new if norm(new) != norm(old) else None


# ------------------------------------------------------------------ distribution
def hashtags(post, n=3):
    out = []
    for l in post.get("labels", []):
        w = re.sub(r"[^\w]", "", l)
        if 3 <= len(w) <= 20 and not w.isupper() and w.lower() not in ("english", "urdu") and w not in out:
            out.append(w)
    return ["#" + w for w in out[:n]]


def share_text(post, limit=280):
    tags = " ".join(hashtags(post))
    head = post["title"]
    desc = description_of(post["content"], 170)
    text = f"{head}\n\n{desc}"
    room = limit - len(post["url"]) - len(tags) - 4
    if len(text) > room:
        text = text[:room - 1].rsplit(" ", 1)[0] + "…"
    return (text + "\n" + post["url"] + (" " + tags if tags else "")).strip()


def post_telegram(post):
    tok, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not (tok and chat):
        return None
    r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                      json={"chat_id": chat, "text": share_text(post, 900), "disable_web_page_preview": False}, timeout=25)
    r.raise_for_status()
    return str(r.json()["result"]["message_id"])


def post_mastodon(post):
    base, tok = os.getenv("MASTODON_BASE_URL"), os.getenv("MASTODON_TOKEN")
    if not (base and tok):
        return None
    r = requests.post(base.rstrip("/") + "/api/v1/statuses", headers={"Authorization": "Bearer " + tok,
                      "Idempotency-Key": "growth-" + post["id"]},
                      data={"status": share_text(post, 480), "language": lang_of(post), "visibility": "public"}, timeout=25)
    r.raise_for_status()
    return r.json().get("url")


def post_bluesky(post):
    handle, pw = os.getenv("BLUESKY_HANDLE"), os.getenv("BLUESKY_APP_PASSWORD")
    if not (handle and pw):
        return None
    s = requests.post("https://bsky.social/xrpc/com.atproto.server.createSession",
                      json={"identifier": handle, "password": pw}, timeout=25)
    s.raise_for_status()
    sess = s.json()
    text = share_text(post, 295)
    b = text.encode("utf-8")
    facets = []
    u = post["url"].encode("utf-8")
    i = b.find(u)
    if i >= 0:
        facets.append({"index": {"byteStart": i, "byteEnd": i + len(u)},
                       "features": [{"$type": "app.bsky.richtext.facet#link", "uri": post["url"]}]})
    for tag in hashtags(post):
        t = tag.encode("utf-8")
        j = b.find(t)
        if j >= 0:
            facets.append({"index": {"byteStart": j, "byteEnd": j + len(t)},
                           "features": [{"$type": "app.bsky.richtext.facet#tag", "tag": tag[1:]}]})
    rec = {"$type": "app.bsky.feed.post", "text": text, "createdAt": now().isoformat().replace("+00:00", "Z"),
           "langs": [lang_of(post)], "facets": facets,
           "embed": {"$type": "app.bsky.embed.external", "external": {
               "uri": post["url"], "title": post["title"][:200], "description": description_of(post["content"], 250)}}}
    r = requests.post("https://bsky.social/xrpc/com.atproto.repo.createRecord",
                      headers={"Authorization": "Bearer " + sess["accessJwt"]},
                      json={"repo": sess["did"], "collection": "app.bsky.feed.post", "record": rec}, timeout=25)
    r.raise_for_status()
    return r.json().get("uri")


PLATFORMS = {"telegram": post_telegram, "bluesky": post_bluesky, "mastodon": post_mastodon}


def distribute(posts, st, apply, max_posts=3, max_age_h=72):
    log = []
    cutoff = now() - datetime.timedelta(hours=max_age_h)
    fresh = [p for p in sorted(posts, key=lambda p: p.get("published", ""))
             if parse_time(p.get("published", "")) >= cutoff][-max_posts:]
    configured = {n for n, f in PLATFORMS.items() if _configured(n)}
    for n in PLATFORMS:
        if n not in configured:
            log.append(f"{n}: not configured (secrets missing) - skipped")
    for p in fresh:
        done = st["distributed"].setdefault(p["id"], {})
        for name in sorted(configured):
            if name in done:
                continue
            if not apply:
                log.append(f"{name}: WOULD post '{p['title'][:60]}'")
                continue
            try:
                ref = PLATFORMS[name](p)
                done[name] = ref or "ok"
                log.append(f"{name}: posted '{p['title'][:60]}' -> {ref}")
            except Exception as ex:
                log.append(f"{name}: FAILED for '{p['title'][:50]}': {ex}")
        if not done:
            st["distributed"].pop(p["id"], None)
    return log


def _configured(name):
    need = {"telegram": ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"), "bluesky": ("BLUESKY_HANDLE", "BLUESKY_APP_PASSWORD"),
            "mastodon": ("MASTODON_BASE_URL", "MASTODON_TOKEN")}[name]
    return all(os.getenv(k) for k in need)


# ------------------------------------------------------------------ Google Search Console
def gsc_service():
    sa, tok = os.getenv("GSC_SERVICE_ACCOUNT_JSON", "").strip(), os.getenv("GSC_TOKEN_JSON", "").strip()
    scopes = ["https://www.googleapis.com/auth/webmasters"]
    from googleapiclient.discovery import build
    if sa:
        from google.oauth2 import service_account
        creds = service_account.Credentials.from_service_account_info(json.loads(sa), scopes=scopes)
    elif tok:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        creds = Credentials.from_authorized_user_info(json.loads(tok), scopes)
        if not creds.valid and creds.refresh_token:
            creds.refresh(Request())
    else:
        return None
    return build("searchconsole", "v1", credentials=creds, cache_discovery=False)


def run_gsc(blog, posts, apply, metrics):
    lines = []
    try:
        svc = gsc_service()
    except Exception as ex:
        return [f"Search Console: credentials present but unusable: {ex}"]
    if svc is None:
        return ["Search Console: NOT CONFIGURED. Add secret GSC_SERVICE_ACCOUNT_JSON (or GSC_TOKEN_JSON) - see growth/SETUP.md."]
    try:
        sites = [s["siteUrl"] for s in svc.sites().list().execute().get("siteEntry", [])]
        site = os.getenv("GSC_SITE_URL") or next((s for s in sites if host(s.replace("sc-domain:", "https://")) == host(blog["url"])), None)
        if not site:
            return [f"Search Console: connected, but this blog ({blog['url']}) is not among its properties {sites}. "
                    "Add it in Search Console and share it with the service account."]
        lines.append(f"Search Console property: {site}")
        base = blog["url"]
        want = [base + "sitemap.xml"]
        have = {s.get("path") for s in svc.sitemaps().list(siteUrl=site).execute().get("sitemap", [])}
        for sm in want:
            if sm in have:
                lines.append(f"sitemap already submitted: {sm}")
            elif apply:
                svc.sitemaps().submit(siteUrl=site, feedpath=sm).execute()
                lines.append(f"sitemap submitted: {sm}")
            else:
                lines.append(f"sitemap WOULD be submitted: {sm}")
        for s in svc.sitemaps().list(siteUrl=site).execute().get("sitemap", []):
            lines.append(f"sitemap {s.get('path')}: errors={s.get('errors', 0)} warnings={s.get('warnings', 0)} "
                         f"last downloaded={s.get('lastDownloaded', 'never')}")
        end = datetime.date.today() - datetime.timedelta(days=2)
        start = end - datetime.timedelta(days=27)
        body = {"startDate": start.isoformat(), "endDate": end.isoformat(), "rowLimit": 25}
        tot = svc.searchanalytics().query(siteUrl=site, body={**body, "dimensions": ["date"], "rowLimit": 40}).execute().get("rows", [])
        clicks, imps = sum(r["clicks"] for r in tot), sum(r["impressions"] for r in tot)
        metrics["gsc"] = {"clicks_28d": clicks, "impressions_28d": imps}
        lines.append(f"28-day search performance: {int(clicks)} clicks, {int(imps)} impressions")
        for dim in ("page", "query"):
            rows = svc.searchanalytics().query(siteUrl=site, body={**body, "dimensions": [dim]}).execute().get("rows", [])
            lines.append(f"top {dim}s:")
            lines += [f"  - {r['keys'][0]}: {int(r['clicks'])} clicks / {int(r['impressions'])} impr / pos {r['position']:.1f}" for r in rows[:10]]
        lines.append("indexing status (URL Inspection):")
        for p in sorted(posts, key=lambda p: p.get("published", ""), reverse=True)[:15]:
            try:
                r = svc.urlInspection().index().inspect(body={"inspectionUrl": p["url"], "siteUrl": site}).execute()
                ix = r.get("inspectionResult", {}).get("indexStatusResult", {})
                lines.append(f"  - {ix.get('coverageState', '?')} | crawled {ix.get('lastCrawlTime', 'never')} | {p['url']}")
            except Exception as ex:
                lines.append(f"  - inspection failed for {p['url']}: {str(ex)[:100]}")
    except Exception as ex:
        lines.append(f"Search Console error: {str(ex)[:300]}")
    return lines


# ------------------------------------------------------------------ analytics + rendered-page health
def tag_attrs(page, tag):
    """All <tag ...> elements of a page as attribute dicts (any quote style, any attribute order)."""
    out = []
    for m in re.finditer(r"<%s\b([^>]*)>" % tag, page, flags=re.I):
        out.append({k.lower(): html.unescape(v[1:-1]) for k, v in
                    re.findall(r"([\w:-]+)\s*=\s*(\"[^\"]*\"|'[^']*')", m.group(1))})
    return out


def fetch_page(url, tries=3):
    for i in range(tries):
        r = get(url)
        if r.status_code != 429:
            return r
        time.sleep(4 * (i + 1))
    return r


def public_checks(blog, posts, sample=6):
    out, base = [], blog["url"]
    if not base:
        return ["public checks skipped: blog URL unknown"]
    for path in ("robots.txt", "sitemap.xml"):
        try:
            r = get(base + path)
            if r.status_code != 200:   # Blogger occasionally answers 404/429 to rapid requests; look once more
                time.sleep(4)
                r = get(base + path)
            note = ""
            if path == "sitemap.xml" and r.ok:
                note = f", {len(re.findall(r'<loc>', r.text))} <loc> entries"
            out.append(f"{path}: HTTP {r.status_code}{note}")
        except Exception as ex:
            out.append(f"{path}: unreachable ({str(ex)[:80]})")
    for p in sorted(posts, key=lambda p: p.get("published", ""), reverse=True)[:sample]:
        try:
            r = fetch_page(p["url"] + ("&" if "?" in p["url"] else "?") + "nocache=" + str(int(time.time())))
            t = r.text
            canon = next((a.get("href") for a in tag_attrs(t, "link") if a.get("rel", "").lower() == "canonical"), None)
            md = next((a.get("content", "") for a in tag_attrs(t, "meta") if a.get("name", "").lower() == "description"), "")
            ld = len(re.findall(r"application/ld\+json", t))
            h1 = len(re.findall(r"<h1\b", t, re.I))
            og = next((a.get("content", "") for a in tag_attrs(t, "meta") if a.get("property", "").lower() == "og:description"), "")
            time.sleep(1.5)
            out.append(f"{p['url']} -> HTTP {r.status_code}; canonical={'yes' if canon else 'NO'}; "
                       f"meta description={'yes (' + str(len(md)) + ' chars)' if md.strip() else 'NO'}; JSON-LD blocks={ld}; og:description={'yes' if og.strip() else 'NO'}; h1={h1}")
        except Exception as ex:
            out.append(f"{p['url']} -> unreachable ({str(ex)[:80]})")
    return out


def blogger_views(service, blog_id, metrics):
    try:
        r = service.pageViews().get(blogId=blog_id, range=["7DAYS", "30DAYS", "all"]).execute()
        counts = {c["timeRange"]: int(c["count"]) for c in r.get("counts", [])}
        metrics["blogger_pageviews"] = counts
        return [f"Blogger page views: {counts}"]
    except Exception as ex:
        return [f"Blogger page views unavailable: {str(ex)[:160]}"]


# ------------------------------------------------------------------ legitimate backlink kit
TARGETS = {
    "education": ["ASER Pakistan (aserpakistan.org) and Idara-e-Taleem-o-Aagahi (itacec.org): they publish the data this article discusses - tell them it was cited",
                  "Education / policy reporters at Dawn, The Express Tribune and The News: pitch the data angle, send the link and a 2-line summary",
                  "Relevant Pakistan education communities and subreddits: share only if it adds value to an ongoing discussion and rules allow links"],
    "healthcare": ["HFMA (hfma.org), MGMA (mgma.com) and AAPC (aapc.com) member communities: share as a practical explainer, disclose affiliation",
                   "Revenue-cycle / medical-billing LinkedIn groups and r/medicalbilling: contribute the explanation, not an ad",
                   "Trade newsletters covering revenue cycle management: offer the article as a guest explainer"],
    "world": ["Editors of newsletters and topic roundups that cover this story: send the link if your piece adds context",
              "Relevant subject communities (check each community's self-promotion rules first)",
              "Local/diaspora community pages for the countries covered"],
}


def stream_of(post):
    t = " ".join(post.get("labels", [])) + " " + post["title"] + " " + strip_tags(post["content"])[:600]
    if re.search(r"payer|medicare|billing|healthcare|eligibility|clearinghouse", t, re.I):
        return "healthcare"
    if re.search(r"education|school|student|teacher|ASER|تعلیم|اسکول", t, re.I):
        return "education"
    return "world"


def outreach_kit(posts, st, apply, max_posts=5):
    cutoff = now() - datetime.timedelta(days=7)
    new = [p for p in posts if lang_of(p) == "en" and parse_time(p.get("published", "")) >= cutoff
           and p["id"] not in st["outreach"]][:max_posts]
    if not new:
        return [], None
    md = [f"# Backlink & outreach kit - {datetime.date.today().isoformat()}", "",
          "Nothing here is sent automatically. Every item needs a human to review and send. No paid or artificial links.", ""]
    for p in new:
        c = BLOCK_RE.sub("", p["content"])
        cited = sorted({host(u) for u in re.findall(r"href=[\"'](https?://[^\"']+)", c)
                        if host(u) != host(p["url"]) and not re.search(r"wikimedia|wikipedia|creativecommons|facebook|twitter|x\.com", host(u))})
        md += [f"## {p['title']}", p["url"], "", "### 1. Tell the sources you cited (earned links start with relationships)"]
        if cited:
            md += [f"- {d}" for d in cited]
            md += ["", "Draft:", "> Hello - we cited your reporting/data in our article \"" + p["title"] + "\" (" + p["url"] +
                   "). We tried to represent it accurately. If you spot any error, tell us and we will correct it. Thank you for the work.", ""]
        else:
            md += ["- (no external sources detected - add primary sources to this article)", ""]
        md += ["### 2. Editorial and community targets (" + stream_of(p) + ")"] + [f"- {t}" for t in TARGETS[stream_of(p)]]
        md += ["", "### 3. Syndication that keeps credit with your site",
               "- Publish a short summary (not the full text) on LinkedIn/Medium with a clear link to the original, or use Medium's "
               "'Import a story' which sets the canonical URL to your page.",
               "- Add the article to a relevant resource page only when its owner agrees - never buy, swap or mass-submit links.", ""]
        if apply:
            st["outreach"][p["id"]] = datetime.date.today().isoformat()
    return [f"outreach kit for {len(new)} new article(s)"], "\n".join(md)


# ------------------------------------------------------------------ orchestration
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="write fixes to Blogger and post to social platforms")
    ap.add_argument("--max-patches", type=int, default=6)
    ap.add_argument("--only", default="", help="comma list: fix,distribute,gsc,analytics,outreach")
    args = ap.parse_args()
    only = {x for x in args.only.split(",") if x}
    want = lambda k: not only or k in only

    sys.path.insert(0, str(BASE))
    import agent  # reuse the existing Blogger authorisation and BLOG_ID
    service = agent.blogger_service()
    blog = blog_info(service, agent.BLOG_ID)
    st = load_state()
    posts = fetch_live_posts(service, agent.BLOG_ID)
    print(f"{len(posts)} live posts on {blog['name']} ({blog['url']}) | mode: {'APPLY' if args.apply else 'REPORT ONLY'}")
    metrics = {"date": datetime.date.today().isoformat(), "live_posts": len(posts)}
    rep = [f"# Growth report - {now().strftime('%Y-%m-%d %H:%M')} UTC", "",
           f"Blog: {blog['name']} | live posts: {len(posts)} | mode: {'APPLY' if args.apply else 'report only (nothing written)'}", ""]

    pairs = find_pairs(posts)
    audits = [audit_post(p, posts, pairs) for p in posts]
    avg = sum(a["score"] for a in audits) / max(len(audits), 1)
    metrics["avg_seo_geo_score"] = round(avg, 1)
    rep += ["## 1. SEO / GEO audit of live posts", f"Average score: {avg:.0f}/100 | EN-UR pairs found: {len(pairs) // 2}", ""]
    for a in sorted(audits, key=lambda a: a["score"])[:15]:
        rep.append(f"- {a['score']}/100 [{a['lang']}] {a['title'][:70]} - " + ("; ".join(a["issues"][:4]) or "ok"))
    issue_count = Counter(i.split(":")[0] for a in audits for i in a["issues"])
    rep += ["", "Most common gaps: " + (", ".join(f"{k} ({v})" for k, v in issue_count.most_common(5)) or "none"), ""]

    if want("fix"):
        rep += ["## 1b. Trust page (E-E-A-T)"] + ["- " + l for l in ensure_policy_page(service, agent.BLOG_ID, st, args.apply)] + [""]
        rep.append("## 2. Fixes (alt text, schema, EN-UR links, internal links)")
        done = 0
        for p in sorted(posts, key=lambda p: p.get("published", ""), reverse=True):
            new = plan_fix(p, posts, blog, pairs, st)
            if not new:
                continue
            if done >= args.max_patches:
                rep.append(f"- queued for next run: {p['title'][:60]}")
                continue
            if not args.apply:
                rep.append(f"- WOULD update: {p['title'][:70]}")
                done += 1
                continue
            try:
                service.posts().patch(blogId=agent.BLOG_ID, postId=p["id"], body={"content": new}).execute()
                back = service.posts().get(blogId=agent.BLOG_ID, postId=p["id"]).execute()
                kept = "application/ld+json" in back.get("content", "")
                if not kept and not st["schema_stripped"]:
                    st["schema_stripped"] = True
                    rep.append("- NOTE: Blogger removed the JSON-LD script from the post body; schema injection disabled "
                               "(theme-level schema is needed instead).")
                    service.posts().patch(blogId=agent.BLOG_ID, postId=p["id"],
                                          body={"content": new_without_schema(new)}).execute()
                rep.append(f"- updated: {p['title'][:70]} (schema kept: {kept})")
                done += 1
                time.sleep(1.5)
            except Exception as ex:
                rep.append(f"- FAILED {p['title'][:50]}: {str(ex)[:150]}")
        if not done:
            rep.append("- nothing to change (all posts already optimised)")
        rep.append("")

    if want("distribute"):
        rep += ["## 3. Content distribution"] + ["- " + l for l in distribute(posts, st, args.apply)] + [""]
    if want("gsc"):
        rep += ["## 4. Google Search Console"] + ["- " + l for l in run_gsc(blog, posts, args.apply, metrics)] + [""]
    if want("analytics"):
        rep += ["## 5. Traffic and rendered-page health"] + ["- " + l for l in blogger_views(service, agent.BLOG_ID, metrics)]
        rep += ["- " + l for l in public_checks(blog, posts)] + [""]
    kit = None
    if want("outreach"):
        lines, kit = outreach_kit(posts, st, args.apply)
        rep += ["## 6. Backlinks (legitimate outreach only)"] + ["- " + l for l in (lines or ["no new English articles needing a kit"])] + [""]

    OUT.mkdir(exist_ok=True)
    (OUT / "reports").mkdir(exist_ok=True)
    text = "\n".join(rep)
    (OUT / "reports" / f"{datetime.date.today().isoformat()}.md").write_text(text, encoding="utf-8")
    (OUT / "latest.md").write_text(text, encoding="utf-8")
    if kit:
        (OUT / "outreach").mkdir(exist_ok=True)
        (OUT / "outreach" / f"{datetime.date.today().isoformat()}.md").write_text(kit, encoding="utf-8")
    if args.apply:
        hist = OUT / "metrics.json"
        data = json.loads(hist.read_text(encoding="utf-8")) if hist.exists() else []
        data = [d for d in data if d.get("date") != metrics["date"]] + [metrics]
        hist.write_text(json.dumps(data[-365:], indent=1), encoding="utf-8")
        st["last_run"] = now().isoformat()
        save_state(st)
    print(text)


POLICY_HTML = """<p>This blog publishes long-form English and Urdu articles on Pakistani education, healthcare billing technology, and Urdu fiction and true-story writing.</p>
<h2>How articles are made</h2>
<p>Many articles are drafted with the help of AI tools and then passed through an automated editing step that checks structure, grammar, links and headline quality. Statements about facts, figures and laws should cite a named, linkable source in the article. Stories published as fiction or as true-story-inspired fiction say so clearly, and names and identifying details are changed to protect real people.</p>
<h2>Sources and accuracy</h2>
<p>We prefer primary and official sources. Where numbers are given, the source is named. If a source cannot be confirmed, the claim is left out or clearly marked as uncertain.</p>
<h2>Corrections</h2>
<p>If you find an error, tell us in the comments of the article. Verified corrections are made in the article itself and the update date changes accordingly.</p>
<h2>Images</h2>
<p>Illustrations are either AI-generated or original artwork and are labelled as such. They are not photographs of real events unless stated.</p>
<h2>Medical and health information</h2>
<p>Health and billing content is general information for education, not medical, legal or financial advice. Consult a qualified professional for decisions that affect you.</p>
<h2>Independence</h2>
<p>The blog is independent. Product mentions (for example E&amp;B) are labelled and describe intended capabilities carefully.</p>"""


def ensure_policy_page(service, blog_id, st, apply):
    """Creates one trust page (about + editorial standards + corrections) if it does not exist. Never edits other pages."""
    try:
        pages = service.pages().list(blogId=blog_id, fetchBodies=False).execute().get("items", [])
        if not isinstance(pages, list):
            pages = []
    except Exception as ex:
        return [f"pages list failed: {str(ex)[:120]}"]
    for p in pages:
        if p.get("title") == POLICY_TITLE:
            st["policy_url"] = p.get("url") if isinstance(p.get("url"), str) else st.get("policy_url")
            return [f"trust page exists: {p.get('url')}"]
    if not apply:
        return ["WOULD create trust page: " + POLICY_TITLE]
    try:
        p = service.pages().insert(blogId=blog_id, isDraft=False,
                                   body={"title": POLICY_TITLE, "content": POLICY_HTML}).execute()
        st["policy_url"] = p.get("url") if isinstance(p.get("url"), str) else st.get("policy_url")
        return [f"created trust page: {p.get('url')}"]
    except Exception as ex:
        return [f"could not create trust page: {str(ex)[:150]}"]


def new_without_schema(content):
    return re.sub(r'<script type="application/ld\+json">.*?</script>', "", content, flags=re.S)


if __name__ == "__main__":
    main()
