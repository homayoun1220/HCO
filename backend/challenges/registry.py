"""Registry of challenge families. Families register themselves on import."""

from typing import Dict, List

from challenges.base import ChallengeFamily

_FAMILIES: Dict[str, ChallengeFamily] = {}


def register(cls):
    instance = cls()
    if not instance.name:
        raise ValueError(f"{cls.__name__} has no name")
    if instance.name in _FAMILIES:
        raise ValueError(f"duplicate challenge family: {instance.name}")
    _FAMILIES[instance.name] = instance
    return cls


def get(name: str) -> ChallengeFamily:
    return _FAMILIES[name]


def exists(name: str) -> bool:
    return name in _FAMILIES


def names() -> List[str]:
    return sorted(_FAMILIES)


def families() -> List[ChallengeFamily]:
    return [_FAMILIES[n] for n in names()]


def for_mode(mode: str) -> List[str]:
    return [f.name for f in families() if mode in f.modes]
