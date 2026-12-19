#!/usr/bin/env python3
"""
Render the profile README's cards as animated SVGs into cards/.

Design: "Three Worlds" (paper, ink, and one accent colour per world:
SHIP blue, WIN red, WRITE yellow; Instrument Serif, Geist, Geist Mono).

Every card is a standalone SVG shown through <img>, so it can only use what GitHub
allows there: inline CSS animations, SMIL and fonts embedded as data URIs (no JS,
no external requests). Fonts are subset WOFFs in fonts/ (SIL OFL).

Pure renderer: reads data/contributions.json (fetch_contributions.py) and
data/site_stats.json (fetch_site_stats.py). Run by .github/workflows/update-profile-art.yml.
"""
import base64
import datetime
import json
import os
import re
from html import escape

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
DATA = os.path.join(ROOT, "data", "contributions.json")
SITE_STATS = os.path.join(ROOT, "data", "site_stats.json")
OUT = os.path.join(ROOT, "cards")
FONTS = os.path.join(ROOT, "fonts")
PORTRAIT = os.path.join(ROOT, "sameer-ascii.svg")

# ---- brand tokens -----------------------------------------------------------
PAPER = "#f3f3f1"
PAPER_DEEP = "#e2e2de"
INK = "#111111"
INK_SOFT = "#3a3a3c"
MUTED = "#6e6e73"
RULE = "#dcdcd7"
TECH = "#2f55ff"
STUDIO = "#ef3b2d"
LEARN = "#ffc81a"
W = 880  # full card width, GitHub's README column at 100%

SERIF = "'Instrument Serif', Georgia, serif"
SANS = "Geist, system-ui, -apple-system, sans-serif"
MONO = "'Geist Mono', ui-monospace, SFMono-Regular, Menlo, monospace"

FONT_FILES = {
    "serif": ("Instrument Serif", "normal", 400, "serif-400.woff"),
    "serif-i": ("Instrument Serif", "italic", 400, "serif-italic.woff"),
    "sans": ("Geist", "normal", 400, "geist-400.woff"),
    "sans-b": ("Geist", "normal", 600, "geist-600.woff"),
    "mono": ("Geist Mono", "normal", 400, "geistmono-400.woff"),
}

# Characters guaranteed in all subset WOFFs (ASCII 0x20-0x7E + middle dot + right single quote).
# Arrows are only present in Geist / Geist Mono and are emitted via numeric entities.
_UNICODE_REPLACEMENTS = str.maketrans({
    "\u2013": "-",   # en dash
    "\u2014": "-",   # em dash
    "\u2018": "'",   # left single quote
    "\u2019": "'",   # right single quote
    "\u201c": '"',   # left double quote
    "\u201d": '"',   # right double quote
    "\u2022": "\u00b7",  # bullet -> middle dot
    "\u2026": "...", # ellipsis
    "\u00a0": " ",   # nbsp
})

