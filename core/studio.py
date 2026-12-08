"""Content generators. Every function takes `ask(system, user)` / `ask_json(system, user)` callables,
so this module never touches API keys or Streamlit.
"""
import asyncio
import io
import re

from . import retrieval
from .llm import LLMError

CITE = "Cite sources inline like [S1 p.3] using the labels shown in the context."


# ----------------------------------------------------------------------------- text outputs
def study_guide(ask, ctx):
    return ask(
        "You are a meticulous tutor. Write a study guide in Markdown with: 1) Executive summary, "
        "2) Core concepts & definitions, 3) Key rules/steps/formulas, 4) Likely exam questions with short answers. "
        "Use only the context. " + CITE, ctx, max_tokens=2600)


def data_table(ask, ctx):
    return ask(
        "Extract the key entities, concepts, metrics or protocols from the context into ONE Markdown comparison table "
        "with sensible columns and a Source column holding citations. Use only the context. " + CITE, ctx)


def podcast_script(ask, ctx):
    return ask(
        "Write a lively ~450 word podcast between ALEX (curious host) and MAYA (expert). Every line must start with "
        "'ALEX:' or 'MAYA:'. Cover the main ideas, one debate or trade-off, and a closing takeaway. "
        "Use only the context; no stage directions.", ctx, temperature=0.6, max_tokens=1800)


# ----------------------------------------------------------------------------- audio
def parse_script(script: str) -> list:
    lines = []
    for raw in script.splitlines():
        m = re.match(r"^\W*(ALEX|MAYA)\W*:\s*(.+)$", raw.strip(), re.I)
        if m:
            lines.append((m.group(1).upper(), re.sub(r"[*_#`]", "", m.group(2)).strip()))
    return lines


async def _edge(text: str, voice: str) -> bytes:
    import edge_tts

    out = b""
    async for chunk in edge_tts.Communicate(text, voice).stream():
        if chunk["type"] == "audio":
            out += chunk["data"]
    return out


def podcast_audio(script: str):
    """Return (mp3_bytes, note). Two neural voices via edge-tts; falls back to one gTTS voice."""
    lines = parse_script(script)[:40]
    voices = {"ALEX": "en-US-GuyNeural", "MAYA": "en-US-AriaNeural"}
    if lines:
        try:
            async def run():
                return [await _edge(t[:600], voices[s]) for s, t in lines]

            parts = asyncio.run(run())
            audio = b"".join(parts)
            if audio:
                return audio, "Two voices (Microsoft Edge neural TTS)."
        except Exception:
            pass
    try:
        from gtts import gTTS

        text = re.sub(r"[*_#`]", "", re.sub(r"^\W*(ALEX|MAYA)\W*:", "", script, flags=re.M | re.I))[:3800]
        buf = io.BytesIO()
        gTTS(text=text, lang="en").write_to_fp(buf)
        return buf.getvalue(), "Fallback: single voice (gTTS). Two-voice service was unreachable."
    except Exception as e:
        raise LLMError(f"Audio synthesis failed: {e}")


# ----------------------------------------------------------------------------- structured outputs
def slides(ask_json, ctx, n=6):
    data = ask_json(
        f"Create a {n}-slide deck from the context. JSON: "
        '[{"title":"...","bullets":["3-4 short bullets"],"notes":"2 sentences of speaker notes"}]. '
        "Use only the context.", ctx)
    out = [s for s in data if isinstance(s, dict) and s.get("title")] if isinstance(data, list) else []
    if not out:
        raise LLMError("Could not build slides from the model's answer. Try again.")
    return [{"title": str(s["title"]), "bullets": [str(b) for b in s.get("bullets", [])][:6],
             "notes": str(s.get("notes", ""))} for s in out]


def mindmap_dot(ask_json, ctx):
    data = ask_json(
        'Extract a concept map from the context. JSON: [{"from":"concept","to":"concept","label":"short relation"}] '
        "with 10-18 edges, concepts 1-4 words, one central concept connected to the rest.", ctx)
    edges = [e for e in data if isinstance(e, dict) and e.get("from") and e.get("to")] if isinstance(data, list) else []
    if not edges:
        raise LLMError("Could not build a mind map from the model's answer. Try again.")

    def esc(s):
        return str(s).replace("\\", "").replace('"', "'").replace("\n", " ")[:50]

    lines = ["digraph G {", "rankdir=LR;", 'bgcolor="transparent";',
             'node [shape=box, style="rounded,filled", fillcolor="#1e293b", fontcolor="#f8fafc", color="#38bdf8"];',
             'edge [color="#818cf8", fontcolor="#cbd5e1", fontsize=10];']
    for e in edges[:30]:
        lines.append(f'"{esc(e["from"])}" -> "{esc(e["to"])}" [label="{esc(e.get("label", ""))}"];')
    lines.append("}")
    return "\n".join(lines)


