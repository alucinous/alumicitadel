"""Opt-in bounded semantic retrieval over already authorized memory records.

Only synthetic or approved local memory enters an explicitly trusted local Ollama
daemon. No vector persistence, generation, fallback or automatic context injection.
"""
import hashlib
import json
import math
from .models import OllamaModel
from .profile import _local_model
from .retrieval import rank_texts, validate_query

CANDIDATE_LIMIT = 12
PREVIEW_BYTES = 768
MAX_DIMENSIONS = 4096


def preview(text):
    return text.encode("utf-8")[:PREVIEW_BYTES].decode("utf-8", errors="ignore")


def unit_vectors(vectors, count):
    if not isinstance(vectors, list) or len(vectors) != count or not count:
        raise ValueError("Invalid embedding count")
    width = len(vectors[0]) if isinstance(vectors[0], list) else 0
    if not 1 <= width <= MAX_DIMENSIONS:
        raise ValueError("Invalid embedding width")
    normalized = []
    for vector in vectors:
        if (not isinstance(vector, list) or len(vector) != width
                or any(type(x) not in (int, float) or not -1e6 <= x <= 1e6
                       or not math.isfinite(x) for x in vector)):
            raise ValueError("Invalid embedding vector")
        norm = math.sqrt(math.fsum(x*x for x in vector))
        if not norm:
            raise ValueError("Zero embedding vector")
        normalized.append([x/norm for x in vector])
    return normalized


class OllamaEmbedder(OllamaModel):
    """Fixed loopback transport, exact installed local tag, one bounded batch."""
    def __init__(self, model, *, timeout=120, port=11434):
        if not _local_model(model) or ":" not in model:
            raise ValueError("An explicit local embedding model tag is required")
        super().__init__(model, timeout=timeout, port=port)

    def embed(self, texts):
        if (not isinstance(texts, list) or not 1 <= len(texts) <= CANDIDATE_LIMIT+1
                or any(not isinstance(s, str) or not s.strip()
                       or len(s.encode("utf-8")) > 2048 for s in texts)
                or sum(len(s.encode("utf-8")) for s in texts) > 12288):
            raise ValueError("Invalid embedding inputs")
        if not self.check_installed():
            raise RuntimeError("Local embedding model not installed or remote")
        payload = {"model": self.model, "input": texts, "truncate": False,
                   "keep_alive": 0, "options": {"num_ctx": 2048}}
        data = self._request("/api/embed", json.dumps(payload).encode())
        if not isinstance(data, dict) or data.get("model") != self.model:
            raise ValueError("Unexpected embedding model")
        vectors = unit_vectors(data.get("embeddings"), len(texts))
        count = data.get("prompt_eval_count")
        tokens = count if type(count) is int and 0 < count <= 10**8 else None
        return vectors, tokens


class SemanticRetriever:
    def __init__(self, embedder, router, ledger):
        self.embedder, self.router, self.ledger = embedder, router, ledger

    def search(self, agent, query, rows, *, limit, mode):
        validate_query(query)
        if type(limit) is not int or not 1 <= limit <= 10 or mode not in ("semantic", "hybrid"):
            raise ValueError("Invalid semantic search options")
        if len(rows) > CANDIDATE_LIMIT:
            raise ValueError("Too many candidates")
        # Drop whitespace-only previews (a record may start with long whitespace).
        candidates = [(i, owner, body, preview(body)) for i, owner, body in rows]
        candidates = [item for item in candidates if item[3].strip()]
        result = {"method": "dense cosine" if mode == "semantic" else "weighted cosine (85% dense + 15% lexical)",
                  "mode": mode, "embedding_model": self.embedder.model,
                  "candidate_count": len(candidates), "candidate_limit": CANDIDATE_LIMIT,
                  "preview_bytes": PREVIEW_BYTES, "results": [],
                  "requires_human_review": True, "automatic_context_injection": False,
                  "accounted_tokens": 0, "reported_tokens": None}
        if not candidates:
            return result
        texts = [query] + [c[3] for c in candidates]
        reserve = sum(len(s.encode("utf-8")) + 64 for s in texts)
        with self.router.local_model_slot():
            reservation = self.ledger.reserve(agent, "embedding:"+self.embedder.model, reserve)
            try:
                vectors, actual = self.embedder.embed(texts)
                # Revalidate even for alternate trusted adapters used by tests.
                vectors = unit_vectors(vectors, len(texts))
                if actual is not None and (type(actual) is not int or not 1 <= actual <= 10**8):
                    raise ValueError("Invalid embedding usage")
                dense = [(i, max(-1.0,min(1.0,math.fsum(a*b for a,b in zip(vectors[0],vector)))))
                         for (i,_,_,_), vector in zip(candidates,vectors[1:])]
            except Exception:
                self.ledger.settle(reservation, failed=True)
                # Never forward daemon response bodies, embedded text or transport URLs.
                raise RuntimeError("Local embedding search failed; no automatic retry") from None
            self.ledger.settle(reservation, actual)
        dense.sort(key=lambda item:-item[1])
        scores = dict(dense)
        if mode == "hybrid":
            lexical = rank_texts(query, ((i,p) for i,_,_,p in candidates), limit=CANDIDATE_LIMIT)
            # Equal-weight rank fusion can reward generic word overlap so
            # strongly that an excellent semantic match with zero shared words
            # disappears. Combine cosine magnitudes, favoring meaning.
            lexical_scores = {item["id"]:item["score"] for item in lexical}
            ranked = sorted(((i,.85*score+.15*lexical_scores.get(i,0.0))
                             for i,score in dense),key=lambda item:-item[1])
        else:
            ranked = dense
        visible = {i:(owner,body,p) for i,owner,body,p in candidates}
        for i,score in ranked[:limit]:
            owner,body,p = visible[i]
            result["results"].append({"id":i,"owner":owner,"text":p,"truncated":p!=body,
                "sha256":hashlib.sha256(body.encode("utf-8")).hexdigest(),
                "score":round(score,6),"semantic_score":round(scores[i],6)})
        result.update(accounted_tokens=reserve if actual is None else actual, reported_tokens=actual)
        return result
