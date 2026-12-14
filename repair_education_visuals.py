#!/usr/bin/env python3
"""Repair the live Urdu typography and force a visible editorial cover plus five photos."""
# REPAIR-EDUCATION-VISUALS: trigger live Blogger repair.
import json,re,html,requests
from pathlib import Path
import agent
import education_agent as ed

STATE=Path("education_state.json")
HEADERS={"User-Agent":"PakistanEducationEditorial/3.1"}
def licensed_images():
    found=[]; seen=set()
    queries=[
      "Pakistan school classroom students",
      "Pakistan school girls classroom education",
      "Pakistan students computer laboratory school",
      "Pakistan technical vocational training students",
      "Pakistan school teacher teaching classroom"
    ]
    for q in queries:
      params={"action":"query","format":"json","generator":"search","gsrsearch":q,"gsrnamespace":6,"gsrlimit":30,
              "prop":"imageinfo","iiprop":"url|mime|size|extmetadata","iiurlwidth":1600}
      data=requests.get(ed.API,params=params,headers=HEADERS,timeout=30).json()
      for page in data.get("query",{}).get("pages",{}).values():
        ii=(page.get("imageinfo") or [{}])[0]; meta=ii.get("extmetadata",{})
        if ii.get("mime") not in ("image/jpeg","image/png","image/webp") or int(ii.get("width",0) or 0)<1000: continue
        lic=re.sub("<[^>]+>","",meta.get("LicenseShortName",{}).get("value",""))
        if not re.search(r"(CC BY|CC0|Public domain)",lic,re.I): continue
        url=ii.get("thumburl") or ii.get("url")
        if not url or url in seen: continue
        try:
          z=requests.get(url,headers=HEADERS,stream=True,timeout=20)
          ok=z.ok and z.headers.get("Content-Type","").lower().startswith("image/")
          z.close()
          if not ok: continue
        except Exception: continue
        title=page.get("title","").replace("File:","")
        artist=html.unescape(re.sub("<[^>]+>","",meta.get("Artist",{}).get("value","Wikimedia Commons contributor")))
        pageurl="https://commons.wikimedia.org/wiki/"+requests.utils.quote(page.get("title","").replace(" ","_"))
        found.append({"url":url,"title":title,"artist":artist,"license":lic,"page":pageurl})
        seen.add(url)
        if len(found)==5:return found
    if len(found)<4:raise RuntimeError("Could not verify at least four suitable licensed images; no post changed.")
    return found