BASE_CSS = """
@keyframes rise{from{opacity:0;transform:translateY(16px)}to{opacity:1;transform:none}}
@keyframes fade{from{opacity:0}to{opacity:1}}
@keyframes grow{from{transform:scaleY(0)}to{transform:scaleY(1)}}
@keyframes pop{0%{opacity:0;transform:scale(.3)}70%{opacity:1;transform:scale(1.15)}100%{opacity:1;transform:none}}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.25}}
@keyframes nudge{0%,100%{transform:none}50%{transform:translateX(4px)}}
@keyframes nudgeup{0%,100%{transform:none}50%{transform:translate(3px,-3px)}}
.r{opacity:0;animation:rise .8s cubic-bezier(.2,.7,.2,1) both;transform-box:fill-box}
.f{opacity:0;animation:fade .9s ease-out both}
.g{transform-box:fill-box;transform-origin:bottom;transform:scaleY(0);animation:grow .8s cubic-bezier(.2,.7,.2,1) both}
.p{opacity:0;transform-box:fill-box;transform-origin:center;animation:pop .4s ease-out both}
.live{animation:pulse 1.6s ease-in-out infinite}
.n{transform-box:fill-box;animation:nudge 1.8s ease-in-out infinite}
.nu{transform-box:fill-box;animation:nudgeup 1.8s ease-in-out infinite}
@keyframes tilein{0%{opacity:0;transform:translateY(90px) scale(.6) rotate(-9deg)}55%{opacity:1;transform:translateY(-10px) scale(1.05) rotate(2deg)}75%{transform:translateY(3px) scale(.98) rotate(-.8deg)}90%{transform:translateY(-1px) scale(1.01) rotate(.2deg)}100%{opacity:1;transform:none}}
@keyframes slidein{from{opacity:0;transform:translateX(-26px)}to{opacity:1;transform:none}}
@keyframes arrowin{0%{opacity:0;transform:translateX(-30px)}60%{opacity:1;transform:translateX(6px)}100%{opacity:1;transform:none}}
@keyframes roll{from{transform:translateY(60px)}to{transform:none}}
@keyframes sheen{0%{transform:translateX(-260px) skewX(-20deg)}22%,100%{transform:translateX(420px) skewX(-20deg)}}
@keyframes ring{0%{opacity:.7;transform:scale(.2)}100%{opacity:0;transform:scale(2.4)}}
.ti{opacity:0;transform-box:fill-box;transform-origin:50% 60%;animation:tilein 1.1s cubic-bezier(.2,.8,.2,1) both}
.sl{opacity:0;transform-box:fill-box;animation:slidein .6s cubic-bezier(.2,.7,.2,1) both}
.ai{opacity:0;transform-box:fill-box;animation:arrowin .7s cubic-bezier(.2,.7,.2,1) both}
.ro{transform-box:fill-box;animation:roll .8s cubic-bezier(.15,.8,.2,1) both}
.sh{animation:sheen 5s ease-in-out infinite}
.rg{opacity:0;transform-box:fill-box;transform-origin:center;animation:ring 1s ease-out both}
@media (prefers-reduced-motion: reduce){.r,.f,.g,.p,.live,.n,.nu,.ti,.sl,.ai,.ro,.rg{animation:none!important;opacity:1!important;transform:none!important}.sh,.rg{display:none}}
"""


def safe_text(value):
    """Normalize dynamic text so every character exists in the embedded subset WOFFs."""
    text = str(value).translate(_UNICODE_REPLACEMENTS)
    out = []
    for ch in text:
        code = ord(ch)
        if 0x20 <= code <= 0x7E or ch == "\u00b7":
            out.append(ch)
    return re.sub(r"\s+", " ", "".join(out)).strip()


_STOP_TAIL = {"the", "a", "an", "and", "or", "of", "in", "on", "to", "for", "with", "at", "by", "from"}


def truncate_words(text, max_chars):
    text = safe_text(text)
    if len(text) <= max_chars:
        return text
    cut = text[: max_chars - 3].rsplit(" ", 1)[0].rstrip(" ,;:-/")
    words = cut.split()
    while len(words) > 2 and words[-1].lower().strip(" ,;:-/") in _STOP_TAIL:
        words.pop()
    clean = " ".join(words).rstrip(" ,;:-/") if words else text[: max_chars - 3]
    return clean + "..."


def font_face(keys):
    out = []
    for k in keys:
        fam, style, weight, fn = FONT_FILES[k]
        with open(os.path.join(FONTS, fn), "rb") as fh:
            b64 = base64.b64encode(fh.read()).decode()
        out.append(
            f"@font-face{{font-family:'{fam}';font-style:{style};font-weight:{weight};"
            f"src:url(data:font/woff;base64,{b64}) format('woff')}}"
        )
    return "".join(out)


GAP = 12          # gap between cards, baked into the SVGs (GitHub's own spacing is uneven)
BOTTOM = 12       # bottom padding per row, matching GAP


def env_flag(name, default=False):
    val = os.environ.get(name)
    if val is None or val.strip() == "":
        return default
    return val.strip().lower() not in ("0", "false", "no", "off")


def load_site_stats():
    if not os.path.exists(SITE_STATS):
        return {
            "github": {"public_repos": 143, "followers": 21},
            "repos": {},
            "flowframex_version": "",
            "blog": {"total_posts": 0, "latest": []},
        }
    with open(SITE_STATS, encoding="utf-8") as fh:
        return json.load(fh)


