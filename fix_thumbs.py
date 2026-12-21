#!/usr/bin/env python3
"""Re-make the first (thumbnail) image of our own posts with the safe-zone layout and patch the live posts."""
import hashlib, json, re, sys
from pathlib import Path
from PIL import Image
import agent, visuals

B = Path(__file__).resolve().parent
JOBS = []
m = json.loads((B / "articles/au-healthcare-ai/meta.json").read_text(encoding="utf-8"))
au = json.loads((B / "articles/au-healthcare-ai/published.json").read_text())
JOBS.append(("au", au["id"], None, m["thumb_headline"], "en", m["thumb_kicker"], m["thumb_brand"], "alert", m["images"][0]["prompt"]))
st = json.loads((B / "stories/aisa-muqaddar/published.json").read_text())
art = B / "stories/aisa-muqaddar/art/fig-1.jpg"
JOBS.append(("novel-ur", st["ur"]["id"], art, "ایسا مقدر کون چاہے گا؟", "ur", "TRUE STORY", "Urdu Novel", "edu", None))
JOBS.append(("novel-en", st["en"]["id"], art, "13 Years of Silence", "en", "True-story Urdu novel", "Urdu Novel", "edu", None))


def main():
    live = "--live" in sys.argv
    svc = agent.blogger_service() if live else None
    for key, pid, bgp, head, lang, kick, brand, pal, prompt in JOBS:
        if bgp:
            bg = Image.open(bgp).convert("RGB")
        else:
            bg = visuals.ai_image(prompt, int(hashlib.sha1(head.encode()).hexdigest()[:6], 16), pal)[0]
        th = visuals.make_thumbnail(bg, head, lang, kick, brand, pal)
        p = visuals.save_images([(f"{key}-thumb2", th)])
        if not live:
            print(key, "made", p); continue
        url = visuals.publish_images(p)[0]
        post = svc.posts().get(blogId=agent.BLOG_ID, postId=pid).execute()
        c = post["content"]
        mm = re.search(r'<img[^>]*?\ssrc="([^"]+)"', c)
        if not mm: print(key, "no img found"); continue
        c2 = c[:mm.start(1)] + url + c[mm.end(1):]
        svc.posts().patch(blogId=agent.BLOG_ID, postId=pid, body={"content": c2}).execute()
        print(key, "patched ->", url)


if __name__ == "__main__":
    main()
