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
def prompt(topic,recent=None):
    import editorial
    src="\n".join("- "+n+": "+u for n,u in SOURCES)
    facts=FACTS if topic==TOPICS[0] else "Use only verifiable claims supported by the source links. Do not invent statistics or treat old data as current."
    return f"""You are the senior investigative editor of a Pakistan-focused education publication.
Create a substantial bilingual feature for Pakistan Education Reality & Skills Reform.
TOPIC: {topic}
DATE: {datetime.date.today().isoformat()}
EVIDENCE: {facts}
SOURCES (link relevant sources naturally in a Sources section in BOTH versions):
{src}
RECENT HEADLINES (the new English and Urdu headlines must be clearly different from all of these):
{editorial.recent_block(recent or [])}
EDITORIAL RULES:
Pakistan only. Be hard-hitting, emotionally compelling and fair. Critique systems, incentives, curriculum, teaching practices, assessment and accountability; never shame children, teachers as a class or poor families. Explain the difference between enrolment, attendance, grade progression, exam marks and actual learning. Give parents useful questions and propose measurable reforms. Never invent interviews, quotations, named schools, scenes, incidents, fees or personal stories. Do not claim to have visited a school.
For the first article, title framing must be "اسکول جا رہے ہیں، سیکھ کیا رہے ہیں؟"; thumbnail hook: "والدین کی جیبیں خالی… مگر بچوں کے ہاتھ میں ہنر کہاں ہے؟"
Be precise about ASER sample, year, denominators and Class 2-level assessment tools. Never imply every child or school has the same result.
HEADLINES: English headline 40-62 characters, specific and gripping, with a concrete hook (a number, a sharp question or a stark contrast); never start with Understanding, Why, How, What, The role of, A guide. Urdu headline: powerful, natural Urdu, not a literal translation. Write fluent, polished, magazine-quality prose: strong opening, concrete sentences, varied rhythm, no filler or repetition. Do NOT embed any images; illustrations are added separately.
For each language also give "thumb_headline": 3-7 punchy words for the thumbnail (Urdu one in Urdu script). "images": exactly 4 illustration briefs shared by both versions: prompt = vivid English scene for an AI image generator (symbolic or documentary-style concept art about Pakistan education: classrooms, books, rooftops, empty chairs, pencils, school bags, silhouettes seen from behind; NO text, NO letters, NO close-up faces); caption_en and caption_ur = short plain captions.
English article 1,100–1,400 words; Urdu article 1,100–1,400 words. Both must stand alone and sound naturally written, not line-by-line translations. Each needs a strong opening, 5–7 substantive sections, practical conclusion and linked Sources section.
No fabricated facts, quotations, sources or statistics. Return JSON only:
{{"en":{{"title":"","description":"","thumb_headline":"","html":""}},"ur":{{"title":"","description":"","thumb_headline":"","html":""}},"images":[{{"prompt":"","caption_en":"","caption_ur":""}}]}}
HTML tags allowed: h2,h3,p,ul,ol,li,strong,em,a,blockquote. No h1. Start directly with a <p>; never repeat the article title in the body; no heading before the first paragraph. No CSS, scripts, classes, inline styles, font declarations or markdown. The Blogger theme handles Urdu font and RTL."""
def _clean(body,title):
    """Strip H1/title duplicates/classes/styles and force the body to open with a paragraph."""
    body = re.sub(r"<h1\b[^>]*>.*?</h1\s*>", "", body, flags=re.I|re.S)
    title_key = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", title))).strip().casefold()
    def remove_title_heading(match):
        heading_key = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", match.group(2)))).strip().casefold()
        return "" if heading_key == title_key else match.group(0)
    body = re.sub(r"<(h2|h3)\b[^>]*>(.*?)</\1\s*>", remove_title_heading, body, flags=re.I|re.S)
    body = re.sub(r"<p\b[^>]*>(.*?)</p\s*>", lambda m: "" if re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(1)))).strip().casefold() == title_key else m.group(0), body, flags=re.I|re.S)
    body = re.sub(r"""\s(?:class|style)\s*=\s*(['"]).*?\1""", "", body, flags=re.I|re.S)
    body = re.sub(r"<figure\b.*?</figure\s*>|<img\b[^>]*>", "", body, flags=re.I|re.S)
    body = agent.split_breaks(body).strip()
    while re.match(r"^<h[23]\b[^>]*>.*?</h[23]\s*>", body, flags=re.I|re.S):
        body = re.sub(r"^<h[23]\b[^>]*>.*?</h[23]\s*>", "", body, count=1, flags=re.I|re.S).lstrip()
    first_p = re.search(r"<p\b[^>]*>.*?</p\s*>", body, flags=re.I|re.S)
    if first_p and not re.match(r"^<p\b", body, flags=re.I):
        body = body[first_p.start():]
    return body

