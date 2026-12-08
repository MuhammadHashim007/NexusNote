"""Turn files, URLs, YouTube links and research queries into text segments.

A segment is {"loc": "p.3", "text": "..."}; loc is what citations point to.
"""
import io
import ipaddress
import socket
import xml.etree.ElementTree as ET
from urllib.parse import parse_qs, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

UA = {"User-Agent": "Mozilla/5.0 (compatible; NexusNote/2.0)"}
MAX_BYTES = 3_000_000
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")


def segment_text(text: str, prefix: str = "§", words: int = 250) -> list:
    ws = (text or "").split()
    return [
        {"loc": f"{prefix}{i // words + 1}", "text": " ".join(ws[i:i + words])}
        for i in range(0, len(ws), words)
    ]


# ----------------------------------------------------------------------------- files
def _read_pdf(data: bytes):
    from pypdf import PdfReader

    segs = []
    for n, page in enumerate(PdfReader(io.BytesIO(data)).pages, start=1):
        t = (page.extract_text() or "").strip()
        if t:
            segs.append({"loc": f"p.{n}", "text": t})
    warn = "" if segs else "No text layer found (scanned PDF?). Export the pages as images and upload those for OCR."
    return segs, warn


def _read_docx(data: bytes):
    from docx import Document

    doc = Document(io.BytesIO(data))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    return segment_text("\n".join(parts)), ""


def _shape_text(shape) -> list:
    out = []
    if getattr(shape, "shape_type", None) == 6:  # group
        for s in shape.shapes:
            out += _shape_text(s)
    if getattr(shape, "has_text_frame", False) and shape.has_text_frame and shape.text_frame.text.strip():
        out.append(shape.text_frame.text.strip())
    if getattr(shape, "has_table", False) and shape.has_table:
        for row in shape.table.rows:
            out.append(" | ".join(c.text.strip() for c in row.cells))
    return out


def _read_pptx(data: bytes):
    from pptx import Presentation

    segs = []
    for n, slide in enumerate(Presentation(io.BytesIO(data)).slides, start=1):
        items = []
        for sh in slide.shapes:
            items += _shape_text(sh)
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip():
            items.append("Notes: " + slide.notes_slide.notes_text_frame.text.strip())
        if items:
            segs.append({"loc": f"slide {n}", "text": "\n".join(items)})
    return segs, ""


def extract_file(name: str, data: bytes, ocr=None):
    """Return (segments, warning). `ocr(bytes) -> str` handles images."""
    low = name.lower()
    if low.endswith(IMAGE_EXT):
        if ocr is None:
            return [], "Image OCR is not available."
        return segment_text(ocr(data), prefix="img "), ""
    if low.endswith(".pdf"):
        return _read_pdf(data)
    if low.endswith(".docx"):
        return _read_docx(data)
    if low.endswith(".pptx"):
        return _read_pptx(data)
    return segment_text(data.decode("utf-8", errors="ignore")), ""


# ----------------------------------------------------------------------------- web
def _check_host(url: str):
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError("Only http(s) URLs are allowed.")
    port = p.port or (443 if p.scheme == "https" else 80)
    for info in socket.getaddrinfo(p.hostname, port):
        ip = ipaddress.ip_address(info[4][0])
        if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                or ip.is_multicast or ip.is_unspecified):
            raise ValueError("That address is not allowed (private or internal network).")


def fetch_url(url: str):
    """Fetch a public page. Returns (title, segments). Blocks internal addresses, caps size."""
    cur = url.strip()
    for _ in range(4):
        _check_host(cur)
        r = requests.get(cur, headers=UA, timeout=15, stream=True, allow_redirects=False)
        if r.status_code in (301, 302, 303, 307, 308):
            cur = urljoin(cur, r.headers.get("location", ""))
            r.close()
            continue
        r.raise_for_status()
        raw = b""
        for chunk in r.iter_content(65536):
            raw += chunk
            if len(raw) > MAX_BYTES:
                break
        ctype = r.headers.get("content-type", "").lower()
        enc = r.encoding or "utf-8"
        r.close()
        if "pdf" in ctype or cur.lower().endswith(".pdf"):
            segs, _ = _read_pdf(raw)
            return cur, segs
        soup = BeautifulSoup(raw.decode(enc, errors="ignore"), "html.parser")
        title = (soup.title.string.strip() if soup.title and soup.title.string else cur)[:80]
        for tag in soup(["script", "style", "nav", "footer", "header", "aside", "form", "noscript"]):
            tag.decompose()
        lines = [ln.strip() for ln in soup.get_text("\n").splitlines() if ln.strip()]
        return title, segment_text("\n".join(lines)[:120_000])
    raise ValueError("Too many redirects.")


