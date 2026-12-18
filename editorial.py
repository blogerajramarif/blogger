#!/usr/bin/env python3
"""Title rules and an optional editor pass (second AI read) for NEW articles only."""
import html, re
import agent

BAD_OPENERS = ("understanding", "why ", "how ", "what ", "the role of", "a guide", "an introduction",
               "introduction", "exploring", "navigating", "unlocking", "the importance")


def _tokens(t):
    return {w for w in re.findall(r"[a-z0-9\u0600-\u06ff]{3,}", html.unescape(t).lower())}


def similarity(a, b):
    ta, tb = _tokens(a), _tokens(b)
    return len(ta & tb) / max(1, len(ta | tb))


def title_problems(title, recent, lang="en"):
    t = (title or "").strip()
    probs = []
    if lang == "en":
        if not 28 <= len(t) <= 70:
            probs.append(f"length {len(t)} (want 28-70)")
        if t.lower().startswith(BAD_OPENERS):
            probs.append("generic opener")
    elif not 10 <= len(t) <= 100:
        probs.append(f"length {len(t)}")
    for r in recent:
        if similarity(t, r) >= 0.5:
            probs.append(f"too close to earlier title: {r}")
            break
    return probs


def recent_block(recent, n=25):
    r = [x for x in recent if x][-n:]
    return "\n".join("- " + x for x in r) if r else "- (none yet)"


def _plain(s):
    return html.unescape(re.sub(r"<[^>]+>", " ", s or ""))


def _hrefs(s):
    return set(re.findall(r'href\s*=\s*["\']([^"\']+)["\']', s or "", re.I))


def accept_edit(orig, new):
    """The edited body must keep structure, links and substance; otherwise the original is kept."""
    if not isinstance(new, str) or not new.strip():
        return False
    if re.search(r"<h1\b|<style|<script|<img|<figure|\sclass\s*=|\sstyle\s*=|font-family", new, re.I):
        return False
    if not re.match(r"\s*<p\b", new, re.I):
        return False
    if len(_plain(new)) < 0.8 * len(_plain(orig)):
        return False
    if len(re.findall(r"<p\b", new, re.I)) < 0.8 * len(re.findall(r"<p\b", orig, re.I)):
        return False
    if not _hrefs(orig) <= _hrefs(new):
        return False
    return True


def polish(title, body, lang, recent, rules=""):
    """Second pass: senior editor tightens prose, fixes grammar/spelling and sharpens the headline.
    Returns (title, body, changed). Never raises: on any failure the original is returned."""
    if lang == "ur":
        task = ("You are a meticulous senior Urdu editor. Proofread and polish this Urdu article: fix every grammar, "
                "spelling, agreement and punctuation error (use ، ۔ ؟ correctly), replace stiff or translated-sounding "
                "phrasing with natural, fluent, powerful Urdu, tighten repetition, strengthen the opening paragraph "
                "and the transitions. Do not change facts, numbers, names or links, and do not shorten the article.")
        tlim = "Urdu headline, sharp and curiosity-driven, 10-16 words max."
    else:
        task = ("You are a ruthless senior magazine editor. Rewrite this article so it reads like finished, "
                "professional journalism: a gripping first paragraph, concrete and specific sentences, varied rhythm, "
                "no filler, no clichés, no repeated points, smooth transitions, correct grammar and spelling. "
                "Do not change facts, numbers, names, caveats or links, and do not shorten the article.")
        tlim = ("English headline of 40-62 characters: specific, concrete, with a number, a sharp question or a clear "
                "payoff. It must NOT begin with Understanding, Why, How, What, The role of, A guide, Exploring, "
                "Navigating.")
    prompt = f"""{task}
{rules}
CURRENT TITLE: {title}
HEADLINE RULE: {tlim}
The new headline must be clearly different from all of these earlier headlines:
{recent_block(recent)}

ARTICLE HTML (allowed tags only: p, h2, h3, ul, ol, li, strong, em, a, blockquote; keep every link and every heading level; no h1, no class, no style, no images):
{body}

Return JSON only: {{"title":"...","body_html":"..."}}"""
    try:
        out = agent.gemini_json(prompt, 12000)
    except agent.QuotaExhausted:
        print("  . editor pass skipped (quota); keeping first draft")
        return title, body, False
    except BaseException as ex:  # SystemExit from missing keys etc. must not kill the run here
        print(f"  . editor pass skipped ({type(ex).__name__}); keeping first draft")
        return title, body, False
    if not isinstance(out, dict):
        return title, body, False
    new_body, new_title = out.get("body_html"), (out.get("title") or "").strip()
    changed = False
    if accept_edit(body, new_body):
        body, changed = new_body.strip(), True
    else:
        print("  . editor body rejected by safety checks; keeping first draft")
    if new_title and new_title != title and not title_problems(new_title, recent, lang):
        title, changed = new_title, True
    elif new_title and new_title != title:
        print(f"  . editor title rejected: {title_problems(new_title, recent, lang)}")
    return title, body, changed
