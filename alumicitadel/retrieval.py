"""Bounded offline sparse lexical vectors. No embedding service or semantic claims."""
from collections import Counter
import hashlib
import math
import re
import unicodedata


def _vector(text):
    normalized = unicodedata.normalize("NFKD", text.casefold())
    normalized = "".join(c for c in normalized if not unicodedata.combining(c))
    return Counter(re.findall(r"[^\W_]{2,64}",normalized,flags=re.UNICODE))


def validate_query(query):
    if not isinstance(query,str) or not query.strip() or len(query)>512:
        raise ValueError("Invalid retrieval query")
    result=_vector(query)
    if not result:
        raise ValueError("Query must contain searchable terms")
    return result


def rank_texts(query, records, *, limit=5):
    """Rank supplied authorized (ID, text) records; never queries storage/network."""
    if type(limit) is not int or not 1<=limit<=20:
        raise ValueError("Invalid retrieval limit")
    needle=validate_query(query)
    norm=math.sqrt(sum(v*v for v in needle.values()))
    ranked=[]
    for identifier,text in records:
        vector=_vector(text)
        overlap=sum(needle[k]*vector[k] for k in needle.keys() & vector.keys())
        if not overlap:
            continue
        score=overlap/(norm*math.sqrt(sum(v*v for v in vector.values())))
        ranked.append((score, identifier, hashlib.sha256(text.encode("utf-8")).hexdigest()))
    # Stable input-order tie break; only include positive lexical matches.
    ranked.sort(key=lambda row: -row[0])
    return [{"id":identifier,"score":round(score,6),"sha256":digest}
            for score,identifier,digest in ranked[:limit]]
