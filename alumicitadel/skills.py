"""Explicit host-selected deterministic skills. Never load or run untrusted plugins."""
import json
import re
from types import MappingProxyType
from .evidence import verify_evidence, rank_sources
from .operational_skills import ANALYSIS_SKILLS

_NAME = re.compile(r"skill\.[a-z][a-z0-9_]{0,63}")

def word_count(text):
    return str(len(text.split()))

class SkillRegistry:
    def __init__(self, skills, *, _builtin=False):
        values = dict(skills)
        if any(not isinstance(name,str) or not _NAME.fullmatch(name) or not callable(fn)
               for name,fn in values.items()):
            raise ValueError("Invalid skill registration")
        self._skills = MappingProxyType(values)
        self._builtin = _builtin

    @property
    def names(self):
        return tuple(self._skills)

    def describe(self, name):
        if name not in self._skills:
            raise PermissionError("Skill not registered")
        if self._builtin:
            return describe_builtin(name)
        return {"name":name,"description":"Host-registered skill; consult the trusted host operator.",
                "example":None,"effect":"host_defined","requires_independent_approval":True}

    def invoke(self, name, text):
        if name not in self._skills:
            raise PermissionError("Skill not registered")
        if not isinstance(text,str) or not 1 <= len(text) <= 16384:
            raise ValueError("Invalid skill input")
        result = self._skills[name](text)
        if not isinstance(result,str) or len(result.encode("utf-8"))>1048576:
            raise ValueError("Invalid skill output")
        return result

def builtin_skills(fetcher=None):
    skills={"skill.word_count":word_count,"skill.verify_evidence":verify_evidence,"skill.rank_sources":rank_sources}
    skills.update(ANALYSIS_SKILLS)
    if fetcher is not None:
        skills["skill.fetch_source"]=fetcher.capture
    return SkillRegistry(skills, _builtin=True)


# Human-readable contracts are descriptive, never additional permissions.
_EXAMPLES = {
    "skill.word_count": ("Count whitespace-separated words.", "one two three"),
    "skill.verify_evidence": ("Match literal quotations against supplied sources; does not verify facts.",
                              {"sources":[{"id":"s1","text":"Sample fact."}],"evidence":[{"source_id":"s1","quote":"Sample fact."}]}),
    "skill.rank_sources": ("Rank supplied sources by lexical relevance, not credibility.", None),
    "skill.fetch_source": ("Capture a host-allowlisted HTTPS source. External network access.", None),
    "skill.research_triage": ("Identify gaps in supplied candidate metadata and reported requirement fit.",
                              {"requirements":["r1"],"candidates":[{"id":"c1","origin":None,"license":None,"evidence_sha256":None,"reported_fit":[]}]}),
    "skill.verification_gate": ("Account for every expected check; supplied observations are not independently verified.",
                                {"expected":["unit"],"observations":[{"id":"unit","status":"not_run","evidence_sha256":None}]}),
    "skill.requirements_trace": ("Identify missing checks against explicit requirements; no automatic approval.",
                                  {"requirements":[{"id":"r1","expected_checks":["c1"]}],"observations":[]}),
    "skill.compare_texts": ("Exact hashes and lexical overlap of two supplied texts.",
                             {"first":"sample text","second":"another text"}),
    "skill.numeric_summary": ("Bounded descriptive statistics for supplied decimal numbers.",
                               {"values":[1,2,3]}),
    "skill.csv_profile": ("Profile supplied CSV text; no file access or formula execution.",
                           {"csv":"name,value\nA,1\nB,\n"}),
}


def describe_builtin(name):
    description, example = _EXAMPLES.get(name, ("Host-registered skill; consult the trusted host operator.", None))
    if isinstance(example, dict):
        example = json.dumps(example, ensure_ascii=True)
    return {"name":name,"description":description,"example":example,
            "effect":"allowlisted_https" if name=="skill.fetch_source" else
                     ("supplied_data" if name in _EXAMPLES else "host_defined"),
            "requires_independent_approval":True}