def flashcards(ask_json, ctx, n=8):
    data = ask_json(
        f"Create {n} high-yield flashcards. JSON: "
        '[{"front":"question or concept","back":"concise answer with [S# loc] citation"}]. Use only the context.', ctx)
    cards = [{"front": str(c["front"]), "back": str(c["back"]), "box": 1, "seen": 0}
             for c in (data if isinstance(data, list) else [])
             if isinstance(c, dict) and c.get("front") and c.get("back")]
    if not cards:
        raise LLMError("Could not build flashcards from the model's answer. Try again.")
    return cards


def next_card(cards) -> int:
    """Leitner: weakest box first; among equals, the card seen longest ago. Box 5 = mastered."""
    live = [i for i, c in enumerate(cards) if c["box"] < 5] or list(range(len(cards)))
    return min(live, key=lambda i: (cards[i]["box"], cards[i].get("seen", 0)))


def anki_tsv(cards) -> str:
    def clean(s):
        return s.replace("\t", " ").replace("\n", "<br>")

    return "\n".join(f"{clean(c['front'])}\t{clean(c['back'])}" for c in cards)


def quiz(ask_json, ctx, difficulty="Standard exam", n=5):
    data = ask_json(
        f"Write {n} multiple-choice questions ({difficulty}) strictly from the context. JSON: "
        '[{"question":"...","options":["text A","text B","text C","text D"],"answer":"B","explanation":"why, with [S# loc]"}]. '
        "Options must NOT include letter prefixes. Exactly 4 options. Exactly one correct.", ctx)
    out = []
    for q in data if isinstance(data, list) else []:
        try:
            opts = [re.sub(r"^[A-D][).:]\s*", "", str(o)).strip() for o in q["options"]]
            letter = str(q["answer"]).strip().upper()[:1]
            if len(opts) == 4 and letter in "ABCD" and letter:
                out.append({"question": str(q["question"]), "options": opts,
                            "answer": "ABCD".index(letter), "explanation": str(q.get("explanation", ""))})
        except (KeyError, TypeError):
            continue
    if not out:
        raise LLMError("Could not build a valid quiz from the model's answer. Try again.")
    return out


# ----------------------------------------------------------------------------- verified contradictions
def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[“”\"'`]", "", s or "")).strip().lower()


def find_contradictions(ask_json, entries, max_sources=6):
    """1) extract claims + verbatim quotes per source, 2) drop any quote not found in the source text,
    3) compare only verified claims across sources. Quotes are shown so you can check them yourself."""
    entries = entries[:max_sources]
    claims, dropped = [], 0
    for label, _nb, src in entries:
        full = _norm(" ".join(s["text"] for s in src["segments"]))
        ctx, _ = retrieval.broad_context([(label, _nb, src)], budget=7000)
        data = ask_json(
            "Extract up to 10 specific, checkable factual claims (numbers, dates, definitions, rankings, causal claims) "
            'from this single source. JSON: [{"claim":"short paraphrase","quote":"VERBATIM sentence copied from the source"}]',
            ctx)
        for c in data if isinstance(data, list) else []:
            if not isinstance(c, dict) or not c.get("quote") or not c.get("claim"):
                continue
            if _norm(str(c["quote"])) in full:
                claims.append({"id": f"c{len(claims) + 1}", "label": label, "src": src["name"],
                               "claim": str(c["claim"]), "quote": str(c["quote"])})
            else:
                dropped += 1
    result = {"conflicts": [], "claims": len(claims), "dropped": dropped, "sources": len(entries)}
    if len({c["label"] for c in claims}) < 2:
        return result
    listing = "\n".join(f"{c['id']} [{c['label']}]: {c['claim']}" for c in claims)
    pairs = ask_json(
        "Below are claims from different sources. Find pairs from DIFFERENT sources that cannot both be true "
        "(conflicting numbers, dates, definitions, conclusions). Ignore differences in wording or scope. "
        'JSON: [{"topic":"...","a":"c1","b":"c7","why":"one sentence"}]. Return [] if there are none.', listing)
    by_id = {c["id"]: c for c in claims}
    for p in pairs if isinstance(pairs, list) else []:
        a, b = by_id.get(str(p.get("a"))), by_id.get(str(p.get("b")))
        if a and b and a["label"] != b["label"]:
            result["conflicts"].append({"topic": str(p.get("topic", "")), "a": a, "b": b, "why": str(p.get("why", ""))})
    return result


