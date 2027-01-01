"""Isolated NVIDIA hosted prototype probe; no workspace, task, or provider fallback."""
import json
import os
import ssl
from time import monotonic
import urllib.error
import urllib.request
from .models import _NoRedirect

ENDPOINT = "https://integrate.api.nvidia.com/v1/chat/completions"
MODEL = "nvidia/nemotron-3-ultra-550b-a55b"
_PROMPT = "Return exactly the single word CITADEL. No other text."
_MAX_COMPLETION = 256
_MAX_RESPONSE = 65536


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate response field")
    return result


def _no_constant(_):
    raise ValueError("Non-finite number")


def _parse(raw):
    if len(raw) > _MAX_RESPONSE:
        raise ValueError("Response too large")
    data = json.loads(raw.decode("utf-8"),object_pairs_hook=_object,parse_constant=_no_constant)
    if not isinstance(data,dict) or data.get("model") != MODEL:
        raise ValueError("Unexpected model")
    choices = data.get("choices")
    if not isinstance(choices,list) or len(choices) != 1 or not isinstance(choices[0],dict):
        raise ValueError("Unexpected choices")
    choice = choices[0]
    msg = choice.get("message")
    if (choice.get("finish_reason") != "stop" or not isinstance(msg,dict)
            or msg.get("role") != "assistant" or msg.get("tool_calls") or msg.get("function_call")
            or not isinstance(msg.get("content"),str) or not msg["content"].strip()):
        raise ValueError("Missing complete final text")
    usage = data.get("usage")
    if not isinstance(usage,dict):
        raise ValueError("Missing usage")
    counts = tuple(usage.get(k) for k in ("prompt_tokens","completion_tokens","total_tokens"))
    if (any(type(n) is not int or not 0 <= n <= 10**6 for n in counts)
            or counts[0] <= 0 or not 1 <= counts[1] <= _MAX_COMPLETION
            or counts[2] != counts[0]+counts[1]):
        raise ValueError("Invalid usage")
    return msg["content"].strip() == "CITADEL", counts[2]


def probe_ultra(*, confirmed=False):
    """One explicitly authorized synthetic request. Does not verify billing or quota."""
    report = {"schema_version":1,"model":MODEL,"scope":"hosted NVIDIA trial; fixed synthetic prompt only",
              "billing_or_quota_verified":False,"request_attempted":False,"max_completion_tokens_requested":_MAX_COMPLETION,
              "status":"confirmation required","requested_checks_passed":False}
    if confirmed is not True:
        return report
    key = os.environ.get("NVIDIA_API_KEY","")
    if not 1 <= len(key) <= 512 or any(not 33 <= ord(c) <= 126 for c in key):
        report["status"] = "credential missing or invalid"
        return report
    payload = {"model":MODEL,"messages":[{"role":"user","content":_PROMPT}],
               "stream":False,"max_tokens":_MAX_COMPLETION,"temperature":0.2,
               "chat_template_kwargs":{"enable_thinking":False}}
    req = urllib.request.Request(ENDPOINT,data=json.dumps(payload).encode(),method="POST",
        headers={"Authorization":"Bearer "+key,"Content-Type":"application/json","Accept":"application/json"})
    started = monotonic()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),_NoRedirect(),
            urllib.request.HTTPSHandler(context=ssl.create_default_context()))
        report["request_attempted"] = True
        with opener.open(req,timeout=45) as response:
            if response.status != 200:
                raise ValueError("Unexpected response status")
            matched,tokens = _parse(response.read(_MAX_RESPONSE+1))
        report.update(status="passed" if matched else "output mismatch",
                      reported_total_tokens=tokens,requested_checks_passed=matched)
    except urllib.error.HTTPError as exc:
        # Never read or log provider error bodies/headers, which can echo data.
        report["status"] = {401:"authentication denied",403:"access denied",
            402:"payment or quota required",429:"rate or quota limited"}.get(exc.code,"http error")
        report["http_status"] = exc.code
        exc.close()
    except (OSError,ValueError,RuntimeError,RecursionError):
        report["status"] = "transport or response rejected"
    report["elapsed_ms"] = round((monotonic()-started)*1000)
    return report
