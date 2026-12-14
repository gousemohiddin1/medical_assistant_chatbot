"""The look of the page, taken from the Orca web UI (rag-for-unstructured-data-altgan2/web/orca).

Colours, gradient, radius and shadows follow Orca's tokens (web/orca/src/styles/tailwind.css and
tailwind.config.ts). Everything here is plain strings so it can be tested without a browser. Text
that came from a person or from the book is always escaped before it goes into HTML.
"""

import html

# Orca's colour tokens: "r g b" so they can be used with an alpha, e.g. rgb(var(--brand) / .4)
LIGHT = {
    "bg": "246 247 251",
    "surface": "255 255 255",
    "surface-2": "241 243 249",
    "line": "226 230 240",
    "fg": "17 24 39",
    "muted": "100 110 130",
    "brand": "79 70 229",
    "brand-soft": "238 240 255",
    "violet": "124 58 237",
    "cyan": "6 182 212",
    "shadow": "30 41 90",
}
DARK = {
    "bg": "9 11 20",
    "surface": "17 21 36",
    "surface-2": "26 31 51",
    "line": "40 47 74",
    "fg": "232 236 247",
    "muted": "139 150 176",
    "brand": "129 140 248",
    "brand-soft": "30 34 72",
    "violet": "167 139 250",
    "cyan": "34 211 238",
    "shadow": "0 0 0",
}

# What the starter cards ask. Plain textbook questions: no patient details, and the first two show
# a written answer and the brand-name note.
STARTERS = [
    ("What are the classic symptoms of appendicitis?", "A quick look-up with its page"),
    ("What's the Zyvox dose for MRSA pneumonia?", "Brand names are matched to the book's name"),
    ("What are the symptoms and the treatment of gout?", "A two-part question, with sources"),
    ("How is acute pancreatitis treated?", "Treatment as the book describes it"),
]

TAGLINE = "Answers come from the Merck Manual, with the page they were found on."


def tokens(theme: str | None) -> str:
    """The CSS custom properties for the "light" or "dark" palette (anything else is light)."""
    palette = DARK if theme == "dark" else LIGHT
    return ":root{" + ";".join(f"--{name}:{value}" for name, value in palette.items()) + "}"


