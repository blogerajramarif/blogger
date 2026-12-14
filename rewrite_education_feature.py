#!/usr/bin/env python3
"""Rewrite the live bilingual Pakistan education feature with a stronger AI-era editorial."""
import json, re, html, datetime, requests
from pathlib import Path
import agent
import education_agent as ed

STATE = Path("education_state.json")
HEADERS = {"User-Agent":"PakistanEducationEditorial/3.0 (Blogger editorial publisher)"}
QUERIES = [
    "Pakistan school children classroom learning",
    "Pakistan girls students classroom school",
    "Pakistan computer training students vocational skills",
    "Pakistan technical vocational education students workshop",
    "Pakistan school teacher classroom students"
]
def editorial_images():
    found, seen = [], set()
    for query in QUERIES:
        params={"action":"query","format":"json","generator":"search","gsrsearch":query,
                "gsrnamespace":6,"gsrlimit":20,"prop":"imageinfo",
                "iiprop":"url|mime|size|extmetadata","iiurlwidth":1400}
        data=requests.get(ed.API,params=params,headers=HEADERS,timeout=30).json()
        for page in data.get("query",{}).get("pages",{}).values():
            ii=(page.get("imageinfo") or [{}])[0]
            title=page.get("title","").replace("File:","")
            if ii.get("mime") not in ("image/jpeg","image/png","image/webp") or int(ii.get("width",0) or 0)<900:
                continue
            meta=ii.get("extmetadata",{})
            lic=re.sub("<[^>]+>","",meta.get("LicenseShortName",{}).get("value",""))
            if not re.search(r"(CC BY|CC0|Public domain)",lic,re.I):
                continue
            url=ii.get("thumburl") or ii.get("url")
            if not url or url in seen: continue
            try:
                response=requests.get(url,headers=HEADERS,stream=True,timeout=20)
                ok=response.ok and response.headers.get("Content-Type","").lower().startswith("image/")
                response.close()
                if not ok: continue
            except Exception: continue
            artist=html.unescape(re.sub("<[^>]+>","",meta.get("Artist",{}).get("value","Wikimedia Commons contributor")))
            pageurl="https://commons.wikimedia.org/wiki/"+requests.utils.quote(page.get("title","").replace(" ","_"))
            found.append({"url":url,"title":title,"artist":artist,"license":lic,"page":pageurl})
            seen.add(url)
            if len(found)>=5: return found
    if len(found)<4: raise RuntimeError(f"Only {len(found)} relevant licensed editorial images verified: {len(found)}")
    return found

