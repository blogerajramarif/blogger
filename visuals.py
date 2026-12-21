#!/usr/bin/env python3
"""AI illustrations, bombastic thumbnails and image hosting for NEW posts.

Pipeline: AI image (Pollinations/FLUX, optional Hugging Face) -> never blank: generated art fallback ->
Pillow thumbnail with a crisp headline -> committed to this public repo -> served by jsDelivr (pinned to a commit).
Old posts are never touched by this module.
"""
import base64, io, os, random, re, subprocess, tempfile, time, datetime, hashlib
from pathlib import Path
from urllib.parse import quote

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps, features

BASE = Path(__file__).parent
IMAGES_DIR = BASE / "images"
REPO = os.environ.get("GITHUB_REPOSITORY", "blogerajramarif/blogger")
W, H = 1280, 720
HF_TOKEN = os.environ.get("HF_TOKEN", "").strip()
CF_ACCOUNT = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
CF_TOKEN = os.environ.get("CLOUDFLARE_API_TOKEN", "").strip()
TOGETHER_KEY = os.environ.get("TOGETHER_API_KEY", "").strip()
POLL_TOKEN = os.environ.get("POLLINATIONS_TOKEN", "").strip()

STYLE = ("premium editorial illustration, cinematic lighting, rich saturated colours, dramatic depth, "
         "ultra detailed, sharp focus, no text, no letters, no logos, no watermark, no people, no person, no face, no character")

PALETTES = {  # (dark, mid, accent)
    "eb": ((6, 21, 38), (8, 124, 170), (39, 224, 161)),
    "edu": ((20, 18, 40), (150, 60, 40), (255, 190, 70)),
    "alert": ((14, 6, 24), (170, 18, 52), (255, 190, 30)),
}

DEJAVU = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
          "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"]


# ------------------------------------------------------------------ AI image
def _decode(data):
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
        if im.width < 400 or im.height < 250:
            return None
        return im.convert("RGB")
    except Exception:
        return None


def _pollinations(prompt, seed, model):
    url = (f"https://image.pollinations.ai/prompt/{quote(prompt)}"
           f"?width={W}&height={H}&model={model}&nologo=true&enhance=true&seed={seed}")
    hdr = {"User-Agent": "Mozilla/5.0 (BloggerEditorial)"}
    if POLL_TOKEN:
        hdr["Authorization"] = f"Bearer {POLL_TOKEN}"
    r = requests.get(url, timeout=150, headers=hdr)
    if r.status_code != 200 or "image" not in r.headers.get("content-type", ""):
        raise RuntimeError(f"pollinations {model} -> {r.status_code}")
    im = _decode(r.content)
    if im is not None:  # anonymous tier stamps a corner badge: crop it away
        im = im.crop((0, 0, im.width, int(im.height * 0.92)))
    return im


def _cloudflare(prompt, seed):
    if not (CF_ACCOUNT and CF_TOKEN):
        return None
    r = requests.post(f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT}/ai/run/@cf/black-forest-labs/flux-1-schnell",
                      headers={"Authorization": f"Bearer {CF_TOKEN}"}, json={"prompt": prompt[:2000], "steps": 8}, timeout=150)
    if r.status_code != 200:
        raise RuntimeError(f"cloudflare -> {r.status_code} {r.text[:120]}")
    return _decode(base64.b64decode(r.json()["result"]["image"]))


def _together(prompt, seed):
    if not TOGETHER_KEY:
        return None
    r = requests.post("https://api.together.xyz/v1/images/generations",
                      headers={"Authorization": f"Bearer {TOGETHER_KEY}"},
                      json={"model": "black-forest-labs/FLUX.1-schnell-Free", "prompt": prompt, "width": W, "height": H,
                            "steps": 4, "seed": seed, "n": 1, "response_format": "b64_json"}, timeout=150)
    if r.status_code != 200:
        raise RuntimeError(f"together -> {r.status_code} {r.text[:120]}")
    return _decode(base64.b64decode(r.json()["data"][0]["b64_json"]))


def _huggingface(prompt, seed):
    if not HF_TOKEN:
        return None
    r = requests.post("https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell",
                      headers={"Authorization": f"Bearer {HF_TOKEN}"},
                      json={"inputs": prompt, "parameters": {"width": W, "height": H, "seed": seed}}, timeout=150)
    if r.status_code != 200:
        raise RuntimeError(f"huggingface -> {r.status_code}")
    return _decode(r.content)


def cover(im, w=W, h=H):
    return ImageOps.fit(im, (w, h), Image.LANCZOS, centering=(0.5, 0.45))


