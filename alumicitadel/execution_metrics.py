"""Bounded, content-free metadata of a configured adapter at reservation time.

An Ollama tag is a declared label, not a verified immutable weights digest.
Unknown adapters are intentionally never attributed to a model tag.
"""
import hashlib
import json
import re
from .models import MockModel, OllamaModel
from .process_model import ProcessMockModel
from .container_model import DockerMockModel

_TAG=re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}",re.ASCII)
_SHA=re.compile(r"[a-f0-9]{64}",re.ASCII)


def _digest(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()).hexdigest()


def describe_adapter(model, min_ram):
    if type(model) is OllamaModel and _TAG.fullmatch(model.model) and "://" not in model.model:
        backend,label="ollama",model.model
        settings={"context_window":model.context_window,"think":model.think,
                  "unload_after":model.unload_after,"timeout":model.timeout,
                  "num_predict":512,"minimum_ram_mib":min_ram}
        # Preserve the fingerprint of existing default settings.
        if model.deterministic:
            settings.update(temperature=0,seed=42)
    elif type(model) in (MockModel,ProcessMockModel,DockerMockModel):
        backend="mock"
        label={MockModel:"in-process-mock",ProcessMockModel:"process-mock",DockerMockModel:"docker-mock"}[type(model)]
        settings={"adapter":label,"image":getattr(model,"image",None),
                  "timeout":getattr(model,"timeout",None),"minimum_ram_mib":min_ram}
    else:
        return {"schema":1,"backend":"unknown","label":None,"settings_sha256":None}
    return {"schema":1,"backend":backend,"label":label,"settings_sha256":_digest(settings)}


def validate_descriptor(value):
    if not isinstance(value,dict) or set(value)!={"schema","backend","label","settings_sha256"} or type(value["schema"]) is not int or value["schema"]!=1:
        raise ValueError("Invalid execution metadata")
    backend,label,settings=(value[k] for k in ("backend","label","settings_sha256"))
    if backend=="unknown":
        if label is not None or settings is not None:
            raise ValueError("Unknown adapter cannot claim a label")
    elif (backend not in ("ollama","mock") or not isinstance(label,str) or not _TAG.fullmatch(label)
            or "://" in label or not isinstance(settings,str) or not _SHA.fullmatch(settings)):
        raise ValueError("Invalid execution metadata")
    return value


def pack_descriptor(value):
    raw=json.dumps(validate_descriptor(value),sort_keys=True,separators=(",",":"),ensure_ascii=True)
    return raw,hashlib.sha256(raw.encode()).hexdigest()


def unpack_descriptor(raw,digest):
    if not isinstance(raw,str) or len(raw)>512 or not isinstance(digest,str) or hashlib.sha256(raw.encode()).hexdigest()!=digest:
        raise ValueError("Execution metadata integrity mismatch")
    value=json.loads(raw)
    if pack_descriptor(value)!=(raw,digest):
        raise ValueError("Execution metadata canonical mismatch")
    return value
