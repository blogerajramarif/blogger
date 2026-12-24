#!/usr/bin/env python3
"""
Viral News -> Blogger agent (English + Urdu) with keyword research, SEO + GEO structure and scoring.
  news: public RSS feeds + Google Trends | keywords: Google autocomplete
  writing: Groq (optional) or Gemini free API | posting: Blogger API

Commands:
  python agent.py auth                 # one-time Google login for Blogger
  python agent.py run                  # find stories, write EN+UR, save as DRAFTS
  python agent.py run --count 5        # process up to 5 stories
  python agent.py run --dry-run        # write articles to ./preview, don't touch Blogger
  python agent.py run --publish        # publish non-sensitive stories directly (not recommended)
  python agent.py link                 # after you publish a pair: EN<->UR links, saves URLs, social posts
  python agent.py hub --dry-run        # preview the healthcare technology page locally
  python agent.py hub                  # create the permanent Blogger page as a draft
"""
import os, re, sys, json, html, time, hashlib, base64, shutil, datetime, argparse
from pathlib import Path
from urllib.parse import urlparse

import feedparser
import requests
from dotenv import load_dotenv
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build

BASE = Path(__file__).parent
load_dotenv(BASE / ".env")
load_dotenv(BASE / "settings.env")

BLOG_ID = os.getenv("BLOG_ID", "6790119114886944481")
GEMINI_KEY = os.getenv("GEMINI_API_KEY", "")
GROQ_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
# Tried in order. If one is unavailable or out of free quota, the next is used.
MODELS = [m.strip() for m in os.getenv("GEMINI_MODELS", "gemini-3.8-flash,gemini-3.5-flash-lite").split(",") if m.strip()]
IMAGE_MODEL = os.getenv("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image")
# Off by default: Gemini image generation is not part of the free API tier and the picture was never
# attached to the draft anyway. Set IMAGE_ENABLED=1 in settings.env to try it.
IMAGE_ENABLED = os.getenv("IMAGE_ENABLED", "0") == "1"
SEO_AUTOFIX = os.getenv("SEO_AUTOFIX", "1") != "0"   # one rewrite when a post scores below MIN_SCORE
try:
    MIN_SCORE = int(os.getenv("MIN_SCORE", "75"))
except ValueError:
    MIN_SCORE = 75
SCOPES = ["https://www.googleapis.com/auth/blogger"]
CREDS_FILE = BASE / "credentials.json"
TOKEN_FILE = BASE / "token.json"
STATE_FILE = BASE / "state.json"
UA = {"User-Agent": "ViralBlogAgent/1.0 (personal blog automation)"}

FEEDS = {
    "BBC World": "http://feeds.bbci.co.uk/news/world/rss.xml",
    "Al Jazeera": "https://www.aljazeera.com/xml/rss/all.xml",
    "The Guardian": "https://www.theguardian.com/world/rss",
    "The Guardian Environment": "https://www.theguardian.com/environment/rss",
    "Inside Climate News": "https://insideclimatenews.org/feed/",
    "Carbon Brief": "https://www.carbonbrief.org/feed",
    "Mongabay": "https://news.mongabay.com/feed/",
    "Grist": "https://grist.org/feed/",
    "Yale Environment 360": "https://e360.yale.edu/feed.xml",
    "NOAA": "https://www.noaa.gov/rss.xml",
    "NPR": "https://feeds.npr.org/1004/rss.xml",
    "Google News": "https://news.google.com/rss?hl=en&gl=US&ceid=US:en",
    "Google Trends US": "https://trends.google.com/trending/rss?geo=US",
    "Google Trends UK": "https://trends.google.com/trending/rss?geo=GB",
    "Google Trends PK": "https://trends.google.com/trending/rss?geo=PK",
    "Google Trends IN": "https://trends.google.com/trending/rss?geo=IN",
}

# ---- Look: restrained, Reuters-inspired editorial typography. Urdu keeps its dedicated Nastaleeq stack.
PALETTE = [("#B5121B", "#F8ECEE")]
GBAR = "#B5121B"
EN_HEAD = "'Arial', 'Helvetica Neue', Helvetica, sans-serif"
EN_BODY = "'Arial', 'Helvetica Neue', Helvetica, sans-serif"
_extra_name = os.getenv("URDU_FONT_NAME", "").strip()      # the exact name your PC uses, from font_test.html
URDU_FONT_URL = os.getenv("URDU_FONT_URL", "").strip()     # optional: your own hosted .woff2/.ttf file
LOCAL_NAMES = (["Jameel Noori Nastaleeq", "JameelNooriNastaleeq", "Noori Nastaleeq", "Noori Nastaliq",
                "Jameel Noori Nastaliq"] + ([_extra_name] if _extra_name else []))
_stack = ["Jameel Noori Nastaleeq", "UrduLocal", "Noori Nastaleeq", "Noori Nastaliq", "Jameel Noori Nastaliq",
          "Nafees Nastaleeq", "Alvi Nastaleeq", "Urdu Typesetting"]
if _extra_name:
    _stack.insert(0, _extra_name)
if URDU_FONT_URL:
    _stack.insert(0, "UrduMain")
UR_FONT = ",".join("'" + n + "'" for n in _stack) + ",serif"
# 'UrduLocal' only reads fonts installed on the reader's device, so a failed web font can never hide them.
_face = "@font-face{font-family:'UrduLocal';src:" + ",".join("local('" + n + "')" for n in LOCAL_NAMES) + ";}"
if URDU_FONT_URL:
    _face += ("@font-face{font-family:'UrduMain';src:" + ",".join("local('" + n + "')" for n in LOCAL_NAMES)
              + ",url('" + URDU_FONT_URL + "');font-display:swap;}")
FONT_CSS = {
    "en": ("<style>.gpost{font-family:Arial,'Helvetica Neue',Helvetica,sans-serif;}"
           ".gpost h2,.gpost h3{font-family:Arial,'Helvetica Neue',Helvetica,sans-serif;}</style>"),
    "ur": ("<style>@import url('https://fonts.cdnfonts.com/css/jameel-noori-nastaleeq');" + _face
           + ".jameel, .jameel * {font-family:" + UR_FONT + " !important;}</style>"),
}
MOBILE_CSS = ("@media (max-width:600px){.gcard{padding:18px 16px !important;border-radius:4px !important;font-size:16px !important;}"
              ".gcard.jameel{font-size:18px !important;}"
              ".gh{font-size:20px !important;padding:0 0 9px !important;margin:30px 0 13px !important;}"
              ".jameel .gh{font-size:23px !important;}.gq{font-size:17px !important;}.jameel .gq{font-size:20px !important;}}")
FONT_CSS = {k: v.replace("</style>", MOBILE_CSS + "</style>") for k, v in FONT_CSS.items()}

TXT = {
    "en": {"answer": "Quick answer", "facts": "Key facts", "faq": "Frequently asked questions",
           "related": "Related reading", "sources": "Sources", "by": "Original reporting by:",
           "published": "Published"},
    "ur": {"answer": "مختصر جواب", "facts": "اہم نکات", "faq": "عام سوالات",
           "related": "مزید پڑھیں", "sources": "ماخذ", "by": "اصل رپورٹنگ:",
           "published": "اشاعت"},
}
UR_MONTHS = ["جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون",
             "جولائی", "اگست", "ستمبر", "اکتوبر", "نومبر", "دسمبر"]
Q_EN = ("who", "what", "why", "when", "where", "how", "is", "are", "did", "does", "will", "can")
Q_UR = ("کیا", "کیوں", "کیسے", "کب", "کون", "کہاں")
STOP = {"the", "and", "for", "with", "news", "world", "what", "why", "how", "this", "that", "from", "are", "was"}

SCHEMA = ('{"en": {"title":"","keyword":"","answer":"","key_facts":[""],"body_html":"",'
          '"faq":[{"q":"","a":""}],"labels":[],"image_alt":"","social_short":"","social_long":""}, '
          '"ur": {"title":"","keyword":"","answer":"","key_facts":[""],"body_html":"",'
          '"faq":[{"q":"","a":""}],"labels":[],"image_alt":"","social_short":"","social_long":""}, '
          '"countries": []}')


class QuotaExhausted(Exception):
    pass


# ---------------------------------------------------------------- state
def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"seen": [], "pairs": []}


def save_state(s):
    STATE_FILE.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------------------------------------------------------- google auth (Blogger)
def blogger_service():
    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CREDS_FILE.exists():
                sys.exit("credentials.json not found. See README step 3.")
            flow = InstalledAppFlow.from_client_secrets_file(str(CREDS_FILE), SCOPES)
            creds = flow.run_local_server(port=0)
        TOKEN_FILE.write_text(creds.to_json())
    return build("blogger", "v3", credentials=creds)


# ---------------------------------------------------------------- AI text (Groq optional, Gemini free)
def groq_json(prompt, max_tokens=8000):
    if not GROQ_KEY:
        return None
    body = {"model": GROQ_MODEL, "messages": [{"role": "user", "content": prompt}], "temperature": 0.4,
            "max_tokens": max_tokens, "response_format": {"type": "json_object"}}
    try:
        r = requests.post("https://api.groq.com/openai/v1/chat/completions", json=body,
                          headers={"Authorization": f"Bearer {GROQ_KEY}"}, timeout=120)
    except Exception as ex:
        print(f"  ! groq network error: {ex}")
        return None
    if r.status_code != 200:
        print(f"  ! groq returned {r.status_code}: {r.text[:300]}")
        return None
    try:
        text = r.json()["choices"][0]["message"]["content"]
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            m = re.search(r"(\{.*\}|\[.*\])", text, re.S)
            return json.loads(m.group(1))
    except Exception as ex:
        print(f"  ! groq bad reply: {ex}")
        return None


def gemini_json(prompt, max_tokens=8000):
    """Call Groq (if a key is set) then Gemini; returns parsed JSON. Raises QuotaExhausted."""
    if GROQ_KEY:
        out = groq_json(prompt, max_tokens)
        if out is not None:
            return out
        print("  ! groq failed, falling back to Gemini...")
    if not GEMINI_KEY or GEMINI_KEY.startswith("paste_"):
        sys.exit("GEMINI_API_KEY missing. Put your key in settings.env (README step 4).")
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": max_tokens,
                             "responseMimeType": "application/json"},
    }
    quota_hit = False
    for model in MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        for attempt in range(3):
            try:
                r = requests.post(url, json=body, headers={"x-goog-api-key": GEMINI_KEY}, timeout=120)
            except requests.RequestException as ex:
                print(f"  ! network error ({model}): {ex}")
                time.sleep(5)
                continue
            if r.status_code == 200:
                try:
                    parts = r.json()["candidates"][0]["content"]["parts"]
                    text = "".join(p.get("text", "") for p in parts)
                    try:
                        return json.loads(text)
                    except json.JSONDecodeError:
                        m = re.search(r"(\{.*\}|\[.*\])", text, re.S)
                        return json.loads(m.group(1))
                except Exception as ex:
                    print(f"  ! bad reply from {model}: {ex}")
                    break  # try next model
            if r.status_code == 429:
                quota_hit = True
                wait = 35 * (attempt + 1)
                print(f"  ! rate/quota limit on {model}, waiting {wait}s...")
                time.sleep(wait)
                continue
            if r.status_code in (500, 503):
                time.sleep(10)
                continue
            if r.status_code in (400, 401, 403):
                sys.exit(f"Gemini rejected the request ({r.status_code}): {r.text[:300]}\n"
                         "Check that GEMINI_API_KEY is correct.")
            print(f"  ! {model} returned {r.status_code}, trying next model")
            break
    if quota_hit:
        raise QuotaExhausted()
    raise RuntimeError("Gemini did not return a usable answer.")


