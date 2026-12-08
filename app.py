import hashlib
import html
import os
import re
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # make `core/` importable on any host

import streamlit as st

from core import ingest, llm, retrieval, store, studio

st.set_page_config(page_title="NexusNote", page_icon="🧠", layout="wide", initial_sidebar_state="auto")

st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
html, body, .stApp { font-family: 'Inter', sans-serif; }
.stApp {
  background: radial-gradient(circle at 15% 15%, rgba(99,102,241,.16), transparent 35%),
              radial-gradient(circle at 85% 20%, rgba(6,182,212,.14), transparent 35%),
              radial-gradient(circle at 50% 85%, rgba(236,72,153,.11), transparent 40%), #070b14 !important;
  background-attachment: fixed;
}
#MainMenu, footer { visibility: hidden; }
header[data-testid="stHeader"] { background: transparent; }
section[data-testid="stSidebar"] { background: rgba(10,15,30,.96) !important; border-right: 1px solid rgba(129,140,248,.25); }
@keyframes gradientShift { 0%{background-position:0% 50%} 50%{background-position:100% 50%} 100%{background-position:0% 50%} }
@keyframes floatPulse { 0%,100%{transform:translateY(0)} 50%{transform:translateY(-4px)} }
.hero-box { position: relative; padding: 1.3rem 1.6rem; border-radius: 18px; overflow: hidden; margin-bottom: 1rem;
  background: linear-gradient(135deg, rgba(15,23,42,.94), rgba(30,27,75,.9)); border: 1px solid rgba(129,140,248,.45);
  box-shadow: 0 12px 35px rgba(0,0,0,.5); }
