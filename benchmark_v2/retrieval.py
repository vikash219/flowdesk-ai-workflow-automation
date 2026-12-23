"""Deterministic lexical retrieval baselines, standard library only."""
from collections import Counter
from math import log
import re

def tokens(text):
    return re.findall(r"[a-z0-9]+", text.lower())

def rank(query, documents, method="bm25", k=5):
    if method not in {"bm25", "overlap"}:
        raise ValueError("unknown retrieval method")
    if k < 1:
        raise ValueError("k must be positive")
    if len({d["id"] for d in documents}) != len(documents):
        raise ValueError("document IDs must be unique")
    q = set(tokens(query))
    bags = [Counter(tokens(d["text"])) for d in documents]
    avglen = sum(map(lambda b: sum(b.values()), bags)) / max(len(bags), 1)
    n = len(bags)
    scores = []
    for doc, bag in zip(documents, bags):
        if method == "overlap":
            score = len(q & bag.keys())
        else:
            score = 0.0
            for term in q:
                tf = bag[term]
                df = sum(term in b for b in bags)
                idf = log(1 + (n - df + 0.5) / (df + 0.5))
                norm = 1.2 * (0.25 + 0.75 * sum(bag.values()) / max(avglen, 1))
                score += idf * tf * 2.2 / (tf + norm)
        if score > 0:
            scores.append((doc["id"], score))
    return [doc_id for doc_id, _ in sorted(scores, key=lambda item: (-item[1], item[0]))[:k]]
