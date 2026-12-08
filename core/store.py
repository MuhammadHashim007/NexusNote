"""Workspace data model, backup/restore and optional cloud sync (Supabase, free tier)."""
import hashlib
import json
import uuid
from datetime import datetime

import requests

SAMPLE = """# Zero-Trust Architecture
Zero-Trust Architecture (ZTA) removes implicit trust based on network location. Every access request is verified
using identity, device posture and least-privilege policy (NIST SP 800-207).
Pillars: 1) Identity verification with MFA and short-lived tokens. 2) Micro-segmentation to block lateral movement.
3) Continuous telemetry that revokes access on anomalous behaviour.
Traditional perimeter firewalls assume internal traffic is safe, whereas ZTA treats every packet as potentially hostile."""


def new_id() -> str:
    return uuid.uuid4().hex[:8]


def normalize(nb: dict) -> dict:
    """Fill every field the app expects, so old or hand-edited backups still load."""
    nb.setdefault("id", new_id())
    nb.setdefault("title", "Untitled")
    nb.setdefault("folder", "General")
    nb.setdefault("tags", [])
    nb.setdefault("created", datetime.now().strftime("%Y-%m-%d"))
    nb.setdefault("sources", [])
    nb.setdefault("chat", [])
    nb.setdefault("notes", "")
    nb.setdefault("studio", {})
    nb.setdefault("cards", [])
    nb.setdefault("fc_i", 0)
    nb.setdefault("fc_flip", False)
    nb.setdefault("fc_step", 0)
    nb.setdefault("quiz", [])
    nb.setdefault("quiz_gen", 0)
    nb.setdefault("quiz_scores", [])
    for s in nb["sources"]:
        s.setdefault("id", new_id())
        s.setdefault("active", True)
        s.setdefault("type", "NOTE")
        if "segments" not in s:  # migrate from a plain-text backup
            text = s.pop("content", "")
            words = text.split()
            s["segments"] = [{"loc": f"§{i // 250 + 1}", "text": " ".join(words[i:i + 250])}
                             for i in range(0, len(words), 250)]
    return nb


def new_notebook(title: str, folder: str = "General", tags=None) -> dict:
    return normalize({"title": title.strip() or "Untitled", "folder": folder.strip() or "General",
                      "tags": list(tags or []), "notes": f"## {title.strip() or 'Notes'}\n"})


def sample_notebook() -> dict:
    nb = new_notebook("Zero-Trust (sample)", "Examples", ["Security", "Sample"])
    add_source(nb, "Zero-Trust_Brief.md", "MARKDOWN", [{"loc": "§1", "text": SAMPLE}])
    return nb


def add_source(nb: dict, name: str, typ: str, segments: list) -> None:
    nb["sources"].append({"id": new_id(), "name": name, "type": typ, "active": True, "segments": segments})


def source_words(src: dict) -> int:
    return sum(len(s["text"].split()) for s in src["segments"])


# ----------------------------------------------------------------------------- backup
def to_payload(nbs: dict, active: str) -> dict:
    clean = {}
    for nid, nb in nbs.items():
        c = dict(nb)
        c["studio"] = {k: v for k, v in nb.get("studio", {}).items() if not isinstance(v, (bytes, bytearray))}
        clean[nid] = c
    return {"version": 2, "active": active, "notebooks": clean}


def export_json(nbs: dict, active: str) -> str:
    return json.dumps(to_payload(nbs, active), indent=1)


def from_payload(data: dict):
    """Return (notebooks dict, active id). Raises ValueError on a bad file."""
    raw = data.get("notebooks") if isinstance(data, dict) else None
    if not raw or not isinstance(raw, dict):
        raise ValueError("This file does not contain any notebooks.")
    nbs = {}
    for key, nb in raw.items():
        if not isinstance(nb, dict):
            continue
        nb["id"] = nb.get("id") or key
        nbs[nb["id"]] = normalize(nb)
    if not nbs:
        raise ValueError("No valid notebooks found.")
    active = data.get("active")
    return nbs, active if active in nbs else next(iter(nbs))


def import_json(text: str):
    return from_payload(json.loads(text))


def merge(existing: dict, incoming: dict) -> dict:
    out = dict(existing)
    for nb in incoming.values():
        if nb["id"] in out:
            nb["id"] = new_id()
        out[nb["id"]] = nb
    return out


# ----------------------------------------------------------------------------- cloud (Supabase RPC)
def _hash(code: str) -> str:
    return hashlib.sha256(code.strip().encode()).hexdigest()


def _headers(key: str) -> dict:
    return {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def cloud_save(url: str, key: str, code: str, payload: dict) -> None:
    r = requests.post(f"{url.rstrip('/')}/rest/v1/rpc/ws_put", headers=_headers(key), timeout=30,
                      data=json.dumps({"p_hash": _hash(code), "p_data": payload}))
    r.raise_for_status()


def cloud_load(url: str, key: str, code: str):
    r = requests.post(f"{url.rstrip('/')}/rest/v1/rpc/ws_get", headers=_headers(key), timeout=30,
                      data=json.dumps({"p_hash": _hash(code)}))
    r.raise_for_status()
    return r.json()
