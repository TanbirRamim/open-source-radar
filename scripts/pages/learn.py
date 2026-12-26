"""/learn/: how contributing works, from setting up Git to a merged pull request.

Owner: the learn page builder. Source: the guide in guide/*.md (and its translations under
guide/<locale>/). Until the builder ships, the page is a scaffold that points at /first-pr/.
"""

from __future__ import annotations

from . import common

SLUG = "learn"
TITLE = "Learn"
LEDE = "How contributing works, step by step, from your first fork to a merged pull request."


def render(ctx: common.Context) -> bool:
    body = common.scaffold(
        SLUG,
        TITLE,
        LEDE,
        [
            ("first-pr/", "Your first PR, step by step"),
            ("resources/", "Resources"),
            ("issues/?level=beginner", "Beginner issues"),
        ],
    )
    ctx.write_page(
        SLUG,
        common.document(
            slug=SLUG,
            title=TITLE,
            description=LEDE,
            body=body,
            section="learn",
            next_kind="learn",
            css="learn",
            i18n="learn",
        ),
    )
    return True
