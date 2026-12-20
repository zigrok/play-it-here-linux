"""Per-game profile registry.

A profile is deliberately small: it lists reversible actions and points at the
documentation page that explains the symptom, the diagnosis, and how to undo
the change.  Adding support for a game means adding one module and importing it
at the bottom of this file.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from ..actions import Action
from ..steam import SteamGame


@dataclass(frozen=True)
class Profile:
    appid: int
    slug: str
    title: str
    summary: str
    doc: str
    version: int = 1
    default_variant: str = "default"
    variants: Dict[str, Callable[[], List[Action]]] = field(default_factory=dict)
    notes: List[str] = field(default_factory=list)
    log_paths: Callable[[SteamGame], List[str]] = field(default=lambda game: [])

    def actions(self, variant: Optional[str] = None) -> List[Action]:
        name = variant or self.default_variant
        if name not in self.variants:
            available = ", ".join(sorted(self.variants))
            raise KeyError(f"unknown variant {name!r}; available: {available}")
        return self.variants[name]()

    def variant_names(self) -> List[str]:
        return sorted(self.variants)


_REGISTRY: Dict[int, Profile] = {}


def register(profile: Profile) -> Profile:
    _REGISTRY[profile.appid] = profile
    return profile


def get(appid: int) -> Optional[Profile]:
    return _REGISTRY.get(appid)


def all_profiles() -> List[Profile]:
    return sorted(_REGISTRY.values(), key=lambda profile: profile.title.lower())


# Import profile modules for their registration side effects.
from . import anonymous_code  # noqa: E402,F401
from . import human_fall_flat  # noqa: E402,F401