.hero-box::before { content:""; position:absolute; top:0; left:0; right:0; height:3px;
  background: linear-gradient(90deg,#6366f1,#06b6d4,#ec4899,#6366f1); background-size:300% 300%; animation: gradientShift 6s ease infinite; }
.hero-title { font-size: 1.7rem; font-weight: 800; margin: 0;
  background: linear-gradient(90deg,#fff,#c7d2fe,#67e8f9); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }
.hero-sub { color: #e2e8f0; font-size: .92rem; margin: .35rem 0 .75rem 0; }
.badge-row { display: flex; flex-wrap: wrap; gap: .45rem; }
.pill-badge { padding: .25rem .7rem; border-radius: 999px; font-size: .76rem; font-weight: 600; color: #e0e7ff;
  background: rgba(99,102,241,.24); border: 1px solid rgba(165,180,252,.45); }
.pill-badge.cyan { background: rgba(6,182,212,.22); border-color: rgba(103,232,249,.45); color: #cffafe; }
.stTabs [data-baseweb="tab-list"] { gap:.4rem; background: rgba(15,23,42,.88); padding:.42rem; border-radius:14px;
  border:1px solid rgba(148,163,184,.28); overflow-x:auto; flex-wrap:nowrap; }
.stTabs [data-baseweb="tab"] { border-radius:10px; padding:.5rem .95rem; font-weight:600; font-size:.88rem; white-space:nowrap; }
.stTabs [aria-selected="true"] { background: linear-gradient(135deg,#4f46e5,#0891b2) !important; color:#fff !important;
  box-shadow: 0 4px 14px rgba(79,70,229,.45); }
.stTabs [data-baseweb="tab-highlight"], .stTabs [data-baseweb="tab-border"] { display: none; }
.stButton > button, .stDownloadButton > button { width: 100%; border-radius: 11px; font-weight: 600; color: #fff;
  border: 1px solid rgba(129,140,248,.45); background: linear-gradient(135deg,#4f46e5,#0e7490); transition: all .2s ease; }
.stButton > button:hover, .stDownloadButton > button:hover { transform: translateY(-1px); border-color:#38bdf8;
  box-shadow: 0 6px 20px rgba(56,189,248,.35); color:#fff; }
div[data-testid="stExpander"] { background: rgba(15,23,42,.85); border: 1px solid rgba(129,140,248,.35); border-radius: 12px; }
div[data-testid="stChatMessage"] { background: rgba(17,25,40,.7); border: 1px solid rgba(99,102,241,.25); border-radius: 14px; }
section[data-testid="stFileUploaderDropzone"] { background: rgba(15,23,42,.9); border: 1.5px dashed #38bdf8; border-radius: 14px; }
.flashcard { background: linear-gradient(145deg, rgba(30,41,59,.95), rgba(15,23,42,.98)); border: 1.5px solid rgba(56,189,248,.55);
  border-radius: 20px; padding: 2rem 1.5rem; text-align: center; min-height: 200px; display: flex; flex-direction: column;
  justify-content: center; box-shadow: 0 15px 35px rgba(0,0,0,.45); animation: floatPulse 5s ease-in-out infinite; margin: .75rem 0 1rem 0; }
.flashcard .tag { font-size:.74rem; text-transform:uppercase; letter-spacing:.12em; color:#38bdf8; font-weight:700; margin-bottom:.7rem; }
.flashcard .txt { font-size: 1.18rem; font-weight: 600; line-height: 1.55; color: #fff; }
.quote { border-left: 3px solid #6366f1; padding: .2rem .8rem; margin: .3rem 0; color: #cbd5e1; font-size: .92rem; }
@media (max-width: 768px) {
  .block-container { padding: .9rem .7rem !important; }
  .hero-title { font-size: 1.3rem; } .hero-sub { font-size: .82rem; }
  .stTabs [data-baseweb="tab"] { padding: .42rem .68rem; font-size: .78rem; }
  .stButton > button, .stDownloadButton > button { min-height: 44px; }
}
</style>
""",
    unsafe_allow_html=True,
)

LANGS = ["English", "Spanish", "French", "German", "Portuguese", "Arabic", "Hindi", "Urdu", "Chinese", "Japanese"]

PERSONAS = {
    "Precise research analyst": "You are a precise research analyst. Be concise and factual.",
    "Strict university tutor": "You are a strict university tutor. Explain step by step and point out common mistakes.",
    "Executive briefer": "You are an executive briefer. Lead with the answer, then 3-5 bullet points.",
    "Exam question predictor": "You are an exam-setter. Answer, then list 2 likely exam questions on the topic.",
}

# ============================================================================ state
S = st.session_state
if "nbs" not in S:
    first = store.sample_notebook()
    S.nbs, S.active = {first["id"]: first}, first["id"]
    S.calls, S.up_gen, S.rs_gen, S.flash = 0, 0, 0, []


def secret(name: str) -> str:
    try:
        return str(st.secrets.get(name, "") or "").strip()
    except Exception:
        return ""


def get_key() -> str:
    return (S.get("user_key") or "").strip() or secret("OPENROUTER_API_KEY") or os.environ.get("OPENROUTER_API_KEY", "")


@st.cache_data(ttl=3600, show_spinner=False)
def cached_models():
    try:
        return llm.list_free_models()
    except Exception:
        return []


models = cached_models()
model_ids = [m["id"] for m in models] or ["openrouter/free"]
model_info = {m["id"]: m for m in models}
vision_model = next((m["id"] for m in models if m["vision"]), None)
S.setdefault("model", model_ids[0])
if S.model not in model_ids:
    S.model = model_ids[0]


def need_key():
    key = get_key()
    if not key:
        raise llm.LLMError("Add your free OpenRouter key in the sidebar first (openrouter.ai/keys).")
    return key


def ask(system, user, temperature=0.3, max_tokens=2200):
    key = need_key()
    S.calls += 1
    return llm.complete(key, S.model, [{"role": "system", "content": system}, {"role": "user", "content": user}],
                        temperature, max_tokens)


def ask_json(system, user, **kw):
    key = need_key()
    S.calls += 1
    return llm.complete_json(key, S.model, system, user, **kw)


def ocr(data: bytes) -> str:
    key = need_key()
    if not vision_model:
        raise llm.LLMError("No free vision-capable model is available right now.")
    S.calls += 1
    return llm.vision_ocr(key, vision_model, data)


def flash(kind: str, msg: str):
    S.flash.append((kind, msg))


# ============================================================================ sidebar
with st.sidebar:
    st.markdown("### 🔑 AI access")
    st.text_input("OpenRouter API key", type="password", key="user_key", placeholder="sk-or-v1-…",
                  help="Free at openrouter.ai/keys. Kept only in this browser session.")
    if (S.get("user_key") or "").strip():
        st.caption("✅ Using your own key")
    elif get_key():
        st.caption("⚠️ Using the app owner's shared key")
    else:
        st.caption("❌ No key yet. Chat and generators need one.")
    st.selectbox("Model", model_ids, key="model",
                 format_func=lambda i: f"{model_info[i]['name']} · {model_info[i]['ctx'] // 1000}k" if i in model_info else i)
    st.caption(f"≈{S.calls} AI requests this session. Free tier: ~50/day per account.")

    st.markdown("### 📁 Workspace")
    folders = sorted({n["folder"] for n in S.nbs.values()})
    tags = sorted({t for n in S.nbs.values() for t in n["tags"]})
    ff = st.selectbox("Folder", ["All folders"] + folders)
    tf = st.multiselect("Tags", tags)
    ids = [i for i, n in S.nbs.items()
           if (ff == "All folders" or n["folder"] == ff) and (not tf or set(tf) & set(n["tags"]))]
    if not ids:
        st.info("No notebook matches these filters.")
        ids = list(S.nbs)
    if S.active not in ids:
        S.active = ids[0]
    S.active = st.selectbox("Notebook", ids, index=ids.index(S.active), format_func=lambda i: S.nbs[i]["title"])
    nb = S.nbs[S.active]

    with st.expander("➕ New notebook"):
        with st.form("new_nb", clear_on_submit=True):
            t = st.text_input("Title")
            f = st.text_input("Folder", value="General")
            g = st.text_input("Tags (comma-separated)")
            if st.form_submit_button("Create") and t.strip():
                new = store.new_notebook(t, f, [x.strip() for x in g.split(",") if x.strip()])
                S.nbs[new["id"]] = new
                S.active = new["id"]
                st.rerun()
    with st.expander("✏️ Edit / delete"):
        nb["title"] = st.text_input("Title", nb["title"], key=f"t_{nb['id']}") or nb["title"]
        nb["folder"] = st.text_input("Folder", nb["folder"], key=f"f_{nb['id']}") or "General"
        raw_tags = st.text_input("Tags", ", ".join(nb["tags"]), key=f"g_{nb['id']}")
        nb["tags"] = [x.strip() for x in raw_tags.split(",") if x.strip()]
        sure = st.checkbox("Yes, delete this notebook", key=f"d_{nb['id']}")
        if st.button("🗑️ Delete notebook", disabled=not sure or len(S.nbs) < 2):
            del S.nbs[nb["id"]]
            S.active = next(iter(S.nbs))
            st.rerun()


def entries(scope: str = "one"):
    """(label, notebook title, source) for every active source. Labels are positional, so they never collide."""
    if scope == "all":
        out, n = [], 0
        for b in S.nbs.values():
            for s in b["sources"]:
                if s.get("active", True):
                    n += 1
                    out.append((f"S{n}", b["title"], s))
        return out
    return [(f"S{i + 1}", nb["title"], s) for i, s in enumerate(nb["sources"]) if s.get("active", True)]


# ============================================================================ header
active_n = sum(1 for s in nb["sources"] if s.get("active", True))
st.markdown(
    f"""<div class="hero-box">
  <div class="hero-title">🧠 NexusNote · Research &amp; Study Studio</div>
  <div class="hero-sub">Chat with citations, podcasts you can interrupt, decks, mind maps, infographics, verified contradiction checks and spaced-repetition study tools.</div>
  <div class="badge-row">
    <span class="pill-badge">📂 {html.escape(nb['folder'])}</span>
    <span class="pill-badge cyan">📘 {html.escape(nb['title'])}</span>
    <span class="pill-badge">📄 {active_n}/{len(nb['sources'])} active sources</span>
    <span class="pill-badge cyan">⚡ Free stack · bring your own key</span>
  </div></div>""",
    unsafe_allow_html=True,
)
for kind, msg in S.flash:
    {"ok": st.success, "warn": st.warning, "err": st.error}.get(kind, st.info)(msg)
S.flash = []

tab_src, tab_chat, tab_studio, tab_study, tab_notes = st.tabs(
    ["📚 Sources", "💬 Chat", "🎬 Studio", "🎓 Study Lab", "📝 Notes & Backup"])

# ============================================================================ sources
with tab_src:
    left, right = st.columns([1.1, 1.4], gap="large")
    with left:
        mode = st.radio("Add a source", ["Files & photos", "Web page", "YouTube", "Research a topic", "Paste text"])
        if mode == "Files & photos":
            ups = st.file_uploader("PDF, DOCX, PPTX, TXT, MD, CSV, or photos of notes (OCR)", accept_multiple_files=True,
                                   type=["pdf", "docx", "pptx", "txt", "md", "csv", "png", "jpg", "jpeg", "webp"],
                                   key=f"up_{S.up_gen}")
            if st.button("Import", disabled=not ups):
                added = 0
                with st.spinner("Reading files…"):
                    for up in ups:
                        try:
                            segs, warn = ingest.extract_file(up.name, up.getvalue(), ocr=ocr)
                        except Exception as e:
                            flash("err", f"{up.name}: {e}")
                            continue
                        if warn:
                            flash("warn", f"{up.name}: {warn}")
                        if segs:
                            store.add_source(nb, up.name, up.name.rsplit(".", 1)[-1].upper(), segs)
                            added += 1
                S.up_gen += 1
                if added:
                    flash("ok", f"Imported {added} source(s).")
                st.rerun()
        elif mode == "Web page":
            url = st.text_input("Public URL", placeholder="https://en.wikipedia.org/wiki/Zero_trust_security_model")
            if st.button("Fetch page", disabled=not url.strip()):
                try:
                    with st.spinner("Fetching…"):
                        title, segs = ingest.fetch_url(url)
                    if not segs:
                        raise ValueError("The page had no readable text.")
                    store.add_source(nb, title, "WEB", segs)
                    flash("ok", "Web page added.")
                    st.rerun()
                except Exception as e:
                    st.error(f"Could not fetch: {e}")
        elif mode == "YouTube":
            yt = st.text_input("YouTube URL")
            if st.button("Fetch transcript", disabled=not yt.strip()):
                try:
                    with st.spinner("Fetching captions…"):
                        vid, segs = ingest.youtube_transcript(yt)
                    store.add_source(nb, f"YouTube {vid}", "YOUTUBE", segs)
                    flash("ok", "Transcript added.")
                    st.rerun()
                except Exception as e:
                    st.error(str(e))
        elif mode == "Research a topic":
            st.caption("Collects REAL pages (Wikipedia, arXiv, web search) as separate sources. Nothing is generated by the AI.")
            topic = st.text_input("Topic", placeholder="post-quantum cryptography NIST standards")
            if st.button("Search & add sources", disabled=not topic.strip()):
                with st.spinner("Searching…"):
                    found = ingest.research(topic.strip())
                for f in found:
                    store.add_source(nb, f["name"], f["type"], f["segments"])
                flash("ok" if found else "warn", f"Added {len(found)} source(s)." if found else "Nothing found. Try other words.")
                st.rerun()
        else:
            title = st.text_input("Title")
            body = st.text_area("Paste notes or a transcript", height=180)
            if st.button("Save as source", disabled=not body.strip()):
                store.add_source(nb, title.strip() or "Pasted note", "NOTE", ingest.segment_text(body))
                flash("ok", "Source added.")
                st.rerun()

    with right:
        st.markdown("**Sources in this notebook** (tick = used by chat and studio)")
        if not nb["sources"]:
            st.info("No sources yet. Add one on the left.")
        for idx, src in enumerate(list(nb["sources"])):
            c1, c2, c3 = st.columns([0.6, 5, 0.9])
            src["active"] = c1.checkbox("use", src["active"], key=f"use_{src['id']}", label_visibility="collapsed")
            c2.markdown(f"**S{idx + 1} · {src['name']}**  \n:gray[{src['type']} · {store.source_words(src):,} words]")
            if c3.button("🗑️", key=f"del_{src['id']}"):
                nb["sources"] = [s for s in nb["sources"] if s["id"] != src["id"]]
                st.rerun()
            with c2.expander("Preview"):
                st.text("\n".join(f"[{s['loc']}] {s['text'][:300]}" for s in src["segments"][:4]) or "(empty)")

# ============================================================================ chat
def pin_note(nid: str, text: str):
    key = f"notes_{nid}"
    add = f"\n\n### Pinned ({datetime.now():%H:%M})\n{text}\n"
    S.nbs[nid]["notes"] += add
    if key in S:
        S[key] = S[key] + add


with tab_chat:
    c1, c2, c3 = st.columns([1.3, 1.3, 0.8])
    scope = c1.selectbox("Search in", ["This notebook", "All notebooks"])
    persona = c2.selectbox("Persona", list(PERSONAS))
    if c3.button("🧹 Clear"):
        nb["chat"] = []
        st.rerun()

    mic = st.audio_input("🎙️ Ask by voice (optional)", key=f"mic_{nb['id']}")
    if mic is not None:
        h = hashlib.md5(mic.getvalue()).hexdigest()
        if S.get("last_mic") != h:
            S.last_mic = h
            with st.spinner("Transcribing…"):
                text, err = ingest.transcribe(mic.getvalue())
            if text:
                S.pending_q = text
            else:
                st.warning(err)

    for i, m in enumerate(nb["chat"]):
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
            if m["role"] == "assistant":
                if m.get("passages"):
                    with st.expander("📎 Cited passages (check the evidence)"):
                        for p in m["passages"]:
                            st.markdown(f"<div class='quote'><b>{html.escape(p['label'])} {html.escape(p['loc'])}</b> · "
                                        f"{html.escape(p['src'])}<br>{html.escape(p['text'])}…</div>", unsafe_allow_html=True)
                if m.get("legend"):
                    with st.expander("Sources used"):
                        st.markdown("\n".join(f"- **{l}** {n}" for l, n in m["legend"]))
                st.button("📌 Pin to notes", key=f"pin_{nb['id']}_{i}", on_click=pin_note, args=(nb["id"], m["content"]))

    q = st.chat_input("Ask anything about your sources…") or S.pop("pending_q", None)
    if q:
        prev = [m["content"] for m in nb["chat"] if m["role"] == "user"][-1:]
        nb["chat"].append({"role": "user", "content": q})
        with st.chat_message("user"):
            st.markdown(q)
        ctx, used = retrieval.select_context(entries("all" if scope == "All notebooks" else "one"), q + " " + " ".join(prev))
        with st.chat_message("assistant"):
            if not ctx:
                msg = "No active sources. Add or tick at least one source in the **Sources** tab."
                st.markdown(msg)
                nb["chat"].append({"role": "assistant", "content": msg})
            else:
                system = (PERSONAS[persona] + " Answer ONLY from the numbered sources provided. After each claim cite it like "
                          "[S1 p.3] using the exact labels given. Never invent citations. If the sources do not contain the "
                          "answer, say what is missing.")
                history = [{"role": m["role"], "content": m["content"]} for m in nb["chat"][:-1][-6:]]
                msgs = [{"role": "system", "content": system}, *history,
                        {"role": "user", "content": f"SOURCES:\n{ctx}\n\nQUESTION:\n{q}"}]
                try:
                    key = need_key()
                    S.calls += 1
                    reply = st.write_stream(llm.stream(key, S.model, msgs))
                except llm.LLMError as e:
                    st.error(str(e))
                    nb["chat"].pop()
                else:
                    bad = set(re.findall(r"\[(S\d+)", reply)) - {l for l, _ in used}
                    if bad:
                        st.warning(f"The answer cites {', '.join(sorted(bad))}, which was not in the context. Treat it with care.")
                    cited = set(re.findall(r"\[(S\d+)", reply))
                    blocks = re.findall(r"\[(S\d+) ([^\]]*)\] \(([^\n]*)\)\n(.*?)(?=\n\n\[S\d+ |\Z)", ctx, re.S)
                    passages = [{"label": l, "loc": lc, "src": sr, "text": t.strip()[:500]}
                                for l, lc, sr, t in blocks if l in cited][:8]
                    nb["chat"].append({"role": "assistant", "content": reply, "legend": used, "passages": passages})
                    st.rerun()

# ============================================================================ studio
def steer(ctx: str) -> str:
    """Prepend the user's focus and output language (set in the Studio tab) to the context."""
    focus, lang = S.get("studio_focus", "").strip(), S.get("studio_lang", "English")
    head = ""
    if focus:
        head += f"USER INSTRUCTIONS: {focus}\n"
    if lang != "English":
        head += f"WRITE THE OUTPUT IN {lang.upper()} (keep JSON keys and [S#] labels unchanged).\n"
    return head + ("\n" if head else "") + ctx


def generate(key: str, label: str, fn, scope_ents=None):
    ents = scope_ents if scope_ents is not None else entries()
    ctx, _ = retrieval.broad_context(ents)
    ctx = steer(ctx) if ctx else ctx
    if not ctx:
        st.warning("Tick at least one source first.")
        return False
    with st.spinner(f"{label}…"):
        try:
            nb["studio"][key] = fn(ctx)
            return True
        except llm.LLMError as e:
            st.error(str(e))
            return False


with tab_studio:
    st.caption("Each button = 1 AI request (verified contradictions = one per source + 1).")
    o1, o2 = st.columns([2, 1])
    o1.text_input("Focus / instructions (optional)", key="studio_focus", placeholder="e.g. beginner level, focus on exam topics")
    o2.selectbox("Output language", LANGS, key="studio_lang")

    b1, b2, b3, b4 = st.columns(4)
    if b1.button("🎙️ Podcast"):
        if generate("podcast", "Writing script", lambda ctx: studio.podcast_script(ask, ctx)):
            with st.spinner("Synthesizing voices…"):
                try:
                    nb["studio"]["podcast_audio"], nb["studio"]["podcast_note"] = studio.podcast_audio(nb["studio"]["podcast"])
                except llm.LLMError as err:
                    nb["studio"].pop("podcast_audio", None)
                    st.error(str(err))
    if b2.button("📊 Slide deck"):
        if generate("slides", "Designing slides", lambda ctx: studio.slides(ask_json, ctx)):
            nb["studio"]["pptx_bytes"] = studio.pptx_bytes(nb["studio"]["slides"], nb["title"])
    if b3.button("🕸️ Mind map"):
        generate("mindmap", "Mapping concepts", lambda ctx: studio.mindmap_dot(ask_json, ctx))
    if b4.button("🖼️ Infographic"):
        if generate("infographic_data", "Designing infographic", lambda ctx: studio.infographic_data(ask_json, ctx)):
            nb["studio"]["infographic"] = studio.infographic_png(nb["studio"]["infographic_data"], nb["title"])

    r1, r2, r3, r4 = st.columns(4)
    if r1.button("📘 Study guide"):
        generate("guide", "Writing guide", lambda ctx: studio.study_guide(ask, ctx))
    if r2.button("📄 Briefing doc"):
        generate("briefing", "Writing briefing", lambda ctx: studio.report(ask, ctx, "briefing"))
    if r3.button("❓ FAQ"):
        generate("faq", "Writing FAQ", lambda ctx: studio.report(ask, ctx, "faq"))
    if r4.button("🗓️ Timeline"):
        generate("timeline", "Building timeline", lambda ctx: studio.report(ask, ctx, "timeline"))

    t1, t2 = st.columns([1, 2])
    if t1.button("📋 Data table"):
        generate("table", "Extracting table", lambda ctx: studio.data_table(ask, ctx))
    scope_c = t2.checkbox("Compare ALL notebooks", help="Contradictions across every notebook's active sources")
    if t2.button("⚖️ Verified contradictions"):
        ents = entries("all" if scope_c else "one")
        if len(ents) < 2:
            st.warning("You need at least two active sources to compare.")
        else:
            with st.spinner(f"Extracting and verifying claims ({min(len(ents), 6)} sources)…"):
                try:
                    nb["studio"]["conflicts"] = studio.find_contradictions(ask_json, ents)
                except llm.LLMError as err:
                    st.error(str(err))

    st.divider()
    ss = nb["studio"]
    if ss.get("podcast"):
        st.subheader("🎙️ Podcast")
        if ss.get("podcast_audio"):
            st.audio(ss["podcast_audio"], format="audio/mp3")
            st.caption(ss.get("podcast_note", ""))
            st.download_button("⬇️ Download MP3", ss["podcast_audio"], "podcast.mp3", "audio/mpeg")
        elif st.button("🔊 Synthesize audio from script"):
            try:
                ss["podcast_audio"], ss["podcast_note"] = studio.podcast_audio(ss["podcast"])
                st.rerun()
            except llm.LLMError as err:
                st.error(str(err))
        with st.expander("Transcript"):
            st.markdown(ss["podcast"])
        st.markdown("**✋ Interrupt the hosts**")
        hq = ""
        hm = st.audio_input("Speak your question", key=f"hm_{nb['id']}")
        if hm is not None:
            hh = hashlib.md5(hm.getvalue()).hexdigest()
            if S.get("last_host_mic") != hh:
                S.last_host_mic = hh
                with st.spinner("Transcribing…"):
                    heard, herr = ingest.transcribe(hm.getvalue())
                if heard:
                    hq = heard
                else:
                    st.warning(herr)
        typed = st.text_input("…or type it", key=f"hq_{nb['id']}", placeholder="Can you explain that again?")
        if st.button("🗣️ Ask the hosts") and typed.strip():
            hq = typed.strip()
        if hq:
            hctx, _ = retrieval.broad_context(entries())
            with st.spinner("Alex & Maya are answering…"):
                try:
                    ss["host_q"], ss["host_a"] = hq, studio.host_reply(ask, steer(hctx), ss["podcast"], hq)
                    ss.pop("host_audio", None)
                    try:
                        ss["host_audio"], _ = studio.podcast_audio(ss["host_a"])
                    except Exception:
                        pass
                except llm.LLMError as err:
                    st.error(str(err))
        if ss.get("host_a"):
            st.info(f"**You asked:** {ss['host_q']}\n\n{ss['host_a']}")
            if ss.get("host_audio"):
                st.audio(ss["host_audio"], format="audio/mp3")
    if ss.get("slides"):
        st.subheader("📊 Slide deck")
        if ss.get("pptx_bytes"):
            st.download_button("⬇️ Download .pptx", ss["pptx_bytes"], f"{nb['title'].replace(' ', '_')}.pptx",
                               "application/vnd.openxmlformats-officedocument.presentationml.presentation")
        for i, sl in enumerate(ss["slides"], 1):
            with st.expander(f"Slide {i}: {sl['title']}"):
                st.markdown("\n".join(f"- {x}" for x in sl["bullets"]))
                if sl.get("notes"):
                    st.caption("Notes: " + sl["notes"])
    if ss.get("mindmap"):
        st.subheader("🕸️ Mind map")
        try:
            st.graphviz_chart(ss["mindmap"])
        except Exception:
            st.code(ss["mindmap"])
    if ss.get("infographic"):
        st.subheader("🖼️ Infographic")
        st.image(ss["infographic"])
        st.download_button("⬇️ Download PNG", ss["infographic"], "infographic.png", "image/png")
    for k, title in (("guide", "📘 Study guide"), ("briefing", "📄 Briefing doc"), ("faq", "❓ FAQ"), ("timeline", "🗓️ Timeline")):
        if ss.get(k):
            st.subheader(title)
            st.markdown(ss[k])
    if ss.get("table"):
        st.subheader("📋 Data table")
        st.markdown(ss["table"])
    if ss.get("conflicts") is not None:
        r = ss["conflicts"]
        st.subheader("⚖️ Verified contradictions")
        st.caption(f"{r['claims']} claims verified against source text across {r['sources']} sources; "
                   f"{r['dropped']} unverifiable claims were discarded.")
        if not r["conflicts"]:
            st.success("No contradictions found between the verified claims.")
        for cf in r["conflicts"]:
            st.markdown(f"**{cf['topic'] or 'Conflict'}** — {cf['why']}")
            for side in (cf["a"], cf["b"]):
                st.markdown(f"<div class='quote'><b>{html.escape(side['label'])}</b> ({html.escape(side['src'])}): "
                            f"“{html.escape(side['quote'])}”</div>", unsafe_allow_html=True)

# ============================================================================ study lab
def fc_flip(nid: str):
    S.nbs[nid]["fc_flip"] = not S.nbs[nid]["fc_flip"]


def fc_rate(nid: str, good: bool):
    b = S.nbs[nid]
    card = b["cards"][b["fc_i"]]
    card["box"] = min(5, card["box"] + 1) if good else 1
    b["fc_step"] += 1
    card["seen"] = b["fc_step"]
    b["fc_i"] = studio.next_card(b["cards"])
    b["fc_flip"] = False


with tab_study:
    mode = st.radio("Tool", ["🃏 Flashcards (Leitner)", "📝 Quiz"], horizontal=True)
    if mode.startswith("🃏"):
        n = st.slider("Cards to generate", 4, 15, 8)
        if st.button("✨ Build deck"):
            ctx, _ = retrieval.broad_context(entries())
            ctx = steer(ctx) if ctx else ctx
            if not ctx:
                st.warning("Tick at least one source first.")
            else:
                with st.spinner("Generating…"):
                    try:
                        nb["cards"] = studio.flashcards(ask_json, ctx, n)
                        nb["fc_i"], nb["fc_flip"], nb["fc_step"] = 0, False, 0
                        st.rerun()
                    except llm.LLMError as err:
                        st.error(str(err))
        cards = nb["cards"]
        if cards:
            nb["fc_i"] = min(nb["fc_i"], len(cards) - 1)
            card = cards[nb["fc_i"]]
            mastered = sum(1 for x in cards if x["box"] >= 5)
            st.progress(mastered / len(cards), text=f"Mastered {mastered}/{len(cards)} · this card is in box {card['box']}/5")
            side, text = ("ANSWER", card["back"]) if nb["fc_flip"] else ("QUESTION", card["front"])
            st.markdown(f"<div class='flashcard'><div class='tag'>{side}</div><div class='txt'>{html.escape(text)}</div></div>",
                        unsafe_allow_html=True)
            x1, x2, x3 = st.columns(3)
            x1.button("🔄 Flip", on_click=fc_flip, args=(nb["id"],))
            x2.button("✅ Got it", on_click=fc_rate, args=(nb["id"], True))
            x3.button("❌ Missed it", on_click=fc_rate, args=(nb["id"], False))
            st.download_button("⬇️ Export for Anki (.txt, tab-separated)", studio.anki_tsv(cards), "flashcards.txt", "text/plain")
    else:
        diff = st.selectbox("Difficulty", ["Foundational", "Standard exam", "Hard / analytical"], index=1)
        if st.button("🎯 Generate 5-question quiz"):
            ctx, _ = retrieval.broad_context(entries())
            ctx = steer(ctx) if ctx else ctx
            if not ctx:
                st.warning("Tick at least one source first.")
            else:
                with st.spinner("Writing questions…"):
                    try:
                        nb["quiz"] = studio.quiz(ask_json, ctx, diff)
                        nb["quiz_gen"] += 1
                        st.rerun()
                    except llm.LLMError as err:
                        st.error(str(err))
        if nb["quiz"]:
            gen = nb["quiz_gen"]
            with st.form(f"quiz_{nb['id']}_{gen}"):
                picks = []
                for i, qq in enumerate(nb["quiz"]):
                    st.markdown(f"**Q{i + 1}. {qq['question']}**")
                    picks.append(st.radio("Answer", qq["options"], index=None, key=f"qa_{nb['id']}_{gen}_{i}",
                                          label_visibility="collapsed"))
                done = st.form_submit_button("✅ Grade")
            if done:
                score = 0
                for i, (qq, pick) in enumerate(zip(nb["quiz"], picks)):
                    right = qq["options"][qq["answer"]]
                    if pick == right:
                        score += 1
                        st.success(f"Q{i + 1} correct. {qq['explanation']}")
                    else:
                        st.error(f"Q{i + 1}: you chose {pick or 'nothing'}; correct is **{right}**. {qq['explanation']}")
                nb["quiz_scores"].append(f"{datetime.now():%Y-%m-%d %H:%M} — {score}/{len(nb['quiz'])}")
                st.metric("Score", f"{score}/{len(nb['quiz'])}")
            if nb["quiz_scores"]:
                st.caption("History: " + " · ".join(nb["quiz_scores"][-5:]))

# ============================================================================ notes & backup
with tab_notes:
    nb["notes"] = st.text_area("Markdown notes", nb["notes"], height=240, key=f"notes_{nb['id']}")
    n1, n2 = st.columns(2)
    if n1.button("🔄 Turn notes into a source", disabled=not nb["notes"].strip()):
        store.add_source(nb, f"Notes ({datetime.now():%b %d})", "NOTES", ingest.segment_text(nb["notes"]))
        flash("ok", "Notes added as a source.")
        st.rerun()
    report = (f"# {nb['title']}\n\n- Folder: {nb['folder']}\n- Tags: {', '.join(nb['tags'])}\n\n---\n\n{nb['notes']}\n\n---\n\n"
              "## Chat\n\n" + "\n\n".join(f"**{m['role']}:** {m['content']}" for m in nb["chat"]))
    n2.download_button("⬇️ Export notebook (.md)", report, f"{nb['title'].replace(' ', '_')}.md", "text/markdown")

    st.divider()
    st.subheader("💾 Backup & restore")
    st.caption("Streamlit apps forget everything on refresh. Download a backup, or use cloud sync below.")
    st.download_button("📥 Download full workspace (.json)", store.export_json(S.nbs, S.active),
                       f"nexusnote_{datetime.now():%Y%m%d}.json", "application/json")
    rf = st.file_uploader("Restore a backup", type=["json"], key=f"rs_{S.rs_gen}")
    how = st.radio("How to restore", ["Add to my workspace", "Replace my workspace"], horizontal=True)
    if st.button("Restore", disabled=rf is None):
        try:
            loaded, act = store.import_json(rf.getvalue().decode("utf-8"))
            if how.startswith("Add"):
                S.nbs = store.merge(S.nbs, loaded)
            else:
                S.nbs, S.active = loaded, act
            S.rs_gen += 1
            flash("ok", f"Restored {len(loaded)} notebook(s).")
            st.rerun()
        except Exception as err:
            st.error(f"Could not restore: {err}")

    url, skey = secret("SUPABASE_URL"), secret("SUPABASE_KEY")
    if url and skey:
        st.subheader("☁️ Cloud sync (Supabase)")
        code = st.text_input("Your private workspace code", type="password",
                             help="Anyone with this code can load your workspace. Use a long random phrase.")
        s1, s2 = st.columns(2)
        if s1.button("Save to cloud", disabled=len(code) < 8):
            try:
                store.cloud_save(url, skey, code, store.to_payload(S.nbs, S.active))
                st.success("Saved.")
            except Exception as err:
                st.error(f"Cloud save failed: {err}")
        if s2.button("Load from cloud", disabled=len(code) < 8):
            try:
                data = store.cloud_load(url, skey, code)
                if not data:
                    st.warning("Nothing saved under that code.")
                else:
                    S.nbs, S.active = store.from_payload(data)
                    flash("ok", "Workspace loaded from the cloud.")
                    st.rerun()
            except Exception as err:
                st.error(f"Cloud load failed: {err}")
        st.caption("Codes must be 8+ characters.")