def svg(w, h, body, fonts, label, extra_css="", left=0, right=0, bottom=BOTTOM):
    """Card of w x h drawn at x=left inside a transparent canvas, padded so rows tile exactly."""
    if left:
        body = f'<g transform="translate({left:.3f} 0)">{body}</g>'
    w, h = w + left + right, h + bottom
    css = font_face(fonts) + BASE_CSS + extra_css
    if env_flag("STATIC"):  # preview: show every animation at its end state
        css += ".r,.f,.g,.p,.live,.n,.nu,.ti,.sl,.ai,.ro{animation:none!important;opacity:1!important;transform:none!important}.sh,.rg{display:none}"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.3f}" height="{h}" viewBox="0 0 {w:.3f} {h}" '
        f'role="img" aria-label="{escape(label)}"><title>{escape(label)}</title>'
        f"<style>{css}</style>{body}</svg>"
    )


def write(name, content):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"wrote cards/{name} ({len(content) // 1024} KB)")


def d(s):  # animation delay attribute
    return f'style="animation-delay:{s:.2f}s"'


def wrap(text, n):
    lines, line = [], ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > n:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return lines + [line] if line else lines


def text_lines(x, y, lines, lh, attrs):
    return "".join(
        f'<text x="{x}" y="{y + i * lh}" {attrs}>{escape(l)}</text>' for i, l in enumerate(lines)
    )


# ---- 1 · hero -----------------------------------------------------------------
def hero():
    h = 420
    with open(PORTRAIT, encoding="utf-8") as fh:
        src = fh.read()
    rows = re.findall(r'<text xml:space="preserve"[^>]*\by="([\d.]+)"[^>]*>(.*?)</text>', src, re.S)
    portrait = []
    for i, (y, txt) in enumerate(rows):
        # rows "print" top to bottom like a slow terminal
        portrait.append(
            f'<text class="f" style="animation-delay:{0.25 + i * 0.018:.3f}s;animation-duration:.35s" '
            f'xml:space="preserve" x="20" y="{y}" fill="{INK}" font-size="7.2" '
            f'textLength="800" lengthAdjust="spacing">{txt}</text>'
        )
    s = 0.41
    static = env_flag("STATIC")
    shine_anim = (
        ""
        if static
        else '<animateTransform attributeName="gradientTransform" type="translate" values="-600 0;600 0;600 0" '
             'keyTimes="0;.45;1" dur="7s" begin="1.6s" repeatCount="indefinite"/>'
    )
    bagul_fill = INK if static else "url(#shine)"
    body = f"""
<defs>
  <linearGradient id="shine" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="600" y2="0" gradientTransform="translate(-600 0)">
    <stop offset="0" stop-color="{INK}"/><stop offset=".42" stop-color="{INK}"/>
    <stop offset=".5" stop-color="{TECH}"/><stop offset=".58" stop-color="{INK}"/>
    <stop offset="1" stop-color="{INK}"/>
    {shine_anim}
  </linearGradient>
</defs>
<rect width="{W}" height="{h}" rx="14" fill="{PAPER}"/>
<g class="f" {d(0)}>
  <rect class="live" x="48" y="49" width="8" height="8" rx="2" fill="{TECH}"/>
  <text x="66" y="57" font-family="{MONO}" font-size="12" letter-spacing="1" fill="{MUTED}">AI ENGINEER AT REVCLOUD (TAVILO)</text>
</g>
<text class="r" {d(0.15)} x="44" y="190" font-family="{SERIF}" font-size="116" letter-spacing="-2.5" fill="{INK}">Sameer</text>
<text class="r" {d(0.3)} x="44" y="290" font-family="{SERIF}" font-style="italic" font-size="116" letter-spacing="-2.5" fill="{bagul_fill}">Bagul</text>
<g class="r" {d(0.55)}>
  {text_lines(48, 338, ["I ship production LLM apps, RAG pipelines,", "and agentic systems, from desktop to cloud."], 27, f'font-family="{SANS}" font-size="18" fill="{INK_SOFT}"')}
</g>
<g class="f" {d(0.8)}>
  <text x="48" y="396" font-family="{MONO}" font-size="13" fill="{INK}">sameerbagul.com</text>
  <text class="nu" x="178" y="396" font-family="{MONO}" font-size="13" fill="{TECH}">&#8599;</text>
</g>
<g transform="translate(520 46) scale({s}) translate(-20 -37)" font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace">
  {''.join(portrait)}
</g>
"""
    write("hero.svg", svg(W, h, body, ["serif", "serif-i", "sans", "mono"],
                          "Sameer Bagul. AI engineer at Revcloud (Tavilo). I ship production LLM apps, RAG pipelines, and agentic systems, from desktop to cloud."))


