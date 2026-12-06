"""Visual layer: themes, CSS, hero banner, live agent-flow diagram, chips and HTML helpers."""
import streamlit as st

GITHUB = "https://github.com/yogesh065/voice-health-coach-demo"
LINKEDIN = "https://www.linkedin.com/in/yogesh-mane-69a47b247"

# name: (accent A, accent B, hero gradient 1, 2, 3)
THEMES = {
    "Violet": ("#7C5CFF", "#22D3EE", "#1b1f4b", "#2a1f63", "#0f3d57"),
    "Ocean": ("#2563EB", "#06B6D4", "#0b2447", "#19376d", "#0a4a5c"),
    "Forest": ("#10B981", "#84CC16", "#0d2b22", "#14532d", "#1a3d2e"),
    "Sunset": ("#F97316", "#EC4899", "#3b1d12", "#5b1f3a", "#4a2a12"),
    "Rose": ("#F43F5E", "#A855F7", "#3a1020", "#4a1d55", "#2e1a4a"),
}

CSS_BASE = """<style>
.block-container {padding-top: 1.1rem; max-width: 1320px;}
.hero {border-radius: 20px; padding: 24px 30px; margin-bottom: 12px;
  background: linear-gradient(135deg, __H1__ 0%, __H2__ 45%, __H3__ 100%);
  border: 1px solid rgba(255,255,255,.09); box-shadow: 0 10px 40px rgba(0,0,0,.35);}
.hero h1 {font-size: 2.0rem; margin: 0 0 6px 0; padding: 0; line-height: 1.15;
  background: linear-gradient(90deg, #ffffff, __B__);
  -webkit-background-clip: text; -webkit-text-fill-color: transparent;}
.hero p {color: #dbe4ff; margin: 0 0 12px 0; font-size: 1.0rem;}
.hero a {color: __B__; text-decoration: none; font-weight: 600; margin-right: 16px;}
.badge {display: inline-block; padding: 4px 11px; margin: 0 6px 6px 0; border-radius: 999px;
  font-size: .78rem; background: rgba(255,255,255,.09); border: 1px solid rgba(255,255,255,.15); color: #e0e7ff;}
.flowwrap {border: 1px solid #222a4d; border-radius: 16px; padding: 10px 14px; margin: 8px 0 12px 0;
  background: rgba(20,27,52,.6);}
.flowtitle {font-size: .78rem; color: #8b95c0; margin-bottom: 6px; letter-spacing: .04em; text-transform: uppercase;}
.flow {display: flex; flex-wrap: wrap; gap: 8px; align-items: center;}
.node {padding: 6px 11px; border-radius: 12px; font-size: .82rem; background: #141B34;
  border: 1px solid #2a3358; color: #aab4d8; transition: all .25s;}
.node.soft {border-color: #1f6f5b; color: #7ee0c3;}
.node.on {background: linear-gradient(135deg, __A__, __B__); color: #fff; border-color: transparent;
  box-shadow: 0 0 18px __A__; animation: pulse 1.8s ease-in-out infinite;}
.group {display: inline-flex; flex-wrap: wrap; gap: 6px; padding: 6px; border: 1px dashed #2a3358; border-radius: 14px;}
.arrow {color: #586089;}
.banner {border-radius: 14px; padding: 10px 14px; margin: 10px 0 6px 0; font-weight: 600;
  background: linear-gradient(135deg, rgba(255,255,255,.07), rgba(255,255,255,.03));
  border: 1px solid __A__;}
.insight {padding: 8px 12px; border-radius: 12px; margin: 6px 0; border: 1px solid #252d52;
  background: rgba(20,27,52,.6); font-size: .92rem;}
.insight.warn {border-color: #a8742a; background: rgba(168,116,42,.14);}
.insight.good {border-color: #1f6f5b; background: rgba(31,111,91,.14);}
.chip {display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: .74rem; font-weight: 700; margin: 0 0 4px 4px;}
.chip.good {background: rgba(16,185,129,.18); color: #6ee7b7;}
.chip.info {background: rgba(96,165,250,.18); color: #93c5fd;}
.chip.warn {background: rgba(245,158,11,.18); color: #fcd34d;}
.chip.bad {background: rgba(239,68,68,.20); color: #fca5a5;}
.tokens {font-size: .8rem; color: #9aa5cf;}
@keyframes pulse {0%,100% {transform: scale(1);} 50% {transform: scale(1.05);}}
@media (prefers-reduced-motion: reduce) {.node.on {animation: none;}}
@media (max-width: 640px) {.hero {padding: 16px;} .hero h1 {font-size: 1.4rem;} .node {font-size: .74rem; padding: 5px 8px;}}
[data-testid="stChatMessage"] {border-radius: 16px; border: 1px solid rgba(255,255,255,.07);
  background: rgba(255,255,255,.03); padding: 12px 16px;}
[data-testid="stMetric"] {padding: 2px 4px;}
.stTabs [data-baseweb="tab"] {font-weight: 600; padding: 8px 16px;}
.stTabs [aria-selected="true"] {color: __A__ !important;}
.stTabs [data-baseweb="tab-highlight"] {background-color: __A__ !important;}
.stButton > button, .stDownloadButton > button {border-radius: 12px;}
.stButton > button:hover, .stDownloadButton > button:hover {border-color: __A__; color: __A__;}
</style>"""


