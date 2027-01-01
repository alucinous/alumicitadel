"""Strict, offline runtime profiles bound to one validated organization."""
import hashlib
import json
from pathlib import Path
import re
from .config import _unique, organization_data
from .drafts import validate_host_organization

_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}", re.ASCII)
_IMAGE = re.compile(r"sha256:[a-f0-9]{64}", re.ASCII)
_FIELDS = {"schema", "organization_sha256", "backend", "default_model", "docker_image",
           "budget", "model_overrides", "agent_limits"}


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()


def organization_digest(org):
    data = organization_data(validate_host_organization(org))
    data["agents"].sort(key=lambda a: a["id"])
    return digest(data)


def validate_profile(data, org):
    if not isinstance(data, dict) or set(data) != _FIELDS or type(data["schema"]) is not int or data["schema"] != 1:
        raise ValueError("Invalid profile schema")
    if data["organization_sha256"] != organization_digest(org):
        raise ValueError("Profile belongs to a different organization")
    backend, model, image, budget = (data[k] for k in ("backend", "default_model", "docker_image", "budget"))
    caps, overrides = data["agent_limits"], data["model_overrides"]
    if type(budget) is not int or not 1 <= budget <= 10**12:
        raise ValueError("Invalid global budget")
    if not isinstance(caps, dict) or not isinstance(overrides, dict):
        raise ValueError("Expected per-agent configuration objects")
    executors = {a.id for a in org.agents.values() if a.manager is not None}
    if set(caps) - executors or set(overrides) - executors:
        raise ValueError("Only execution agents may receive overrides or limits")
    if any(type(v) is not int or not 1 <= v <= budget for v in caps.values()):
        raise ValueError("Invalid per-agent budget")
    if backend == "ollama":
        if image is not None or not isinstance(model, str) or not _MODEL.fullmatch(model):
            raise ValueError("Expected explicit local Ollama model name")
        if any(not isinstance(v, str) or not _MODEL.fullmatch(v) for v in overrides.values()):
            raise ValueError("Invalid Ollama model override")
    elif backend == "docker-mock":
        if model is not None or overrides or not isinstance(image, str) or not _IMAGE.fullmatch(image):
            raise ValueError("Expected trusted installed Docker image ID")
    elif backend == "mock":
        if model is not None or image is not None or overrides:
            raise ValueError("Offline mock cannot have external model settings")
    else:
        raise ValueError("Unknown backend")
    return dict(data, agent_limits=dict(caps), model_overrides=dict(overrides))


def make_profile(org, settings):
    if not isinstance(settings, dict) or set(settings) != _FIELDS - {"schema", "organization_sha256"}:
        raise ValueError("Invalid profile settings")
    return validate_profile({"schema": 1, "organization_sha256": organization_digest(org), **settings}, org)


def load_profile(path, org):
    with Path(path).open("rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("Profile too large")
    return validate_profile(json.loads(raw.decode("utf-8"), object_pairs_hook=_unique), org)