# ---- 2 · world tiles ----------------------------------------------------------
TILE_W, TILE_H = 880 / 3 - 8, 210  # 285.33: two 12px gaps across the row


def count_up(num, word, x, y, attrs, begin, dur=1.1, frames=18):
    """Number counts up from 0 with SMIL <set> frames (works inside <img>), easing out."""
    tail = f' <tspan font-style="italic">{escape(word)}</tspan>'
    m = re.match(r"([\d,]+(?:\.\d+)?)(.*)", num)
    if not m or env_flag("STATIC"):
        return f'<text x="{x}" y="{y}" {attrs}>{escape(num)}{tail}</text>'
    raw_num, suf = m.group(1), m.group(2)
    has_comma = "," in raw_num
    clean = raw_num.replace(",", "")
    val = float(clean)
    dec = len(clean.split(".")[1]) if "." in clean else 0
    out = []
    for i in range(frames + 1):
        e = 1 - (1 - i / frames) ** 3
        if i == frames:
            txt = num
        else:
            v = val * e
            fmt = f"{v:,.{dec}f}" if has_comma else f"{v:.{dec}f}"
            txt = f"{fmt}{suf}"
        on = begin + dur * i / frames
        off = "" if i == frames else f'<set attributeName="opacity" to="0" begin="{begin + dur * (i + 1) / frames:.3f}s"/>'
        out.append(f'<text x="{x}" y="{y}" {attrs} opacity="0">{escape(txt)}{tail}'
                   f'<set attributeName="opacity" to="1" begin="{on:.3f}s"/>{off}</text>')
    return "".join(out)


def tile(name, label, color, on, num, word, blurb, delay, pos):
    lines = wrap(safe_text(blurb), 34)
    blurb_svg = "".join(
        f'<text class="r" {d(delay + 0.75 + i * 0.1)} x="24" y="{150 + i * 20}" font-family="{SANS}" '
        f'font-size="14" fill="{on}" opacity=".92">{escape(l)}</text>'
        for i, l in enumerate(lines)
    )
    body = f"""
<defs>
  <clipPath id="card"><rect width="{TILE_W}" height="{TILE_H}" rx="14"/></clipPath>
  <clipPath id="slot"><rect x="0" y="62" width="{TILE_W}" height="62"/></clipPath>
  <linearGradient id="gl" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/>
    <stop offset=".5" stop-color="#fff" stop-opacity=".35"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
</defs>
<g class="ti" {d(delay)}>
  <g clip-path="url(#card)">
    <rect width="{TILE_W}" height="{TILE_H}" fill="{color}"/>
    <circle class="rg" {d(delay + 0.5)} cx="{TILE_W - 40}" cy="{TILE_H - 40}" r="60" fill="none" stroke="{on}" stroke-opacity=".5" stroke-width="2"/>
    <rect class="sh" style="animation-delay:{delay + 1.4:.2f}s" x="0" y="-20" width="90" height="{TILE_H + 40}" fill="url(#gl)" transform="translate(-260 0)"/>
  </g>
  <text class="sl" {d(delay + 0.35)} x="24" y="38" font-family="{MONO}" font-size="12" letter-spacing="1.2" fill="{on}">{label}</text>
  <g class="ai" {d(delay + 0.5)}><text class="n" style="animation-delay:{delay + 1.3:.2f}s" x="250" y="38" font-family="{MONO}" font-size="14" fill="{on}">&#8594;</text></g>
  <g clip-path="url(#slot)"><g class="ro" {d(delay + 0.45)}>
    {count_up(num, word, 22, 112, f'font-family="{SERIF}" font-size="44" fill="{on}"', delay + 0.45)}
  </g></g>
  {blurb_svg}
</g>
"""
    write(f"{name}.svg", svg(TILE_W, TILE_H, body, ["serif", "serif-i", "sans", "mono"],
                             f"{label}: {num} {word}. {safe_text(blurb)}", left=4 * pos, right=8 - 4 * pos))