def main():
  state=json.loads(STATE.read_text(encoding="utf-8"))
  item=next((p for p in state.get("published",[]) if p.get("ur_id") and p.get("en_id")),None)
  if not item:raise RuntimeError("No live bilingual post IDs in education_state.json")
  imgs=licensed_images()
  svc=agent.blogger_service()
  for lang,key in (("ur","ur_id"),("en","en_id")):
    post=svc.posts().get(blogId=agent.BLOG_ID,postId=item[key]).execute()
    content=post.get("content","")
    # Remove previously inserted repair cover, preserving the rest of the article.
    content=re.sub(r'<div class="edu-feature-cover".*?</div>\s*<!--EDU-COVER-END-->',"",content,flags=re.S)
    existing=re.findall(r'<img\b[^>]*src=["\']([^"\']+)["\']',content,re.I)
    chosen=[]
    for im in imgs:
      if im["url"] not in existing:chosen.append(im)
    cover=imgs[0]
    if lang=="ur":
      family="jameel-noori-nastaleeq"
      headline="سکول جا رہے ہیں، سیکھ کیا رہے ہیں؟"
      strap="AI کے دور میں بنیادی علم اور ہنر کے بغیر مستقبل کیسے بنے گا؟"
      alt="پاکستان میں اسکول اور تعلیم کی نمائندہ تصویر"
      cover_html=f'''<div class="edu-feature-cover" dir="rtl" style="position:relative;display:block;width:100%;aspect-ratio:16/9;min-height:280px;max-height:620px;overflow:hidden;margin:0 auto 34px;background:#111;">
<img src="{html.escape(cover["url"],quote=True)}" alt="{html.escape(alt,quote=True)}" style="display:block;width:100%;height:100%;object-fit:cover;filter:brightness(.62) saturate(1.12);">
<div style="position:absolute;inset:0;background:linear-gradient(90deg,rgba(115,0,0,.18),rgba(0,0,0,.22)),linear-gradient(0deg,rgba(0,0,0,.92),transparent 85%);"></div>
<div style="position:absolute;right:5%;left:5%;bottom:7%;z-index:3;color:#fff;text-align:right;font-family:'jameel-noori-nastaleeq'!important;font-size:clamp(32px,5.8vw,66px);font-weight:700;line-height:1.9;text-shadow:0 3px 8px #000;">{headline}<span style="display:block;color:#ffe23d;font-size:.48em;line-height:2.1;">{strap}</span></div>
</div><!--EDU-COVER-END-->'''
      font_css=f'''<style>
@font-face{{font-family:'jameel-noori-nastaleeq';src:url('https://cdn.jsdelivr.net/gh/tariq-abdullah/urdu-web-font-CDN/JameelNooriNastaleeq.woff') format('woff');font-style:normal;font-weight:400 700;font-display:swap;}}
.edu-urdu-body,.edu-urdu-body *{{font-family:'jameel-noori-nastaleeq'!important;}}
.edu-urdu-body{{font-size:22px!important;line-height:2.2!important;}}
.edu-urdu-body h1,.edu-urdu-body h2,.edu-urdu-body h3{{font-family:'jameel-noori-nastaleeq'!important;font-weight:700!important;line-height:2!important;}}
</style>'''
      # Put the article's own headline inside the content, where the custom font can be applied.
      heading=f'<h1 style="font-family:jameel-noori-nastaleeq!important;font-size:38px!important;line-height:2!important;font-weight:700!important;text-align:right;margin:24px 0;">{headline}</h1>'
      # Put cover and explicit H1 before article text; title field itself is controlled by Blogger theme.
      content=font_css+cover_html+f'<div class="edu-urdu-body" dir="rtl" style="font-family:jameel-noori-nastaleeq!important;font-size:22px;line-height:2.2;">'+heading+content+"</div>"
    else:
      cover_html=f'''<div class="edu-feature-cover" style="position:relative;width:100%;aspect-ratio:16/9;min-height:250px;max-height:620px;overflow:hidden;margin:0 auto 32px;background:#111;"><img src="{html.escape(cover["url"],quote=True)}" alt="School and education in Pakistan" style="display:block;width:100%;height:100%;object-fit:cover;filter:brightness(.62);"><div style="position:absolute;inset:0;background:linear-gradient(0deg,rgba(0,0,0,.9),transparent 80%);"></div><div style="position:absolute;left:5%;right:5%;bottom:8%;color:#fff;font:bold clamp(28px,5vw,56px)/1.2 Georgia,serif;text-shadow:0 3px 8px #000;">Pakistan is sending children to school. Is it preparing them for an AI-shaped world?</div></div><!--EDU-COVER-END-->'''
      content=cover_html+content
    # Add selected images with factual attribution. This guarantees four-to-six visible images even if generated HTML omitted them.
    figures=[]
    for im in chosen:
      alt=("پاکستان میں تعلیم اور تدریس کی نمائندہ تصویر" if lang=="ur" else "Education and learning in Pakistan")
      caption=f'{html.escape(im["title"])} — {html.escape(im["artist"])}. {html.escape(im["license"])}. <a href="{html.escape(im["page"],quote=True)}" target="_blank" rel="noopener">Image source and licence</a>.'
      figures.append(f'<figure style="margin:30px 0;"><img src="{html.escape(im["url"],quote=True)}" alt="{alt}" style="display:block;width:100%;height:auto;object-fit:cover;"><figcaption style="font:12px/1.5 Arial,sans-serif;direction:ltr;text-align:left;color:#626b73;">{caption}</figcaption></figure>')
    # Keep 5 photos total in body, including the full-width cover.
    current_count=len(re.findall(r'<img\b',content,re.I))
    for figure in figures:
      if current_count>=5:break
      content+=figure;current_count+=1
    if current_count<5:raise RuntimeError(f"{lang} post has only {current_count} embedded images; refusing update.")
    svc.posts().patch(blogId=agent.BLOG_ID,postId=item[key],body={"content":content}).execute()
    print(f"Updated {lang} post; confirmed embedded image tags={current_count}; URL={post.get('url')}")
  print("Cover and five-image treatment inserted in both live articles.")
if __name__=="__main__":main()
