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

_V2_FIELDS = _FIELDS | {"task_model_overrides", "local_resource_policy"}

_V3_FIELDS = _V2_FIELDS | {"semantic_memory"}

def _local_model(name):
    return (isinstance(name, str) and bool(_MODEL.fullmatch(name))
            and name.rsplit(":",1)[-1].lower() != "cloud"
            and not name.rsplit(":",1)[-1].lower().endswith("-cloud"))

def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()


def organization_digest(org):
    data = organization_data(validate_host_organization(org))
    data["agents"].sort(key=lambda a: a["id"])
    return digest(data)


def validate_profile(data, org):
    if (not isinstance(data, dict) or type(data.get("schema")) is not int
            or data["schema"] not in (1, 2, 3)
            or set(data) != {1:_FIELDS, 2:_V2_FIELDS, 3:_V3_FIELDS}[data["schema"]]):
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
    result = dict(data, agent_limits=dict(caps), model_overrides=dict(overrides))
    if data["schema"] in (2, 3):
        routes = data["task_model_overrides"]
        policy = data["local_resource_policy"]
        if backend != "ollama" or not _local_model(model) or not all(_local_model(v) for v in overrides.values()):
            raise ValueError("Advanced profiles require explicitly local Ollama settings")
        if not isinstance(routes, dict) or set(routes) - executors:
            raise ValueError("Invalid task routing agents")
        for agent_id, mapping in routes.items():
            agent = org.agents[agent_id]
            if not isinstance(mapping, dict) or not mapping or len(mapping) > 32:
                raise ValueError("Invalid task route mapping")
            for permission, name in mapping.items():
                if (not isinstance(permission, str) or permission.startswith(("skill.","learning.","performance."))
                        or permission not in agent.permissions
                        or not org.can_delegate(agent.manager, agent_id, permission)
                        or not _local_model(name)):
                    raise ValueError("Invalid task permission or local model route")
        if not isinstance(policy, dict) or set(policy) != {"min_available_ram_mib"}:
            raise ValueError("Invalid local resource policy")
        minimum = policy["min_available_ram_mib"]
        if type(minimum) is not int or not 256 <= minimum <= 32768:
            raise ValueError("Invalid available RAM threshold")
        result.update(task_model_overrides={a:dict(m) for a,m in routes.items()},
                      local_resource_policy=dict(policy))
    if data["schema"] == 3:
        semantic = data["semantic_memory"]
        if (not isinstance(semantic, dict) or set(semantic) != {"embedding_model"}
                or not _local_model(semantic["embedding_model"])
                or ":" not in semantic["embedding_model"]):
            raise ValueError("Explicit local embedding model tag required")
        if not any(a.manager is not None and {"memory.read","memory.semantic"} <= a.permissions
                   for a in org.agents.values()):
            raise ValueError("Semantic memory requires an explicitly permitted execution agent")
        result["semantic_memory"] = dict(semantic)
    return result


def make_profile(org, settings):
    if not isinstance(settings, dict) or set(settings) not in (_FIELDS - {"schema", "organization_sha256"}, _V2_FIELDS - {"schema", "organization_sha256"}, _V3_FIELDS - {"schema", "organization_sha256"}):
        raise ValueError("Invalid profile settings")
    return validate_profile({"schema": 3 if "semantic_memory" in settings else (2 if "task_model_overrides" in settings else 1), "organization_sha256": organization_digest(org), **settings}, org)


def load_profile(path, org):
    with Path(path).open("rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("Profile too large")
    return validate_profile(json.loads(raw.decode("utf-8"), object_pairs_hook=_unique), org)