def generate_image(topic, out_path):
    """Optional (IMAGE_ENABLED=1). Returns path or None. May need a paid Gemini plan."""
    if not IMAGE_ENABLED or not GEMINI_KEY or GEMINI_KEY.startswith("paste_"):
        return None
    prompt = (f"Flat vector editorial illustration, clearly not a photograph, about: {topic}. "
              "No text, no logos, no real people or faces, 16:9.")
    body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseModalities": ["IMAGE"]}}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{IMAGE_MODEL}:generateContent"
    try:
        r = requests.post(url, json=body, headers={"x-goog-api-key": GEMINI_KEY}, timeout=180)
    except requests.RequestException as ex:
        print(f"  ! image network error: {ex}")
        return None
    if r.status_code != 200:
        print(f"  ! image model returned {r.status_code}: {r.text[:200]!r} (skipping image)")
        return None
    try:
        for part in r.json()["candidates"][0]["content"]["parts"]:
            data = part.get("inlineData") or part.get("inline_data")
            if data and data.get("data"):
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(base64.b64decode(data["data"]))
                print(f"  image saved: {out_path.name}")
                return out_path
    except Exception as ex:
        print(f"  ! image parse failed: {ex}")
    return None


# ---------------------------------------------------------------- news
def strip_html(t):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t or ""))).strip()


def _feed_image(entry):
    for key in ("media_content", "media_thumbnail"):
        for media in entry.get(key, []) or []:
            url = media.get("url", "")
            if url.startswith(("https://", "http://")):
                return url
    for enclosure in entry.get("enclosures", []) or []:
        url = enclosure.get("href") or enclosure.get("url", "")
        if url.startswith(("https://", "http://")) and "image" in enclosure.get("type", ""):
            return url
    raw = entry.get("summary", "") or entry.get("description", "")
    match = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', raw, re.I)
    return html.unescape(match.group(1)) if match else ""


ENVIRONMENT_SOURCES = {
    "The Guardian Environment", "Inside Climate News", "Carbon Brief", "Mongabay",
    "Grist", "Yale Environment 360", "NOAA"
}


def is_environment_source(source):
    return source in ENVIRONMENT_SOURCES


def is_environment_topic(topic):
    terms = ("climate", "environment", "pollution", "conservation", "wildlife", "biodiversity",
             "deforestation", "ocean", "plastic", "emission", "renewable", "ecosystem", "species",
             "heatwave", "flood", "drought", "wildfire", "carbon", "forest", "nature", "water")
    low = (topic or "").lower()
    return any(term in low for term in terms)


FEED_DIAGNOSTICS = {}


def fetch_items():
    items = []
    FEED_DIAGNOSTICS.clear()
    for name, url in FEEDS.items():
        try:
            feed = feedparser.parse(url, request_headers=UA)
            FEED_DIAGNOSTICS[name] = {
                "entries": len(feed.entries),
                "warning": str(getattr(feed, "bozo_exception", ""))[:180] if getattr(feed, "bozo", False) else "",
            }
            for e in feed.entries[:20]:
                link = e.get("link", "")
                if not link.startswith(("https://", "http://")):
                    continue
                items.append({
                    "id": len(items), "source": name,
                    "title": strip_html(e.get("title", "")),
                    "summary": strip_html(e.get("summary", ""))[:700],
                    "link": link, "image_url": _feed_image(e),
                    "published": e.get("published", e.get("updated", "")),
                })
        except Exception as ex:
            FEED_DIAGNOSTICS[name] = {"entries": 0, "warning": str(ex)[:180]}
            print(f"  ! feed failed: {name}: {ex}")
    print(f"Fetched {len(items)} headlines from {len(FEEDS)} feeds.")
    empty = [name for name, info in FEED_DIAGNOSTICS.items() if info.get("entries", 0) == 0]
    if empty:
        print("  ! Feeds with no entries: " + ", ".join(empty))
    return items


def is_trends(source):
    return source.startswith("Google Trends")


# ---------------------------------------------------------------- never repeat a story
STOP = set("the and for with from that this have has had will was were are not but its into over after about what when "
           "who how why new says said say amid more than their they them his her out one two all can could would "
           "year years today now news live latest update updates first last".split())
USED_DAYS = 14


def _toks(s):
    return {w for w in re.findall(r"\w+", (s or "").lower()) if len(w) > 2 and w not in STOP}


def used_index(state):
    """Links and headline/topic word-sets of everything already written (recent only)."""
    cutoff = (datetime.date.today() - datetime.timedelta(days=USED_DAYS)).isoformat()
    links, heads, topics = set(), [], []
    for u in state.get("used", []):
        if u.get("d", "9999") < cutoff:
            continue
        links.update(u.get("links", []))
        heads += [t for t in (_toks(x) for x in u.get("titles", [])) if len(t) >= 3]
        topics.append(_toks(u.get("topic", "")))
    for t in state.get("seen", [])[-100:]:  # older state.json files only have topic names
        topics.append(_toks(t))
    return {"links": links, "heads": heads, "topics": [t for t in topics if len(t) >= 2]}


def is_used(item, idx):
    if item["link"] and item["link"] in idx["links"]:
        return True
    t = _toks(item["title"])
    if len(t) < 2:
        return False
    for h in idx["heads"]:
        k = len(t & h)
        if k >= 3 and k / min(len(t), len(h)) >= 0.5:
            return True
    return any(tp <= t for tp in idx["topics"])


def mark_used(state, story, items, idx=None):
    picked = [items[i] for i in story["item_ids"]]
    entry = {"d": datetime.date.today().isoformat(), "topic": story["topic"],
             "links": [i["link"] for i in picked if i["link"]], "titles": [i["title"] for i in picked]}
    state.setdefault("used", []).append(entry)
    state["used"] = state["used"][-300:]
    if story["topic"] not in state.setdefault("seen", []):
        state["seen"].append(story["topic"])
    if idx is not None:  # keep the in-memory index current inside one run
        idx["links"].update(entry["links"])
        idx["heads"] += [t for t in (_toks(x) for x in entry["titles"]) if len(t) >= 3]
        if len(_toks(story["topic"])) >= 2:
            idx["topics"].append(_toks(story["topic"]))
    save_state(state)


def pick_stories(items, seen, count, idx, category="world"):
    # Environment specialists define the category, while reputable general publishers may
    # corroborate the same environmental event. Aggregators are never eligible as evidence.
    fresh = {i["id"] for i in items if not is_used(i, idx) and not is_trends(i["source"])
             and i["source"] != "Google News"
             and (category == "environment" or not is_environment_source(i["source"]))}
    if not fresh:
        return []
    listing = "\n".join(f"[{i['id']}] ({i['source']}) {i['title']}" for i in items if i["id"] in fresh)
    if category == "environment":
        brief = ("Choose environmental journalism only: climate change, extreme weather, pollution, conservation, "
                 "wildlife, biodiversity, oceans, forests, energy transition, water or environmental policy. "
                 "At least one selected headline MUST come from a specialist environmental publisher "
                 "(Inside Climate News, Carbon Brief, Mongabay, Grist, Yale Environment 360, NOAA or The Guardian Environment). "
                 "Other reputable original publishers may corroborate the same event. Do not select general crime, "
                 "politics or celebrity stories unless the environmental issue is central.")
    else:
        brief = "Choose international world news only: diplomacy, politics, business, society, science, major events and public affairs. Do not choose environment-led stories; those belong in the separate Environment stream."
    prompt = f"""You are selecting {category.upper()} news stories for a two-language international news desk.
{brief}
Pick up to {count} current, substantial stories.
Rules:
- Each story MUST be supported by at least 2 DIFFERENT independent original publishers in the supplied headlines.
- Never count Google News, Google Trends, aggregators, or press-release mirrors as an independent publisher.
- Include ids of all supplied headlines that cover the same event, but use only relevant category sources.
- Skip anything already done: {json.dumps(seen[-60:], ensure_ascii=False)}
- "sensitive": true for war, terror, deaths, disasters, crime against people, politics-heavy or unverified claims.
- "topic_ur": natural Urdu topic name.
Return ONLY JSON: {{"stories":[{{"topic":"short neutral topic name","topic_ur":"...","item_ids":[ids],"sensitive":true}}]}}

HEADLINES:
{listing}"""
    data = gemini_json(prompt, 3000)
    if isinstance(data, dict):  # JSON-object mode wraps lists, so accept {"stories": [...]} or any list inside
        data = next((v for v in data.values() if isinstance(v, list)), [])
    good = []
    for s in data if isinstance(data, list) else []:
        if not isinstance(s, dict) or not s.get("topic"):
            continue
        ids = [i for i in s.get("item_ids", []) if isinstance(i, int) and i in fresh]
        outlets = {items[i]["source"] for i in ids
                   if not is_trends(items[i]["source"]) and items[i]["source"] != "Google News"}
        specialist_outlets = {items[i]["source"] for i in ids if is_environment_source(items[i]["source"])}
        if category == "environment" and (not is_environment_topic(s.get("topic")) or not specialist_outlets):
            continue
        if category == "world" and is_environment_topic(s.get("topic")):
            continue
        if len(outlets) >= 2:
            s["item_ids"] = ids
            s["category"] = category
            s["sensitive"] = bool(s.get("sensitive"))
            if any(is_used(items[i], idx) for i in ids):
                continue
            good.append(s)
            for i in ids:
                idx["heads"].append(_toks(items[i]["title"]))
                idx["links"].add(items[i]["link"])
            if len(good) >= count:
                break
    return good


# ---------------------------------------------------------------- keyword research (free)
def suggest(query, hl="en", gl=""):
    """Google autocomplete suggestions. Returns [] on any problem."""
    try:
        r = requests.get("https://suggestqueries.google.com/complete/search",
                         params={"client": "firefox", "q": query, "hl": hl, "gl": gl}, headers=UA, timeout=10)
        data = json.loads(r.content.decode("utf-8", errors="replace"))
        return [s.strip() for s in data[1] if isinstance(s, str) and s.strip() and "�" not in s]
    except Exception:
        return []


def _uniq(xs):
    seen, out = set(), []
    for x in xs:
        k = x.lower()
        if k not in seen:
            seen.add(k)
            out.append(x)
    return out


def _is_question(s, starts):
    parts = s.strip().split(" ", 1)
    return bool(parts) and parts[0].lower() in starts


def research_keywords(story, items):
    topic = story["topic"]
    base_ur = story.get("topic_ur") or topic
    en, ur = [], []
    for q in (topic, "why is " + topic, "what is " + topic):
        en += suggest(q, "en")
        time.sleep(0.4)
    for q in (base_ur, "کیا " + base_ur):
        ur += suggest(q, "ur", "pk")
        time.sleep(0.4)
    trend_terms = [items[i]["title"] for i in story["item_ids"] if is_trends(items[i]["source"])]
    en, ur = _uniq(en), _uniq(ur)
    return {"trend_terms": _uniq(trend_terms)[:4], "en": en[:12], "ur": ur[:10],
            "q_en": [s for s in en if _is_question(s, Q_EN)][:5],
            "q_ur": [s for s in ur if _is_question(s, Q_UR)][:5]}


# ---------------------------------------------------------------- writing
def clean_body(h):
    """Keep a small safe HTML vocabulary; preserve only HTTP(S) links."""
    h = re.sub(r"<(script|style)\b.*?</\1>", "", h or "", flags=re.S | re.I)
    def safe_tag(match):
        closing, tag, attrs = match.group(1), match.group(2).lower(), match.group(3) or ""
        if closing:
            return f"</{tag}>"
        if tag == "a":
            href = re.search(r"href\s*=\s*[\"'](https?://[^\"']+)[\"']", attrs, re.I)
            if href:
                return f'<a href="{html.escape(href.group(1), quote=True)}" rel="nofollow noopener">'
        return f"<{tag}>"
    pattern = r"<(?!/?(?:p|h2|h3|ul|li|strong|em|a)\b)[^>]*>|<(\s*)(/?)\s*(p|h2|h3|ul|li|strong|em|a)\b([^>]*)>"
    def replace_tag(match):
        if match.group(3) is None:
            return ""
        return safe_tag(type("Tag", (), {"group": lambda self, n: (match.group(2) if n == 1 else match.group(3) if n == 2 else match.group(4) if n == 3 else match.group(5))})())
    return re.sub(pattern, replace_tag, h, flags=re.I)


