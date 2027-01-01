"""Packaged, generic organization presets. No private identities or executable configuration."""
from .core import Agent, Organization
from .config import organization_data

# Preserve the initial sample IDs while adding different reporting branches.
_PRESETS = {
    "corporation": ("Company", (
        ("leader", "CEO", None), ("supervisor", "Operations Manager", "leader"),
        ("specialist", "Business Analyst", "supervisor"),
        ("engineering", "Engineering Manager", "leader"),
        ("developer", "Developer", "engineering"),
        ("quality", "Quality Analyst", "engineering"),
        ("finance", "Finance Analyst", "leader"))),
    "sports_club": ("Sports club", (
        ("leader", "President", None), ("supervisor", "Head Coach", "leader"),
        ("specialist", "Performance Analyst", "supervisor"),
        ("scouting", "Scout", "supervisor"), ("operations", "Club Operations Manager", "leader"),
        ("communications", "Communications Coordinator", "operations"))),
    "research_lab": ("Research lab", (
        ("leader", "Director", None), ("supervisor", "Research Lead", "leader"),
        ("specialist", "Researcher", "supervisor"), ("methods", "Methods Analyst", "supervisor"),
        ("data", "Data Lead", "leader"), ("curator", "Data Curator", "data"))),
    "game_studio": ("Game studio", (
        ("leader", "Producer", None), ("supervisor", "Creative Director", "leader"),
        ("specialist", "Designer", "supervisor"), ("artist", "Art Coordinator", "supervisor"),
        ("engineering", "Technical Lead", "leader"), ("developer", "Developer", "engineering"),
        ("quality", "Quality Tester", "engineering"))),
    "monarchy": ("Monarchy", (
        ("leader", "Monarch", None), ("supervisor", "Regent", "leader"),
        ("specialist", "Researcher", "supervisor"), ("advisor", "Advisor", "leader"),
        ("steward", "Steward", "leader"), ("records", "Archivist", "steward"))),
    "custom": ("Custom starter", (
        ("leader", "Coordinator", None), ("supervisor", "Team member", "leader"))),
}
# No source-fetch authorization in presets. Host opt-in remains independent.
_PERMISSIONS = frozenset({"research", "message", "memory.read", "skill.word_count", "skill.verify_evidence"})

def preset_names():
    return tuple(_PRESETS)

def get_preset(name):
    if name not in _PRESETS:
        raise ValueError("Unknown organization preset")
    return Organization(Agent(id, role, manager, _PERMISSIONS)
                        for id, role, manager in _PRESETS[name][1])

def catalog():
    return [{"id": name, "label": label, "agent_count": len(roles),
             "organization": organization_data(get_preset(name))}
            for name, (label, roles) in _PRESETS.items()]