def youtube_id(url: str) -> str:
    p = urlparse(url.strip())
    if "youtu.be" in p.netloc:
        return p.path.lstrip("/").split("/")[0]
    if "youtube.com" in p.netloc:
        if p.path == "/watch":
            return parse_qs(p.query).get("v", [""])[0]
        parts = p.path.split("/")
        if len(parts) > 2 and parts[1] in ("shorts", "embed", "live"):
            return parts[2]
    return ""


def youtube_transcript(url: str):
    """Return (video_id, segments grouped per minute). Raises ValueError with a friendly message."""
    vid = youtube_id(url)
    if not vid:
        raise ValueError("Could not find a video ID in that URL.")
    try:
        from youtube_transcript_api import YouTubeTranscriptApi

        fetched = YouTubeTranscriptApi().fetch(vid, languages=["en", "en-US", "en-GB"])
        snippets = [(float(s.start), s.text) for s in fetched]
    except Exception as e:
        raise ValueError(
            f"No transcript available ({type(e).__name__}). YouTube often blocks cloud servers; "
            "paste the transcript manually via 'Paste text' instead."
        )
    segs, bucket, start = [], [], 0
    for t, text in snippets:
        if int(t // 60) != start and bucket:
            segs.append({"loc": f"{start}:00", "text": " ".join(bucket)})
            bucket = []
        start = int(t // 60)
        bucket.append(text.replace("\n", " "))
    if bucket:
        segs.append({"loc": f"{start}:00", "text": " ".join(bucket)})
    return vid, segs


# ----------------------------------------------------------------------------- voice
def transcribe(wav_bytes: bytes):
    """Return (text, error). Uses the free Google web-speech endpoint (unofficial, may fail)."""
    try:
        import speech_recognition as sr
    except Exception:
        return "", "Voice input is unavailable (SpeechRecognition not installed)."
    try:
        rec = sr.Recognizer()
        with sr.AudioFile(io.BytesIO(wav_bytes)) as src:
            audio = rec.record(src)
        return rec.recognize_google(audio), ""
    except sr.UnknownValueError:
        return "", "Could not understand the audio. Try again closer to the mic."
    except Exception as e:
        return "", f"Voice recognition failed: {e}"


# ----------------------------------------------------------------------------- research
_WIKI = "https://en.wikipedia.org/w/api.php"


def research(topic: str, max_pages: int = 3) -> list:
    """Collect REAL sources (Wikipedia, arXiv, web search). No LLM involved, so nothing is invented."""
    found = []
    try:
        hits = requests.get(_WIKI, headers=UA, timeout=12, params={
            "action": "query", "list": "search", "srsearch": topic, "srlimit": 2, "format": "json"}).json()
        for h in hits["query"]["search"]:
            page = requests.get(_WIKI, headers=UA, timeout=12, params={
                "action": "query", "prop": "extracts", "explaintext": 1, "redirects": 1,
                "titles": h["title"], "format": "json"}).json()
            text = next(iter(page["query"]["pages"].values())).get("extract", "")[:30000]
            if text:
                found.append({"name": f"Wikipedia: {h['title']}", "type": "WIKI", "segments": segment_text(text)})
    except Exception:
        pass
    try:
        xml = requests.get("https://export.arxiv.org/api/query", headers=UA, timeout=15,
                           params={"search_query": f"all:{topic}", "max_results": 3}).text
        ns = {"a": "http://www.w3.org/2005/Atom"}
        for e in ET.fromstring(xml).findall("a:entry", ns):
            title = " ".join(e.findtext("a:title", "", ns).split())
            summary = " ".join(e.findtext("a:summary", "", ns).split())
            link = e.findtext("a:id", "", ns)
            if summary:
                found.append({"name": f"arXiv: {title[:60]}", "type": "ARXIV",
                              "segments": segment_text(f"{title}. {summary} Link: {link}")})
    except Exception:
        pass
    try:
        from ddgs import DDGS

        n = 0
        for h in DDGS().text(topic, max_results=max_pages + 3):
            if n >= max_pages:
                break
            try:
                title, segs = fetch_url(h["href"])
                if segs:
                    found.append({"name": f"Web: {title}", "type": "WEB", "segments": segs})
                    n += 1
            except Exception:
                continue
    except Exception:
        pass
    return found
