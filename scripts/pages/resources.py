"""/resources/: free guides, courses, tools and communities for contributors, each link checked.

Owner: the resources page builder. Data: data/resources.json (``resources`` with ``url`` and
``last_checked``; ``categories`` with ids and labels). Written for the browser to site/data/resources.json.
"""

from __future__ import annotations

from . import common

SLUG = "resources"
TITLE = "Resources"
LEDE = "Free guides, courses and tools for every stage, from your first pull request to running a project."


def render(ctx: common.Context) -> bool:
    data = ctx.data("resources", {"resources": [], "categories": []})
    ctx.write_site_data("resources", data)
    count = len(data.get("resources", []))
    body = common.scaffold(
        SLUG, TITLE, LEDE, [("learn/", "Learn"), ("first-pr/", "Your first PR, step by step"), ("", "Home")]
    )
    ctx.write_page(
        SLUG,
        common.document(
            slug=SLUG,
            title=TITLE,
            description=f"{count} free resources for open source contributors, each link checked by hand.",
            body=body,
            section="resources",
            next_kind="resources",
            css="resources",
            i18n="resources",
        ),
    )
    return True