def split_breaks(body):
    """Turn <br><br> into real paragraph breaks (never delete them, that would merge paragraphs)."""
    blk = r"(</?(?:p|h2|h3|ul|ol|li|figure|figcaption|blockquote|div)\b[^>]*>)"
    body = re.sub(blk + r"\s*(?:<br\s*/?>\s*)+", r"\1", body, flags=re.I)
    body = re.sub(r"(?:<br\s*/?>\s*)+" + blk, r"\1", body, flags=re.I)
    body = re.sub(r"(?:<br\s*/?>\s*){2,}", "</p><p>", body, flags=re.I)
    return re.sub(r"<p>\s*</p>", "", body, flags=re.I)


def enforce_body_contract(body, title):
    """Remove repeated title headings and ensure the article starts with a paragraph."""
    body = re.sub(r"<h1\b[^>]*>.*?</h1\s*>", "", body or "", flags=re.I | re.S)
    title_key = re.sub(r"\s+", " ", strip_html(title)).strip().casefold()
    def drop_duplicate_heading(match):
        heading_key = re.sub(r"\s+", " ", strip_html(match.group(2))).strip().casefold()
        return "" if heading_key == title_key else match.group(0)
    body = re.sub(r"<(h2|h3)\b[^>]*>(.*?)</\1\s*>", drop_duplicate_heading, body, flags=re.I | re.S)
    body = re.sub(r"<p\b[^>]*>(.*?)</p\s*>", lambda m: "" if re.sub(r"\s+", " ", strip_html(m.group(1))).strip().casefold() == title_key else m.group(0), body, flags=re.I | re.S)
    body = clean_body(body).strip()
    while re.match(r"^<h[23]\b[^>]*>.*?</h[23]\s*>", body, flags=re.I | re.S):
        body = re.sub(r"^<h[23]\b[^>]*>.*?</h[23]\s*>", "", body, count=1, flags=re.I | re.S).lstrip()
    first_p = re.search(r"<p\b[^>]*>.*?</p\s*>", body, flags=re.I | re.S)
    if first_p and not re.match(r"^<p\b", body, flags=re.I):
        body = body[first_p.start():]
    if not re.match(r"^<p\b", body, flags=re.I) or re.search(r"<h1\b", body, flags=re.I):
        raise ValueError("Generated body must contain zero H1 elements and begin with a paragraph.")
    return body


def clean_labels(xs, limit=5):
    seen, out = set(), []
    for x in xs if isinstance(xs, list) else []:
        s = re.sub(r"[,<>]", " ", str(x)).strip()[:50]
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    return out[:limit]


def _txt(x):
    return str(x).strip() if x is not None else ""


def normalize_article(art, topic):
    out = {}
    for lang in ("en", "ur"):
        a = art[lang]
        n = {}
        for k in ("title", "answer", "body_html"):
            n[k] = _txt(a.get(k))
            if not n[k]:
                raise ValueError(f"missing {lang}.{k}")
        n["body_html"] = enforce_body_contract(n["body_html"], n["title"])
        n["keyword"] = _txt(a.get("keyword")) or topic
        n["key_facts"] = [_txt(x) for x in a.get("key_facts", []) if _txt(x)][:6]
        n["faq"] = [{"q": _txt(f["q"]), "a": _txt(f["a"])} for f in a.get("faq", [])
                    if isinstance(f, dict) and _txt(f.get("q")) and _txt(f.get("a"))][:4]
        n["labels"] = clean_labels(a.get("labels", []))
        n["image_alt"] = _txt(a.get("image_alt"))
        n["social_short"] = _txt(a.get("social_short"))
        n["social_long"] = _txt(a.get("social_long"))
        out[lang] = n
    out["countries"] = clean_labels(art.get("countries", []), 2)
    return out


def article_prompt(story, items, kw, extra=""):
    src = story.get("evidence") or [items[i] for i in story["item_ids"]]
    material = "\n".join(
        f"- ({s['source']}) {s.get('title', '')} | Original URL: {s.get('url', s.get('link', ''))}\n"
        f"Verified page text: {s.get('text', s.get('summary', ''))[:4500]}"
        for s in src
    )
    dumps = lambda x: json.dumps(x, ensure_ascii=False)
    return f"""You are a careful news blogger. Write ORIGINAL posts about this story using ONLY facts in the retrieved original publisher pages below. The posts must be easy for Google and for AI answer engines (ChatGPT, Gemini, Google AI answers) to understand and quote.
Topic: {story['topic']}
Today: {datetime.date.today().isoformat()}
Source notes:
{material}

Search data (real queries people type; use naturally, never stuff):
- Trending terms: {dumps(kw['trend_terms'])}
- English suggestions: {dumps(kw['en'])}
- English questions: {dumps(kw['q_en'])}
- Urdu suggestions: {dumps(kw['ur'])}
- Urdu questions: {dumps(kw['q_ur'])}

Rules for EACH language (the Urdu must be natural, native Urdu, not a word-for-word translation):
- Own words; never copy sentences. No invented quotes, numbers, dates, locations, names, statistics or details. Every factual claim must be supported by the retrieved publisher-page text. If sources disagree or evidence is insufficient, explicitly qualify it.
- keyword: ONE main search phrase (2-4 words) that people would type, in that language.
- title: under 60 characters and contains the keyword.
- answer: 35-55 words that directly answer "what happened and why is it in the news?" and make sense on their own. The FIRST sentence must contain the keyword (Google often shows the opening text as the search snippet).
- key_facts: 3-5 short bullets, only facts from the notes (who, what, where, when).
- body_html: 350-500 words. Use only <p>, <h2>, <ul>, <li>, <strong>. Start immediately with the first <p>. Never include an <h1>, never repeat the article title in the body, and never place a heading before the first paragraph. Use the keyword in the first 100 words and in one <h2>. At least 3 <h2> sections; the last is "Why it matters". No sources section and no links (the program adds them).
- faq: exactly 3 items with "q" and "a". Prefer the real questions above when they fit. Each answer 25-60 words, only from the notes.
- labels: 3-5 short topic labels in that language.
- image_alt: 8-14 words describing a suitable photo, without the words "image of".
- social_short: under 230 characters: a hook, 1-2 hashtags and the text [LINK]. social_long: 2-3 sentences ending with [LINK].
- countries: up to 2 English country names this story mainly concerns, or [] if it is global.
{extra}
Return ONLY JSON with exactly this shape:
{SCHEMA}"""


def write_article(story, items, kw, extra=""):
    art = gemini_json(article_prompt(story, items, kw, extra), 10000)
    return normalize_article(art, story["topic"])


# ---------------------------------------------------------------- internal links
def _tokens(s):
    return {w for w in re.findall(r"\w{3,}", (s or "").lower()) if w not in STOP}


def pool_size(state, lang):
    return sum(1 for p in state["pairs"] if p.get(lang + "_url") and p.get(lang + "_title"))


def related_posts(state, a, lang, limit=3):
    want = _tokens(a["keyword"] + " " + a["title"])
    scored = []
    for p in state["pairs"]:
        url, title = p.get(lang + "_url"), p.get(lang + "_title")
        if not url or not title:
            continue
        have = _tokens(title + " " + " ".join(p.get("kw_" + lang, [])))
        overlap = len(want & have)
        if overlap:
            scored.append((overlap, title, url))
    scored.sort(key=lambda x: -x[0])
    return [(t, u) for _, t, u in scored[:limit]]


# ---------------------------------------------------------------- SEO + GEO score
def source_links(story, items):
    seen, out = set(), []
    evidence = story.get("evidence") or []
    for src in evidence:
        host = urlparse(src.get("url", "")).netloc.lower().removeprefix("www.")
        if host and host not in seen:
            seen.add(host)
            out.append((src.get("source", host), src["url"]))
    return out


def _meta_value(page, key, attr="property"):
    match = re.search(r'<meta\b[^>]*\b' + attr + r'=["\']' + re.escape(key) +
                      r'["\'][^>]*\bcontent=["\']([^"\']+)["\']', page, re.I)
    if not match:
        match = re.search(r'<meta\b[^>]*\bcontent=["\']([^"\']+)["\'][^>]*\b' +
                          attr + r'=["\']' + re.escape(key) + r'["\']', page, re.I)
    return html.unescape(match.group(1)).strip() if match else ""


def verify_story_sources(story, items):
    """Resolve publisher URLs, retrieve original pages, extract evidence and a publisher image."""
    evidence, seen_hosts = [], set()
    for item_id in story["item_ids"]:
        item = items[item_id]
        if is_trends(item["source"]):
            continue
        try:
            response = requests.get(item["link"], headers=UA, timeout=18, allow_redirects=True)
            if response.status_code != 200 or "text/html" not in response.headers.get("content-type", "").lower():
                continue
            page = response.text[:1_500_000]
            final_url = response.url
            canonical = re.search(r'<link\b[^>]*rel=["\']canonical["\'][^>]*href=["\']([^"\']+)', page, re.I)
            canonical_url = html.unescape(canonical.group(1)) if canonical else final_url
            canonical_url = requests.compat.urljoin(final_url, canonical_url)
            host = urlparse(canonical_url).netloc.lower().removeprefix("www.")
            if not host or host.endswith("google.com") or host in seen_hosts:
                continue
            title = _meta_value(page, "og:title") or _meta_value(page, "twitter:title", "name")
            description = _meta_value(page, "og:description") or _meta_value(page, "description", "name")
            paragraphs = re.findall(r'<p\b[^>]*>(.*?)</p>', page, re.I | re.S)
            text = " ".join(strip_html(p) for p in paragraphs)
            text = re.sub(r"\s+", " ", text).strip()[:6000]
            if len(text) < 180:
                text = (title + ". " + description).strip()
            if len(text) < 100:
                continue
            # Prefer publisher page metadata (usually the full-size editorial image) over
            # RSS thumbnail URLs, which are often tiny variants such as BBC's /240/ images.
            image_candidates = [
                _meta_value(page, "og:image"),
                _meta_value(page, "twitter:image", "name"),
                item.get("image_url", ""),
            ]
            image_candidates = [x for x in image_candidates if x]
            normalized_images = []
            for candidate_url in image_candidates:
                if candidate_url.startswith("//"):
                    candidate_url = "https:" + candidate_url
                if not candidate_url.startswith(("https://", "http://")):
                    candidate_url = requests.compat.urljoin(canonical_url, candidate_url)
                if candidate_url not in normalized_images:
                    normalized_images.append(candidate_url)
            seen_hosts.add(host)
            evidence.append({"source": item["source"], "url": canonical_url, "title": title or item["title"],
                             "text": text, "image_url": normalized_images[0] if normalized_images else "",
                             "image_urls": normalized_images})
        except requests.RequestException as ex:
            print(f"  ! source unavailable ({item['source']}): {ex}")
    if len(evidence) < 2:
        return [], "", ""
    image_record = {}
    # Try higher-resolution-looking publisher images before known thumbnail variants.
    image_candidates = []
    for candidate in evidence:
        for candidate_url in candidate.get("image_urls", [candidate.get("image_url", "")]):
            if candidate_url.startswith(("https://", "http://")):
                low = candidate_url.lower()
                is_thumbnail = bool(re.search(r"/(?:120|160|240|320|360|480)/|(?:width|w)=(?:120|160|240|320|360|480)(?:&|$)", low))
                image_candidates.append((is_thumbnail, candidate, candidate_url))
    image_candidates.sort(key=lambda item: item[0])
    checked_urls = set()
    for _, candidate, candidate_url in image_candidates:
        if candidate_url in checked_urls:
            continue
        checked_urls.add(candidate_url)
        try:
            check = requests.get(candidate_url, headers=UA, timeout=12, stream=True)
            image_ok = check.status_code == 200 and check.headers.get("content-type", "").lower().startswith("image/")
            check.close()
            if image_ok:
                image_record = {**candidate, "selected_image_url": candidate_url}
                break
        except requests.RequestException:
            continue
    image = image_record.get("selected_image_url", "")
    return evidence, image, image_record.get("source", "")