# ---- 3 · activity (monthly bars) ------------------------------------------------
def activity(data):
    h = 340
    monthly = data["monthly"][-12:]
    best = max(monthly[:-1] or monthly, key=lambda m: m["total"])
    top = max((m["total"] for m in monthly), default=1) or 1
    x0, x1, base, maxh, gap = 40, 600, 292, 140, 10
    bw = (x1 - x0 - gap * (len(monthly) - 1)) / len(monthly)
    bars = []
    for i, m in enumerate(monthly):
        partial = i == len(monthly) - 1
        is_best = m is best
        bh = max(4, round(m["total"] / top * maxh))
        x = x0 + i * (bw + gap)
        fill = TECH if is_best else ("#c9c9c4" if partial else INK)
        label = datetime.date.fromisoformat(m["month"] + "-01").strftime("%b")
        bars.append(
            f'<rect class="g" style="animation-delay:{2.2 + i * 0.07:.2f}s" x="{x:.1f}" y="{base - bh}" '
            f'width="{bw:.1f}" height="{bh}" rx="4" fill="{fill}"><title>{label}: {m["total"]:,}</title></rect>'
            f'<text class="f" style="animation-delay:{2.2 + i * 0.07:.2f}s" x="{x + bw / 2:.1f}" y="{base + 22}" '
            f'text-anchor="middle" font-family="{MONO}" font-size="11" fill="{MUTED}">{label}</text>'
        )
        if is_best:
            bars.append(
                f'<text class="p" style="animation-delay:3.2s" x="{x + bw / 2:.1f}" y="{base - bh - 10}" '
                f'text-anchor="middle" font-family="{MONO}" font-size="11" fill="{TECH}">{m["total"]:,}</text>'
            )
    cs = data["current_streak"]["length"]
    ls = data["longest_streak"]["length"]
    streak_note = "current streak, and the longest" if cs >= ls else f"current streak, longest {ls}"
    total_days = len(data["days"])
    stats = [
        (f'{cs} <tspan font-style="italic">days</tspan>', streak_note),
        (f'{data["active_days"]}<tspan fill="#8e8e93" dx="6">/ {total_days}</tspan>', "days with a commit"),
        (f'{data["best_day"]["count"]}', "on the busiest day"),
    ]
    side = []
    for i, (big, small) in enumerate(stats):
        y = 104 + i * 92
        side.append(
            f'<g class="r" {d(2.6 + i * 0.15)}>'
            f'<text x="650" y="{y}" font-family="{SERIF}" font-size="40" fill="{INK}">{big}</text>'
            f'<text x="650" y="{y + 24}" font-family="{SANS}" font-size="13" fill="{MUTED}">{small}</text></g>'
        )
        if i < 2:
            side.append(f'<rect class="f" {d(2.6)} x="650" y="{y + 44}" width="190" height="1" fill="{RULE}"/>')
    body = f"""
<rect width="{W}" height="{h}" rx="14" fill="{PAPER}"/>
<text class="f" {d(1.9)} x="40" y="58" font-family="{MONO}" font-size="12" letter-spacing="1" fill="{MUTED}">THE LAST 53 WEEKS ON GITHUB</text>
<text class="r" {d(2.0)} x="38" y="114" font-family="{SERIF}" font-size="52" fill="{INK}">{data["total_contributions"]:,} <tspan font-style="italic">contributions</tspan></text>
{''.join(bars)}
{''.join(side)}
"""
    write("activity.svg", svg(W, h, body, ["serif", "serif-i", "sans", "mono"],
                              f'{data["total_contributions"]:,} contributions in the last 53 weeks, {cs}-day streak'))


