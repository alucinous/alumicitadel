"""Explicit host-selected deterministic skills. Never load or run untrusted plugins."""
import re
from types import MappingProxyType
from .evidence import verify_evidence, rank_sources

_NAME = re.compile(r"skill\.[a-z][a-z0-9_]{0,63}")

def word_count(text):
    return str(len(text.split()))

class SkillRegistry:
    def __init__(self, skills):
        values = dict(skills)
        if any(not isinstance(name,str) or not _NAME.fullmatch(name) or not callable(fn)
               for name,fn in values.items()):
            raise ValueError("Invalid skill registration")
        self._skills = MappingProxyType(values)

    @property
    def names(self):
        return tuple(self._skills)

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
    if fetcher is not None:
        skills["skill.fetch_source"]=fetcher.capture
    return SkillRegistry(skills)