def fact_check_article(art, story):
    """Independent second-pass consistency check against retrieved source-page evidence."""
    evidence = [{"source": x["source"], "url": x["url"], "text": x["text"][:4500]}
                for x in story.get("evidence", [])]
    prompt = (
        "Act as a strict newsroom fact-check editor. Compare both language drafts ONLY against the supplied "
        "original publisher-page evidence. Do not use outside knowledge. Check names, dates, places, numbers, "
        "quotes, causal claims and whether each factual statement is supported. Treat unsupported specifics "
        "as errors. Return JSON only: {approved:boolean, issues:[short precise issues]}. "
        "Approve only if both drafts contain no material unsupported or contradicted factual claims.\n"
        "SOURCE EVIDENCE:\n" + json.dumps(evidence, ensure_ascii=False) +
        "\nDRAFTS:\n" + json.dumps(art, ensure_ascii=False)
    )
    result = gemini_json(prompt, 3000)
    if not isinstance(result, dict):
        return False, ["Fact-check did not return a valid decision."]
    approved = result.get("approved") is True
    issues = result.get("issues", [])
    return approved, [str(x) for x in issues][:12]


def score_post(a, links, pool, n_related):
    """Returns (score out of 100, [(problem, can_the_AI_fix_it)]). SEO = 55 points, GEO = 45."""
    kw = a["keyword"].lower()
    h2s = [strip_html(h).lower() for h in re.findall(r"<h2>(.*?)</h2>", a["body_html"], re.S | re.I)]
    first100 = " ".join(strip_html(a["answer"] + " " + a["body_html"]).split()[:100]).lower()
    body_words = len(strip_html(a["body_html"]).split())
    answer_words = len(a["answer"].split())
    faq_ok = len(a["faq"]) >= 3 and all(15 <= len(f["a"].split()) <= 80 for f in a["faq"])
    checks = [
        # SEO (55)
        (8, 30 <= len(a["title"]) <= 65, f"Title is {len(a['title'])} characters; aim for 30-65.", True),
        (10, kw in a["title"].lower(), "Put the main keyword in the title.", True),
        (8, kw in first100, "Use the main keyword in the first 100 words.", True),
        (6, any(kw in h for h in h2s), "Use the main keyword in one <h2> heading.", True),
        (8, kw in a["answer"][:160].lower(), "Put the main keyword in the first sentence of the Quick answer (it is the search snippet).", True),
        (8, 300 <= body_words <= 800, f"Body is {body_words} words; aim for 350-600.", True),
        (4, len(h2s) >= 2, "Add at least 2 <h2> headings.", True),
        (3, 3 <= len(a["labels"]) <= 5, "Use 3-5 labels.", True),
        # GEO (45)
        (10, 25 <= answer_words <= 70, f"Quick answer is {answer_words} words; aim for 35-55.", True),
        (6, 3 <= len(a["key_facts"]) <= 6, "Give 3-5 key facts.", True),
        (9, faq_ok, "Give 3 FAQ items with 25-60 word answers.", True),
        (8, len(links) >= 2, "Fewer than 2 source links.", False),
        (4, True, "", False),  # publish date is always shown
        (4, len(h2s) >= 3, "Use at least 3 sections, ending with 'Why it matters'.", True),
        (4, pool == 0 or n_related > 0, "No related older post to link to yet.", False),
    ]
    score = sum(p for p, ok, _, _ in checks if ok)
    return score, [(msg, fixable) for _, ok, msg, fixable in checks if not ok]


def evaluate(art, links, state):
    res = {}
    for lang in ("en", "ur"):
        rel = related_posts(state, art[lang], lang)
        score, fixes = score_post(art[lang], links, pool_size(state, lang), len(rel))
        res[lang] = {"score": score, "fixes": fixes, "related": rel}
    return res


# ---------------------------------------------------------------- html
def fmt_date(d, lang):
    if lang == "ur":
        return f"{d.day} {UR_MONTHS[d.month - 1]} {d.year}"
    return d.strftime("%B %d, %Y").replace(" 0", " ")


def build_html(a, links, lang, related, today, image_url="", image_credit=""):
    t, e = TXT[lang], html.escape
    rtl = lang == "ur"
    if rtl:
        # Urdu typography and direction are supplied by the Blogger theme.
        # Keep all generated markup semantic: no classes, CSS or inline font overrides.
        body = re.sub(r"""\s(?:class|style|dir|lang)\s*=\s*(['"]).*?\1""", "", a["body_html"], flags=re.I | re.S)
        body = re.sub(r"<h1\b[^>]*>.*?</h1\s*>", "", body, flags=re.I | re.S)
        body = split_breaks(body)
        body = re.sub(r"<h3\b([^>]*)>", "<h2>", body, flags=re.I)
        body = re.sub(r"</h3\s*>", "</h2>", body, flags=re.I)
        intro = '<p><strong>' + e(t["answer"]) + ':</strong> ' + e(a["answer"]) + '</p>'
        facts = ""
        if a["key_facts"]:
            facts = '<h2>' + e(t["facts"]) + '</h2><ul>' + "".join('<li>' + e(f) + '</li>' for f in a["key_facts"]) + '</ul>'
        photo = ""
        if image_url:
            photo = '<figure><img src="' + e(image_url, quote=True) + '" alt="' + e(a.get("image_alt") or a["title"], quote=True) + '"><figcaption>' + e(image_credit or "Source publisher") + '</figcaption></figure>'
        faq = ""
        if a["faq"]:
            faq = '<h2>' + e(t["faq"]) + '</h2>' + "".join('<h2>' + e(f["q"]) + '</h2><p>' + e(f["a"]) + '</p>' for f in a["faq"])
        rel = ""
        if related:
            rel = '<h2>' + e(t["related"]) + '</h2>' + "".join('<p><a href="' + e(u, quote=True) + '">' + e(ti) + '</a></p>' for ti,u in related)
        src = ""
        if links:
            src = '<h2>' + e(t["sources"]) + '</h2>' + "".join('<p><a href="' + e(u, quote=True) + '">' + e(n) + '</a></p>' for n,u in links)
        # First rendered element is a paragraph; photo is deliberately after the opening paragraph.
        first_p = re.search(r"<p\b[^>]*>.*?</p\s*>", body, flags=re.I | re.S)
        if first_p:
            body = body[:first_p.end()] + photo + body[first_p.end():]
            photo = ""
        return intro + body + photo + facts + faq + rel + src
    side = "left"
    head = body_font = UR_FONT if rtl else None
    if not rtl:
        head, body_font = EN_HEAD, EN_BODY
    hsize = 27 if rtl else 23
    count = [0]

    def h2(text):
        count[0] += 1
        return ('<h2 class="gh" style="font-family:%s;font-size:%dpx;font-weight:700;line-height:1.25;color:#202124;'
                'background:transparent;border-bottom:2px solid #B5121B;border-radius:0;padding:0 0 10px;'
                'margin:34px 0 16px;letter-spacing:-.25px">%s</h2>'
                % (head, hsize, text))

    def host(u):
        return urlparse(u).netloc.replace("www.", "")

    pill = ('<span style="display:inline-block;background:#F3F4F5;color:#555;border-radius:2px;padding:5px 9px;'
            'font-size:%dpx;font-family:%s;font-weight:600;letter-spacing:.25px">%s: %s</span>'
            % (15 if rtl else 12, body_font, t["published"], fmt_date(today, lang)))
    answer = ('<div style="background:#F5F5F5;border-left:3px solid #B5121B;border-radius:0;padding:16px 18px;margin:20px 0">'
              '<div style="color:#B5121B;font-family:%s;font-size:%dpx;font-weight:700;margin-bottom:7px">%s</div>%s</div>'
              % (head, hsize - 5, t["answer"], e(a["answer"])))
    facts = ""
    if a["key_facts"]:
        lis = "".join('<li style="list-style:none;margin:8px 0"><span style="color:%s;font-size:13px">&#9679;</span> %s</li>'
                      % (PALETTE[i % len(PALETTE)][0], e(f)) for i, f in enumerate(a["key_facts"]))
        facts = h2(t["facts"]) + '<ul style="padding:0;margin:0 0 14px">' + lis + "</ul>"
    body = re.sub(r"<h2>(.*?)</h2>", lambda m: h2(m.group(1)), a["body_html"], flags=re.S)
    body = body.replace("<p>", '<p style="margin:0 0 14px;font-family:%s">' % body_font)
    body = body.replace("<ul>", '<ul style="padding-inline-start:24px;margin:0 0 14px">')
    body = body.replace("<li>", '<li style="margin:6px 0;font-family:%s">' % body_font)
    faq = ""
    if a["faq"]:
        rows = "".join('<div style="border-bottom:1px solid #dadce0;padding:12px 0"><h3 class="gq" style="font-family:%s;font-size:%dpx;'
                       'font-weight:500;color:#202124;margin:0 0 4px">%s</h3><div style="color:#4d5156">%s</div></div>'
                       % (head, hsize - 3, e(f["q"]), e(f["a"])) for f in a["faq"])
        faq = h2(t["faq"]) + rows
    rel = ""
    if related:
        rows = "".join('<div style="padding:8px 0;border-bottom:1px solid #eee"><a href="%s" style="color:#1A0DAB;'
                       'font-family:%s;font-size:%dpx;text-decoration:none">%s</a>'
                       '<div style="color:#188038;font-size:13px">%s</div></div>'
                       % (e(u, quote=True), head, hsize - 4, e(ti), e(host(u))) for ti, u in related)
        rel = h2(t["related"]) + rows
    src = ""
    if links:
        rows = "".join('<div style="padding:6px 0"><a href="%s" target="_blank" rel="nofollow noopener" '
                       'style="color:#1A0DAB;text-decoration:none">%s</a> <span style="color:#188038;font-size:13px">%s</span></div>'
                       % (e(u, quote=True), e(n), e(host(u))) for n, u in links)
        src = ('<h3 style="font-family:%s;color:#5F6368;border-top:1px solid #dadce0;padding-top:12px;margin:30px 0 6px">%s</h3>'
               '<p style="margin:0 0 6px;color:#5F6368">%s</p>%s' % (head, t["sources"], t["by"], rows))
    bar = '<div style="height:3px;background:%s;margin:0 0 20px"></div>' % GBAR
    card = ('<div class="gcard %s" dir="%s" style="background:#fff;color:#242424;border:0;border-radius:2px;'
            'padding:26px;box-sizing:border-box;max-width:100%%;overflow-wrap:anywhere;box-shadow:none;font-family:%s;font-size:%dpx;line-height:%s;text-align:%s">'
            % ("jameel" if rtl else "gpost", "rtl" if rtl else "ltr", body_font, 20 if rtl else 17,
               "2.2" if rtl else "1.78", side))
    photo = ""
    if image_url:
        safe_image = html.escape(image_url, quote=True)
        credit = html.escape(image_credit or "Source publisher")
        alt = html.escape(a.get("image_alt") or a["title"], quote=True)
        photo = ('<figure style="margin:0 0 22px;padding:0">'
                 '<img src="' + safe_image + '" alt="' + alt + '" loading="lazy" '
                 'style="display:block;width:100%;height:auto;max-height:480px;object-fit:cover">'
                 '<figcaption style="margin-top:7px;color:#666;font-size:12px">Image: ' + credit + '</figcaption>'
                 '</figure>')
    out = (FONT_CSS[lang] + card + bar + photo + answer + '<p style="margin:0 0 10px">' + pill + "</p>"
           + facts + body + faq + rel + src + "</div>")
    if rtl:
        # Blogger theme owns Urdu font and RTL; remove all generated font overrides.
        out = re.sub(r"<style>.*?</style>", "", out, flags=re.I | re.S)
        out = re.sub(r'font-family\s*:[^;"]+;?', "", out, flags=re.I)
        out = re.sub(r'(class="[^"]*)\bjameel\b\s*', r'\1', out, flags=re.I)
    return out


