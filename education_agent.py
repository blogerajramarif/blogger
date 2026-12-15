#!/usr/bin/env python3
"""Independent Pakistan Education Reality & Skills Reform Blogger stream."""
# REWRITE-EDUCATION-FEATURE: next live feature uses the AI-era editorial framework.
import argparse, datetime, html, json, re
from pathlib import Path
import requests
import agent

BASE = Path(__file__).parent
STATE = BASE / "education_state.json"
OUT = BASE / "preview" / "pakistan-education"
API = "https://commons.wikimedia.org/w/api.php"
TOPICS = [
"اسکول جا رہے ہیں، سیکھ کیا رہے ہیں؟ — school attendance versus actual learning",
"رٹّا، نمبر اور خالی ذہن — memorisation versus understanding",
"فیس، ٹیوشن اور والدین کا بوجھ — family costs and learning outcomes",
"انگریزی کا خوف، ریاضی کی کمزوری — foundational literacy and numeracy",
"ڈگری کے بعد ہنر کہاں؟ — education-to-work transition",
"کلاس روم میں استاد، مگر سیکھنے کا وقت کہاں؟ — teaching practice",
"اسکول میں ڈیجیٹل دور کی تیاری — digital and AI literacy",
"لڑکیوں کی تعلیم: داخلے سے آگے، سیکھنے اور روزگار تک",
"فنی تعلیم کو کم تر کیوں سمجھا جاتا ہے؟ — vocational pathways",
"امتحان پاس، مسئلہ حل نہیں — critical thinking and application",
"ابتدائی جماعتیں، پوری زندگی کی بنیاد — early childhood learning",
"سرکاری یا نجی؟ والدین اسکول سے کون سے سوال پوچھیں؟"
]
SOURCES = [
("ASER Pakistan 2025 National Report","https://aserpakistan.org/document/2025/aser_national_2025.pdf"),
("Ministry of Federal Education — ASER 2025 findings","https://mofept.gov.pk/NewsDetail/MDRkMTM4ZDYtODI1ZC00OWZjLTllODEtZjIwOWNiNmQ0YzJi"),
("Pakistan Institute of Education — Education Statistics","https://pie.gov.pk/Detail/NzgwYWRmZjQtOWFlYi00YTAxLThkMzMtOTU5NWNhODY3Mzcz"),
("UNICEF — The State of Children in Pakistan 2024","https://www.unicef.org/pakistan/media/7456/file/State-of-Children-Report%20Final%20%282%29.pdf.pdf")
]
FACTS = """For the first feature, use only these ASER Pakistan 2025 facts:
The survey covered 138 districts, 117,058 households and 183,876 children aged 3–16; 125,682 children aged 5–16 were assessed in language and arithmetic.
Class 5: 52.3% could read a Class 2-level Urdu/Sindhi story; 56.3% could read Class 2-level English sentences; 49.6% could perform two-digit division.
Class 3: 12.4% could read a story; 13.8% could read Class 2-level English sentences; 9.1% could perform two-digit division.
7.7% of children were reported out of school in this ASER survey. Do not conflate this survey estimate with administrative estimates.
Paid tuition: 49.2% of private-school students and 24.4% of government-school students. Do not claim tuition caused the learning results.
Class 5 private-school results: 57.1%, 61.1%, 53.6% for Urdu/Sindhi story reading, English sentence reading and division. Government-school results: 49.8%, 53.9%, 47.4%.
Assessment tools test competencies up to Class 2 level. Explain survey scope and limitations. Do not generalise these results to every child or school. Do not add unsupported statistics, fees, salaries, quotes or personal stories."""
MIN_PARAGRAPHS = 6


def state_load():
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"published":[],"next_topic":0}
def state_save(s):
    STATE.write_text(json.dumps(s,ensure_ascii=False,indent=2),encoding="utf-8")