# ---- 4 · repo cards (2 rows of 3) ---------------------------------------------
REPO_W, REPO_H = 880 / 3 - 8, 176
REPO_ROWS = [
    [
        {
            "slug": "NoteForge-AI",
            "card_id": "noteforge-ai",
            "title": "NoteForge AI",
            "desc": "Native desktop app (Tauri v2, Rust, SQLite) with React, Ollama and Gemini 2.5 Flash.",
            "lang": "TypeScript",
            "meta_kind": "stars_or_fallback",
            "meta_fallback": "TS · Tauri · RAG",
            "color": TECH,
        },
        {
            "slug": "athena-end-to-end-ai-agent",
            "card_id": "athena",
            "title": "Athena",
            "desc": "Desktop AI assistant with VRM avatar, local Whisper voice, and MCP tools.",
            "lang": "TypeScript",
            "meta_kind": "stars_or_fallback",
            "meta_fallback": "TS · Voice · MCP",
            "color": STUDIO,
        },
        {
            "slug": "jalsakhi-ai-powered-precision-agriculture-platform",
            "card_id": "jalsakhi",
            "title": "JalSakhi",
            "desc": "Precision-ag platform: 3 ML services, LangChain tool calling, FastAPI.",
            "lang": "TypeScript",
            "meta_kind": "live_forks",
            "meta_fallback": "TS · live · 4 forks",
            "color": LEARN,
        },
    ],
    [
        {
            "slug": "flowframex-releases",
            "card_id": "flowframex",
            "title": "Flowframex",
            "desc": "Desktop app with public binary releases and OTA update manifests.",
            "lang": "Desktop",
            "meta_kind": "release",
            "meta_fallback": "v1.1.0 · OTA",
            "color": TECH,
        },
        {
            "slug": "create-e2e-saas",
            "card_id": "create-e2e-saas",
            "title": "create-e2e-saas",
            "desc": "CLI scaffolding MERN auth with JWT, OTP and email verification.",
            "lang": "JS",
            "meta_kind": "npm_stars",
            "meta_fallback": "JS · npm · * 1",
            "color": STUDIO,
        },
        {
            "slug": "Wcareer",
            "card_id": "wcareer",
            "title": "Wcareer",
            "desc": "AI career platform for mock interviews, resumes and roadmaps.",
            "lang": "JS",
            "meta_kind": "stars_forks",
            "meta_fallback": "JS · * 2 · 4 forks",
            "color": LEARN,
        },
    ],
]


def format_repo_meta(repo, stats):
    info = stats.get("repos", {}).get(repo["slug"], {})
    stars = int(info.get("stars", 0))
    forks = int(info.get("forks", 0))
    kind = repo.get("meta_kind", "stars_or_fallback")

    if kind == "live_forks":
        return f"TS · live · {forks} fork{'s' if forks != 1 else ''}" if forks else "TS · live"
    if kind == "release":
        ver = safe_text(stats.get("flowframex_version", ""))
        return f"{ver} · OTA" if ver else repo["meta_fallback"]
    if kind == "npm_stars":
        return f"{repo['lang']} · npm · * {stars}" if stars else f"{repo['lang']} · npm"
    if kind == "stars_forks":
        parts = [repo["lang"]]
        if stars:
            parts.append(f"* {stars}")
        if forks:
            parts.append(f"{forks} fork{'s' if forks != 1 else ''}")
        return " · ".join(parts) if len(parts) > 1 else repo["meta_fallback"]
    return f"{repo['lang']} · * {stars}" if stars else repo["meta_fallback"]


def repo_card(col, row_idx, repo, stats):
    delay = 4.6 + (row_idx * 3 + col) * 0.12
    title = safe_text(repo["title"])
    desc = safe_text(repo["desc"])
    meta = safe_text(format_repo_meta(repo, stats))
    color = repo["color"]
    card_id = repo["card_id"]
    body = f"""
<rect width="{REPO_W}" height="{REPO_H}" rx="14" fill="{PAPER}"/>
<g class="r" {d(delay)}>
  <rect x="24" y="30" width="8" height="8" rx="2" fill="{color}"/>
  <text x="40" y="39" font-family="{SANS}" font-weight="600" font-size="18" fill="{INK}">{escape(title)}</text>
  {text_lines(24, 72, wrap(desc, 34), 21, f'font-family="{SANS}" font-size="14" fill="{INK_SOFT}"')}
  <text x="24" y="{REPO_H - 24}" font-family="{MONO}" font-size="12" fill="{MUTED}">{escape(meta)}</text>
</g>
"""
    write(f"repo-{card_id}.svg", svg(REPO_W, REPO_H, body, ["sans", "sans-b", "mono"], f"{title}: {desc}",
                                     left=4 * col, right=8 - 4 * col))