def preview_page(title, inner, rtl):
    # plain string joins on purpose: CSS braces and f-strings do not mix
    return ('<!doctype html><html><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><title>' + html.escape(title)
            + '</title></head><body style="margin:0;padding:16px;max-width:820px;background:#F1F3F4">'
            '<h1 dir="' + ("rtl" if rtl else "ltr") + '" style="color:#202124;font-family:'
            + (UR_FONT if rtl else EN_HEAD) + '">' + html.escape(title) + "</h1>" + inner + "</body></html>")


# ---------------------------------------------------------------- social posts
def _fill(txt, url):
    return txt.replace("[LINK]", url) if "[LINK]" in txt else (txt + " " + url).strip()


def write_social(path, topic, social, en_url="[LINK]", ur_url="[LINK]"):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"Social posts for: {topic}", ""]
    for lang, name, url in (("en", "ENGLISH", en_url), ("ur", "URDU", ur_url)):
        short, long_ = social.get(lang, ["", ""])
        lines += [name, "-" * len(name), "Short (X / Twitter):", _fill(short, url), "",
                  "Longer (Facebook / WhatsApp):", _fill(long_, url), ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def write_report(path, entries):
    path.parent.mkdir(parents=True, exist_ok=True)
    # One report per execution: never mix stale diagnostics from earlier runs on the same day.
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(entries) + "\n")


# ---------------------------------------------------------------- commands
def cmd_run(args):
    state = load_state()
    items = fetch_items()
    categories = ("world", "environment") if args.category == "both" else (args.category,)
    today = datetime.date.today()
    report = [f"NEWS RUN REPORT — {today.isoformat()}", f"Requested categories: {', '.join(categories)}",
              f"Headlines fetched: {len(items)} from {len(FEEDS)} configured feeds", ""]
    if not items:
        report.append("RUN STATUS: FAILED — no RSS headlines were fetched.")
        report.extend(f"FEED {name}: {info.get('warning') or 'no entries'}"
                      for name, info in FEED_DIAGNOSTICS.items())
        target = (BASE / "preview" if args.dry_run else BASE / "reports") / (today.isoformat() + ".txt")
        write_report(target, report)
        print("No headlines fetched. A diagnostic report was saved.")
        return

    stories = []
    category_results = {}
    for category in categories:
        category_idx = used_index(state)
        if category == "environment":
            candidates = [i for i in items if not is_trends(i["source"]) and i["source"] != "Google News"
                          and not is_used(i, category_idx)]
            specialist_count = sum(1 for i in candidates if is_environment_source(i["source"]))
        else:
            candidates = [i for i in items if not is_trends(i["source"]) and i["source"] != "Google News"
                          and not is_environment_source(i["source"]) and not is_used(i, category_idx)]
            specialist_count = None
        try:
            picked = pick_stories(items, state["seen"], args.count, category_idx, category)
            category_results[category] = {"candidates": len(candidates), "specialists": specialist_count,
                                          "selected": len(picked)}
            print(f"Selected {len(picked)} {category} stories from {len(candidates)} eligible headlines.")
            stories.extend(picked)
        except QuotaExhausted:
            category_results[category] = {"candidates": len(candidates), "specialists": specialist_count,
                                          "selected": 0, "error": "AI quota exhausted during story selection"}
            print(f"  ! AI quota exhausted while selecting {category} stories.")
        except Exception as ex:
            category_results[category] = {"candidates": len(candidates), "specialists": specialist_count,
                                          "selected": 0, "error": str(ex)[:300]}
            print(f"  ! {category} selection failed: {ex}")

    for category in categories:
        result = category_results[category]
        if result["selected"]:
            report.append(f"[{category.upper()}] SELECTED: {result['selected']} story/stories.")
        elif result.get("error"):
            report.append(f"[{category.upper()}] NOT GENERATED: {result['error']}.")
        elif result["candidates"] == 0:
            report.append(f"[{category.upper()}] NOT GENERATED: no eligible headlines arrived from the configured feeds.")
        elif category == "environment" and result.get("specialists", 0) == 0:
            report.append(f"[{category.upper()}] NOT GENERATED: no specialist environmental-feed headlines were available.")
        else:
            report.append(f"[{category.upper()}] NOT GENERATED: no story met the independent-publisher and category checks.")
    report.append("")
    for name, info in FEED_DIAGNOSTICS.items():
        status = f"{info.get('entries', 0)} entries"
        if info.get("warning"):
            status += f"; feed warning: {info['warning']}"
        report.append(f"FEED {name}: {status}")

    idx = used_index(state)
    generated_by_category = {category: 0 for category in categories}
    print(f"Picked {len(stories)} NEW stories (already-written ones are skipped).")
    if not stories:
        report.append("")
        report.append("RUN STATUS: COMPLETED — no eligible stories were selected; nothing was sent to Blogger.")
        target = (BASE / "preview" if args.dry_run else BASE / "reports") / (today.isoformat() + ".txt")
        write_report(target, report)
        print(f"No articles generated. Diagnostic report: {target}")
        return

    service = None if args.dry_run else blogger_service()
    preview = BASE / "preview"
    if args.dry_run:
        preview.mkdir(exist_ok=True)
    images_dir = BASE / "images"
    social_dir = preview if args.dry_run else BASE / "social_posts";

    for n, story in enumerate(stories, 1):
        print(f"\n[{n}] [{story.get('category', 'world').upper()}] {story['topic']}  (sensitive={story['sensitive']})")
        time.sleep(6)
        story["evidence"], image_url, image_credit = verify_story_sources(story, items)
        if len(story["evidence"]) < 2:
            msg = "Skipped: fewer than two accessible, independent original publisher pages."
            print("  ! " + msg)
            report.append(f"[{story['category']}] {story['topic']} — {msg}")
            continue
        if not image_url:
            msg = "Skipped: no usable publisher image was found; no image-free article will be posted."
            print("  ! " + msg)
            report.append(f"[{story['category']}] {story['topic']} — {msg}")
            continue
        links = source_links(story, items)
        kw = research_keywords(story, items)
        print(f"  verified original publishers: {len(story['evidence'])}; image: available")
        print(f"  keywords: {len(kw['en'])} EN + {len(kw['ur'])} UR suggestions")
        try:
            art = write_article(story, items, kw)
            approved, issues = fact_check_article(art, story)
            if not approved:
                print("  ! fact-check rejected first draft; requesting correction...")
                correction = "\nSTRICT FACT-CHECK CORRECTIONS REQUIRED: " + json.dumps(issues, ensure_ascii=False)
                time.sleep(6)
                art = write_article(story, items, kw, correction)
                approved, issues = fact_check_article(art, story)
            if not approved:
                raise ValueError("Fact-check failed after correction: " + "; ".join(issues))
            print("  fact-check: PASSED against retrieved original publisher pages")
            res = evaluate(art, links, state)
            if SEO_AUTOFIX and min(res["en"]["score"], res["ur"]["score"]) < MIN_SCORE:
                extra = ("\nYour previous draft scored low. Fix EVERY problem below and return the full improved JSON.\n"
                         "PREVIOUS DRAFT: " + json.dumps({k: art[k] for k in ("en", "ur")}, ensure_ascii=False)
                         + "\nPROBLEMS (English): " + json.dumps([m for m, f in res["en"]["fixes"] if f])
                         + "\nPROBLEMS (Urdu): " + json.dumps([m for m, f in res["ur"]["fixes"] if f], ensure_ascii=False))
                print("  score below %d, asking for one rewrite..." % MIN_SCORE)
                time.sleep(6)
                try:
                    art2 = write_article(story, items, kw, extra)
                    res2 = evaluate(art2, links, state)
                    if res2["en"]["score"] + res2["ur"]["score"] > res["en"]["score"] + res["ur"]["score"]:
                        approved2, issues2 = fact_check_article(art2, story)
                        if approved2:
                            art, res = art2, res2
                        else:
                            print("  ! SEO rewrite failed fact-check; retaining the previously approved draft: "
                                  + "; ".join(issues2))
                except QuotaExhausted:
                    print("  ! AI limit hit during rewrite; keeping the first draft.")
                except Exception as ex:
                    print(f"  ! rewrite failed, keeping the first draft: {ex}")
        except QuotaExhausted:
            print("  ! AI free limit reached. Stopping for now; finished stories are already saved.")
            break
        except Exception as ex:
            print(f"  ! writing or fact-check failed; story remains eligible for a later retry: {ex}")
            report.append(f"[{story.get('category', 'world')}] {story['topic']} — NOT PUBLISHED: {ex}")
            continue

        print(f"  score: EN {res['en']['score']}/100, UR {res['ur']['score']}/100")
        for lang in ("en", "ur"):
            for msg, _ in res[lang]["fixes"]:
                print(f"    {lang.upper()}: {msg}")

        slug = re.sub(r"\W+", "-", story["topic"], flags=re.ASCII).strip("-")[:40] or f"story{n}"
        publishing = args.publish and not story["sensitive"]
        as_draft = not publishing
        img_path = None
        if IMAGE_ENABLED and not publishing and not story["sensitive"]:
            img_path = generate_image(story["topic"], images_dir / f"{slug}.png")
        html_by = {}
        for lang in ("en", "ur"):
            html_by[lang] = build_html(art[lang], links, lang, res[lang]["related"], today,
                                       image_url, image_credit)
        generated_by_category[story.get("category", "world")] = generated_by_category.get(story.get("category", "world"), 0) + 1
        report.append("[%s | %s]  EN %d/100 | UR %d/100 | AI FACT-CHECK PASSED AGAINST RETRIEVED PUBLISHER TEXT (NOT HUMAN REVIEW) | IMAGE EMBEDDED" %
                      (story.get("category", "world").upper(), story["topic"],
                       res["en"]["score"], res["ur"]["score"]))
        for lang in ("en", "ur"):
            for msg, _ in res[lang]["fixes"]:
                report.append("  %s still weak: %s" % (lang.upper(), msg))
            report.append("  %s photo alt text (optional): %s" % (lang.upper(), art[lang]["image_alt"]))
        if img_path:
            report.append("  AI picture saved: images/" + img_path.name)
        report.append("")
        social = {l: [art[l]["social_short"], art[l]["social_long"]] for l in ("en", "ur")}
        write_social(social_dir / f"{today.isoformat()}-{slug}.txt", story["topic"], social)

        if args.dry_run:
            if img_path:
                shutil.copy(img_path, preview / img_path.name)
            for lang in ("en", "ur"):
                (preview / f"{slug}-{lang}.html").write_text(
                    preview_page(art[lang]["title"], html_by[lang], lang == "ur"), encoding="utf-8")
            continue

        extra_label = ["REVIEW-SENSITIVE"] if story["sensitive"] else []
        posts = {}
        try:
            for lang, lang_label in (("en", "English"), ("ur", "Urdu")):
                category_label = "Environment News" if story.get("category") == "environment" else "World News"
                labels = clean_labels(art[lang]["labels"] + art["countries"] +
                                      [category_label, lang_label] + extra_label, 9)
                posts[lang] = service.posts().insert(
                    blogId=BLOG_ID, isDraft=as_draft,
                    body={"kind": "blogger#post", "title": art[lang]["title"], "content": html_by[lang],
                          "labels": labels}).execute()
                print(f"  {lang.upper()} {'draft' if as_draft else 'published'}: {posts[lang].get('id')}")
        except Exception as ex:
            print(f"  ! Blogger error: {ex}")
        if len(posts) == 1:
            orphan_id = next(iter(posts.values())).get("id")
            try:
                if orphan_id:
                    service.posts().delete(blogId=BLOG_ID, postId=orphan_id).execute()
                    report.append(f"[{story.get('category')}] {story['topic']} — one-language partial post rolled back; story remains eligible for retry.")
            except Exception as rollback_error:
                report.append(f"[{story.get('category')}] {story['topic']} — WARNING: partial post {orphan_id} could not be rolled back: {rollback_error}")
        if len(posts) == 2:
            mark_used(state, story, items, idx)
            state["pairs"].append({
                "en": posts["en"]["id"], "ur": posts["ur"]["id"], "linked": False, "topic": story["topic"],
                "slug": slug, "kw_en": [art["en"]["keyword"]], "kw_ur": [art["ur"]["keyword"]], "social": social})
            save_state(state)

    report.append("")
    report.append("CATEGORY SUMMARY:")
    for category in categories:
        result = category_results[category]
        report.append(f"  {category.upper()}: {result['selected']} selected; {generated_by_category.get(category, 0)} complete bilingual article pair(s) prepared from {result['candidates']} eligible headlines.")
    total_prepared = sum(generated_by_category.values())
    report.append(f"RUN STATUS: completed; {total_prepared} complete bilingual article pair(s) prepared.")
    report.append("FACT-CHECK NOTE: automated AI consistency review against retrieved publisher-page text; not independent human fact-checking.")
    report.append("IMAGE NOTE: publisher-hosted image URL embedded in HTML; higher-resolution metadata is preferred, with RSS image fallback; display/hotlink behavior depends on the publisher.")
    write_report((preview if args.dry_run else BASE / "reports") / (today.isoformat() + ".txt"), report)
    if args.dry_run:
        print("\nDRY RUN finished. Files are in the 'preview' folder and NOTHING was sent to Blogger.\n"
              "To create drafts in Blogger, run:  python agent.py run")
    else:
        print("\nDone. Open Blogger > Posts to review the English and Urdu posts. Publisher images are embedded, "
              "and only stories that pass the source and fact-check gates can be posted. "
              "Scores and verification notes are in reports/" + today.isoformat() + ".txt")


