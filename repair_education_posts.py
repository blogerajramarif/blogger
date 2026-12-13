#!/usr/bin/env python3
"""Repair the first bilingual Pakistan education feature: typography, layout and verified images."""
import html, re, requests
from pathlib import Path
import agent

BLOG_ID = agent.BLOG_ID
POST_URLS = {
    "en": "https://pakdestroyededucation.blogspot.com/2026/12/going-to-school-but-what-are-they.html",
    "ur": "https://pakdestroyededucation.blogspot.com/2026/12/blog-post_161.html",
}
API = "https://commons.wikimedia.org/w/api.php"
CATEGORIES = [
    "Category:School children of Pakistan",
    "Category:Schools in Pakistan",
    "Category:Education in Pakistan",
]
GOOD = re.compile(r"(classroom|school|student|children|girls|teacher|education|computer lab|studying|training|library)", re.I)
BAD = re.compile(r"(logo|coat of arms|map|chart|graph|university logo|college logo|\.pdf$|construction|faculty block|duchess|duke|royal tour|books gift)", re.I)

def strip_tags(value):
    return html.unescape(re.sub(r"<[^>]+>", "", value or "")).strip()

def collect_images():
    found, seen = [], set()
    headers = {"User-Agent": "PakistanEducationEditorial/2.0 (Blogger editorial publisher)"}
    for category in CATEGORIES:
        params = {"action":"query","format":"json","generator":"categorymembers",
                  "gcmtitle":category,"gcmtype":"file","gcmlimit":50,
                  "prop":"imageinfo","iiprop":"url|mime|size|extmetadata","iiurlwidth":1600}
        try:
            data = requests.get(API, params=params, headers=headers, timeout=30).json()
        except Exception as exc:
            print("Commons category lookup failed:", category, exc)
            continue
        for page in data.get("query", {}).get("pages", {}).values():
            title = page.get("title", "").replace("File:", "")
            if title in seen or not GOOD.search(title) or BAD.search(title):
                continue
            info = (page.get("imageinfo") or [{}])[0]
            mime = info.get("mime", "")
            if not mime.startswith("image/") or mime not in ("image/jpeg","image/png","image/webp"):
                continue
            meta = info.get("extmetadata", {})
            licence = strip_tags(meta.get("LicenseShortName", {}).get("value", ""))
            if not re.search(r"(CC BY|CC0|Public domain)", licence, re.I):
                continue
            url = info.get("thumburl") or info.get("url")
            if not url or url in seen:
                continue
            width = int(info.get("width", 0) or 0)
            if width < 900:
                continue
            artist = strip_tags(meta.get("Artist", {}).get("value", "Wikimedia Commons contributor"))
            page_url = "https://commons.wikimedia.org/wiki/" + requests.utils.quote(page.get("title","").replace(" ","_"))
            found.append({"url":url,"title":title,"artist":artist,"license":licence,"page":page_url})
            seen.add(url)
            if len(found) >= 6:
                return found
    if len(found) < 4:
        raise RuntimeError(f"Only {len(found)} verified, relevant, freely licensed Pakistan education images found; refusing to update posts.")
    return found[:6]

def figure(im, index, lang):
    caption = im["title"]
    return (
        '<figure class="edu-figure">'
        f'<img src="{html.escape(im["url"], quote=True)}" alt="{html.escape(caption, quote=True)}" loading="lazy">'
        f'<figcaption>{html.escape(caption)} — Photo: {html.escape(im["artist"])}. '
        f'<a href="{html.escape(im["page"], quote=True)}" target="_blank" rel="noopener">Source and {html.escape(im["license"])} licence</a>.</figcaption>'
        '</figure>'
    )

def hero(im, lang):
    title = ("والدین کی جیبیں خالی… مگر بچوں کے ہاتھ میں ہنر کہاں ہے؟"
             if lang == "ur" else "SCHOOLING WITHOUT LEARNING?")
    return (
        '<div class="edu-hero">'
        f'<img src="{html.escape(im["url"], quote=True)}" alt="A school learning environment in Pakistan">'
        '<div class="edu-hero-shade"></div>'
        f'<div class="edu-hero-title" dir="{"rtl" if lang=="ur" else "ltr"}">{title}</div>'
        '</div>'
    )

def rebuild(content, images, lang):
    # Remove the old gold-border/shadow banner and all untrusted or duplicate image markup.
    content = re.sub(r'<div dir="rtl" style="position:relative;min-height:360px.*?</div></div>', '', content, flags=re.I|re.S)
    content = re.sub(r'<figure\b[^>]*>.*?</figure>', '', content, flags=re.I|re.S)
    content = re.sub(r'<img\b[^>]*>', '', content, flags=re.I|re.S)
    content = re.sub(r'<figcaption\b[^>]*>.*?</figcaption>', '', content, flags=re.I|re.S)
    content = re.sub(r'\sstyle="[^"]*"', '', content, flags=re.I)
    # Place editorial photographs between sections rather than dumping them at the end.
    chunks = re.split(r'(?=<h2\b)', content, flags=re.I)
    photo_index = 1
    rebuilt = [chunks[0].strip()]
    for section_no, chunk in enumerate(chunks[1:], start=1):
        rebuilt.append(chunk.strip())
        if photo_index < len(images) and section_no in (1, 3, 5, 7):
            rebuilt.append(figure(images[photo_index], photo_index, lang))
            photo_index += 1
    while photo_index < len(images):
        rebuilt.append(figure(images[photo_index], photo_index, lang))
        photo_index += 1
    body = "\n".join(x for x in rebuilt if x)
    font = ("'Noto Nastaliq Urdu',serif" if lang == "ur" else "Georgia, 'Times New Roman', serif")
    direction = "rtl" if lang == "ur" else "ltr"
    align = "right" if lang == "ur" else "left"
    style = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Noto+Nastaliq+Urdu:wght@400;600;700&display=swap');
