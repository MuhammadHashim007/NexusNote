"""Run with:  python tests/test_core.py   (no network or Streamlit needed)"""
import io, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import ingest, llm, retrieval, store, studio

def src(name, text, loc="p."):
    words = text.split()
    segs = [{"loc": f"{loc}{i//200+1}", "text": " ".join(words[i:i+200])} for i in range(0, len(words), 200)]
    return {"id": name, "name": name, "type": "T", "active": True, "segments": segs}

def test_extract_json():
    assert llm.extract_json('Sure!\n```json\n[{"a": 1}]\n```') == [{"a": 1}]
    assert llm.extract_json('text {"x": [1,2]} trailing') == {"x": [1, 2]}
    assert llm.extract_json("no json here") is None

def test_bm25_finds_needle_in_large_doc():
    filler = " ".join(f"filler{i} lorem ipsum dolor" for i in range(6000))
    needle = "The quarterly reactor coolant threshold is 742 kelvin according to the safety annex"
    big = src("big", filler + " " + needle + " " + filler)
    ctx, used = retrieval.select_context([("S1", "nb", big)], "what is the reactor coolant threshold?", budget=8000)
    assert "742 kelvin" in ctx, "needle must be retrieved"
    assert len(ctx) < 12000, "context must be bounded"
    assert used == [("S1", "big")]

def test_small_corpus_goes_in_whole_and_spread_covers_end():
    small = src("s", "alpha beta gamma " * 50)
    ctx, _ = retrieval.select_context([("S1", "nb", small)], "anything")
    assert "alpha" in ctx
    marker_end = "ENDMARKER"
    big = src("b", ("word " * 30000) + marker_end)
    ctx2, _ = retrieval.broad_context([("S1", "nb", big)], budget=6000)
    assert marker_end in ctx2, "spread sampling must reach the end of long docs"
    assert len(ctx2) < 9000

def test_labels_unique_across_sources():
    a, b = src("a", "cats purr " * 50), src("b", "dogs bark " * 50)
    ctx, used = retrieval.select_context([("S1", "n1", a), ("S2", "n2", b)], "dogs")
    assert [u[0] for u in used] == ["S1", "S2"]
    assert "[S2 p.1]" in ctx

def test_store_roundtrip_and_migration():
    nb = store.sample_notebook()
    nb["studio"]["podcast_audio"] = b"bytes"
    nbs = {nb["id"]: nb}
    text = store.export_json(nbs, nb["id"])
    assert "podcast_audio" not in text
    loaded, active = store.import_json(text)
    assert active == nb["id"] and loaded[nb["id"]]["sources"][0]["segments"]
    old = {"notebooks": {"x": {"title": "Old", "sources": [{"id": "S1", "name": "n", "content": "hello world " * 300}]}}}
    migrated, _ = store.from_payload(old)
    segs = migrated["x"]["sources"][0]["segments"]
    assert len(segs) == 3 and migrated["x"]["cards"] == []
    merged = store.merge(loaded, loaded)
    assert len(merged) == 2
    for bad in ({}, {"notebooks": {}}, {"notebooks": []}):
        try: store.from_payload(bad); assert False
        except ValueError: pass

def test_ssrf_guard():
    for u in ("http://127.0.0.1/x", "http://localhost:8501", "http://10.0.0.5", "http://169.254.169.254/latest",
              "ftp://example.com", "file:///etc/passwd"):
        try: ingest._check_host(u); assert False, u
        except (ValueError, OSError): pass

def test_youtube_id():
    assert ingest.youtube_id("https://youtu.be/abc123XYZ") == "abc123XYZ"
    assert ingest.youtube_id("https://www.youtube.com/watch?v=abc123XYZ&t=5") == "abc123XYZ"
    assert ingest.youtube_id("https://www.youtube.com/shorts/abc123XYZ") == "abc123XYZ"
    assert ingest.youtube_id("https://example.com") == ""