# ----------------------------------------------------------------------------- slide deck file
def pptx_bytes(slide_list, title: str) -> bytes:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]

    def add(title_text, bullets, notes="", cover=False):
        s = prs.slides.add_slide(blank)
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = RGBColor(0x0B, 0x10, 0x20)
        bar = s.shapes.add_shape(1, 0, 0, prs.slide_width, Inches(0.12))
        bar.fill.solid()
        bar.fill.fore_color.rgb = RGBColor(0x63, 0x66, 0xF1)
        bar.line.fill.background()
        tb = s.shapes.add_textbox(Inches(0.8), Inches(2.6 if cover else 0.5), Inches(11.7), Inches(1.4))
        tb.text_frame.word_wrap = True
        p = tb.text_frame.paragraphs[0]
        p.text = title_text
        p.font.size, p.font.bold = Pt(44 if cover else 32), True
        p.font.color.rgb = RGBColor(0xF8, 0xFA, 0xFC)
        if bullets:
            body = s.shapes.add_textbox(Inches(0.9), Inches(1.9), Inches(11.5), Inches(5))
            body.text_frame.word_wrap = True
            for i, b in enumerate(bullets):
                para = body.text_frame.paragraphs[0] if i == 0 else body.text_frame.add_paragraph()
                para.text = "• " + b
                para.font.size = Pt(22)
                para.font.color.rgb = RGBColor(0xE2, 0xE8, 0xF0)
                para.space_after = Pt(14)
        if notes:
            s.notes_slide.notes_text_frame.text = notes

    add(title, ["Generated by NexusNote"], cover=True)
    for sl in slide_list:
        add(sl["title"], sl["bullets"], sl.get("notes", ""))
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


# ----------------------------------------------------------------------------- more report types
def report(ask, ctx, kind: str):
    prompts = {
        "briefing": "Write a briefing document in Markdown: purpose, key findings, supporting evidence, implications, "
                    "open questions. ",
        "faq": "Write an FAQ: 8-10 questions a newcomer would ask, each with a concise answer. ",
        "timeline": "Build a chronological timeline as a Markdown table (When | What | Source). If the sources contain "
                    "no dates, order the steps logically and say so. ",
    }
    return ask(prompts[kind] + "Use only the context. " + CITE, ctx, max_tokens=2400)


def host_reply(ask, ctx, script: str, question: str):
    return ask(
        "You are ALEX and MAYA, podcast hosts. A listener interrupts with a question. Answer as a short dialogue "
        "(~120 words) where every line starts with 'ALEX:' or 'MAYA:'. Use only the context.",
        f"{ctx}\n\nPODCAST SO FAR:\n{script[:2500]}\n\nLISTENER QUESTION: {question}", temperature=0.5, max_tokens=700)


# ----------------------------------------------------------------------------- infographic
def infographic_data(ask_json, ctx):
    data = ask_json(
        'Summarize the context as a 4-section infographic. JSON: {"headline":"max 40 chars","subtitle":"max 70 chars",'
        '"sections":[{"heading":"max 36 chars","points":["max 80 chars","max 80 chars","max 80 chars"]}]}', ctx)
    if not isinstance(data, dict) or not data.get("sections"):
        raise LLMError("Could not build an infographic from the model's answer. Try again.")
    return data


def _font(size: int, bold: bool = False):
    from PIL import ImageFont

    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                 "arialbd.ttf" if bold else "arial.ttf"):
        try:
            return ImageFont.truetype(path, size=size)
        except Exception:
            continue
    return ImageFont.load_default(size=size)


def infographic_png(data: dict, title: str) -> bytes:
    import textwrap

    from PIL import Image, ImageDraw

    W, H = 1080, 1480
    img = Image.new("RGB", (W, H), (9, 14, 28))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 14], fill=(56, 189, 248))
    d.rounded_rectangle([48, 44, W - 48, 250], radius=24, fill=(22, 33, 62), outline=(99, 102, 241), width=3)
    d.text((80, 82), str(data.get("headline", title))[:44], fill=(255, 255, 255), font=_font(40, True))
    d.text((80, 145), str(data.get("subtitle", ""))[:70], fill=(103, 232, 249), font=_font(22))
    accents = [(56, 189, 248), (129, 140, 248), (244, 114, 182), (52, 211, 153)]
    y = 285
    for i, sec in enumerate(data.get("sections", [])[:4]):
        a = accents[i % 4]
        d.rounded_rectangle([48, y, W - 48, y + 265], radius=20, fill=(17, 24, 39), outline=a, width=3)
        d.rounded_rectangle([72, y + 24, 128, y + 74], radius=12, fill=a)
        d.text((90, y + 34), f"0{i + 1}", fill=(9, 14, 28), font=_font(28, True))
        d.text((150, y + 32), str(sec.get("heading", ""))[:40], fill=(248, 250, 252), font=_font(28, True))
        py = y + 92
        for pt in sec.get("points", [])[:3]:
            for line in textwrap.fill(f"• {pt}", width=62).split("\n")[:2]:
                d.text((76, py), line, fill=(226, 232, 240), font=_font(21))
                py += 28
            py += 6
        y += 289
    d.text((48, H - 52), "Generated with NexusNote", fill=(148, 163, 184), font=_font(18, True))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