def get_images():
    """Return real, directly embeddable, freely licensed Pakistan education photographs."""
    categories = [
        "Category:School children of Pakistan",
        "Category:Schools in Pakistan",
        "Category:Education in Pakistan",
    ]
    relevant = re.compile(r"(classroom|school|student|children|girls|teacher|education|computer lab|studying|training|library)", re.I)
    reject = re.compile(r"(logo|coat of arms|map|chart|graph|\.pdf$|construction|faculty block|duchess|duke|royal tour|gift)", re.I)
    found, seen = [], set()
    headers = {"User-Agent": "PakistanEducationEditorial/2.0 (Blogger editorial publisher)"}
    for category in categories:
        params = {"action":"query","format":"json","generator":"categorymembers",
                  "gcmtitle":category,"gcmtype":"file","gcmlimit":50,
                  "prop":"imageinfo","iiprop":"url|mime|size|extmetadata","iiurlwidth":1400}
        try:
            pages = requests.get(API, params=params, headers=headers, timeout=30).json().get("query",{}).get("pages",{}).values()
            for page in pages:
                title = page.get("title","").replace("File:","")
                if title in seen or not relevant.search(title) or reject.search(title):
                    continue
                ii = (page.get("imageinfo") or [{}])[0]
                if ii.get("mime") not in ("image/jpeg","image/png","image/webp") or int(ii.get("width",0) or 0) < 900:
                    continue
                meta = ii.get("extmetadata",{})
                lic = re.sub("<[^>]+>","",meta.get("LicenseShortName",{}).get("value",""))
                if not re.search(r"(CC BY|CC0|Public domain)",lic,re.I):
                    continue
                url = ii.get("thumburl") or ii.get("url")
                if not url or url in seen:
                    continue
                artist = html.unescape(re.sub("<[^>]+>","",meta.get("Artist",{}).get("value","Wikimedia Commons contributor")))
                pageurl = "https://commons.wikimedia.org/wiki/" + requests.utils.quote(page.get("title","").replace(" ","_"))
                found.append({"url":url,"title":title,"artist":artist,"license":lic,"page":pageurl})
                seen.add(url)
                if len(found) == 5:
                    return found
        except Exception as e:
            print("Commons category warning:",category,e)
    verified = []
    for item in found:
        try:
            response = requests.get(item["url"], headers=headers, stream=True, timeout=25)
            content_type = response.headers.get("Content-Type", "").lower()
            response.raise_for_status()
            if content_type.startswith("image/"):
                verified.append(item)
            response.close()
        except Exception as exc:
            print("Skipping broken image URL:", item["title"], exc)
    if len(verified) < 4:
        raise RuntimeError(f"Only {len(verified)} working, relevant, freely licensed image files verified; refusing publication.")
    return verified[:5]

