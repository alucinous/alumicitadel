"""Bounded, deterministic analysis of supplied data. No I/O or model calls."""
import csv
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import hashlib
import io
import json
import re

_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_SHA = re.compile(r"[a-f0-9]{64}")
_STATUSES = ("pass", "fail", "not_run")
_LIMIT = 32


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def _constant(_):
    raise ValueError("Non-finite JSON number")


def _parse(text, keys):
    if not isinstance(text, str) or not 1 <= len(text.encode("utf-8")) <= 16384:
        raise ValueError("Invalid payload size")
    try:
        obj = json.loads(text, object_pairs_hook=_unique, parse_float=Decimal,
                         parse_constant=_constant)
    except (ValueError, ArithmeticError, RecursionError):
        raise ValueError("Invalid JSON") from None
    return _fields(obj, keys)


def _fields(obj, keys):
    if not isinstance(obj, dict) or set(obj) != set(keys):
        raise ValueError("Unexpected or missing fields")
    return obj


def _items(value, minimum=1, maximum=_LIMIT):
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        raise ValueError("Invalid list length")
    return value


def _id(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("Invalid identifier")
    return value


def _ids(value):
    ids = [_id(v) for v in _items(value)]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate identifier")
    return ids


def _text(value, maximum, *, empty=False):
    if not isinstance(value, str) or len(value.encode("utf-8")) > maximum or (not empty and not value.strip()):
        raise ValueError("Invalid text")
    return value


def _digest_or_null(value):
    if value is not None and (not isinstance(value, str) or not _SHA.fullmatch(value)):
        raise ValueError("Invalid evidence digest")
    return value


def _report(**result):
    return json.dumps({"schema": 1, **result}, ensure_ascii=True, allow_nan=False, sort_keys=True)


def research_triage(text):
    """Summarize supplied candidate metadata, never fetch, install or endorse."""
    data = _parse(text, ("requirements", "candidates"))
    requirements = _ids(data["requirements"])
    seen = set()
    results = []
    for row in _items(data["candidates"]):
        _fields(row, ("id", "origin", "license", "evidence_sha256", "reported_fit"))
        cid = _id(row["id"])
        if cid in seen:
            raise ValueError("Duplicate candidate")
        seen.add(cid)
        for key in ("origin", "license"):
            if row[key] is not None:
                _text(row[key], 512)
        _digest_or_null(row["evidence_sha256"])
        fit = [_id(v) for v in _items(row["reported_fit"], 0)]
        if len(set(fit)) != len(fit) or not set(fit) <= set(requirements):
            raise ValueError("Invalid reported fit")
        missing = [key for key in ("origin", "license", "evidence_sha256") if row[key] is None]
        gaps = [r for r in requirements if r not in fit]
        results.append({"id": cid, "missing_metadata": missing, "unaddressed_requirements": gaps,
                        "ready_for_review": not missing and not gaps})
    return _report(candidates=results, claims_verified=False, requires_human_review=True,
                   scope="supplied metadata only; no license, source or fit validation")


def _observations(rows, expected, *, mapping=False):
    index = {}
    for row in _items(rows, 0, 64 if mapping else _LIMIT):
        fields = ("id", "requirement_id", "status", "evidence_sha256") if mapping else ("id", "status", "evidence_sha256")
        _fields(row, fields)
        key = _id(row["id"])
        if key in index or (not mapping and key not in expected):
            raise ValueError("Duplicate or unexpected check")
        if mapping and _id(row["requirement_id"]) not in expected:
            raise ValueError("Unknown requirement")
        status = row["status"]
        if not isinstance(status, str) or status not in _STATUSES:
            raise ValueError("Invalid check status")
        digest = _digest_or_null(row["evidence_sha256"])
        index[key] = {**row, "reported_pass_with_reference": status == "pass" and digest is not None}
    return index


def verification_gate(text):
    """Account for every expected check; never approve or run a check."""
    data = _parse(text, ("expected", "observations"))
    expected = _ids(data["expected"])
    index = _observations(data["observations"], expected)
    results = [{"id": key, "status": index[key]["status"] if key in index else "missing",
                "evidence_sha256": index[key]["evidence_sha256"] if key in index else None,
                "reported_pass_with_reference": key in index and index[key]["reported_pass_with_reference"]}
               for key in expected]
    return _report(checks=results, all_reported_pass_with_reference=all(r["reported_pass_with_reference"] for r in results),
                   requires_human_review=True, checks_executed=False, evidence_verified=False)


def requirements_trace(text):
    """Map explicitly expected checks to requirements and expose omissions."""
    data = _parse(text, ("requirements", "observations"))
    requirements = {}
    check_owner = {}
    for row in _items(data["requirements"]):
        _fields(row, ("id", "expected_checks"))
        rid = _id(row["id"])
        if rid in requirements:
            raise ValueError("Duplicate requirement")
        checks = _ids(row["expected_checks"])
        if set(checks) & set(check_owner):
            raise ValueError("Check IDs must be globally unique")
        requirements[rid] = checks
        check_owner.update({c: rid for c in checks})
    if len(check_owner) > 64:
        raise ValueError("Too many checks")
    index = _observations(data["observations"], requirements, mapping=True)
    if any(check_owner.get(c) != row["requirement_id"] for c, row in index.items()):
        raise ValueError("Unexpected check or requirement mapping")
    results = []
    for rid, checks in requirements.items():
        incomplete = [c for c in checks if c not in index or not index[c]["reported_pass_with_reference"]]
        results.append({"id": rid, "expected_checks": checks, "incomplete_checks": incomplete,
                        "all_reported_pass_with_reference": not incomplete})
    return _report(requirements=results, all_reported_pass_with_reference=all(r["all_reported_pass_with_reference"] for r in results),
                   requires_human_review=True, checks_executed=False, evidence_verified=False)


def compare_texts(text):
    data = _parse(text, ("first", "second"))
    first, second = (_text(data[k], 12000, empty=True) for k in ("first", "second"))
    def tokens(s):
        return set(re.findall(r"\w+", s.casefold()))
    a, b = tokens(first), tokens(second)
    union = len(a | b)
    return _report(exact_match=first == second,
                   first_sha256=hashlib.sha256(first.encode("utf-8")).hexdigest(),
                   second_sha256=hashlib.sha256(second.encode("utf-8")).hexdigest(),
                   unique_tokens_first=len(a), unique_tokens_second=len(b),
                   shared_unique_tokens=len(a & b), lexical_jaccard=round(len(a & b) / union, 6) if union else None,
                   semantic_equivalence_verified=False)


def numeric_summary(text):
    data = _parse(text, ("values",))
    numbers = []
    for raw in _items(data["values"], 1, 256):
        if type(raw) not in (int, Decimal):
            raise ValueError("Expected decimal numbers")
        n = Decimal(raw)
        # Bound exponent before comparisons/formatting; avoid pathological decimals.
        t = n.as_tuple()
        if not n.is_finite() or len(t.digits) > 19 or not -6 <= t.exponent <= 12 or n.copy_abs() > 10**12:
            raise ValueError("Number out of supported bounds")
        numbers.append(n)
    with localcontext() as ctx:
        ctx.prec = 40
        ctx.rounding = ROUND_HALF_EVEN
        numbers.sort()
        count = len(numbers)
        total = sum(numbers, Decimal(0))
        mid = (numbers[(count - 1)//2] + numbers[count//2]) / 2
        return _report(count=count, minimum=format(numbers[0], "f"), maximum=format(numbers[-1], "f"),
                       total=format(total, "f"), median=format(mid, "f"),
                       mean=format((total / count).quantize(Decimal("0.000001")), "f"),
                       mean_rounding="6 decimal places, half-even")


def csv_profile(text):
    data = _parse(text, ("csv",))
    raw = _text(data["csv"], 12000)
    try:
        reader = csv.reader(io.StringIO(raw, newline=""), strict=True)
        headers = next(reader, [])
        if not 1 <= len(headers) <= 32 or len(set(headers)) != len(headers):
            raise ValueError("Invalid CSV headers")
        for h in headers:
            _text(h, 128)
        missing = [0] * len(headers)
        rows = 0
        for row in reader:
            rows += 1
            if rows > 256 or len(row) != len(headers):
                raise ValueError("CSV dimensions exceeded or irregular row")
            for i, cell in enumerate(row):
                _text(cell, 2048, empty=True)
                missing[i] += not cell.strip()
    except csv.Error:
        raise ValueError("Invalid CSV") from None
    return _report(rows=rows, columns=len(headers),
                   fields=[{"name": h, "missing": n} for h, n in zip(headers, missing)],
                   formulas_executed=False, scope="supplied CSV text only")


# Original bounded callables. No discovery, imports or execution from untrusted input.
ANALYSIS_SKILLS = {
    "skill.research_triage": research_triage,
    "skill.verification_gate": verification_gate,
    "skill.requirements_trace": requirements_trace,
    "skill.compare_texts": compare_texts,
    "skill.numeric_summary": numeric_summary,
    "skill.csv_profile": csv_profile,
}
