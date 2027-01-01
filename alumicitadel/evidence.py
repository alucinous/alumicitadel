"""Offline evidence matching against supplied source text, not fact checking."""
import hashlib
import json
import re

_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_SHA = re.compile(r"[a-f0-9]{64}")

def _unique(pairs):
    result=dict(pairs)
    if len(result)!=len(pairs):
        raise ValueError("Duplicate JSON key")
    return result

def verify_evidence(payload):
    """Return a JSON report. A match proves only literal presence in supplied text."""
    if not isinstance(payload, str) or not 1 <= len(payload) <= 16384:
        raise ValueError("Invalid evidence payload")
    try:
        data = json.loads(payload,object_pairs_hook=_unique)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Invalid JSON") from exc
    if not isinstance(data, dict) or set(data) != {"sources","evidence"}:
        raise ValueError("Expected sources and evidence")
    sources, evidence = data["sources"], data["evidence"]
    if not isinstance(evidence,list) or not 1 <= len(evidence) <= 32:
        raise ValueError("Expected 1 to 32 evidence items")
    index,manifest = _source_index(sources)
    results = []
    for item in evidence:
        if not isinstance(item,dict) or set(item) != {"source_id","quote"}:
            raise ValueError("Invalid evidence item")
        sid, quote = item["source_id"], item["quote"]
        if not isinstance(sid,str) or not _ID.fullmatch(sid):
            raise ValueError("Invalid source reference")
        if not isinstance(quote,str) or not quote.strip() or len(quote)>1000:
            raise ValueError("Invalid quote")
        offset = index[sid].find(quote) if sid in index else -1
        results.append({"source_id":sid,"matched":offset>=0,
                        "offset":offset if offset>=0 else None,
                        "reason":"literal_match" if offset>=0 else ("quote_not_found" if sid in index else "unknown_source")})
    return json.dumps({"all_matched":all(row["matched"] for row in results),
                       "requires_human_review":True,"source_authenticity_verified":False,
                       "claims_verified":False,"sources":manifest,"results":results},ensure_ascii=False)


def _source_index(sources):
    if not isinstance(sources,list) or not 1 <= len(sources) <= 8:
        raise ValueError("Expected 1 to 8 sources")
    index = {}
    manifest = []
    for source in sources:
        if not isinstance(source,dict) or not {"id","text"} <= set(source) <= {"id","text","origin","expected_sha256"}:
            raise ValueError("Invalid source")
        sid, content = source["id"], source["text"]
        if not isinstance(sid,str) or not _ID.fullmatch(sid) or sid in index:
            raise ValueError("Invalid or duplicate source ID")
        if not isinstance(content,str) or not content.strip() or len(content)>12000:
            raise ValueError("Invalid source text")
        origin=source.get("origin")
        if "origin" in source and (not isinstance(origin,str) or not origin.strip() or len(origin)>2048):
            raise ValueError("Invalid supplied origin")
        digest=hashlib.sha256(content.encode("utf-8")).hexdigest()
        expected=source.get("expected_sha256")
        if "expected_sha256" in source and (not isinstance(expected,str) or not _SHA.fullmatch(expected) or digest!=expected):
            raise ValueError("Source digest mismatch or invalid digest")
        manifest.append({"id":sid,"sha256":digest,"provided_origin":origin,
                         "provided_digest_matched":expected is not None})
        index[sid] = content
    if sum(map(len,index.values())) > 12000:
        raise ValueError("Source text limit exceeded")
    return index,manifest


def rank_sources(payload):
    """Rank explicitly supplied material, never search the web or endorse claims."""
    from .retrieval import rank_texts
    if not isinstance(payload,str) or not 1 <= len(payload) <= 16384:
        raise ValueError("Invalid source ranking payload")
    data=json.loads(payload,object_pairs_hook=_unique)
    if not isinstance(data,dict) or set(data)!={"query","sources"}:
        raise ValueError("Expected query and sources")
    index,manifest=_source_index(data["sources"])
    ranked=rank_texts(data["query"],index.items(),limit=8)
    fingerprints={}
    for row in manifest:
        fingerprints.setdefault(row["sha256"],[]).append(row["id"])
    return json.dumps({"method":"lexical sparse cosine; not a credibility score",
        "ranked":ranked,"sources":manifest,
        "duplicate_text_groups":[ids for ids in fingerprints.values() if len(ids)>1],
        "requires_human_review":True,"claims_verified":False,
        "source_authenticity_verified":False},ensure_ascii=False)