def prompt(topic,images):
    imglist="\n".join("- "+x["title"]+" | "+x["page"] for x in images)
    src="\n".join("- "+n+": "+u for n,u in SOURCES)
    facts=FACTS if topic==TOPICS[0] else "Use only verifiable claims supported by the source links. Do not invent statistics or treat old data as current."
    return f"""You are the senior investigative editor of a Pakistan-focused education publication.
Create a substantial bilingual feature for Pakistan Education Reality & Skills Reform.
TOPIC: {topic}
DATE: {datetime.date.today().isoformat()}
EVIDENCE: {facts}
SOURCES (link relevant sources naturally in a Sources section in BOTH versions):
{src}
AVAILABLE FREE-LICENSED PHOTOGRAPHS (use all five, each with caption, alt text, photographer credit and licence/source link):
{imglist}
EDITORIAL RULES:
Pakistan only. Be hard-hitting, emotionally compelling and fair. Critique systems, incentives, curriculum, teaching practices, assessment and accountability; never shame children, teachers as a class or poor families. Explain the difference between enrolment, attendance, grade progression, exam marks and actual learning. Give parents useful questions and propose measurable reforms. Never invent interviews, quotations, named schools, scenes, incidents, fees or personal stories. Do not claim to have visited a school.
For the first article, title framing must be "اسکول جا رہے ہیں، سیکھ کیا رہے ہیں؟"; thumbnail hook: "والدین کی جیبیں خالی… مگر بچوں کے ہاتھ میں ہنر کہاں ہے؟"
Be precise about ASER sample, year, denominators and Class 2-level assessment tools. Never imply every child or school has the same result.
Use all five supplied images, not generic decorative images. Embed exact URLs, meaningful alt text and figure captions with credits and licence links. Never invent image credits.
English article 1,100–1,400 words; Urdu article 1,100–1,400 words. Both must stand alone and sound naturally written, not line-by-line translations. Each needs a strong opening, 5–7 substantive sections, practical conclusion and linked Sources section.
No fabricated facts, quotations, sources or statistics. Return JSON only:
{{"en":{{"title":"","description":"","html":""}},"ur":{{"title":"","description":"","html":""}}}}
HTML tags allowed: h2,h3,p,ul,ol,li,strong,em,a,figure,img,figcaption,blockquote. No h1. Start directly with a <p>; never repeat the article title in the body; no heading before the first paragraph. No CSS, scripts, classes, inline styles, font declarations or markdown. The Blogger theme handles Urdu font and RTL."""
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--dry-run",action="store_true"); ap.add_argument("--publish",action="store_true"); ap.add_argument("--force",action="store_true")
    args=ap.parse_args(); st=state_load(); today=datetime.date.today().isoformat()
    if st["published"] and st["published"][-1].get("date")==today and not args.force: print("Today's Pakistan education article is already recorded; duplicate blocked (nothing to do)."); return
    idx=0 if not st["published"] else int(st.get("next_topic",1))%len(TOPICS)
    topic=TOPICS[idx]; print("Writing:",topic)
    imgs=get_images()
    if len(imgs)<4: raise RuntimeError(f"Only {len(imgs)} freely licensed images found; refusing to publish an under-illustrated article.")
    def _thin(d):
        for l in ("en","ur"):
            it=d.get(l,{}) or {}; b=agent.split_breaks(re.sub(r"<h1\b[^>]*>.*?</h1\s*>","",it.get("html",""),flags=re.I|re.S))
            if not it.get("title") or len(b)<4500 or len(re.findall(r"<p\b",b,re.I))<MIN_PARAGRAPHS: return True
        return False
    for attempt in range(1,4):
        data=agent.gemini_json(prompt(topic,imgs),12000)
        if not _thin(data): break
        print(f"  attempt {attempt}: article too thin, "+("retrying" if attempt<3 else "giving up"))
    posts={}
    for lang in ("en","ur"):
        item=data.get(lang,{})
        body=item.get("html","")
        if not item.get("title") or len(body)<4500: raise RuntimeError(f"{lang} article incomplete; nothing published.")
        body = re.sub(r"<h1\b[^>]*>.*?</h1\s*>", "", body, flags=re.I|re.S)
        title_key = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", item["title"]))).strip().casefold()
        def remove_title_heading(match):
            heading_key = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", match.group(2)))).strip().casefold()
            return "" if heading_key == title_key else match.group(0)
        body = re.sub(r"<(h2|h3)\b[^>]*>(.*?)</\1\s*>", remove_title_heading, body, flags=re.I|re.S)
        body = re.sub(r"<p\b[^>]*>(.*?)</p\s*>", lambda m: "" if re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(1)))).strip().casefold() == title_key else m.group(0), body, flags=re.I|re.S)
        body = re.sub(r"""\s(?:class|style)\s*=\s*(['"]).*?\1""", "", body, flags=re.I|re.S)
        body = agent.split_breaks(body)
        body = body.strip()
        while re.match(r"^<h[23]\b[^>]*>.*?</h[23]\s*>", body, flags=re.I|re.S):
            body = re.sub(r"^<h[23]\b[^>]*>.*?</h[23]\s*>", "", body, count=1, flags=re.I|re.S).lstrip()
        first_p = re.search(r"<p\b[^>]*>.*?</p\s*>", body, flags=re.I|re.S)
        if first_p and not re.match(r"^<p\b", body, flags=re.I):
            body = body[first_p.start():]
        if re.search(r"<h1\b", body, re.I) or not re.match(r"^<p\b", body, re.I):
            raise RuntimeError(f"{lang} article must have zero H1 elements and begin with a paragraph; nothing published.")
        n_par = len(re.findall(r"<p\b", body, re.I))
        if n_par < MIN_PARAGRAPHS:
            raise RuntimeError(f"{lang} article has too few paragraphs ({n_par}); nothing published.")
        if re.search(r"font-family|urdu-jameel|jameel-noori|JameelNoori", body, re.I):
            raise RuntimeError(f"{lang} article contains a forbidden font override; nothing published.")
        for im in imgs:
            if im["url"] not in body:
                body+=f'<figure><img src="{im["url"]}" alt="{html.escape(im["title"],quote=True)}"><figcaption>{html.escape(im["title"])}. Photo: {html.escape(im["artist"])}. <a href="{im["page"]}">Source and licence: {html.escape(im["license"])}</a>.</figcaption></figure>'
        if len(re.findall(r"<img\b",body,re.I))<4: raise RuntimeError(f"{lang} article has fewer than four images.")
        thumb = ""
        if idx == 0:
            thumb = f'<div dir="rtl" style="position:relative;width:100%;aspect-ratio:16/9;min-height:250px;max-height:540px;margin:0 auto 32px;overflow:hidden;background:#172b3a;"><img src="{imgs[0]["url"]}" alt="پاکستان کے اسکول میں تدریسی ماحول" style="display:block;width:100%;height:100%;object-fit:cover;"><div style="position:absolute;inset:0;background:linear-gradient(0deg,rgba(0,0,0,.86),rgba(0,0,0,.02) 78%);"></div><div style="position:absolute;right:5%;left:5%;bottom:7%;color:#fff;font-weight:700;font-size:clamp(30px,5vw,56px);line-height:1.8;text-shadow:0 2px 5px rgba(0,0,0,.55);">والدین کی جیبیں خالی…<br>مگر بچوں کے ہاتھ میں ہنر کہاں ہے؟</div></div>'
            # Body must open with a paragraph: the thumbnail goes right after the first one.
            _p = re.search(r"</p\s*>", body, flags=re.I)
            body = body[:_p.end()] + thumb + body[_p.end():] if _p else body
        if lang == "ur":
            # The Blogger theme handles Urdu font and RTL; no font classes or inline font styles.
            pass
        else:
            layout_css = f'<style>.edu-article{{box-sizing:border-box;display:block;width:100%;max-width:960px;margin:0 auto;padding:0 22px 42px;color:#20252b;font-size:18px;line-height:1.85;text-align:left;overflow-wrap:break-word}}.edu-article *{{box-sizing:border-box;max-width:100%}}.edu-article h1,.edu-article h2,.edu-article h3{{font-weight:700}}.edu-article h1{{font-size:34px;line-height:1.7;color:#172b3a;margin:28px 0 20px}}.edu-article h2{{font-size:27px;line-height:1.7;color:#163d4b;margin:38px 0 14px;padding-bottom:9px;border-bottom:2px solid #c58b37}}.edu-article p{{margin:0 0 22px}}.edu-article img{{display:block;width:100%;max-width:100%;height:auto;object-fit:cover}}.edu-article figure{{display:block;width:100%;margin:34px 0 40px;padding:0}}.edu-article figcaption{{font:12px/1.5 Arial,sans-serif;color:#66717a;text-align:left;direction:ltr}}@media(max-width:600px){{.edu-article{{padding:0 12px 30px;font-size:18px;line-height:2.0}}.edu-article h1{{font-size:28px}}.edu-article h2{{font-size:23px}}}}</style>'
            body = layout_css + f'<div class="edu-article" dir="ltr">' + body + '</div>'
        OUT.mkdir(parents=True,exist_ok=True)
        page=f"<!doctype html><html lang='{lang}'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{html.escape(item['title'])}</title></head><body>{body}</body></html>"
        (OUT/f"{today}-{lang}.html").write_text(page,encoding="utf-8")
        posts[lang]={"title":item["title"],"body":body}
    (OUT/f"{today}-image-credits.json").write_text(json.dumps(imgs,ensure_ascii=False,indent=2),encoding="utf-8")
    print("Bilingual previews saved; images:",len(imgs))
    if args.dry_run: print("DRY RUN: nothing sent to Blogger."); return
    if not args.publish: raise SystemExit("Publishing requires --publish.")
    service=agent.blogger_service(); made=[]
    try:
        for lang,label in (("en","English"),("ur","Urdu")):
            p=service.posts().insert(blogId=agent.BLOG_ID,isDraft=False,body={"kind":"blogger#post","title":posts[lang]["title"],"content":posts[lang]["body"],"labels":["Pakistan Education","Education Reform","Skills","Pakistan",label]}).execute()
            made.append(p)
    except Exception:
        for p in made:
            try: service.posts().delete(blogId=agent.BLOG_ID,postId=p["id"]).execute()
            except Exception: pass
        raise
    st["published"].append({"date":today,"topic":topic,"en_url":made[0].get("url"),"ur_url":made[1].get("url"),"en_id":made[0].get("id"),"ur_id":made[1].get("id")})
    st["published"]=st["published"][-200:]; st["next_topic"]=(idx+1)%len(TOPICS); state_save(st)
    print("PUBLISHED EN:",made[0].get("url")); print("PUBLISHED UR:",made[1].get("url"))
if __name__=="__main__": main()
