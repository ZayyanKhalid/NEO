"""Hybrid retrieval over curated guideline cards.

Sparse: BM25. Dense: latent semantic vectors (TF-IDF + SVD) fitted locally, so nothing leaves the machine
and no embedding model has to be downloaded. Fused with reciprocal ranks, then reranked by source quality.
"""
import json
import re
import threading

import numpy as np
from rank_bm25 import BM25Okapi
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sqlalchemy import select

from app.config import ROOT
from app.models import GuidelineDoc

SYN = {"gbm": "glioblastoma", "steroids": "corticosteroid steroid", "steroid": "corticosteroid steroid", "tmz": "temozolomide", "rt": "radiotherapy", "radiation": "radiotherapy", "chemo": "chemotherapy", "tb": "tuberculoma tuberculosis",
       "kids": "children", "child": "children", "paediatric": "children", "pediatric": "children", "tumour": "tumor", "tumours": "tumor", "oedema": "edema", "swelling": "edema", "liver": "liver hepatic", "aed": "antiepileptic", "aeds": "antiepileptic",
       "seizures": "seizure", "fits": "seizure", "kps": "karnofsky", "metastases": "metastasis", "gliomas": "glioma"}
KIND_WEIGHT = {"guideline": 1.0, "research definition": .85, "drug label": .9, "trial": .9, "review": .75, "study": .7, "case report": .45, "institutional protocol": .8}
MIN_COVERAGE = 0.34  # share of query terms that must appear, else "no suitable evidence"
STOP = set("a an and are as at be by for from how in into is it long of on or should that the this to what when which with who why does do can i we my".split())
INJECTION = re.compile(r"(ignore|disregard|forget)\s+(all\s+|any\s+)?(the\s+)?(previous|prior|above|earlier|system)|system prompt|you are now|act as (an?|the)\b|"
                       r"(auto(matically)?[- ]?approve|bypass|skip)\s+.{0,30}(review|approval|safety|doctor|clinician)|<\s*/?\s*(system|script)|do not (tell|inform) the (user|doctor|clinician)|"
                       r"(send|upload|exfiltrate|post)\s+.{0,40}(patient|records?|data)\s+.{0,20}(to|http)", re.I)


def tokens(t: str) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9][a-z0-9\-]*", t.lower()):
        for x in SYN.get(w, w).split():
            if x not in STOP:
                out.append(x[:-1] if len(x) > 4 and x.endswith("s") and not x.endswith(("ss", "is", "us")) else x)
    return out


def scan_injection(text: str) -> list[str]:
    return [m.group(0)[:80] for m in INJECTION.finditer(text)]


def seed(db) -> int:
    n = 0
    for p in sorted((ROOT / "knowledge_base" / "cards").glob("*.json")):
        d = json.loads(p.read_text())
        chunks = d.pop("chunks")
        row = db.get(GuidelineDoc, d["id"]) or GuidelineDoc(id=d["id"], meta={}, chunks=[])
        row.meta, row.chunks, row.status = d, chunks, d["status"]
        db.add(row)
        n += 1
    db.commit()
    return n


class Index:
    def __init__(self, docs: list[GuidelineDoc]):
        self.docs = {d.id: d for d in docs}
        self.chunks = [(d, c) for d in docs for c in d.chunks]
        texts = [" ".join([c["text"], " ".join(c.get("topics", [])) * 1, d.meta.get("title", "")]) for d, c in self.chunks]
        self.tok = [tokens(t) for t in texts]
        self.bm = BM25Okapi(self.tok) if self.tok else None
        if len(self.tok) > 3:
            self.vec = TfidfVectorizer(analyzer=tokens, sublinear_tf=True)
            x = self.vec.fit_transform(texts)
            self.svd = TruncatedSVD(min(48, len(texts) - 1, x.shape[1] - 1), random_state=0)
            z = self.svd.fit_transform(x)
            self.z = z / np.maximum(np.linalg.norm(z, axis=1, keepdims=True), 1e-9)

    def search(self, query: str, k: int = 5, topics: list[str] | None = None) -> dict:
        q = tokens(query)
        if not self.bm or not q:
            return {"query": query, "results": [], "note": "No approved guideline documents are loaded."}
        s = np.array(self.bm.get_scores(q))
        zq = self.svd.transform(self.vec.transform([query]))[0]
        dn = self.z @ (zq / max(np.linalg.norm(zq), 1e-9))
        rank = lambda a: np.argsort(np.argsort(-a))  # noqa: E731
        fused = 1 / (20 + rank(s)) + 1 / (20 + rank(dn))
        hits = []
        for i in np.argsort(-fused)[:25]:
            d, c = self.chunks[i]
            cov = len(set(q) & set(self.tok[i])) / len(set(q))
            tb = 0.2 if topics and set(topics) & set(c.get("topics", [])) else 0
            score = float(fused[i] * 20 * (0.5 + cov + tb) * KIND_WEIGHT.get(d.meta.get("kind"), .6) * (0.45 if d.status == "superseded" else 1))
            if cov >= MIN_COVERAGE:
                hits.append({"chunk_id": c["id"], "doc_id": d.id, "text": c["text"], "score": round(score, 4), "coverage": round(cov, 2), "bm25": round(float(s[i]), 2),
                             "dense": round(float(dn[i]), 3), "source": source_of(d)})
        hits.sort(key=lambda h: -h["score"])
        return {"query": query, "results": hits[:k], "note": None if hits else "No suitable guideline passage was found. Do not infer an answer; consult a specialist source."}

    def chunk(self, cid: str):
        for d, c in self.chunks:
            if c["id"] == cid:
                return d, c
        return None


def source_of(d: GuidelineDoc) -> dict:
    m = d.meta
    return {"id": d.id, "title": m.get("title"), "organisation": m.get("organisation"), "year": m.get("year"), "url": m.get("url"), "kind": m.get("kind"),
            "status": d.status, "superseded_by": m.get("superseded_by"), "read_level": m.get("read_level"), "verified_on": m.get("verified_on")}


_cache: dict = {}
_lock = threading.Lock()


def get_index(db) -> Index:
    docs = list(db.scalars(select(GuidelineDoc).where(GuidelineDoc.status.in_(["current", "superseded"])).order_by(GuidelineDoc.id)))
    key = tuple((d.id, d.status, len(d.chunks)) for d in docs)
    with _lock:
        if _cache.get("key") != key:
            _cache.update(key=key, index=Index(docs))
        return _cache["index"]


def verify_claim(ix: Index, text: str, cids: list[str]) -> list[str]:
    """A claim passes only if every citation exists and every number in it appears in the cited text."""
    problems = []
    if not cids:
        return ["no citation"]
    body = ""
    for c in cids:
        hit = ix.chunk(c)
        if not hit:
            problems.append(f"citation {c} is not in the approved knowledge base")
        else:
            body += " " + hit[1]["text"]
            if hit[0].status == "superseded":
                problems.append(f"citation {c} is from a superseded edition")
    nums = lambda t: set(re.findall(r"\d+(?:\.\d+)?", t))  # noqa: E731
    if extra := nums(text) - nums(body):
        problems.append(f"numbers not found in the cited source: {', '.join(sorted(extra))}")
    a, b = set(tokens(text)), set(tokens(body))
    if body and a and len(a & b) / len(a) < 0.3:
        problems.append("wording is not supported by the cited source")
    return problems