def add_inside(content, add):
    c = content.rstrip()
    return c[:-6] + add + "</div>" if c.endswith("</div>") else c + add


def cmd_link(_):
    """For pairs where BOTH posts are live: link EN<->UR, remember their URLs (used for related-reading
    links in later posts) and write ready-to-paste social posts with the real links."""
    service = blogger_service()
    state = load_state()
    for pair in state["pairs"]:
        if pair.get("linked") and pair.get("en_url"):
            continue
        try:
            en = service.posts().get(blogId=BLOG_ID, postId=pair["en"]).execute()
            ur = service.posts().get(blogId=BLOG_ID, postId=pair["ur"]).execute()
        except Exception as ex:
            print(f"  ! could not read pair {pair.get('topic', pair['en'])}: {ex}")
            continue
        if en.get("status") != "LIVE" or ur.get("status") != "LIVE":
            continue
        if not pair.get("linked"):
            en_add = f'<p><a href="{ur["url"]}">اردو میں پڑھیں</a></p>'
            ur_add = f'<p dir="rtl"><a href="{en["url"]}">Read in English</a></p>'
            service.posts().patch(blogId=BLOG_ID, postId=pair["en"], body={"content": add_inside(en["content"], en_add)}).execute()
            service.posts().patch(blogId=BLOG_ID, postId=pair["ur"], body={"content": add_inside(ur["content"], ur_add)}).execute()
            pair["linked"] = True
            print(f"Linked {en['title']}")
        pair.update({"en_url": en["url"], "ur_url": ur["url"], "en_title": en["title"], "ur_title": ur["title"]})
        if pair.get("social"):
            name = f"{datetime.date.today().isoformat()}-{pair.get('slug') or pair['en']}.txt"
            write_social(BASE / "social_posts" / name, pair.get("topic", en["title"]), pair["social"], en["url"], ur["url"])
            print(f"  social posts with real links: social_posts/{name}")
    save_state(state)




# ---------------------------------------------------------------- E&B editorial article automation
EB_SITE = "https://e-and-b-the-payer-order-engine.vercel.app/"
EB_TOPICS = [
    "Why identifying the correct primary payer is still difficult for medical practices",
    "Eligibility verification versus determining the correct billing order",
    "How coordination of benefits information can create conflicting records",
    "Medicare Secondary Payer considerations in everyday medical billing workflows",
    "Why evidence and explainable rules matter in payer-order decisions",
    "How practice-management calendar workflows can reduce duplicate data entry",
    "When payer information is incomplete: verification versus a clear outcome",
    "The role of clearinghouse connectivity in modern eligibility workflows",
    "How billing teams can approach payer-order discrepancies systematically",
    "What an explainable payer-order engine is designed to do",
    "The hidden cost of billing the wrong payer first, from a workflow point of view",
    "Dependent children covered by two plans: how the commonly used birthday-rule approach fits in, and where it does not",
    "Reading a 271 eligibility response: what it can and cannot tell a billing team",
    "Batch eligibility checks before the schedule fills: why timing matters",
    "Patients with Medicare and employer coverage: questions front-desk staff should ask",
    "ESRD and the coordination period: why general rules need verification",
    "Stale insurance data: how outdated coverage records slip into claims",
    "Individual versus group NPI in eligibility requests: why the choice matters",
    "Service type codes in eligibility checks: broad inquiry versus specific benefits",
    "A checklist for front-desk insurance verification that actually gets used",
    "Denials that start at registration: tracing claim problems back to intake",
    "Why two staff members can reach two different payer-order answers",
    "Auditing payer-order decisions: what evidence should a practice keep",
    "Rules-based decision support versus black-box AI in billing",
    "Workers' compensation, auto and liability coverage: when health insurance may not be primary",
    "Medicare Advantage and Original Medicare: confusion points for eligibility checks",
    "Small practices and eligibility: automation without an enterprise budget",
    "What to do when two payers both claim to be secondary",
    "How scheduling data can feed eligibility checks without re-keying",
    "Turning payer-order exceptions into a short daily work queue",
    "COB questionnaires: the patient-facing step that prevents rework",
    "Clearinghouse rejections versus payer denials: knowing which problem you have",
    "Retroactive coverage changes and how they upset billing order",
    "Medicaid as payer of last resort: workflow implications for practices",
    "Dual coverage in pediatrics: handling separated and blended families",
    "Telehealth visits and eligibility verification: what changes and what does not",
    "Measuring the quality of eligibility workflows without inventing numbers",
    "Explainability: why billing staff trust a decision they can trace",
    "Handoffs between front desk and billing: where payer-order information gets lost",
    "Building a payer-order knowledge base inside a small practice",
]

TITLE_STYLES = [
    "a numbered list headline, e.g. '7 ... that ...' (use a real number that fits the content)",
    "a sharp question a billing manager would actually ask",
    "a myth-busting headline ('The ... myth that ...')",
    "a mistake-focused headline ('... mistakes that quietly ...')",
    "a how-to / step-by-step headline with a concrete outcome",
    "a checklist headline ('The ... checklist for ...')",
    "a contrast headline ('X vs Y: ...')",
    "a bold-claim headline that the article then qualifies honestly",
]


def eb_recent_titles(history, n=30):
    return [h.get("title", "") for h in history[-n:] if h.get("title")]


def eb_article_prompt(topic, style="", recent=None):
    import editorial
    return f"""You are the editorial writer for a professional US healthcare technology publication. Write one original, useful, substantial English-language article focused on E&B – The Payer Order Engine and the real operational problem it addresses.

ARTICLE ANGLE: {topic}
HEADLINE STYLE FOR THIS ARTICLE: {style or "specific and concrete"}
DATE: {datetime.date.today().isoformat()}

PRODUCT FACTS YOU MAY USE (do not go beyond these facts):
- E&B is a developing US healthcare technology platform focused on eligibility, benefits, coordination of benefits (COB), Medicare Secondary Payer (MSP) considerations and payer-order analysis.
- Its central question is: who should be billed first, why, and what information or action is needed next?
- It is designed as an evidence-led, predominantly rules-based decision-support engine. AI may support explanations; do not describe AI as making final payer-order decisions.
- It is designed to distinguish determined outcomes from cases requiring verification, conflicting information, or insufficient data.
- It aims to help practices and billing teams reduce fragmented manual work and understand discrepancies.
- A planned workflow connects practice-management appointment calendars with supported eligibility/clearinghouse services, reducing repeated manual patient entry. Do not claim every integration is live.
- Stedi connectivity and batch processing have been demonstrated by the founder; do not invent performance figures, customer counts, certifications, production deployments, payer approvals, savings, or clinical outcomes.
- The product website is {EB_SITE}

EDITORIAL RULES:
- Make the article informative even to readers who have never heard of E&B. Explain the industry problem first, then show how E&B is being developed to address it.
- Be credible, specific, balanced and professional. No hype, sales pitch, fabricated statistics, invented customer stories, quotes, legal conclusions or unsupported claims.
- Clearly distinguish current product facts from intended capabilities and future direction. Use cautious wording such as “is designed to”, “aims to” and “is being developed to” where appropriate.
- Do not claim E&B replaces payer decisions, official rules, professional judgement or verification by billing teams.
- Treat US insurance coordination and Medicare Secondary Payer details as legally nuanced. Never present a general rule as universal when state law, plan documents, payer contracts, beneficiary circumstances or statutory exceptions can change the result.
- NAIC birthday rule: describe it only as a commonly used model-rule approach for dependent children covered by both parents' plans. State adoption, plan language, custody arrangements, court orders and other applicable rules can change the result. Do not imply that the birthday rule applies in every state or every plan.
- Medicare Secondary Payer: explain employer-size thresholds with their proper context. The 20-employee threshold generally concerns coverage based on current employment for people age 65 or older; the 100-employee threshold generally concerns large-group health plans for certain people entitled to Medicare because of disability. Explain that the applicable statutory definitions, counting rules, group-plan status and exceptions matter. Do not reduce these rules to a simple headcount slogan.
- ESRD: describe the 30-month coordination period carefully, including that its application depends on the relevant group health plan and Medicare entitlement circumstances. Do not imply every commercial policy is primary in every ESRD case.
- EDI 270/271: do not say a 271 response never contains other-payer or coordination-of-benefits information. Explain that response content varies by payer and transaction implementation, and that an eligibility response alone may not resolve every legal or contractual payer-priority question.
- Product evidence: Stedi connectivity and batch processing have been demonstrated by the founder; describe this as a demonstration, not a production deployment or customer implementation. PMS calendar integration is planned unless a specific live integration is confirmed. Never imply all integrations are currently operational.
- If a precise legal or regulatory point cannot be stated confidently from the prompt, qualify it, explain that the case requires verification against current official guidance and plan terms, or omit the detail. Do not invent citations, quotations, statutes, dates or thresholds.
- Avoid repetitive keyword stuffing. Use US healthcare terminology and spelling.
- HEADLINE: 40-62 characters, specific, concrete, with a clear payoff for the reader. Never start with Understanding, Why, How, What, The role of, A guide, Exploring or Navigating. It must be clearly different from these recent headlines:\n{editorial.recent_block(recent or [])}\n- Write 900-1,200 words with a concise 2-sentence introduction that hooks the reader, 4-6 useful H2 sections, and a practical conclusion. The Blogger post title is displayed separately: never repeat it in body_html, never use H1, and begin body_html directly with the first <p>. Do not begin with an H2/H3.
- Include a section explaining how E&B approaches the problem, but do not make the entire article an advertisement.
- Include a short “About E&B” paragraph near the end with the website link.
- Return clean HTML using only <p>, <h2>, <h3>, <ul>, <li>, <strong>, and <a> tags. No CSS, scripts, markdown fences or tables.
- "thumb_headline": 3-7 punchy words for the thumbnail image (not the full title), e.g. "WRONG PAYER, DENIED CLAIM". "thumb_kicker": 1-3 words topic tag.
- "images": exactly 3 illustration briefs (hero first). Each prompt is a vivid English scene description for an AI image generator: concept art, abstract or symbolic, modern healthcare-technology mood, documents, shield, network, flow diagrams as shapes; NO text, NO letters, NO people's faces. "caption" is a short plain-English caption.
- Return JSON only in this exact shape: {{"title":"...","meta_description":"...","body_html":"...","labels":["..."],"social_post":"...","thumb_headline":"...","thumb_kicker":"...","images":[{{"prompt":"...","caption":"..."}},{{"prompt":"...","caption":"..."}},{{"prompt":"...","caption":"..."}}]}}
"""