def main():
    import editorial, visuals, hashlib
    ap=argparse.ArgumentParser()
    ap.add_argument("--dry-run",action="store_true"); ap.add_argument("--publish",action="store_true"); ap.add_argument("--force",action="store_true")
    args=ap.parse_args(); st=state_load(); today=datetime.date.today().isoformat()
    if st["published"] and not args.force:
        try: gap=(datetime.date.fromisoformat(today)-datetime.date.fromisoformat(st["published"][-1].get("date",""))).days
        except ValueError: gap=99
        if gap<3: print("Last Pakistan education article was under 3 days ago; publishing every 3rd day, nothing to do."); return
    idx=0 if not st["published"] else int(st.get("next_topic",1))%len(TOPICS)
    topic=TOPICS[idx]; print("Writing:",topic)
    recent={"en":[x.get("en_title","") for x in st["published"][-25:]],"ur":[x.get("ur_title","") for x in st["published"][-25:]]}
    def _thin(d):
        for l in ("en","ur"):
            it=d.get(l,{}) or {}; b=agent.split_breaks(re.sub(r"<h1\b[^>]*>.*?</h1\s*>","",it.get("html",""),flags=re.I|re.S))
            if not it.get("title") or len(b)<4500 or len(re.findall(r"<p\b",b,re.I))<MIN_PARAGRAPHS: return True
        return False
    for attempt in range(1,4):
        data=agent.gemini_json(prompt(topic,recent["en"]+recent["ur"]),12000)
        if not _thin(data): break
        print(f"  attempt {attempt}: article too thin, "+("retrying" if attempt<3 else "giving up"))
    posts={}
    for lang in ("en","ur"):
        item=data.get(lang,{})
        title=(item.get("title") or "").strip()
        if not title or len(item.get("html",""))<4500: raise RuntimeError(f"{lang} article incomplete; nothing published.")
        body=_clean(item["html"],title)
        print(f"  [{lang}] first-draft headline problems:",editorial.title_problems(title,recent[lang],lang) or "none")
        title,body,edited=editorial.polish(title,body,lang,recent[lang],
            rules="Keep every statistic exactly as given, keep the fair, non-shaming tone, do not add facts, interviews or quotations.")
        body=_clean(body,title)
        print(f"  [{lang}] final headline: {title}  (edited={edited})")
        if re.search(r"<h1\b", body, re.I) or not re.match(r"^<p\b", body, re.I):
            raise RuntimeError(f"{lang} article must have zero H1 elements and begin with a paragraph; nothing published.")
        n_par = len(re.findall(r"<p\b", body, re.I))
        if n_par < MIN_PARAGRAPHS:
            raise RuntimeError(f"{lang} article has too few paragraphs ({n_par}); nothing published.")
        if re.search(r"font-family|urdu-jameel|jameel-noori|JameelNoori", body, re.I):
            raise RuntimeError(f"{lang} article contains a forbidden font override; nothing published.")
        posts[lang]={"title":title,"body":body,"description":item.get("description",""),"thumb":(item.get("thumb_headline") or "").strip()}

    # ---- AI illustrations + bombastic thumbnails (new posts only); URLs filled in after hosting
    briefs=[b for b in (data.get("images") or []) if isinstance(b,dict) and (b.get("prompt") or "").strip()][:4]
    spare=["a lone school bag and an empty wooden desk in a golden-lit Pakistani classroom, symbolic concept art",
           "a tall stack of exam papers beside a small glowing book, concept art about memorisation versus understanding",
           "students seen from behind walking toward a bright doorway with a sunrise, hopeful concept art",
           "a rooftop classroom in a Pakistani city at sunset with chalkboards and silhouettes, concept art"]
    while len(briefs)<4: briefs.append({"prompt":spare[len(briefs)],"caption_en":"Concept illustration","caption_ur":"تصوراتی خاکہ"})
    seed=int(hashlib.sha1(posts["en"]["title"].encode()).hexdigest()[:6],16)
    ims=[]
    for i,b in enumerate(briefs):
        print(f"  generating image {i+1}/4 ..."); ims.append(visuals.ai_image(b["prompt"].strip(),seed+i*17,"edu"))
    bg=ims[0][0]
    en_head=posts["en"]["thumb"] or posts["en"]["title"]
    ur_head=posts["ur"]["thumb"] or posts["ur"]["title"]
    if idx==0: ur_head="والدین کی جیبیں خالی… مگر بچوں کے ہاتھ میں ہنر کہاں ہے؟"
    thumbs={"en":visuals.make_thumbnail(bg,en_head,"en","Pakistan Education","Pakistan Education Reality","edu")}
    if visuals.can_render_urdu(): thumbs["ur"]=visuals.make_thumbnail(bg,ur_head,"ur","Pakistan Education","Pakistan Education Reality","edu")
    else: thumbs["ur"]=thumbs["en"]
    named=[("thumb-en",thumbs["en"]),("thumb-ur",thumbs["ur"])]+[(f"fig{i}",ims[i][0]) for i in (1,2,3)]
    paths=visuals.save_images([(posts["en"]["title"][:24]+"-"+n,im) for n,im in named],datetime.date.fromisoformat(today))
    OUT.mkdir(parents=True,exist_ok=True)
    urls=[visuals.data_uri(p) for p in paths] if args.dry_run else visuals.publish_images(paths)
    for lang in ("en","ur"):
        p=posts[lang]; body=p["body"]; plain=(lang=="ur")
        thumb_url=urls[0] if lang=="en" else urls[1]
        figs=[visuals.figure_html(urls[2+k],briefs[k+1]["prompt"][:120],("تصوراتی خاکہ: " if plain else "AI-generated illustration: ")+(briefs[k+1].get("caption_ur" if plain else "caption_en") or "").strip().rstrip(".۔")+("۔" if plain else "."),plain=plain) for k in range(3)]
        body=visuals.distribute_figures(body,figs)
        thumb_alt=p["title"]
        thumb=f'<figure{"" if plain else " class=\"ai-figure\""}><img src="{thumb_url}" alt="{html.escape(thumb_alt,quote=True)}"{" style=\"max-width:100%;height:auto;display:block;margin:0 auto\"" if plain else ""}></figure>'
        _p=re.search(r"</p\s*>",body,flags=re.I)
        body=body[:_p.end()]+thumb+body[_p.end():]
        if len(re.findall(r"<img\b",body,re.I))<4: raise RuntimeError(f"{lang} article has fewer than four images.")
        if not plain:
            layout_css = f'<style>.edu-article{{box-sizing:border-box;display:block;width:100%;max-width:960px;margin:0 auto;padding:0 22px 42px;color:#20252b;font-size:18px;line-height:1.85;text-align:left;overflow-wrap:break-word}}.edu-article *{{box-sizing:border-box;max-width:100%}}.edu-article h1,.edu-article h2,.edu-article h3{{font-weight:700}}.edu-article h1{{font-size:34px;line-height:1.7;color:#172b3a;margin:28px 0 20px}}.edu-article h2{{font-size:27px;line-height:1.7;color:#163d4b;margin:38px 0 14px;padding-bottom:9px;border-bottom:2px solid #c58b37}}.edu-article p{{margin:0 0 22px}}.edu-article img{{display:block;width:100%;max-width:100%;height:auto;object-fit:cover}}.edu-article figure{{display:block;width:100%;margin:34px 0 40px;padding:0}}.edu-article figcaption{{font:12px/1.5 Arial,sans-serif;color:#66717a;text-align:left;direction:ltr}}@media(max-width:600px){{.edu-article{{padding:0 12px 30px;font-size:18px;line-height:2.0}}.edu-article h1{{font-size:28px}}.edu-article h2{{font-size:23px}}}}</style>'
            body = layout_css + f'<div class="edu-article" dir="ltr">' + body + '</div>'
        p["body"]=body
        page=f"<!doctype html><html lang='{lang}'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{html.escape(p['title'])}</title></head><body>{body}</body></html>"
        (OUT/f"{today}-{lang}.html").write_text(page,encoding="utf-8")
    (OUT/f"{today}-image-credits.json").write_text(json.dumps([{"prompt":b["prompt"],"source":ims[i][1]} for i,b in enumerate(briefs)],ensure_ascii=False,indent=2),encoding="utf-8")
    print("Bilingual previews saved; images per post: 4 (AI sources: "+", ".join(x[1] for x in ims)+")")
    if args.dry_run: print("DRY RUN: nothing sent to Blogger."); return
    if not args.publish: raise SystemExit("Publishing requires --publish.")
    service=agent.blogger_service(); made=[]
    try:
        for lang,label in (("en","English"),("ur","Urdu")):
            pst=service.posts().insert(blogId=agent.BLOG_ID,isDraft=False,body={"kind":"blogger#post","title":posts[lang]["title"],"content":posts[lang]["body"],"labels":["Pakistan Education","Education Reform","Skills","Pakistan",label]}).execute()
            made.append(pst)
    except Exception:
        for pst in made:
            try: service.posts().delete(blogId=agent.BLOG_ID,postId=pst["id"]).execute()
            except Exception: pass
        raise
    st["published"].append({"date":today,"topic":topic,"en_title":posts["en"]["title"],"ur_title":posts["ur"]["title"],"en_url":made[0].get("url"),"ur_url":made[1].get("url"),"en_id":made[0].get("id"),"ur_id":made[1].get("id")})
    st["published"]=st["published"][-200:]; st["next_topic"]=(idx+1)%len(TOPICS); state_save(st)
    print("PUBLISHED EN:",made[0].get("url")); print("PUBLISHED UR:",made[1].get("url"))
if __name__=="__main__": main()