def generated_art(seed, palette="eb"):
    """Fallback when no AI service answers: glowing abstract artwork, never blank or ugly."""
    rnd = random.Random(seed)
    dark, mid, acc = PALETTES.get(palette, PALETTES["eb"])
    im = Image.new("RGB", (W, H), dark)
    px = ImageDraw.Draw(im)
    for y in range(H):  # diagonal base gradient
        t = y / H
        px.line([(0, y), (W, y)], fill=tuple(int(dark[i] * (1 - t) + mid[i] * t * 0.7) for i in range(3)))
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    g = ImageDraw.Draw(glow)
    for _ in range(7):
        col = rnd.choice([mid, acc, mid])
        r = rnd.randint(120, 330)
        x, y = rnd.randint(0, W), rnd.randint(0, H)
        g.ellipse([x - r, y - r, x + r, y + r], fill=tuple(int(c * 0.8) for c in col))
    glow = glow.filter(ImageFilter.GaussianBlur(110))
    im = Image.blend(im, Image.composite(glow, im, Image.new("L", (W, H), 255)), 0.75)
    lines = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lines)
    for i in range(14):  # flowing network lines + nodes
        pts = [(rnd.randint(-50, W + 50), rnd.randint(-50, H + 50)) for _ in range(4)]
        d.line(pts, fill=acc + (70,), width=rnd.choice([2, 3, 4]))
        for p in pts:
            rr = rnd.randint(4, 11)
            d.ellipse([p[0] - rr, p[1] - rr, p[0] + rr, p[1] + rr], fill=acc + (150,))
    im = Image.alpha_composite(im.convert("RGBA"), lines).convert("RGB")
    return im


def ai_image(prompt, seed, palette="eb"):
    """Returns (PIL image, source) where source is 'ai' or 'generated'."""
    full = f"{prompt}, {STYLE}"
    attempts = [lambda s: _cloudflare(full, s), lambda s: _together(full, s), lambda s: _huggingface(full, s),
                lambda s: _pollinations(full, s, "flux"), lambda s: _pollinations(full, s + 1, "turbo")]
    for i, fn in enumerate(attempts):
        try:
            im = fn(seed)
            if im is not None:
                return cover(im), "ai"
        except Exception as ex:
            print(f"  ! image attempt {i + 1} failed: {ex}")
            time.sleep(2)
    print("  ! all AI image services failed; using generated artwork")
    return generated_art(seed, palette), "generated"


# ------------------------------------------------------------------ fonts / text
_font_cache = {}


def latin_font(size):
    for p in DEJAVU:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    try:
        return ImageFont.truetype("DejaVuSans-Bold.ttf", size)
    except Exception:
        return ImageFont.load_default()


def urdu_font_path():
    if "ur" in _font_cache:
        return _font_cache["ur"]
    src = BASE / "fonts" / "JameelNooriNastaleeq-subset.woff2"
    out = Path(tempfile.gettempdir()) / "jameel-noori.ttf"
    if not out.exists():
        from fontTools.ttLib import TTFont  # needs brotli for woff2
        f = TTFont(str(src))
        f.flavor = None
        f.save(str(out))
    _font_cache["ur"] = str(out)
    return _font_cache["ur"]


def can_render_urdu():
    try:
        urdu_font_path()
        return features.check("raqm")
    except Exception as ex:
        print(f"  ! Urdu thumbnail rendering unavailable: {ex}")
        return False