def section_title(filename, text, italic, theme, delay=4.4):
    fg = "#e6edf3" if theme == "dark" else INK
    body = (
        f'<text class="r" {d(delay)} x="2" y="46" font-family="{SERIF}" font-size="34" fill="{fg}">{escape(text)} '
        f'<tspan font-style="italic">{escape(italic)}</tspan></text>'
    )
    write(f"{filename}-{theme}.svg", svg(W, 64, body, ["serif", "serif-i"], f"{text} {italic}", bottom=0))


# ---- 5 · latest writing card --------------------------------------------------
def writing_card(stats):
    blog = stats.get("blog", {})
    total = int(blog.get("total_posts", 0))
    posts = blog.get("latest", [])[:3]
    if not posts:
        return
    h = 74 + len(posts) * 64 + 12
    accents = [TECH, STUDIO, LEARN]
    rows_svg = []
    for i, post in enumerate(posts):
        y_top = 74 + i * 64
        delay = 5.55 + i * 0.12
        title = truncate_words(post.get("title", ""), 66)
        cat = safe_text(post.get("category", "Article")).upper()
        date = safe_text(post.get("date", ""))
        rt = safe_text(post.get("read_time", "")).replace(" read", "")
        right_meta = " · ".join(p for p in (date, rt) if p)
        rows_svg.append(
            f'<g class="r" {d(delay)}>'
            f'<rect x="40" y="{y_top + 16}" width="8" height="8" rx="2" fill="{accents[i % 3]}"/>'
            f'<text x="58" y="{y_top + 25}" font-family="{SANS}" font-weight="600" font-size="16" fill="{INK}">{escape(title)}</text>'
            f'<text x="58" y="{y_top + 45}" font-family="{MONO}" font-size="10.5" letter-spacing="0.8" fill="{MUTED}">{escape(cat)}</text>'
            f'<text x="{W - 40}" y="{y_top + 25}" text-anchor="end" font-family="{MONO}" font-size="11.5" fill="{MUTED}">{escape(right_meta)}</text>'
            f'</g>'
        )
        if i < len(posts) - 1:
            rows_svg.append(
                f'<rect class="f" {d(delay)} x="40" y="{y_top + 62}" width="{W - 80}" height="1" fill="{RULE}"/>'
            )

    badge = f"{total} ARTICLES" if total else "ALL ARTICLES"
    body = f"""
<rect width="{W}" height="{h}" rx="14" fill="{PAPER}"/>
<g class="f" {d(5.45)}>
  <text x="40" y="46" font-family="{MONO}" font-size="12" letter-spacing="1" fill="{MUTED}">SAMEERBAGUL.COM/BLOG</text>
  <text x="{W - 58}" y="46" text-anchor="end" font-family="{MONO}" font-size="12" letter-spacing="1" fill="{INK}">{escape(badge)}</text>
  <text class="nu" x="{W - 40}" y="46" text-anchor="end" font-family="{MONO}" font-size="13" fill="{TECH}">&#8599;</text>
  <rect x="40" y="64" width="{W - 80}" height="1" fill="{RULE}"/>
</g>
{''.join(rows_svg)}
"""
    write(
        "writing.svg",
        svg(
            W,
            h,
            body,
            ["sans", "sans-b", "mono"],
            f"Latest writing from sameerbagul.com/blog: {total} AI systems and engineering articles",
        ),
    )


# ---- 6 · blue contribution graph ----------------------------------------------
BLUE = [PAPER_DEEP, "#c8d3ff", "#94a8ff", "#6280ff", TECH, "#1a3be0"]


def level_for(c):
    return 0 if c == 0 else 1 if c <= 5 else 2 if c <= 15 else 3 if c <= 30 else 4 if c <= 50 else 5


