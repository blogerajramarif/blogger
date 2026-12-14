#!/usr/bin/env python3
"""Read-only SEO, discoverability and Search Console audit for Blogger."""
import csv,datetime as dt,json,os,re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse,urlunparse
import requests
from google.auth.transport.requests import AuthorizedSession,Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
import agent
BASE=Path(__file__).resolve().parent
OUT=BASE/"reports"/"growth"
SCOPES=["https://www.googleapis.com/auth/webmasters.readonly"]
UA={"User-Agent":"BloggerGrowthAudit/1.0 (read-only)"}
STOP=set("the and for with from that this have has had will was were are not but its into over after about what when who how why new says said say amid more than their they them his her out one two all can could would".split())
def norm_url(value):
 p=urlparse(value or ""); return urlunparse((p.scheme.lower(),p.netloc.lower().removeprefix("www."),p.path.rstrip("/"),"","",""))
def tokens(value):
 return {w for w in re.findall(r"[a-z0-9]{3,}",(value or "").lower()) if w not in STOP}
class PageParser(HTMLParser):
 def __init__(self):
  super().__init__(convert_charrefs=True); self.title=[]; self.title_open=False; self.meta={}; self.canonical=""; self.robots=""; self.h2=0; self.h3=0; self.images=[]; self.links=[]; self.schema=[]; self.text=[]; self.jsonld=False; self.jsonparts=[]
 def handle_starttag(self,tag,attrs):
  a=dict(attrs); tag=tag.lower()
  if tag=="title": self.title_open=True
  elif tag=="meta":
   k=(a.get("name") or a.get("property") or "").lower()
   if k and a.get("content"): self.meta[k]=a["content"].strip()
   if k=="robots": self.robots=a.get("content","")
  elif tag=="link" and "canonical" in (a.get("rel") or "").lower().split(): self.canonical=a.get("href","")
  elif tag=="h2": self.h2+=1
  elif tag=="h3": self.h3+=1
  elif tag=="img": self.images.append((a.get("alt") or "").strip())
  elif tag=="a" and a.get("href"): self.links.append(a["href"])
  elif tag=="script" and "ld+json" in (a.get("type") or "").lower(): self.jsonld=True; self.jsonparts=[]
 def handle_endtag(self,tag):
  if tag.lower()=="title": self.title_open=False
  elif tag.lower()=="script" and self.jsonld:
   try:
    data=json.loads("".join(self.jsonparts)); nodes=data if isinstance(data,list) else [data]
    for node in nodes:
     if isinstance(node,dict):
      t=node.get("@type",""); self.schema.extend(t if isinstance(t,list) else ([t] if t else []))
      graph=node.get("@graph",[])
      for child in graph if isinstance(graph,list) else []:
       if isinstance(child,dict) and child.get("@type"):
        t=child["@type"]; self.schema.extend(t if isinstance(t,list) else [t])
   except (ValueError,TypeError): pass
   self.jsonld=False
 def handle_data(self,data):
  if self.title_open: self.title.append(data)
  if self.jsonld: self.jsonparts.append(data)
  s=re.sub(r"\s+"," ",data).strip()
  if s: self.text.append(s)
def inspect_page(url):
 r=requests.get(url,headers=UA,timeout=25,allow_redirects=True); r.raise_for_status(); p=PageParser(); p.feed(r.text[:2000000])
 desc=p.meta.get("description") or p.meta.get("og:description") or p.meta.get("twitter:description","")
 final=r.url; host=urlparse(final).netloc.lower().removeprefix("www."); internal=[]; external=[]
 for href in p.links:
  if href.startswith(("mailto:","tel:","javascript:","#")): continue
  absolute=requests.compat.urljoin(final,href); h=urlparse(absolute).netloc.lower().removeprefix("www.")
  if h==host and h: internal.append(absolute)
  elif h: external.append(absolute)
 return {"http_status":r.status_code,"final_url":final,"title_tag":"".join(p.title).strip() or p.meta.get("og:title",""),"description":desc,
 "canonical":requests.compat.urljoin(final,p.canonical) if p.canonical else "","robots":p.robots,"h2_count":p.h2,"h3_count":p.h3,
 "image_count":len(p.images),"images_missing_alt":sum(not x for x in p.images),"internal_link_count":len(internal),
 "external_link_count":len(external),"schema_types":sorted(set(p.schema)),"word_count":len(" ".join(p.text).split()),
 "internal_links":internal[:100]}