def build_eb_article_html(title, description, body, publish_date, hero_src=None, hero_alt=""):
    """Shared premium editorial identity for every E&B Blogger article and preview."""
    safe_title = html.escape(title)
    safe_desc = html.escape(description or "US healthcare technology and payer coordination insights.", quote=True)
    date_label = publish_date.strftime("%B %d, %Y")
    hero_image = hero_src or ""
    hero_alt = html.escape(hero_alt or title, quote=True)
    return f'''
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700;800&family=Manrope:wght@400;500;600;700;800&display=swap');
.ebx-shell{{max-width:1120px;margin:0 auto;padding:30px 22px 70px;background:linear-gradient(145deg,#071526 0%,#102b49 48%,#073d42 100%);color:#f7fbff;font-family:'DM Sans','Manrope',Arial,sans-serif;}}
.ebx-top{{display:flex;align-items:center;justify-content:space-between;gap:18px;padding:8px 2px 24px;border-bottom:1px solid rgba(255,255,255,.18);}}
.ebx-brand{{font-size:34px;line-height:1;font-weight:800;letter-spacing:-2px;color:#fff;}}
.ebx-brand span{{color:#27e0a1;}}
.ebx-product{{font-size:12px;font-weight:800;letter-spacing:2.1px;text-transform:uppercase;color:#d7e7f5;text-align:right;}}
.ebx-kicker{{display:inline-flex;margin:30px 0 14px;padding:8px 13px;border:1px solid rgba(47,231,174,.48);border-radius:99px;background:rgba(19,213,157,.12);color:#69f2c2;font-size:11px;font-weight:800;letter-spacing:1.8px;text-transform:uppercase;}}
.ebx-title{{max-width:950px;margin:0 0 18px;font-family:'Manrope','DM Sans',Arial,sans-serif;font-size:clamp(36px,6vw,66px);line-height:1.04;font-weight:800;letter-spacing:-2.5px;color:#fff;text-wrap:balance;}}
.ebx-deck{{max-width:820px;margin:0 0 24px;color:#d5e5f3;font-size:18px;line-height:1.65;}}
.ebx-meta{{display:flex;flex-wrap:wrap;gap:12px 22px;margin-bottom:28px;color:#a9c5da;font-size:12px;font-weight:700;letter-spacing:.7px;text-transform:uppercase;}}
.ebx-hero{{position:relative;overflow:hidden;min-height:300px;border-radius:22px;background:linear-gradient(120deg,#00a77b 0%,#087caa 45%,#182e75 100%);box-shadow:0 24px 70px rgba(0,0,0,.35);}}
.ebx-hero img{{display:block;width:100%;height:auto;aspect-ratio:16/9;object-fit:cover;}}
.ebx-hero-label{{position:absolute;z-index:1;left:30px;bottom:26px;max-width:520px;color:#fff;font-size:clamp(19px,3vw,30px);font-weight:800;line-height:1.15;letter-spacing:-.7px;}}
.ebx-article figure.ai-figure{{margin:34px 0;padding:0}}.ebx-article figure.ai-figure img{{display:block;width:100%;height:auto;aspect-ratio:16/9;object-fit:cover;border-radius:14px;box-shadow:0 12px 34px rgba(7,21,38,.25)}}.ebx-article figcaption{{margin-top:10px;font-size:13px;line-height:1.5;color:#5b6e82;text-align:center}}
.ebx-article{{max-width:860px;margin:34px auto 0;padding:clamp(24px,5vw,58px);border-radius:22px;background:#fff;color:#14243a;box-shadow:0 24px 70px rgba(0,0,0,.22);font-size:17px;line-height:1.85;}}
.ebx-article p{{margin:0 0 22px;color:#34465c;}}
.ebx-article h2{{margin:42px 0 14px;padding-left:16px;border-left:5px solid #12b98b;color:#0b2945;font-family:'Manrope','DM Sans',Arial,sans-serif;font-size:clamp(23px,3vw,31px);line-height:1.2;font-weight:800;letter-spacing:-.7px;}}
.ebx-article h3{{margin:28px 0 10px;color:#0c4261;font-size:20px;font-weight:800;}}
.ebx-article ul{{margin:0 0 24px;padding-left:24px;color:#34465c;}}
.ebx-article li{{margin:0 0 9px;padding-left:4px;}}
.ebx-article strong{{color:#102f4d;font-weight:800;}}
.ebx-article a{{color:#008e70;font-weight:700;text-decoration-thickness:1px;text-underline-offset:3px;}}
.ebx-footer{{max-width:860px;margin:26px auto 0;padding:22px 26px;border:1px solid rgba(104,240,195,.28);border-radius:18px;background:rgba(3,17,34,.42);color:#c6d9e8;font-size:13px;line-height:1.7;}}
.ebx-footer strong{{color:#fff;}}
@media(max-width:640px){{.ebx-shell{{padding:18px 13px 42px}}.ebx-brand{{font-size:29px}}.ebx-product{{max-width:190px;font-size:9px;letter-spacing:1.3px}}.ebx-article{{margin-top:20px;border-radius:16px;padding:24px 19px;font-size:16px}}.ebx-title{{letter-spacing:-1.4px}}}}
</style>
<div class="ebx-shell">
 <header class="ebx-top"><div class="ebx-brand">E<span>&amp;</span>B</div><div class="ebx-product">E&amp;B – The Payer Order Engine</div></header>
 <div class="ebx-kicker">Healthcare Technology &amp; Innovation</div>

 <p class="ebx-deck">{safe_desc}</p>
 <div class="ebx-meta"><span> E&amp;B Editorial</span><span>{date_label}</span><span>US Healthcare</span></div>
 <div class="ebx-hero"><img src="{hero_image}" alt="{hero_alt}" loading="eager"></div>
 <main class="ebx-article">{body}</main>
 <footer class="ebx-footer"><strong>E&amp;B – The Payer Order Engine</strong><br>Developing an evidence-led approach to eligibility, coverage coordination and payer-order analysis. <a href="{EB_SITE}">Explore E&amp;B</a>.<br><br>Editorial note: E&amp;B is a developing technology product. Capabilities and integrations depend on implementation, partner access and validation. This article is informational and does not replace payer determinations, official guidance or professional billing judgment.</footer>
</div>'''

def cmd_eb_article(args):
    state = load_state()
    history = state.setdefault("eb_articles", [])
    today = datetime.date.today()
    last_date = None
    if history:
        try:
            last_date = datetime.date.fromisoformat(history[-1].get("date", ""))
        except ValueError:
            pass
    if not args.dry_run and last_date and (today - last_date).days < 3 and not args.force:
        print(f"Last E&B article was {last_date}; publishing every 3rd day, so nothing to do today.")
        return

    n = (int(history[-1].get("n", len(history) - 1)) + 1) if history else 0
    topic_index = n % len(EB_TOPICS)
    topic = EB_TOPICS[topic_index]
    recent_topics = [x.get("topic", "") for x in history[-len(EB_TOPICS):]]
    if topic in recent_topics and len(history) < len(EB_TOPICS):
        topic = EB_TOPICS[(topic_index + len(recent_topics)) % len(EB_TOPICS)]
    import editorial, visuals
    style = TITLE_STYLES[n % len(TITLE_STYLES)]
    recent = eb_recent_titles(history)
    print(f"Generating E&B article: {topic}\n  headline style: {style}")
    data = gemini_json(eb_article_prompt(topic, style, recent), 8000)
    if not isinstance(data, dict):
        raise RuntimeError("The AI response was not a JSON object.")
    title = _txt(data.get("title"))
    body = enforce_body_contract(data.get("body_html", ""), title)
    description = _txt(data.get("meta_description"))
    if len(description) < 80 or len(description) > 160:
        description = ("A practical look at payer-order challenges, coordination of benefits, Medicare "
                       "Secondary Payer rules, and clearer billing workflows for medical practices.")
    if not title or len(body) < 1200:
        raise RuntimeError("The generated article is incomplete; nothing was published. Try again later.")
    print("  first-draft headline problems:", editorial.title_problems(title, recent) or "none")
    title, body, edited = editorial.polish(
        title, body, "en", recent,
        rules="Keep the cautious wording about E&B (is designed to / aims to / is being developed to) and never add claims about customers, savings or live integrations.")
    body = enforce_body_contract(body, title)
    print(f"  final headline: {title}  (edited={edited})")
    if "e-and-b-the-payer-order-engine.vercel.app" not in body:
        body += f'<p><strong>About E&amp;B:</strong> E&amp;B – The Payer Order Engine is being developed to help US medical practices and billing teams understand payer-order and coverage-coordination complexity. <a href="{EB_SITE}">Learn more about E&amp;B</a>.</p>'

    # ---- AI illustrations + bombastic thumbnail (new posts only)
    briefs = [x for x in (data.get("images") or []) if isinstance(x, dict) and _txt(x.get("prompt"))][:3]
    fallback_prompts = [f"abstract concept art for a healthcare billing technology article titled '{title}', glowing shield, flowing data streams, documents",
                        "two insurance cards and a flowing arrow showing which comes first, symbolic concept art",
                        "clean digital workflow connecting a calendar, a medical document and a verification checkmark, concept art"]
    while len(briefs) < 3:
        briefs.append({"prompt": fallback_prompts[len(briefs)], "caption": "Concept illustration"})
    seed = int(hashlib.sha1(title.encode()).hexdigest()[:6], 16)
    ims = []
    for i, b in enumerate(briefs):
        print(f"  generating image {i + 1}/3 ...")
        ims.append(visuals.ai_image(_txt(b["prompt"]), seed + i * 17, "eb"))
    headline = _txt(data.get("thumb_headline")) or title
    if len(headline.split()) > 9:
        headline = " ".join(headline.split()[:8])
    thumb = visuals.make_thumbnail(ims[0][0], headline, "en", _txt(data.get("thumb_kicker")) or "Medical billing",
                                   "E&B · Healthcare Technology", "eb")
    named = [(title + "-thumb", thumb), (title + "-fig1", ims[1][0]), (title + "-fig2", ims[2][0])]
    img_paths = visuals.save_images(named, today)
    if args.dry_run:
        urls = [visuals.data_uri(p) for p in img_paths]
    else:
        urls = visuals.publish_images(img_paths)
    caps = [("AI-generated illustration: " + _txt(b.get("caption"))).rstrip(". ") + "." for b in briefs]
    figs = [visuals.figure_html(urls[1], briefs[1]["prompt"][:120], caps[1]),
            visuals.figure_html(urls[2], briefs[2]["prompt"][:120], caps[2])]
    body = visuals.distribute_figures(body, figs)
    labels = clean_labels(["E&B", "Healthcare Technology", "Medical Billing", "Payer Coordination"] + data.get("labels", []), 9)
    preview_dir = BASE / "preview"
    preview_dir.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:65] or "eb-article"
    preview_file = preview_dir / f"eb-{today.isoformat()}-{safe}.html"
    article_html = build_eb_article_html(title, description, body, today, urls[0], title)
    preview_file.write_text(
        "<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html.escape(title)}</title><meta name='description' content='{html.escape(description, quote=True)}'></head>"
        f"<body style='margin:0;padding:0;background:#071526'>{article_html}</body></html>", encoding="utf-8")
    print(f"Preview saved: {preview_file}")
    if args.dry_run:
        print("DRY RUN: no Blogger post was created and the schedule history was not changed.")
        return

    service = blogger_service()
    post = service.posts().insert(
        blogId=BLOG_ID, isDraft=not args.publish,
        body={"kind": "blogger#post", "title": title, "content": article_html, "labels": labels}
    ).execute()
    record = {"date": today.isoformat(), "n": n, "topic": topic, "title": title,
              "post_id": post.get("id"), "url": post.get("url"), "status": post.get("status", "UNKNOWN")}
    history.append(record)
    state["eb_articles"] = history[-100:]
    save_state(state)
    print(f"Blogger post {record['status']}: {title}")
    if record.get("url"):
        print(record["url"])
    if not args.publish:
        print("Saved as a draft. Use --publish to publish automatically.")