def palette(theme: str = "Violet"):
    t = THEMES.get(theme, THEMES["Violet"])
    return t[0], t[1]


def inject(theme: str = "Violet"):
    a, b, h1, h2, h3 = THEMES.get(theme, THEMES["Violet"])
    css = (CSS_BASE.replace("__A__", a).replace("__B__", b)
           .replace("__H1__", h1).replace("__H2__", h2).replace("__H3__", h3))
    st.markdown(css, unsafe_allow_html=True)


def hero():
    badges = ["Google ADK", "6 agents", "Agent skills", "Voice + text", "Propose-then-commit",
              "Guardrails", "Tracing", "Token and cost meter", "Privacy shield", "10-day memory", "Free tier"]
    b = "".join(f'<span class="badge">{x}</span>' for x in badges)
    html = (
        '<div class="hero"><h1>🩺 Voice + Text Health Coach</h1>'
        '<p>Talk or type. Agents only propose changes, and nothing is saved until you approve it. Dummy data only.</p>'
        f'{b}<div style="margin-top:6px">'
        f'<a href="{GITHUB}" target="_blank">GitHub repo</a>'
        f'<a href="{LINKEDIN}" target="_blank">LinkedIn</a></div></div>'
    )
    st.markdown(html, unsafe_allow_html=True)


def banner(text: str):
    st.markdown(f'<div class="banner">{text}</div>', unsafe_allow_html=True)


def insight(icon: str, text: str, level: str = "info"):
    st.markdown(f'<div class="insight {level}">{icon} {text}</div>', unsafe_allow_html=True)


def chip(text: str, level: str = "info"):
    st.markdown(f'<span class="chip {level}">{text}</span>', unsafe_allow_html=True)


def tokens_line(text: str):
    st.markdown(f'<div class="tokens">{text}</div>', unsafe_allow_html=True)


def flow(active=None, privacy_on=True):
    """Live diagram. Agents that ran for the last reply glow."""
    active = set(active or [])
    if "single agent" in active:
        active.add("coach")

    def node(label, key=None, soft=False):
        cls = "node" + (" on" if key and key in active else "") + (" soft" if soft else "")
        return f'<span class="{cls}">{label}</span>'

    arrow = '<span class="arrow">\u279c</span>'
    spec = [("🥗 nutrition", "nutrition_agent"), ("💊 medication", "medication_agent"),
            ("🧘 wellbeing", "wellbeing_agent"), ("📈 vitals", "vitals_agent"),
            ("😴 lifestyle", "lifestyle_agent")]
    group = '<span class="group">' + "".join(node(label, key) for label, key in spec) + "</span>"
    html = (
        '<div class="flowwrap"><div class="flowtitle">Live request flow</div><div class="flow">'
        + node("🎙️ You") + arrow
        + node("🔒 Privacy shield", soft=privacy_on) + arrow
        + node("🚨 Emergency screen", soft=True) + arrow
        + node("🧭 coach", "coach") + arrow
        + group + arrow
        + node("✅ Approve gate", soft=True) + arrow
        + node("💬 Reply")
        + "</div></div>"
    )
    st.markdown(html, unsafe_allow_html=True)