def _wrap(draw, text, font, max_w, rtl):
    words, lines, cur = text.split(), [], ""
    kw = {"direction": "rtl", "language": "ur"} if rtl else {}
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font, **kw) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def make_thumbnail(bg, headline, lang="en", kicker="", brand="", palette="eb"):
    """1280x720 thumbnail: AI background + dark gradient + big crisp headline. Returns PIL image."""
    dark, mid, acc = PALETTES.get(palette, PALETTES["eb"])
    rtl = lang == "ur"
    im = cover(bg).convert("RGBA")
    # vignette + bottom/side gradient so the headline always reads
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    for y in range(H):
        a = int(235 * max(0, (y - H * 0.18) / (H * 0.82)) ** 1.25)
        od.line([(0, y), (W, y)], fill=dark + (min(a, 240),))
    for x in range(W):
        edge = (x / W) if not rtl else (1 - x / W)
        od.line([(x, 0), (x, H)], fill=dark + (int(120 * max(0, 0.55 - edge) / 0.55),))
    im = Image.alpha_composite(im, ov)
    d = ImageDraw.Draw(im)
    # SAFE ZONE: Blogger lists/home pages crop thumbnails to a centred square, and social cards crop top/bottom.
    # Keep every word inside the central 680px column and between y=70..650 so nothing is ever cut off.
    pad = 300
    max_w = W - 2 * pad
    text = headline.strip()
    kw = {"direction": "rtl", "language": "ur"} if rtl else {}
    size = 104
    while size > 40:
        font = ImageFont.truetype(urdu_font_path(), size) if rtl else latin_font(size)
        lines = _wrap(d, text if rtl else text.upper(), font, max_w, rtl)
        lh = int(size * (1.75 if rtl else 1.12))
        widest = max(d.textlength(l, font=font, **kw) for l in lines)
        if len(lines) <= (4 if rtl else 5) and len(lines) * lh <= 360 and widest <= max_w:
            break
        size -= 4
    total = len(lines) * lh
    y = H - 135 - total
    d.rounded_rectangle([W // 2 - 70, y - 26, W // 2 + 70, y - 16], radius=5, fill=acc)
    for i, line in enumerate(lines):
        yy = y + i * lh
        w = d.textlength(line, font=font, **kw)
        x = (W - w) / 2
        color = acc if i == len(lines) - 1 and len(lines) > 1 else (255, 255, 255)
        d.text((x + 3, yy + 4), line, font=font, fill=(0, 0, 0, 200), **kw)  # shadow
        d.text((x, yy), line, font=font, fill=color, **kw)
    if kicker:
        kf = latin_font(24)
        k = kicker.upper()
        kw_ = d.textlength(k, font=kf)
        if kw_ > max_w - 44:
            kf = latin_font(20)
            kw_ = d.textlength(k, font=kf)
        kx = (W - kw_ - 44) / 2
        d.rounded_rectangle([kx, 76, kx + kw_ + 44, 122], radius=23, fill=acc + (235,))
        d.text((kx + 22, 84), k, font=kf, fill=dark)
    if brand:
        bf = latin_font(22)
        bw = d.textlength(brand, font=bf)
        d.text(((W - bw) / 2, H - 100), brand, font=bf, fill=(220, 232, 244))
    return im.convert("RGB")


# ------------------------------------------------------------------ saving / hosting
def slugify(s):
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return (s[:40] or "img")


def save_images(named, today=None):
    """named: list of (slug, PIL image). Writes JPEGs under images/YYYY/MM/ and returns list of repo-relative paths."""
    today = today or datetime.date.today()
    folder = IMAGES_DIR / f"{today:%Y}" / f"{today:%m}"
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for slug, im in named:
        p = folder / f"{today:%d}-{slugify(slug)}.jpg"
        im.convert("RGB").save(p, "JPEG", quality=86, optimize=True, progressive=True)
        paths.append(p)
    return paths


def data_uri(path):
    return "data:image/jpeg;base64," + base64.b64encode(Path(path).read_bytes()).decode()


def _git(*a, check=True):
    r = subprocess.run(["git", "-c", "user.name=github-actions[bot]",
                        "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com", *a],
                       cwd=BASE, capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError(f"git {a[0]} failed: {r.stderr.strip()[:300]}")
    return r


def _url_ok(url):
    try:
        r = requests.get(url, timeout=30, stream=True)
        ok = r.status_code == 200 and "image" in r.headers.get("content-type", "")
        r.close()
        return ok
    except Exception:
        return False


def publish_images(paths):
    """Commit + push images (GitHub Actions only), return list of public URLs. Raises if they cannot be served."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("image hosting only runs inside GitHub Actions")
    rels = [str(Path(p).relative_to(BASE)) for p in paths]
    _git("add", *rels)
    if _git("diff", "--cached", "--quiet", check=False).returncode != 0:
        _git("commit", "-m", f"Add article images {datetime.date.today().isoformat()} [skip ci]")
    for i in range(1, 6):
        r = _git("pull", "--rebase", "--autostash", "origin", "main", check=False)
        r2 = _git("push", "origin", "HEAD:main", check=False) if r.returncode == 0 else r
        if r.returncode == 0 and r2.returncode == 0:
            break
        print(f"  ! push attempt {i} failed: {(r2.stderr or r.stderr).strip()[:300]}")
        time.sleep(i * 5)
    else:
        raise RuntimeError("could not push article images to the repository")
    sha = _git("rev-parse", "HEAD").stdout.strip()
    urls = []
    for rel in rels:
        cdn = f"https://cdn.jsdelivr.net/gh/{REPO}@{sha}/{rel}"
        raw = f"https://raw.githubusercontent.com/{REPO}/{sha}/{rel}"
        chosen = None
        for attempt in range(4):
            if _url_ok(cdn):
                chosen = cdn
                break
            if _url_ok(raw):
                chosen = raw
                break
            time.sleep(6)
        if not chosen:
            raise RuntimeError(f"hosted image not reachable: {rel}")
        urls.append(chosen)
    return urls


def figure_html(url, alt, caption, plain=False):
    """plain=True: no class attribute (Urdu posts must stay free of classes); minimal inline image sizing only."""
    from html import escape
    cls = "" if plain else ' class="ai-figure"'
    sty = ' style="max-width:100%;height:auto;display:block;margin:0 auto"' if plain else ""
    return (f'<figure{cls}><img src="{url}" alt="{escape(alt, quote=True)}"{sty} loading="lazy">'
            f'<figcaption>{escape(caption)}</figcaption></figure>')


def distribute_figures(body, figures):
    """Insert figures between sections, evenly spaced, never before the first paragraph is finished."""
    parts = re.split(r"(</p\s*>)", body, flags=re.I)
    paras = [i for i, p in enumerate(parts) if re.match(r"</p\s*>", p, re.I)]
    if len(paras) < 3 or not figures:
        return body + "".join(figures)
    n = len(figures)
    picks = []
    for k in range(n):
        idx = paras[min(len(paras) - 1, max(1, int((k + 1) * len(paras) / (n + 1))))]
        picks.append(idx)
    out = list(parts)
    for idx, fig in sorted(zip(picks, figures), reverse=True):
        out.insert(idx + 1, fig)
    return "".join(out)
