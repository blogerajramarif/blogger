import json
from pathlib import Path
import agent

STATE = Path("education_state.json")
FONT_CSS = """<style>
@font-face {
  font-family: 'Jameel Noori Nastaleeq';
  src: url('https://cdn.jsdelivr.net/gh/tariq-abdullah/urdu-web-font-CDN/JameelNooriNastaleeq.woff') format('woff');
  font-style: normal;
  font-weight: 400 700;
  font-display: swap;
}
.edu-article[dir="rtl"],
.edu-article[dir="rtl"] *,
.edu-article[dir="rtl"] h1,
.edu-article[dir="rtl"] h2,
.edu-article[dir="rtl"] h3,
.edu-article[dir="rtl"] p,
.edu-article[dir="rtl"] li,
.edu-article[dir="rtl"] blockquote,
.edu-article[dir="rtl"] figcaption {
  font-family: 'Jameel Noori Nastaleeq' !important;
}
h1.post-title, h2.post-title, h3.post-title,
.post-title, .post-title a, .entry-title, .entry-title a,
h1.entry-title, h2.entry-title, h3.entry-title,
.blog-post-title, .blog-post-title a {
  font-family: 'Jameel Noori Nastaleeq' !important;
  font-weight: 700 !important;
  line-height: 2 !important;
}
</style>"""

def main():
    data = json.loads(STATE.read_text(encoding="utf-8"))
    posts = [p for p in data.get("published", []) if p.get("ur_id")]
    if not posts:
        raise RuntimeError("No published Urdu education post is recorded in education_state.json.")
    service = agent.blogger_service()
    for item in posts:
        post_id = item["ur_id"]
        post = service.posts().get(blogId=agent.BLOG_ID, postId=post_id).execute()
        content = post.get("content", "")
        content = content.replace("font-family:serif;", "font-family:'Jameel Noori Nastaleeq'!important;")
        content = content.replace("font-family: serif;", "font-family:'Jameel Noori Nastaleeq'!important;")
        if "Jameel Noori Nastaleeq" not in content:
            content = FONT_CSS + content
        else:
            content = FONT_CSS + content
        service.posts().patch(blogId=agent.BLOG_ID, postId=post_id, body={"content": content}).execute()
        print(f"Applied Jameel Noori Nastaleeq to Urdu post {post_id}: {post.get('url')}")

if __name__ == "__main__":
    main()
