"""Who counts as a project's own team in the figures about pull requests from outside.

GitHub shows owners, members and collaborators. It hides private memberships: such a person comes back
as CONTRIBUTOR, like anybody from outside. So Radar also goes by what people did in the project. The
team is everybody who

- GitHub shows as owner, member or collaborator,
- merged one of the pull requests read, because only people with write access can, or
- opened one of them from a branch inside the project instead of a fork.

Once is enough, and it counts for all pull requests of that person in the project. The last point is a
strong sign, not proof: anybody can open a pull request from a branch that is already there. Radar errs
on the side of calling somebody team, because the other mistake usually makes a project look more open than it
is.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}


def login(person: Mapping[str, Any] | None) -> str:
    """The login in lower case, or "" for a deleted account."""
    return ((person or {}).get("login") or "").lower()


def insiders(pulls: Iterable[Mapping[str, Any] | None]) -> set[str]:
    """Logins that showed write access in these pull requests, whatever GitHub calls them.

    Each pull request needs ``mergedBy``, ``author`` and ``isCrossRepository`` (false for a branch
    inside the project). One without ``isCrossRepository`` says nothing about its author.
    """
    found = set()
    for pull in pulls:
        if not pull:
            continue
        found.add(login(pull.get("mergedBy")))
        if pull.get("isCrossRepository") is False:
            found.add(login(pull.get("author")))
    return found - {""}


def is_team(pull: Mapping[str, Any], inside: set[str]) -> bool:
    """True when the author of this pull request belongs to the team. ``inside`` comes from insiders()."""
    return pull.get("authorAssociation") in ASSOCIATIONS or login(pull.get("author")) in inside