def live_posts():
 svc=agent.blogger_service(); out=[]; token=None
 while True:
  page=svc.posts().list(blogId=agent.BLOG_ID,status=["LIVE"],maxResults=100,fetchBodies=False,pageToken=token).execute()
  out.extend(page.get("items",[])); token=page.get("nextPageToken")
  if not token: return out
def blog_url(): return agent.blogger_service().blogs().get(blogId=agent.BLOG_ID).execute().get("url","")
def gsc_credentials():
 raw=os.getenv("GSC_TOKEN_JSON","").strip()
 if not raw: return None
 c=Credentials.from_authorized_user_info(json.loads(raw),scopes=SCOPES)
 if c.expired and c.refresh_token: c.refresh(Request())
 if not c.valid: raise RuntimeError("GSC_TOKEN_JSON is invalid or expired; re-authorise it.")
 return c
def findings(post,page):
 out=[]; title=page.get("title_tag") or post.get("title",""); desc=page.get("description","")
 if not title: out.append("Missing rendered title")
 elif not 30<=len(title)<=65: out.append(f"Title length {len(title)}; aim for 30–65 characters")
 if not desc: out.append("No rendered meta description detected")
 elif not 70<=len(desc)<=160: out.append(f"Meta description length {len(desc)}; aim for 70–160 characters")
 if not page.get("canonical"): out.append("No canonical link detected")
 if "noindex" in page.get("robots","").lower(): out.append("Page has a noindex directive")
 if page.get("h2_count",0)<2: out.append("Fewer than two H2 sections")
 if page.get("word_count",0)<350: out.append("Rendered text is under 350 words")
 if page.get("images_missing_alt",0): out.append(f"{page['images_missing_alt']} image(s) missing alt text")
 if not page.get("schema_types"): out.append("No JSON-LD structured data detected")
 return out
def link_suggestions(posts,limit=3):
 result=[]; records=[(p,tokens(p.get("title",""))) for p in posts]
 for source,st in records:
  ranked=[]
  for target,tt in records:
   if source.get("id")==target.get("id") or not target.get("url"): continue
   n=len(st&tt)
   if n>=2: ranked.append((n,target.get("title",""),target["url"]))
  ranked.sort(key=lambda x:(-x[0],x[1]))
  for n,title,url in ranked[:limit]: result.append({"source_title":source.get("title",""),"source_url":source.get("url",""),"suggested_title":title,"suggested_url":url,"keyword_overlap":n})
 return result
def search_console(site,creds,posts):
 out={"connected":True,"site_url":site,"search_analytics":[],"sitemaps":[],"inspections":{},"warnings":[]}
 try:
  svc=build("webmasters","v3",credentials=creds,cache_discovery=False); end=dt.date.today()-dt.timedelta(days=3); start=end-dt.timedelta(days=27)
  out["search_analytics"]=svc.searchanalytics().query(siteUrl=site,body={"startDate":start.isoformat(),"endDate":end.isoformat(),"dimensions":["page"],"rowLimit":1000}).execute().get("rows",[])
  out["sitemaps"]=svc.sitemaps().list(siteUrl=site).execute().get("sitemap",[])
 except Exception as e: out["warnings"].append("Search Analytics/Sitemaps: "+str(e)[:400])
 session=AuthorizedSession(creds); endpoint="https://searchconsole.googleapis.com/v1/urlInspection/index:inspect"
 for post in posts[:10]:
  url=post.get("url","")
  if not url: continue
  try:
   r=session.post(endpoint,json={"inspectionUrl":url,"siteUrl":site,"languageCode":"en-US"},timeout=30); r.raise_for_status()
   ix=r.json().get("inspectionResult",{}).get("indexStatusResult",{})
   out["inspections"][url]={"verdict":ix.get("verdict","UNKNOWN"),"coverage_state":ix.get("coverageState",""),"indexing_state":ix.get("indexingState",""),"last_crawl_time":ix.get("lastCrawlTime",""),"google_canonical":ix.get("googleCanonical","")}
  except Exception as e: out["inspections"][url]={"error":str(e)[:350]}
 return out
