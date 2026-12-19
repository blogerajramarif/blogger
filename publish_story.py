#!/usr/bin/env python3
"""Publish a prepared story (Urdu post + English companion) to Blogger. Safe by default: dry-run writes previews only.

  python publish_story.py aisa-muqaddar            # preview in preview/
  python publish_story.py aisa-muqaddar --publish  # live (GitHub Actions: images must already be pushed to main)
Idempotent: stories/<slug>/published.json stops a second publication.
"""
import argparse, html, json, os, re, subprocess, sys, time
from pathlib import Path
import requests
import agent, visuals

BASE = Path(__file__).resolve().parent
REPO = os.environ.get("GITHUB_REPOSITORY", "blogerajramarif/blogger")


def sha():
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=BASE, capture_output=True, text=True).stdout.strip()


def hosted(path, commit):
    cdn = f"https://cdn.jsdelivr.net/gh/{REPO}@{commit}/{path}"
    raw = f"https://raw.githubusercontent.com/{REPO}/{commit}/{path}"
    for _ in range(5):
        for u in (cdn, raw):
            try:
                r = requests.head(u, timeout=30, allow_redirects=True)
                if r.status_code == 200:
                    return u
            except Exception:
                pass
        time.sleep(6)
    raise RuntimeError(f"not reachable online: {path}")


def esc(s):
    return html.escape(s, quote=True)


def ur_html(m, U):
    body = (BASE / "stories" / m["slug"] / "body.html").read_text(encoding="utf-8")
    hook = m["ur"]["hook"]
    fig = lambda k, alt, cap: visuals.figure_html(U[k], alt, cap, plain=True)
    middle = [fig("fig-1", "ویران گاؤں اور سوکھے درخت کا اداس منظر", "جہاں خاموشی نے گھر بنا لیا تھا"),
              fig("fig-2", "ڈھلتی شام میں اجڑی ہوئی گلی", "کچھ فاصلے مکان بدلنے سے ختم نہیں ہوتے"),
              fig("fig-3", "غروبِ آفتاب میں کھنڈر اور خشک درخت", "اور پھر وہ واقعی دور چلا گیا")]
    body = visuals.distribute_figures(body, middle)
    pdf = U["pdf"]
    pdf_p = (f'<p style="text-align:center"><a href="{esc(pdf)}" rel="noopener" download><strong>📖 مکمل ناول کی PDF مفت ڈاؤن لوڈ کریں</strong></a>'
             f' — ہر صفحے پر اداس منظر کے ساتھ، پڑھنے کے لیے بہترین۔</p>')
    thumb = (f'<figure><img src="{U["thumb"]}" alt="ایسا مقدر کون چاہے گا؟ — اردو ناول کا سرورق" width="1280" height="720" '
             f'style="max-width:100%;height:auto;display:block;margin:0 auto"></figure>')
    cover = (f'<figure><img src="{U["cover"]}" alt="اردو ناول ایسا مقدر کون چاہے گا؟ کا سرورق" width="800" height="1200" loading="lazy" '
             f'style="max-width:360px;width:100%;height:auto;display:block;margin:0 auto"><figcaption>ناول کا سرورق</figcaption></figure>')
    note = ('<p><em>یہ کہانی ایک حقیقی واقعے سے متاثر ہے۔ کرداروں کے نام اور شناخت کی تفصیلات رازداری کے لیے تبدیل کر دی گئی ہیں۔ '
            'اس میں کسی کو الزام دینا مقصود نہیں، صرف یہ دکھانا مقصود ہے کہ خاموشی رشتوں کو کیسے کھوکھلا کر دیتی ہے۔</em></p>')
    out = f'<p>{html.escape(hook)}</p>{thumb}{pdf_p}{note}{cover}{body}'
    out += ('<h2>اس کہانی کو پڑھ کر کیا محسوس ہوا؟</h2><p>کیا آپ نے بھی کبھی کسی رشتے میں ایسی خاموشی دیکھی ہے جو لفظوں سے زیادہ چبھتی ہو؟ '
            'اپنی رائے نیچے تبصرے میں ضرور لکھیں، اور یہ کہانی کسی ایسے شخص کے ساتھ شیئر کریں جسے اس کی ضرورت ہو۔</p>')
    out += ('<h2>اکثر پوچھے گئے سوالات</h2>'
            '<h3>"ایسا مقدر کون چاہے گا؟" کس بارے میں ہے؟</h3>'
            '<p>یہ ایک ایسے جوڑے کی کہانی ہے جو ایک ہی گھر میں رہتے ہوئے تیرہ برس تک ایک دوسرے سے دور رہا۔ ایک طرف قربت اور بات چیت کی خواہش ہے، دوسری طرف خاموشی، تھکن، ذہنی بیماری اور تلخ جملے۔</p>'
            '<h3>کیا یہ ایک سچی کہانی ہے؟</h3>'
            '<p>جی ہاں، یہ ایک حقیقی واقعے سے متاثر ہے۔ نجی زندگی کے تحفظ کے لیے کرداروں کے نام اور پہچان کی تفصیلات بدل دی گئی ہیں۔</p>'
            '<h3>کیا اس اردو ناول کی PDF دستیاب ہے؟</h3>'
            f'<p>جی ہاں، <a href="{esc(pdf)}" rel="noopener" download>یہاں سے مکمل PDF مفت ڈاؤن لوڈ کریں</a>۔</p>'
            '<h3>یہ کہانی رشتوں کے بارے میں کیا سکھاتی ہے؟</h3>'
            '<p>یہ بتاتی ہے کہ شکوہ دل میں رکھ لینے سے وہ ختم نہیں ہوتا، فاصلہ بن جاتا ہے۔ وقت پر کہی گئی ایک سچی بات اور وقت پر سنی گئی ایک سچی بات برسوں کی دوری بچا سکتی ہے۔</p>'
            '<p><em>اگر آپ یا آپ کا کوئی عزیز ذہنی دباؤ یا رشتے کی تنہائی سے گزر رہا ہو تو کسی قابلِ اعتماد شخص یا ماہرِ نفسیات سے بات کرنا کمزوری نہیں، حوصلہ ہے۔</em></p>')
    return out


