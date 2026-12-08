"""Chunking + BM25 retrieval (pure Python, zero cost) so the whole source is searchable,
not just its first few thousand characters.

`entries` is a list of (label, notebook_title, source_dict); label is what the model cites, e.g. "S2".
"""
import math
import re
from collections import Counter

WIN = 200    # words per chunk
STEP = 170   # overlap of 30 words
STOP = set("the a an and or of to in on for with is are was were be been it this that as by at from "
           "what which who how why when do does did can could should would about into than then".split())


def tokenize(text: str) -> list:
    return [t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if t not in STOP]


def all_chunks(entries) -> list:
    chunks = []
    for label, nb_title, src in entries:
        for seg in src["segments"]:
            words = seg["text"].split()
            for i in range(0, len(words), STEP):
                part = " ".join(words[i:i + WIN])
                if part.strip():
                    chunks.append({"label": label, "src": src["name"], "nb": nb_title,
                                   "loc": seg["loc"], "text": part})
                if i + WIN >= len(words):
                    break
    return chunks


class BM25:
    def __init__(self, docs, k1=1.4, b=0.75):
        self.k1, self.b = k1, b
        self.docs = docs
        self.n = len(docs)
        self.avg = (sum(len(d) for d in docs) / self.n) if self.n else 1
        self.tf = [Counter(d) for d in docs]
        df = Counter()
        for d in docs:
            df.update(set(d))
        self.idf = {t: math.log(1 + (self.n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    def scores(self, query):
        out = []
        for tf, d in zip(self.tf, self.docs):
            s, length = 0.0, len(d)
            for t in set(query):
                f = tf.get(t, 0)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * length / self.avg))
            out.append(s)
        return out


def _format(chunks) -> tuple:
    blocks, used, seen = [], [], set()
    for c in chunks:
        blocks.append(f"[{c['label']} {c['loc']}] ({c['src']})\n{c['text']}")
        if c["label"] not in seen:
            seen.add(c["label"])
            used.append((c["label"], c["src"]))
    return "\n\n".join(blocks), used


def _spread(chunks, budget):
    """Evenly sample chunks from every source so long documents are covered end to end."""
    by_label = {}
    for c in chunks:
        by_label.setdefault(c["label"], []).append(c)
    per = max(1, budget // max(len(by_label), 1))
    picked = []
    for items in by_label.values():
        avg = max(1, sum(len(c["text"]) for c in items) // len(items))
        n = min(len(items), max(1, per // avg))
        if n >= len(items):
            picked += items
        elif n == 1:
            picked.append(items[0])
        else:
            picked += [items[round(j * (len(items) - 1) / (n - 1))] for j in range(n)]
    return picked


def select_context(entries, query: str, budget: int = 24000, k: int = 10) -> tuple:
    """Context for answering a question. Small corpora go in whole; large ones via BM25."""
    chunks = all_chunks(entries)
    if not chunks:
        return "", []
    if sum(len(c["text"]) for c in chunks) <= budget:
        return _format(chunks)
    q = tokenize(query)
    scores = BM25([tokenize(c["text"]) for c in chunks]).scores(q) if q else [0.0] * len(chunks)
    if max(scores) <= 0:
        return _format(_spread(chunks, budget))
    top, size = [], 0
    for i in sorted(range(len(chunks)), key=lambda i: scores[i], reverse=True)[:k]:
        if scores[i] <= 0 or (top and size + len(chunks[i]["text"]) > budget):
            break
        top.append(i)
        size += len(chunks[i]["text"])
    return _format([chunks[i] for i in sorted(top)])


def broad_context(entries, budget: int = 24000) -> tuple:
    """Context for whole-corpus tasks (guides, podcasts, slides)."""
    chunks = all_chunks(entries)
    if not chunks:
        return "", []
    if sum(len(c["text"]) for c in chunks) <= budget:
        return _format(chunks)
    return _format(_spread(chunks, budget))
