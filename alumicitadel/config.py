"""Strict JSON organization configuration, with no executable content."""
import json
from pathlib import Path
from .core import Organization

def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result

def load_organization(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(262145)
    if len(raw) > 262144:
        raise ValueError("Configuration too large")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    return parse_organization(data)

def parse_organization(data):
    if not isinstance(data, dict) or set(data) != {"agents"}:
        raise ValueError("Expected agents object")
    agents = data["agents"]
    if not isinstance(agents, list) or not 1 <= len(agents) <= 256:
        raise ValueError("Expected 1..256 agents")
    for agent in agents:
        if not isinstance(agent, dict) or not {"id", "role"} <= agent.keys() or not agent.keys() <= {"id", "role", "manager", "permissions"}:
            raise ValueError("Invalid agent fields")
        if agent.get("manager") is not None and not isinstance(agent["manager"], str):
            raise ValueError("Invalid manager")
        if "permissions" in agent and (not isinstance(agent["permissions"], list) or any(not isinstance(p, str) for p in agent["permissions"])):
            raise ValueError("Invalid permissions")
    return Organization.from_dict(data)

def organization_data(org):
    return {"agents": [{"id": a.id, "role": a.role, "manager": a.manager,
                        "permissions": sorted(a.permissions)} for a in org.agents.values()]}

def export_organization(org, path):
    data = organization_data(org)
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")

