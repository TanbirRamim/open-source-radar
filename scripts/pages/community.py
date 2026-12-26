"""/community/: the people who build Radar, the numbers behind it and how to join.

Owner: the community page builder. Data: data/community.json (contributors from the GitHub API with
the day they were ``checked``; ``photo`` is the hand-checked list of real-photo avatars used for the
home page crowd; ``stats`` holds merged-PR figures with their ``as_of`` day and method).
"""

from __future__ import annotations

from . import common

SLUG = "community"
TITLE = "Community"
LEDE = "Radar is built in the open by the people who use it. This is who they are, and how to join them."


def render(ctx: common.Context) -> bool:
    body = common.scaffold(
        SLUG,
        TITLE,
        LEDE,
        [("stories/", "Stories"), ("stats/", "Beginner issue statistics"), ("badge/", "For maintainers")],
    )
    ctx.write_page(
        SLUG,
        common.document(
            slug=SLUG,
            title=TITLE,
            description=LEDE,
            body=body,
            section="community",
            next_kind="community",
            css="community",
            i18n="community",
        ),
    )
    return True