CSS = """
:root{
  --brand-gradient:linear-gradient(135deg,#4f46e5 0%,#7c3aed 55%,#06b6d4 120%);
  --brand-text:linear-gradient(90deg,#6366f1,#a855f7,#06b6d4);
  --card:0 1px 2px rgb(var(--shadow)/.06),0 4px 16px rgb(var(--shadow)/.06);
  --pop:0 8px 30px rgb(var(--shadow)/.18);
  --glow:0 6px 24px rgb(99 102 241/.35);
}
.gradient-text{background:var(--brand-text);-webkit-background-clip:text;background-clip:text;
  -webkit-text-fill-color:transparent;color:transparent}
@keyframes rise{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
@media (prefers-reduced-motion:reduce){*{animation-duration:.01ms!important;transition-duration:.01ms!important}}

/* page */
[data-testid="stMain"] .block-container{max-width:52rem;padding-top:1.5rem;padding-bottom:6rem}
h1{font-weight:700!important;letter-spacing:-.02em;font-size:1.7rem!important;padding-bottom:.2rem!important}
[data-testid="stSidebar"]{border-right:1px solid rgb(var(--line))}

/* brand, hero */
.orca-logo{display:inline-flex;align-items:center;justify-content:center;flex:none;
  width:var(--logo,32px);height:var(--logo,32px);border-radius:28%;background:var(--brand-gradient);
  color:#fff;box-shadow:var(--glow)}
.orca-logo{position:relative}
.orca-logo::before,.orca-logo::after{content:"";position:absolute;left:50%;top:50%;background:#fff;
  border-radius:999px;transform:translate(-50%,-50%)}
.orca-logo::before{width:13%;height:54%}
.orca-logo::after{width:54%;height:13%}
.orca-brand{display:flex;align-items:center;gap:.65rem;font-weight:700;letter-spacing:-.01em}
.orca-brand small{display:block;font-weight:500;font-size:.72rem;color:rgb(var(--muted))}
.orca-hero{position:relative;text-align:center;padding:2.2rem 0 1rem;animation:rise .25s ease-out both}
.orca-hero .orca-logo{--logo:56px;margin:0 auto}
.orca-hero h2{margin:1.3rem 0 0;font-size:2rem;font-weight:700;letter-spacing:-.02em;line-height:1.2}
.orca-hero p{margin:.7rem auto 0;max-width:36rem;color:rgb(var(--muted))}
.orca-hero::before,.orca-hero::after{content:"";position:absolute;z-index:-1;border-radius:50%;filter:blur(64px);pointer-events:none}
.orca-hero::before{left:6%;top:4%;width:14rem;height:14rem;background:rgb(99 102 241/.20)}
.orca-hero::after{right:6%;bottom:0;width:15rem;height:15rem;background:rgb(34 211 238/.18)}

/* starter cards (buttons inside the keyed container "starters") */
.st-key-starters button{width:100%;min-height:5.4rem;justify-content:flex-start;text-align:left;
  border:1px solid rgb(var(--line));border-radius:1rem;background:rgb(var(--surface)/.85);
  box-shadow:var(--card);transition:transform .15s ease-out,border-color .15s,box-shadow .15s;padding:.8rem 1rem}
.st-key-starters button:hover{transform:translateY(-2px);border-color:rgb(var(--brand)/.55);box-shadow:var(--pop)}
.st-key-starters button>div,.st-key-starters button div[data-testid="stMarkdownContainer"]{width:100%;text-align:left}
.st-key-starters button p{font-size:.92rem;font-weight:600;line-height:1.35;white-space:normal;
  overflow:visible;text-overflow:clip}
.st-key-starters button small{font-weight:400;opacity:.7}

/* the conversation */
.orca-user{display:flex;justify-content:flex-end;margin:1.1rem 0 .3rem;animation:rise .25s ease-out both}
.orca-bubble{max-width:85%;white-space:pre-wrap;overflow-wrap:anywhere;color:#fff;font-size:.95rem;line-height:1.6;
  padding:.65rem 1rem;border-radius:1rem 1rem .3rem 1rem;background:var(--brand-gradient);box-shadow:var(--glow)}
.orca-assistant-head{display:flex;align-items:center;gap:.6rem;margin:.9rem 0 .35rem;font-size:.82rem;
  font-weight:600;color:rgb(var(--muted))}
.orca-assistant-head .orca-logo{--logo:28px}
[class*="st-key-reply-"]{animation:rise .25s ease-out both}

/* cards: bordered containers, expanders, the why table */
[data-testid="stVerticalBlockBorderWrapper"]{border-radius:1rem;border-color:rgb(var(--line));
  background:rgb(var(--surface));box-shadow:var(--card)}
[data-testid="stVerticalBlockBorderWrapper"] [data-testid="stVerticalBlockBorderWrapper"]{box-shadow:none;
  background:rgb(var(--surface-2)/.6)}
[data-testid="stExpander"]{border-radius:1rem;border-color:rgb(var(--line));background:rgb(var(--surface))}
[data-testid="stAlert"]{border-radius:.9rem}
blockquote{margin:.5rem 0;border-left:4px solid rgb(var(--brand)/.5);background:rgb(var(--brand-soft)/.6);
  padding:.35rem .9rem;border-radius:0 .6rem .6rem 0;color:rgb(var(--fg));line-height:1.65}

/* sources */
.orca-source{display:flex;align-items:center;gap:.7rem;margin:.9rem 0 .2rem}
.orca-badge{display:inline-flex;align-items:center;justify-content:center;flex:none;width:1.75rem;height:1.75rem;
  border-radius:.5rem;background:var(--brand-gradient);color:#fff;font-size:.75rem;font-weight:700}
.orca-source b{display:block;font-size:.88rem;line-height:1.25}
.orca-chip{display:inline-block;margin-top:.1rem;padding:.05rem .55rem;border-radius:999px;font-size:.72rem;
  font-weight:600;color:rgb(var(--brand));background:rgb(var(--brand-soft))}

/* primary buttons carry the brand gradient, as Orca's active controls do */
[data-testid="stBaseButton-primary"]{background:var(--brand-gradient);border:0;color:#fff;box-shadow:var(--glow);
  transition:filter .15s,transform .15s}
[data-testid="stBaseButton-primary"]:hover{filter:brightness(1.1);color:#fff}
[data-testid="stBaseButton-primary"]:active{transform:scale(.97)}

/* sidebar */
.orca-side-title{margin:1.2rem 0 .4rem;font-size:.72rem;font-weight:600;letter-spacing:.07em;
  text-transform:uppercase;color:rgb(var(--muted))}
.orca-history{margin:0;padding:0;list-style:none}
.orca-history li{padding:.4rem .6rem;margin:.15rem 0;border-radius:.6rem;font-size:.85rem;
  background:rgb(var(--surface-2));overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.orca-status{display:flex;flex-wrap:wrap;gap:.35rem}
.orca-status span{padding:.1rem .6rem;border-radius:999px;font-size:.72rem;font-weight:600;
  border:1px solid rgb(var(--line));background:rgb(var(--surface-2));color:rgb(var(--muted))}
.orca-status span.on{color:rgb(var(--brand));background:rgb(var(--brand-soft));border-color:rgb(var(--brand)/.35)}

/* composer */
[data-testid="stChatInput"]{border-radius:1rem;box-shadow:var(--pop)}
[data-testid="stChatInput"]:focus-within{box-shadow:0 0 0 4px rgb(var(--brand)/.15),var(--pop)}
"""