def make_prompt(images):
    src="\n".join("- "+n+": "+u for n,u in ed.SOURCES)
    img="\n".join(f"- {x['title']} | {x['page']} | {x['license']} | {x['artist']} | {x['url']}" for x in images)
    return f"""You are an uncompromising senior editorial writer producing a major Pakistan-focused investigation-style opinion feature. Rewrite the existing first feature as a genuinely original, powerful, deeply argued bilingual editorial, not a school brochure and not a generic list of education problems.

CORE THESIS:
Pakistan is preparing many children for an examination system while the world of work is being reorganised by artificial intelligence. AI is increasingly able to perform or accelerate routine cognitive tasks—drafting, translation, transcription, basic design, data processing, customer support and routine coding. Do NOT claim that millions of Pakistani jobs have already disappeared, invent job-loss totals, or imply every occupation will vanish. Explain the real danger: entry-level tasks are exposed, employers can demand more output from fewer people, and workers without literacy, numeracy, judgement, communication, adaptability and practical skill face a weaker bargaining position. The point is not panic about robots; it is the danger of sending young people into this transition without the foundations to learn, question, adapt and use tools intelligently.

THE CENTRAL QUESTION:
“سکول جا رہے ہیں، سیکھ کیا رہے ہیں؟”
Urdu editorial headline must be exactly: “سکول جا رہے ہیں، سیکھ کیا رہے ہیں؟”
Suggested Urdu deck: “AI کام کی دنیا بدل رہی ہے؛ کیا پاکستان کے بچوں کو بنیادی علم، سوچ اور ہنر مل رہا ہے؟”
Suggested English title: “Pakistan Is Sending Children to School. Is It Preparing Them for an AI-Shaped World?”

EVIDENCE AND HONESTY:
Sources:
{src}
ASER 2025 evidence: Class 5 results: 52.3% read a Class 2-level Urdu/Sindhi story, 56.3% read Class 2-level English sentences, 49.6% perform two-digit division. Class 3 results: 12.4%, 13.8%, 9.1% respectively. Survey scope: 138 districts, 117,058 households, 183,876 children aged 3–16; 125,682 aged 5–16 assessed in language and arithmetic. Explain these are ASER survey results and the tasks are Class 2-level competencies; do not pretend they represent every child or every school. No invented figures, fake quotations, invented scenes, invented people, fabricated school visits, or unsupported claims. No “millions have lost jobs” assertion. You may make clearly labelled analysis and reasoned arguments without attaching fake statistics. Distinguish observed evidence from editorial interpretation.

ARTICLE STRUCTURE:
- Start with a gripping, specific argument about a child leaving school with a certificate but without the ability to read confidently, calculate, explain, solve a problem or learn independently. Do not invent an individual child or scene.
- Explain what AI changes about the value of routine tasks and why basic education is now economic infrastructure, not just an examination requirement.
- Explain the dangerous combination: weak foundational learning + rote assessment + no practical skills + rapid workplace change.
- Challenge the false comfort of enrolment, attendance, grades, certificates and tuition as proxies for learning.
- Explain what meaningful education must now include: reading comprehension, numeracy, writing, critical thinking, communication, digital and AI literacy, verification, practical problem-solving, collaboration, vocational pathways and the ability to keep learning.
- Give a concrete reform agenda: early-grade learning checks, remedial teaching, teacher support, less rote-heavy assessment, practical projects, school-level transparency, career guidance, vocational pathways, responsible AI access and public reporting of actual learning.
- End with a sharp challenge to policymakers and parents: the question is not whether children attend school, but whether they can do something useful, understand the world, and adapt when the world changes.
- No generic “education is the backbone of society” clichés. No padded repetition. No fake urgency.

BILINGUAL QUALITY:
English and Urdu must each be 1,200–1,500 words, standalone, naturally written, not literal translations. Urdu should sound like strong Pakistani editorial journalism, not translated English. Keep the exact Urdu headline. Use 6–8 substantial sections with sharp Urdu subheadings. Maintain dignity: attack systems and failed priorities, never ridicule children, parents, teachers as a class, or poor families.

IMAGES:
Use all five supplied photographs below as genuine supporting editorial images. Place them at relevant points, not in a pile at the bottom. Each image must have meaningful language-specific alt text and a caption with creator, licence and link to its Commons file page. Do not describe a photo as evidence of a claim it cannot prove. Do not use broken image links. Do not fabricate credits.
{img}

THUMBNAIL:
Create an HTML 16:9 high-impact editorial cover using the first image, with a dark overlay and large Urdu headline: “سکول جا رہے ہیں، سیکھ کیا رہے ہیں؟” and a smaller yellow strapline: “AI کے دور میں بنیادی علم اور ہنر کے بغیر مستقبل کیسے بنے گا؟” Use bold red, charcoal and yellow editorial styling, not gold borders or a generic framed box. This is an editorial illustration/cover, not documentary proof.

OUTPUT:
Return JSON only:
{{"en":{{"title":"","description":"","html":""}},"ur":{{"title":"","description":"","html":""}}}}
HTML allowed: h1,h2,h3,p,ul,ol,li,strong,em,a,figure,img,figcaption,blockquote,div,style. No markdown fences. Make article content substantial and publish-ready."""
def main():
    state=json.loads(STATE.read_text(encoding="utf-8"))
    post=next((p for p in state.get("published",[]) if p.get("en_id") and p.get("ur_id")),None)
    if not post: raise RuntimeError("No existing bilingual feature IDs found.")
    images=editorial_images()
    result=agent.gemini_json(make_prompt(images),18000)
    service=agent.blogger_service()
    for lang,key in (("en","en_id"),("ur","ur_id")):
        item=result.get(lang) or {}
        title=(item.get("title") or "").strip()
        body=(item.get("html") or "").strip()
        if not title or len(re.sub(r"<[^>]+>"," ",body))<6000:
            raise RuntimeError(f"{lang} rewrite is incomplete; refusing to replace live article.")
        if len(re.findall(r"<img\b",body,re.I))<4:
            raise RuntimeError(f"{lang} rewrite has fewer than four images; refusing to replace live article.")
        if lang=="ur":
            css="""<style>
@font-face{font-family:'Jameel Noori Nastaleeq';src:url(https://cdn.jsdelivr.net/gh/tariq-abdullah/urdu-web-font-CDN/JameelNooriNastaleeq.woff) format(woff);font-style:normal;font-weight:400 700;font-display:swap}
html body .post-title,html body .post-title *,html body h1.post-title,html body h2.post-title,html body h3.post-title,html body .entry-title,html body .entry-title *,html body h1.entry-title,html body h2.entry-title,html body h3.entry-title,html body .blog-post-title,html body .blog-post-title *,html body .post-header,html body .post-header *{font-family:'Jameel Noori Nastaleeq'!important;font-weight:700!important;line-height:2!important}
.edu-article[dir=rtl],.edu-article[dir=rtl] *{font-family:'Jameel Noori Nastaleeq'!important}
.edu-article{max-width:960px;margin:auto;padding:0 18px 40px;font-size:21px;line-height:2.15;color:#20252b}
.edu-article h1,.edu-article h2,.edu-article h3{font-family:'Jameel Noori Nastaleeq'!important;line-height:2!important}
.edu-article h1{font-size:36px;color:#182b3a}.edu-article h2{font-size:29px;color:#8e2020;border-bottom:3px solid #e4b72f;padding-bottom:8px;margin-top:38px}
.edu-article p{margin:0 0 22px}.edu-article img{display:block;width:100%;height:auto;max-width:100%;object-fit:cover}.edu-article figure{margin:30px 0 38px}.edu-article figcaption{font:12px/1.6 Arial,sans-serif;direction:ltr;text-align:left;color:#68727b}
.edu-cover{position:relative;aspect-ratio:16/9;overflow:hidden;background:#171717;margin:0 0 32px}.edu-cover img{width:100%;height:100%;object-fit:cover}.edu-cover:after{content:'';position:absolute;inset:0;background:linear-gradient(0deg,rgba(0,0,0,.9),rgba(0,0,0,.02) 80%)}.edu-cover .headline{position:absolute;z-index:2;right:5%;left:5%;bottom:7%;color:#fff;font-size:clamp(30px,5vw,58px);line-height:1.8;text-shadow:0 3px 6px #000}.edu-cover .strap{display:block;color:#ffe04b;font-size:.55em}
</style>"""
        else:
            css="""<style>.edu-article{max-width:960px;margin:auto;padding:0 18px 40px;font:18px/1.85 Georgia,serif;color:#20252b}.edu-article h1{font-size:36px;color:#182b3a}.edu-article h2{font-size:28px;color:#8e2020;border-bottom:3px solid #e4b72f;padding-bottom:8px;margin-top:38px}.edu-article p{margin:0 0 22px}.edu-article img{display:block;width:100%;height:auto;max-width:100%;object-fit:cover}.edu-article figure{margin:30px 0 38px}.edu-article figcaption{font:12px/1.6 Arial,sans-serif;color:#68727b}.edu-cover{position:relative;aspect-ratio:16/9;overflow:hidden;background:#171717;margin:0 0 32px}.edu-cover img{width:100%;height:100%;object-fit:cover}.edu-cover:after{content:'';position:absolute;inset:0;background:linear-gradient(0deg,rgba(0,0,0,.9),rgba(0,0,0,.02) 80%)}.edu-cover .headline{position:absolute;z-index:2;left:5%;right:5%;bottom:7%;color:#fff;font-size:clamp(30px,5vw,58px);line-height:1.25;text-shadow:0 3px 6px #000}</style>"""
        wrapped=css+f'<div class="edu-article" dir="{"rtl" if lang=="ur" else "ltr"}">'+body+"</div>"
        service.posts().patch(blogId=agent.BLOG_ID,postId=post[key],body={"title":title,"content":wrapped}).execute()
        print(f"Updated {lang} post: {title}")
    print("Bilingual feature rewritten in place; original URLs preserved.")
if __name__=="__main__": main()