def write_reports(report):
 OUT.mkdir(parents=True,exist_ok=True); stamp=dt.date.today().isoformat()
 jp=OUT/f"{stamp}-audit.json"; mp=OUT/f"{stamp}-audit.md"; lp=OUT/f"{stamp}-internal-links.csv"; sp=OUT/f"{stamp}-social-pack.csv"
 jp.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
 lines=[f"# Blogger Growth Audit — {stamp}","",f"- Live posts reviewed: {len(report['posts'])}",f"- Search Console: {'connected' if report['search_console']['connected'] else 'not configured'}",f"- Search Analytics rows: {len(report['search_console'].get('search_analytics',[]))}","","## Priority findings",""]
 fs=[(p["title"],x) for p in report["posts"] for x in p.get("findings",[])]
 lines.extend([f"- **{t}:** {x}" for t,x in fs] or ["- No issues detected by the checks in this audit."])
 lines += ["","## Search Console",""]
 if report["search_console"]["connected"]:
  lines += [f"- Property: {report['search_console']['site_url']}",f"- Sitemaps listed: {len(report['search_console'].get('sitemaps',[]))}"]
  lines.extend(f"- Warning: {x}" for x in report["search_console"].get("warnings",[]))
 else: lines.append("- Add GSC_TOKEN_JSON and GSC_SITE_URL secrets to enable traffic, sitemap and index reporting.")
 lines += ["","## Backlinks and distribution","","- Search Console API does not expose Google's Links report; backlink counts are not fabricated.","- Social copy is prepared in a CSV; automatic posting requires approved credentials for each platform.","- Internal-link suggestions are advisory; existing posts are not modified.",""]
 mp.write_text("\n".join(lines),encoding="utf-8")
 with lp.open("w",newline="",encoding="utf-8") as f:
  w=csv.DictWriter(f,fieldnames=["source_title","source_url","suggested_title","suggested_url","keyword_overlap"]); w.writeheader(); w.writerows(report["internal_link_suggestions"])
 with sp.open("w",newline="",encoding="utf-8") as f:
  w=csv.writer(f); w.writerow(["platform","title","url","suggested_copy"])
  for p in report["posts"]:
   t,u=p["title"],p["url"]; w.writerow(["LinkedIn",t,u,f"{t}. Read the full article: {u}"]); w.writerow(["Facebook",t,u,f"{t}\n\nRead more: {u}"]); w.writerow(["X",t,u,f"{t} — {u}"])
 return [jp,mp,lp,sp]
def run():
 posts=live_posts(); site=os.getenv("GSC_SITE_URL","").strip() or blog_url(); audited=[]
 for post in posts:
  row={"id":post.get("id",""),"title":post.get("title",""),"url":post.get("url",""),"published":post.get("published",""),"labels":post.get("labels",[])}
  try: page=inspect_page(row["url"]); row["page"]=page; row["findings"]=findings(post,page)
  except Exception as e: row["page"]={}; row["findings"]=["Page fetch failed: "+str(e)[:350]]
  audited.append(row)
 gsc={"connected":False,"site_url":site,"search_analytics":[],"sitemaps":[],"inspections":{},"warnings":[]}; creds=gsc_credentials()
 if creds:
  gsc=search_console(site,creds,posts); metrics={norm_url(x.get("keys",[""])[0]):x for x in gsc.get("search_analytics",[]) if x.get("keys")}
  for p in audited:
   m=metrics.get(norm_url(p["url"]),{}); p["search_performance"]={"clicks":m.get("clicks",0),"impressions":m.get("impressions",0),"ctr":m.get("ctr",0),"position":m.get("position",0)}
   if p["url"] in gsc["inspections"]: p["index_inspection"]=gsc["inspections"][p["url"]]
 report={"generated_at":dt.datetime.now(dt.timezone.utc).isoformat(),"blog_url":site,"blog_id":agent.BLOG_ID,"posts_reviewed":len(audited),"posts":audited,"search_console":gsc,"internal_link_suggestions":link_suggestions(posts),"backlinks":{"available":False,"reason":"Search Console API does not expose the Links report."}}
 for path in write_reports(report): print("Report:",path.relative_to(BASE))
 print(f"Reviewed {len(audited)} live posts. Search Console {'connected' if creds else 'not configured'}.")
 for warning in gsc.get("warnings",[]): print("Search Console warning:",warning)
def auth_gsc():
 client=BASE/"credentials.json"
 if not client.exists(): raise SystemExit("credentials.json is required locally; use your existing Google OAuth desktop client file.")
 flow=InstalledAppFlow.from_client_secrets_file(str(client),SCOPES); creds=flow.run_local_server(port=0); target=BASE/"gsc-token.json"
 target.write_text(creds.to_json(),encoding="utf-8"); print(f"Created {target.name}. Add its complete contents as GitHub secret GSC_TOKEN_JSON.")
def main():
 import argparse
 ap=argparse.ArgumentParser(description="Read-only Blogger SEO and Search Console audit."); sub=ap.add_subparsers(dest="cmd",required=True); sub.add_parser("auth-gsc"); sub.add_parser("run")
 args=ap.parse_args(); auth_gsc() if args.cmd=="auth-gsc" else run()
if __name__=="__main__": main()