def stylesheet(theme: str | None = None) -> str:
    """The whole <style> block: the palette for the theme, then the rules."""
    return f"<style>{tokens(theme)}{CSS}</style>"


def logo_html(size: int = 32) -> str:
    return f'<span class="orca-logo" style="--logo:{size}px" aria-hidden="true"></span>'


def brand_html(title: str, subtitle: str) -> str:
    return (
        f'<div class="orca-brand">{logo_html(36)}'
        f"<div>{html.escape(title)}<small>{html.escape(subtitle)}</small></div></div>"
    )


def hero_html() -> str:
    return (
        '<div class="orca-hero">'
        f"{logo_html(56)}"
        '<h2>Ask the <span class="gradient-text">reference book</span></h2>'
        f"<p>{html.escape(TAGLINE)}</p></div>"
    )


def user_bubble_html(text: str) -> str:
    """What the person typed, escaped, right-aligned on a gradient bubble."""
    return f'<div class="orca-user"><div class="orca-bubble">{html.escape(text)}</div></div>'


def assistant_head_html(name: str) -> str:
    return f'<div class="orca-assistant-head">{logo_html(28)}<span>{html.escape(name)}</span></div>'


def source_html(index: int, doc_name: str, where: str) -> str:
    """A source header: a numbered badge, the document name and a page chip."""
    return (
        f'<div class="orca-source"><span class="orca-badge">{index}</span>'
        f'<div><b>{html.escape(doc_name)}</b><span class="orca-chip">{html.escape(where)}</span></div></div>'
    )


def history_html(questions: list[str]) -> str:
    """The questions asked in this browser session, newest last. Escaped and shortened."""
    items = "".join(f"<li>{html.escape(q[:80])}</li>" for q in questions)
    return f'<div class="orca-side-title">This session</div><ul class="orca-history">{items}</ul>'


def status_html(chips: list[tuple[str, bool]]) -> str:
    """Small status pills for the sidebar: (label, highlighted)."""
    spans = "".join(
        f'<span class="{"on" if on else ""}">{html.escape(label)}</span>' for label, on in chips
    )
    return f'<div class="orca-side-title">Status</div><div class="orca-status">{spans}</div>'