def test_script_and_mindmap_and_anki():
    lines = studio.parse_script("ALEX: Hi there\n**MAYA:** Hello *friend*\nnoise\nalex: second")
    assert lines == [("ALEX", "Hi there"), ("MAYA", "Hello friend"), ("ALEX", "second")]
    dot = studio.mindmap_dot(lambda s, u: [{"from": 'A "x"', "to": "B", "label": "uses"}, {"nope": 1}], "ctx")
    assert dot.startswith("digraph G {") and "'x'" in dot and dot.count("->") == 1
    assert studio.anki_tsv([{"front": "a\tb", "back": "c\nd"}]) == "a b\tc<br>d"

def test_quiz_validation_and_flashcards_and_leitner():
    raw = [{"question": "Q1", "options": ["A) one", "B) two", "C) three", "D) four"], "answer": "b", "explanation": "e"},
           {"question": "bad", "options": ["x"], "answer": "A"}, {"question": "bad2", "options": list("wxyz"), "answer": "Z"}]
    q = studio.quiz(lambda s, u, **k: raw, "ctx")
    assert len(q) == 1 and q[0]["options"][q[0]["answer"]] == "two" and q[0]["options"][0] == "one"
    cards = studio.flashcards(lambda s, u, **k: [{"front": "f1", "back": "b1"}, {"front": "f2", "back": "b2"}, {"x": 1}], "ctx")
    assert len(cards) == 2
    cards[0]["box"], cards[0]["seen"] = 3, 1
    assert studio.next_card(cards) == 1          # weakest box first
    cards[1]["box"] = 5
    assert studio.next_card(cards) == 0          # mastered cards skipped
    for c in cards: c["box"] = 5
    assert studio.next_card(cards) in (0, 1)     # never crashes when all mastered

def test_contradictions_verifies_quotes():
    a = src("A.pdf", "The project budget is 500 thousand dollars. It started in 2019 and ran smoothly.")
    b = src("B.pdf", "Officials say the project budget is 900 thousand dollars. Work began in 2021.")
    calls = []
    def fake(system, user, **kw):
        calls.append(system[:20])
        if system.startswith("Extract"):
            if "500" in user:
                return [{"claim": "budget 500k", "quote": "The project budget is 500 thousand dollars."},
                        {"claim": "fabricated", "quote": "This sentence is not in the source at all."}]
            return [{"claim": "budget 900k", "quote": "the PROJECT budget is 900 thousand dollars."}]
        return [{"topic": "budget", "a": "c1", "b": "c2", "why": "500k vs 900k"},
                {"topic": "same-source", "a": "c1", "b": "c1", "why": "x"}, {"topic": "ghost", "a": "c1", "b": "c99", "why": "x"}]
    r = studio.find_contradictions(fake, [("S1", "n", a), ("S2", "n", b)])
    assert r["dropped"] == 1 and r["claims"] == 2 and len(r["conflicts"]) == 1
    assert r["conflicts"][0]["a"]["label"] != r["conflicts"][0]["b"]["label"]
    assert len(calls) == 3
    one = studio.find_contradictions(fake, [("S1", "n", a)])
    assert one["conflicts"] == []

def test_pptx_and_docx_roundtrip():
    data = studio.pptx_bytes([{"title": "T1", "bullets": ["x", "y"], "notes": "n"}], "Deck")
    segs, _ = ingest.extract_file("d.pptx", data)
    assert len(segs) == 2 and "T1" in segs[1]["text"] and "Notes: n" in segs[1]["text"]
    from docx import Document
    d = Document(); d.add_paragraph("Hello docx"); t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "cellA", "cellB"
    buf = io.BytesIO(); d.save(buf)
    segs, _ = ingest.extract_file("d.docx", buf.getvalue())
    assert "Hello docx" in segs[0]["text"] and "cellA | cellB" in segs[0]["text"]
    segs, warn = ingest.extract_file("n.md", b"# Title\nbody text")
    assert segs and not warn

if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            try: fn(); print("PASS", name)
            except Exception as e:
                fails += 1; print("FAIL", name, "->", repr(e))
    sys.exit(1 if fails else 0)
