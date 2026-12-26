"""/stories/: how other people got into open source, in their own words.

Owner: the stories page builder. Data: data/stories.json. Summaries are ours; ``quote`` is under 15
words, checked word for word against ``story_url``; ``quote_attribution`` names who said it. Some
stories have no quote (null): show the summary only. Written to site/data/stories.json.
"""

from __future__ import annotations

from . import common

SLUG = "stories"
TITLE = "Stories"
LEDE = "How other people made their first contribution, and what they did next."


def render(ctx: common.Context) -> bool:
    data = ctx.data("stories", {"stories": []})
    ctx.write_site_data("stories", data)
    body = common.scaffold(
        SLUG, TITLE, LEDE, [("first-pr/", "Your first PR, step by step"), ("community/", "Community"), ("", "Home")]
    )
    ctx.write_page(
        SLUG,
        common.document(
            slug=SLUG,
            title=TITLE,
            description=f"{len(data.get('stories', []))} people on how they started in open source, with links "
            "to their own words.",
            body=body,
            section="stories",
            next_kind="stories",
            css="stories",
            i18n="stories",
        ),
    )
    return True