def en_html(m, U, ur_url):
    link = ur_url or U["pdf"]
    f = lambda k, alt, cap: f'<figure><img src="{U[k]}" alt="{esc(alt)}" width="1280" height="720" loading="lazy" style="max-width:100%;height:auto"><figcaption>{esc(cap)}</figcaption></figure>'
    thumb = f'<figure><img src="{U["thumb"]}" alt="Urdu novel Aisa Muqaddar Kon Chahega? cover artwork: a bare tree and ruins at sunset" width="1280" height="720" style="max-width:100%;height:auto"></figure>'
    return (
        '<p>One house, two people, thirteen years of silence. <em>Aisa Muqaddar Kon Chahega?</em> (“Who Would Choose Such a Fate?”) is a heart-wrenching Urdu novel inspired by a real event, '
        'about a marriage in which closeness was asked for again and again and never quite arrived.</p>'
        + thumb +
        f'<p><a href="{esc(link)}"><strong>Read the full novel in Urdu</strong></a> · <a href="{esc(U["pdf"])}" rel="noopener" download>Download the illustrated PDF</a></p>'
        '<h2>What is the story about?</h2>'
        '<p>The novel follows a husband and wife from the warmth of early love, through a harsh family environment and a move to a home of their own, into years where work pressure, illness, unspoken hurt and sharp words slowly build a wall between them. '
        'It is told with restraint: no villain is declared, and each person is shown carrying their own wounds.</p>'
        '<h2>Themes you will recognise</h2>'
        '<ul><li><strong>Silence in marriage</strong> — how unanswered questions harden into distance.</li>'
        '<li><strong>Words that wound</strong> — one sentence can end something that took years to build.</li>'
        '<li><strong>Mental and physical strain</strong> — how exhaustion and illness change the way people love.</li>'
        '<li><strong>Too late to explain</strong> — what remains when a second chance is asked for after the door has closed.</li></ul>'
        '<h2>Is it a true story?</h2>'
        '<p>It is inspired by a real event. To protect the people involved, the names and identifying details were changed.</p>'
        + f('fig-1', 'Abandoned village street under a stormy sky', 'Abandoned village scenery from the illustrated edition') +
        '<h2>Frequently asked questions</h2>'
        '<h3>What does “Aisa Muqaddar Kon Chahega?” mean?</h3>'
        '<p>It is Urdu for “Who would want such a fate?” — a fate in which one must live with sorrow and cannot escape it.</p>'
        '<h3>Where can I read it?</h3>'
        f'<p>The full text is free to read in Urdu <a href="{esc(link)}">on this blog</a>, and an illustrated PDF is available <a href="{esc(U["pdf"])}" rel="noopener" download>here</a>.</p>'
        '<h3>Is it suitable for everyone?</h3>'
        '<p>It deals with emotional distance, anger and mental strain in a marriage, without graphic content. Readers who find such themes heavy may wish to read it when they feel ready.</p>'
        '<p><em>If you or someone you know is struggling in a relationship or with mental health, talking to a trusted person or a mental-health professional is a sign of strength.</em></p>'
    )


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("slug"); ap.add_argument("--publish", action="store_true")
    a = ap.parse_args()
    d = BASE / "stories" / a.slug
    m = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    rec = d / "published.json"
    if rec.exists() and a.publish:
        print("Already published:", rec.read_text()); return
    commit = sha()
    files = {"thumb": "art/thumb.jpg", "cover": "art/cover.jpg", "fig-1": "art/fig-1.jpg", "fig-2": "art/fig-2.jpg", "fig-3": "art/fig-3.jpg"}
    U = {k: (hosted(f"stories/{a.slug}/{v}", commit) if a.publish else str(d / v)) for k, v in files.items()}
    U["pdf"] = hosted(m["pdf"], commit) if a.publish else m["pdf"]
    ur = ur_html(m, U)
    (BASE / "preview").mkdir(exist_ok=True)
    (BASE / "preview" / f"{a.slug}-ur.html").write_text(ur, encoding="utf-8")
    en0 = en_html(m, U, None)
    (BASE / "preview" / f"{a.slug}-en.html").write_text(en0, encoding="utf-8")
    print("Urdu post chars:", len(ur), "paragraphs:", ur.count("<p"), "images:", ur.count("<img"))
    if not a.publish:
        print("PREVIEW ONLY"); return
    svc = agent.blogger_service()
    p1 = svc.posts().insert(blogId=agent.BLOG_ID, isDraft=False, body={"kind": "blogger#post", "title": m["ur"]["title"], "content": ur, "labels": m["ur"]["labels"]}).execute()
    print("PUBLISHED UR:", p1.get("url"))
    en = en_html(m, U, p1.get("url"))
    p2 = svc.posts().insert(blogId=agent.BLOG_ID, isDraft=False, body={"kind": "blogger#post", "title": m["en"]["title"], "content": en, "labels": m["en"]["labels"]}).execute()
    print("PUBLISHED EN:", p2.get("url"))
    rec.write_text(json.dumps({"ur": {"id": p1.get("id"), "url": p1.get("url")}, "en": {"id": p2.get("id"), "url": p2.get("url")}}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