def heatmap(data):
    days = data["days"]
    first = datetime.date.fromisoformat(days[0]["date"])
    lead = (first.weekday() + 1) % 7  # sunday = 0
    cell, step, gx, gy = 12, 15, 44, 96
    cells, months, seen = [], [], set()
    for i, day in enumerate(days):
        k = i + lead
        col, row = divmod(k, 7)
        date = datetime.date.fromisoformat(day["date"])
        if date.day <= 7 and (date.year, date.month) not in seen and row == 0:
            seen.add((date.year, date.month))
            months.append((col, date.strftime("%b")))
        c = day["count"]
        delay = 1.0 + col * 0.03 + row * 0.02
        cells.append(
            f'<rect class="p" style="animation-delay:{delay:.2f}s" x="{gx + col * step}" y="{gy + row * step}" '
            f'width="{cell}" height="{cell}" rx="3" fill="{BLUE[level_for(c)]}">'
            f'<title>{day["date"]}: {c} contribution{"s" if c != 1 else ""}</title></rect>'
        )
    ncols = (len(days) + lead + 6) // 7
    right = gx + ncols * step - 3
    labels = "".join(
        f'<text x="{gx + col * step}" y="{gy + 7 * step + 16}" font-family="{MONO}" font-size="11" fill="{MUTED}">{m}</text>'
        for col, m in months if col < ncols - 12
    )
    legend_x = right - len(BLUE) * 14
    legend = "".join(
        f'<rect x="{legend_x + i * 14}" y="{gy + 7 * step + 6}" width="11" height="11" rx="2.5" fill="{c}"/>'
        for i, c in enumerate(BLUE)
    )
    h = gy + 7 * step + 44
    body = f"""
<rect width="{W}" height="{h}" rx="14" fill="{PAPER}"/>
<text class="r" {d(0.8)} x="42" y="62" font-family="{SERIF}" font-size="34" fill="{INK}">Every day, <tspan font-style="italic" fill="{TECH}">in blue</tspan></text>
<text class="f" {d(0.8)} x="{right}" y="60" text-anchor="end" font-family="{MONO}" font-size="12" letter-spacing="1" fill="{MUTED}">REFRESHED DAILY</text>
{''.join(cells)}
<g class="f" {d(2.4)}>{labels}
<text x="{legend_x - 8}" y="{gy + 7 * step + 16}" text-anchor="end" font-family="{MONO}" font-size="11" fill="{MUTED}">less</text>
{legend}
<text x="{legend_x + len(BLUE) * 14 + 2}" y="{gy + 7 * step + 16}" font-family="{MONO}" font-size="11" fill="{MUTED}">more</text></g>
"""
    write("heatmap.svg", svg(W, h, body, ["serif", "serif-i", "mono"],
                             f'Contribution graph: {data["total_contributions"]:,} contributions in the last 53 weeks'))


if __name__ == "__main__":
    with open(DATA, encoding="utf-8") as fh:
        data = json.load(fh)
    stats = load_site_stats()
    public_repos = int(stats.get("github", {}).get("public_repos", 143))
    blog_posts = int(stats.get("blog", {}).get("total_posts", 14))

    hero()
    tile("ship", "SHIP", TECH, "#ffffff", str(public_repos), "repos",
         "Revcloud today. Also Dimakh, Bug0, 100K+ leads, and 25+ apps shipped.", 3.1, 0)
    tile("win", "WIN", STUDIO, "#ffffff", "2x", "national",
         "InnovateYou '25 winner, Hackathon 4.0 1st, SIH '24 runner-up.", 3.35, 1)
    tile("write", "WRITE", LEARN, INK, str(blog_posts), "posts",
         "Deep dives on AI security, agents, RAG, and edge LLM systems.", 3.6, 2)
    activity(data)
    for row_idx, row in enumerate(REPO_ROWS):
        for col, repo in enumerate(row):
            repo_card(col, row_idx, repo, stats)
    section_title("title-coding", "What I'm", "building", "dark", delay=4.4)
    section_title("title-coding", "What I'm", "building", "light", delay=4.4)
    section_title("title-writing", "Latest", "writing", "dark", delay=5.35)
    section_title("title-writing", "Latest", "writing", "light", delay=5.35)
    writing_card(stats)
    heatmap(data)