# ---------------------------------------------------------------- permanent healthcare technology editorial hub
HUB_TITLE = "US Healthcare Technology & Innovation"
HUB_DESCRIPTION = (
    "Independent coverage of US healthcare technology, medical billing, insurance coordination, "
    "healthcare automation and practical innovation."
)

def healthcare_hub_html():
    """Editorial landing page for US healthcare technology coverage and E&B."""
    return r"""
<div style="max-width:980px;margin:0 auto;color:#263238;font-family:Arial,Helvetica,sans-serif;line-height:1.7;">
  <div style="background:#102b3f;color:#fff;padding:34px 28px;border-radius:14px;margin:0 0 28px;">
    <p style="margin:0 0 8px;color:#b9d8d4;font-size:13px;letter-spacing:2px;text-transform:uppercase;">Healthcare technology • United States</p>
    <h1 style="margin:0 0 12px;color:#fff;font-size:32px;line-height:1.2;">US Healthcare Technology &amp; Innovation</h1>
    <p style="margin:0;color:#e7eff2;font-size:17px;">Clear reporting and practical analysis on the technologies, systems and ideas reshaping healthcare in the United States.</p>
  </div>

  <p><strong>Healthcare technology is changing how care is delivered, documented, coordinated and paid for.</strong> This editorial hub follows the developments that matter to healthcare professionals, medical practices, billing teams, technology leaders and patients.</p>

  <h2 style="color:#176b67;border-bottom:2px solid #d9e8e5;padding-bottom:8px;">What we cover</h2>
  <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px;margin:18px 0 26px;">
    <div style="background:#f3f7f6;border:1px solid #dce9e6;border-radius:10px;padding:18px;">
      <h3 style="margin:0 0 7px;color:#176b67;">Healthcare AI &amp; automation</h3>
      <p style="margin:0;">How automation and responsible AI can support administrative workflows, reduce repetitive work and help teams access useful information.</p>
    </div>
    <div style="background:#f3f7f6;border:1px solid #dce9e6;border-radius:10px;padding:18px;">
      <h3 style="margin:0 0 7px;color:#176b67;">Medical billing &amp; revenue cycle</h3>
      <p style="margin:0;">Developments in eligibility, benefits, claims workflows, denial prevention, payment integrity and revenue-cycle operations.</p>
    </div>
    <div style="background:#f3f7f6;border:1px solid #dce9e6;border-radius:10px;padding:18px;">
      <h3 style="margin:0 0 7px;color:#176b67;">Insurance &amp; payer coordination</h3>
      <p style="margin:0;">Coverage verification, coordination of benefits, Medicare Secondary Payer considerations and the challenge of determining the appropriate billing order.</p>
    </div>
    <div style="background:#f3f7f6;border:1px solid #dce9e6;border-radius:10px;padding:18px;">
      <h3 style="margin:0 0 7px;color:#176b67;">Digital health &amp; interoperability</h3>
      <p style="margin:0;">EHR and practice-management connectivity, health data exchange, standards, security and the movement toward more connected systems.</p>
    </div>
  </div>

  <h2 style="color:#176b67;border-bottom:2px solid #d9e8e5;padding-bottom:8px;">A closer look at payer-order complexity</h2>
  <p>For many US medical practices, confirming that a patient has coverage is only one part of the administrative challenge. Teams may also need to understand how multiple coverages interact, whether coordination-of-benefits information is consistent, and which payer should be billed first. Medicare Secondary Payer rules and other coverage arrangements can add further complexity.</p>
  <p>When information is incomplete, outdated or contradictory, staff may need to move between systems, review records and resolve discrepancies before a claim can be submitted with confidence. This hub will examine the policy, technology and workflow developments affecting these everyday challenges.</p>

  <div style="background:#edf4f3;border-left:5px solid #176b67;border-radius:8px;padding:22px;margin:26px 0;">
    <p style="margin:0 0 7px;color:#176b67;font-size:13px;letter-spacing:1.5px;text-transform:uppercase;">Emerging healthcare technology</p>
    <h2 style="margin:0 0 10px;color:#17394b;">Introducing E&amp;B – The Payer Order Engine</h2>
    <p>E&amp;B is a healthcare technology platform being developed to help US medical practices and billing teams address payer-order and coverage-coordination complexity. Its purpose is to make the reasoning behind a payer-order outcome more structured, explainable and actionable.</p>
    <p>The platform is designed to bring together relevant eligibility and benefits information, coordination-of-benefits considerations, Medicare Secondary Payer logic and other applicable rules to support payer-order analysis. It is intended to identify discrepancies and distinguish between outcomes that can be determined from available evidence and cases that need further verification.</p>
    <p><strong>The central question E&amp;B is designed to help answer:</strong> Who should be billed first, why, and what information or action is needed next?</p>
    <ul>
      <li><strong>Evidence-led decisions:</strong> structured rules and available data are used to support transparent outcomes.</li>
      <li><strong>Clear explanations:</strong> the intended workflow explains the factors behind a result rather than presenting an unexplained answer.</li>
      <li><strong>Discrepancy awareness:</strong> conflicting or insufficient information can be surfaced for attention instead of being treated as certain.</li>
      <li><strong>Practice workflow integration:</strong> the product direction includes connecting practice-management workflows with supported eligibility and clearinghouse services to reduce duplicate data entry.</li>
    </ul>
    <p>E&amp;B is a developing technology product. Capabilities, integrations and availability depend on implementation, partner access and validation. It does not replace payer determinations, official guidance or a practice's responsibility to verify coverage and billing requirements.</p>
    <p style="margin:18px 0 0;"><a href="https://e-and-b-the-payer-order-engine.vercel.app/" style="display:inline-block;background:#176b67;color:#fff;text-decoration:none;padding:11px 18px;border-radius:6px;font-weight:bold;">Explore E&amp;B</a></p>
  </div>

  <h2 style="color:#176b67;border-bottom:2px solid #d9e8e5;padding-bottom:8px;">Our editorial approach</h2>
  <p>We aim to explain healthcare technology in plain, practical language. Coverage should distinguish confirmed facts from projections, describe limitations where relevant, and link readers to authoritative sources for regulations, payer policies and technical standards. Articles about products and emerging technologies are informational and are not endorsements or substitutes for professional, legal, coding or billing advice.</p>

  <p style="margin-top:30px;padding-top:16px;border-top:1px solid #dce5e3;color:#60757c;font-size:13px;">Follow this page for updates on US healthcare technology, medical billing innovation, payer coordination and the evolving digital health landscape.</p>
</div>
""".strip()


def cmd_hub(args):
    """Create or refresh the permanent healthcare technology page in Blogger."""
    html_content = healthcare_hub_html()
    if args.dry_run:
        preview_dir = BASE / "preview"
        preview_dir.mkdir(parents=True, exist_ok=True)
        target = preview_dir / "us-healthcare-technology-innovation.html"
        target.write_text(
            "<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{HUB_TITLE}</title></head><body>{html_content}</body></html>",
            encoding="utf-8")
        print(f"Preview saved: {target}")
        print("DRY RUN: nothing was sent to Blogger.")
        return

    service = blogger_service()
    existing = None
    token = None
    while True:
        response = service.pages().list(blogId=BLOG_ID, fetchBodies=False, maxResults=100,
                                        pageToken=token).execute()
        for page in response.get("items", []):
            if (page.get("title") or "").strip().casefold() == HUB_TITLE.casefold():
                existing = page
                break
        if existing or not response.get("nextPageToken"):
            break
        token = response["nextPageToken"]

    body = {"kind": "blogger#page", "title": HUB_TITLE, "content": html_content}
    if existing:
        page = service.pages().update(blogId=BLOG_ID, pageId=existing["id"], body=body).execute()
        action = "Updated"
    else:
        page = service.pages().insert(blogId=BLOG_ID, body=body, isDraft=not args.publish).execute()
        action = "Created"

    status = page.get("status", "UNKNOWN")
    print(f"{action} Blogger page: {page.get('title', HUB_TITLE)}")
    print(f"Status: {status}")
    if page.get("url"):
        print(f"URL: {page['url']}")
    if not args.publish and not existing:
        print("It is a draft. Review it in Blogger > Pages, then publish it.")
    elif existing:
        print("Existing page content has been refreshed. Check its status in Blogger > Pages.")

def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("auth")
    r = sub.add_parser("run")
    r.add_argument("--count", type=int, default=1, help="stories per selected category")
    r.add_argument("--category", choices=("world", "environment", "both"), default="both",
                   help="run World News, Environment News, or both independent streams")
    r.add_argument("--publish", action="store_true")
    r.add_argument("--dry-run", action="store_true")
    sub.add_parser("link")
    h = sub.add_parser("hub", help="create or refresh the US Healthcare Technology & Innovation page")
    h.add_argument("--publish", action="store_true", help="publish the page immediately (new pages are drafts by default)")
    h.add_argument("--dry-run", action="store_true", help="write a local preview without contacting Blogger")
    e = sub.add_parser("eb-article", help="generate one dedicated E&B article")
    e.add_argument("--publish", action="store_true", help="publish the article immediately; otherwise save as a draft")
    e.add_argument("--dry-run", action="store_true", help="generate a local preview without contacting Blogger")
    e.add_argument("--force", action="store_true", help="bypass the 2-day duplicate/interval guard")
    args = ap.parse_args()
    if args.cmd == "auth":
        blogger_service()
        print("Google login OK, token.json saved.")
    elif args.cmd == "run":
        cmd_run(args)
    elif args.cmd == "link":
        cmd_link(args)
    elif args.cmd == "hub":
        cmd_hub(args)
    elif args.cmd == "eb-article":
        cmd_eb_article(args)


if __name__ == "__main__":
    main()