.edu-wrap{{box-sizing:border-box;width:100%;max-width:940px;margin:0 auto;padding:0 18px 36px;color:#20252b;font-family:{font};font-size:{'20px' if lang=='ur' else '18px'};line-height:{'2.15' if lang=='ur' else '1.85'};text-align:{align};overflow:visible;}}
.edu-wrap *{{box-sizing:border-box;max-width:100%;}}
.edu-wrap h1{{font-size:{'34px' if lang=='ur' else '38px'};line-height:1.65;font-weight:700;margin:30px 0 22px;color:#172b3a;}}
.edu-wrap h2{{font-size:{'27px' if lang=='ur' else '26px'};line-height:1.8;font-weight:700;color:#163d4b;margin:42px 0 15px;padding-bottom:10px;border-bottom:2px solid #c58b37;}}
.edu-wrap h3{{font-size:22px;line-height:1.7;color:#244b59;margin:28px 0 10px;}}
.edu-wrap p{{margin:0 0 22px;}}
.edu-wrap ul,.edu-wrap ol{{padding-inline-start:28px;margin:12px 0 25px;}}
.edu-wrap li{{margin:0 0 12px;}}
.edu-wrap a{{color:#075b70;text-decoration:underline;text-underline-offset:3px;overflow-wrap:anywhere;}}
.edu-hero{{position:relative;width:100%;aspect-ratio:16/9;min-height:260px;max-height:540px;margin:0 auto 32px;overflow:hidden;background:#172b3a;}}
.edu-hero>img{{display:block;width:100%;height:100%;object-fit:cover;}}
.edu-hero-shade{{position:absolute;inset:0;background:linear-gradient(0deg,rgba(0,0,0,.82),rgba(0,0,0,.04) 78%);}}
.edu-hero-title{{position:absolute;left:5%;right:5%;bottom:8%;color:#fff;font-size:clamp(25px,4.5vw,54px);font-weight:700;line-height:1.75;text-shadow:0 2px 5px rgba(0,0,0,.55);}}
.edu-figure{{width:100%;margin:34px auto 38px;padding:0;}}
.edu-figure img{{display:block;width:100%;height:auto;max-height:560px;object-fit:cover;border-radius:3px;}}
.edu-figure figcaption{{font-family:Arial,sans-serif;font-size:12px;line-height:1.55;color:#66717a;margin-top:8px;text-align:left;direction:ltr;}}
@media(max-width:600px){{.edu-wrap{{padding:0 12px 26px;font-size:{'18px' if lang=='ur' else '16px'};line-height:{'2.1' if lang=='ur' else '1.75'};}}.edu-wrap h1{{font-size:28px;}}.edu-wrap h2{{font-size:23px;margin-top:32px;}}.edu-hero{{min-height:220px;}}.edu-hero-title{{font-size:clamp(23px,7vw,34px);}}}}
</style>
"""
    return style + f'<div class="edu-wrap" dir="{direction}">' + hero(images[0], lang) + body + '</div>'

def main():
    images = collect_images()
    print("Verified image set:")
    for im in images:
        print("-", im["title"], "|", im["license"], "|", im["page"])
    service = agent.blogger_service()
    listed, page_token = [], None
    while True:
        page = service.posts().list(blogId=BLOG_ID, fetchBodies=True, status=["live","draft"], maxResults=500, pageToken=page_token).execute()
        listed.extend(page.get("items", []))
        page_token = page.get("nextPageToken")
        if not page_token:
            break
    print("Blogger posts retrieved:", len(listed))
    for item in listed[:30]:
        print("POST INDEX:", item.get("id"), item.get("title"), item.get("url"))
    for lang, expected_url in POST_URLS.items():
        post = next((p for p in listed if (p.get("url") or "").rstrip("/") == expected_url.rstrip("/")), None)
        if post is None:
            raise RuntimeError(f"Could not locate the published {lang} post by its saved public URL: {expected_url}")
        updated = dict(post)
        updated["content"] = rebuild(post.get("content",""), images, lang)
        result = service.posts().update(blogId=BLOG_ID, postId=post_id, body=updated).execute()
        print("UPDATED", lang, result.get("title"), result.get("url"), "images:", len(images))
    print("Both existing bilingual posts updated.")

if __name__ == "__main__":
    main()
