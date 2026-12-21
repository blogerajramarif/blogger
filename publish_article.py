#!/usr/bin/env python3
"""Publish a hand-written article (articles/<slug>/body.html + style.css + meta.json) with AI hero + illustrations.
  python publish_article.py <slug>             preview (inline images) -> preview/<slug>.html
  python publish_article.py <slug> --publish   host images in repo (Actions only) and publish to Blogger
Idempotent via articles/<slug>/published.json.
"""
import argparse, hashlib, html, json, sys
from pathlib import Path
import agent, visuals

BASE = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("slug"); ap.add_argument("--publish", action="store_true")
    a = ap.parse_args()
    d = BASE / "articles" / a.slug
    m = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    rec = d / "published.json"
    if a.publish and rec.exists():
        print("Already published:", rec.read_text()); return
    seed = int(hashlib.sha1(m["title"].encode()).hexdigest()[:6], 16)
    pal = m.get("palette", "eb")
    ims = []
    for i, b in enumerate(m["images"]):
        print(f"  generating image {i + 1}/{len(m['images'])} ...")
        ims.append(visuals.ai_image(b["prompt"], seed + i * 17, pal))
    thumb = visuals.make_thumbnail(ims[0][0], m["thumb_headline"], "en", m["thumb_kicker"], m["thumb_brand"], pal)
    imgs = [("thumb", thumb)] + [(f"fig{i}", ims[i][0]) for i in (1, 2)]
    paths = visuals.save_images([(f"{a.slug}-{n}", im) for n, im in imgs])
    urls = [visuals.data_uri(p) for p in paths] if not a.publish else visuals.publish_images(paths)
    def fig(url, b, cap, eager=False, src="ai"):
        if src != "ai" and cap.startswith("AI-generated illustration:"):
            cap = "Illustration:" + cap[len("AI-generated illustration:"):]
        c = f"<figcaption>{html.escape(cap)}</figcaption>" if cap else ""
        return (f'<figure><img src="{url}" alt="{html.escape(b["alt"], quote=True)}" width="1280" height="720" '
                f'{"" if eager else "loading=\"lazy\" "}>{c}</figure>')
    body = (d / "body.html").read_text(encoding="utf-8")
    body = (body.replace("{{HERO}}", fig(urls[0], m["images"][0], "", True))
                .replace("{{FIG1}}", fig(urls[1], m["images"][1], m["images"][1]["caption"], src=ims[1][1]))
                .replace("{{FIG2}}", fig(urls[2], m["images"][2], m["images"][2]["caption"], src=ims[2][1])))
    css = (d / "style.css").read_text(encoding="utf-8")
    out = f"<style>{css}</style>\n{body}"
    (BASE / "preview").mkdir(exist_ok=True)
    (BASE / "preview" / f"{a.slug}.html").write_text(f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><body style='margin:0;background:#fff'><div style='padding:12px'>{out}</div>", encoding="utf-8")
    print("html chars", len(out), "| image sources:", [s for _, s in ims])
    if not a.publish:
        print("PREVIEW ONLY"); return
    svc = agent.blogger_service()
    p = svc.posts().insert(blogId=agent.BLOG_ID, isDraft=False, body={"kind": "blogger#post", "title": m["title"], "content": out, "labels": m["labels"]}).execute()
    print("PUBLISHED:", p.get("url"))
    rec.write_text(json.dumps({"id": p.get("id"), "url": p.get("url")}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
