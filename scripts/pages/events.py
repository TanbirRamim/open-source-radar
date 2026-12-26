"""/events/: conferences, sprints and online sessions where newcomers can meet a project.

Owner: the events page builder. Data: data/events.json (each entry carries its source ``url`` and the
day it was ``checked``; ``status`` is "confirmed" or "expected"). This module writes the page and
site/data/events.json without the events that ended before the scan day; assets/site.js hides rows
whose ``data-until`` day has passed in the reader's own time zone.
"""

from __future__ import annotations

from . import common

SLUG = "events"
TITLE = "Events and sessions"
LEDE = "Conferences, sprints and online calls where you can meet the people behind a project."


def site_events(ctx: common.Context) -> list[dict]:
    """The events still ahead on the scan day, in the order the data lists them."""
    return common.upcoming_events(ctx.data("events", []), ctx.today)


def render(ctx: common.Context) -> bool:
    events = site_events(ctx)
    ctx.write_site_data("events", events)
    body = common.scaffold(
        SLUG,
        TITLE,
        LEDE,
        [("programs/", "Programs and deadlines"), ("issues/?level=beginner", "Beginner issues"), ("", "Home")],
    )
    ctx.write_page(
        SLUG,
        common.document(
            slug=SLUG,
            title=TITLE,
            description=f"{len(events)} open source events and sessions for new contributors, each checked "
            "on its official page.",
            body=body,
            section="events",
            next_kind="events",
            css="events",
            i18n="events",
        ),
    )
    return True
