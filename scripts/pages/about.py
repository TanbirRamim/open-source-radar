"""/about/: what Radar is, why it exists, how the data is checked, who makes it and how to help.

Short on purpose. The method figures (languages searched, claim and stale windows, the safety ratio, how
often rules are re-scanned) are read from scripts/config.toml, the counts in the maker block from
data/community.json, so the page never states a number the pipeline does not use.

Strings are in site/assets/i18n/pages/about.js, English only for now: in any other locale the page stays
English as a whole and the header says so ("This page is in English for now").
"""

from __future__ import annotations

import json
from typing import Any

from . import common
from .common import ICON_EXTERNAL, esc

SLUG = "about"
TITLE = "About Open Source Radar"
LEDE = "A free map of open source for people starting out, built in the open."
DESCRIPTION = (
    "What Open Source Radar is, why it exists, how its issue data is collected and checked, who makes it "
    "and how to support it."
)

REPO = common.REPO_URL
# The hub sections, in header order, with the core nav keys every locale already has.
SECTIONS = (
    ("issues/", "nav.issues", "Find issues"),
    ("learn/", "nav.learn", "Learn"),
    ("events/", "nav.events", "Events"),
    ("programs/", "nav.programs", "Programs"),
    ("resources/", "nav.resources", "Resources"),
    ("stories/", "nav.stories", "Stories"),
    ("community/", "nav.community", "Community"),
)
# English for every key the page uses; site/assets/i18n/pages/about.js holds the same table (checked by
# scripts/site_about.test.mjs). {name}s are filled from data-i18n-values.
STRINGS = {
    "about.title": TITLE,
    "about.lede": LEDE,
    "about.whatTitle": "What Radar is",
    "about.what": "Find your next open source contribution, whether it's your first PR or your fiftieth. Open, "
    "unclaimed issues from active projects, checked against GitHub again through the day. Each one shows the "
    "project's rules (CLA, AI policy) and how fast it merges outside PRs.",
    "about.sections": "Where to go from here:",
    "about.whyTitle": "Why it exists",
    "about.why": 'Finding a first issue is harder than it should be. Popular "good first issue" lists go stale, '
    "many of the issues are already taken, and nobody tells you that a project requires a CLA, bans AI-generated "
    "code, or auto-closes pull requests from new accounts until after you have done the work.",
    "about.howTitle": "How the data is collected and checked",
    "about.howScan": "A Python script with no dependencies searches GitHub in {languages} languages for public, "
    "active projects and collects their issues with newcomer labels through the GraphQL API. Between those "
    "scans it looks every listed issue up again and drops the ones that were taken.",
    "about.howDrop": "It drops any issue that is assigned, locked, linked to an open or merged pull request, "
    "held by someone who asked for it in the last {claim} days, said to be done by a maintainer, or not updated "
    "in {stale} days. It also leaves out projects that take no pull requests from outside their own team.",
    "about.howRules": "Every {refresh} days it reads each project's contribution files for AI policies, CLA and "
    "DCO rules. These badges are found automatically and can be wrong, so the AI policy badge links to the file "
    "it was found in.",
    "about.howSafety": "If a run finds fewer than {ratio}% of the issues its projects had before, it is refused, so a "
    "GitHub outage can't empty the lists.",
    "about.howHand": "Events, programs, resources and stories are added by hand from sources we link, with the "
    "day they were checked.",
    "about.countsTitle": "What the numbers mean",
    "about.counts": "The headline numbers on this site, in the README, in llms.txt, in the feeds and in link "
    "previews are counted once, in one place. A free beginner issue is an issue that passed every check above "
    "and carries a beginner label, like good first issue. Right now there are {beginner} free beginner issues in "
    "{beginnerProjects} projects. Counting help wanted issues too, there are {issues} open, unclaimed "
    "issues in {projects} projects. All of them come from the scan that finished {checked}.",
    "about.method": "Read the full method",
    "about.data": "Use the data",
    "about.everyone": 'Everyone else who built Radar is on the <a href="../community/">Community page</a>.',
    "about.supportTitle": "How to support it",
    "about.star": "If Radar helped you, star the repository so other newcomers can find it. Starring is never "
    "needed for a claim, a review or a merge.",
    "about.contribute": 'Send a pull request. The <a href="{issues}">good first issues</a> are scoped so you can '
    'finish one in an evening, and every pull request gets a reply. Start with <a href="{guide}">CONTRIBUTING.md'
    "</a>.",
    "about.share": 'Share a filtered link with a friend, a class or a club, like <a href="../issues/?language='
    'Python&amp;level=beginner">beginner Python issues</a>. If you maintain a project, add the <a href="../badge/">'
    "Listed on Open Source Radar badge</a> to its README.",
    "about.contactTitle": "Contact",
    "about.contactWrong": "If a listed issue is already taken or a rule was detected wrong, open a <a "
    'href="{wrong}">wrong listing report</a>.',
    "about.contactQa": 'Questions about your first pull request go to the <a href="{qa}">Q&amp;A thread in '
    "Discussions</a>.",
    "about.contactSecurity": 'Security problems go through <a href="{security}">a private advisory</a>.',
    "about.contactMail": 'For anything else, email <a href="mailto:{mail}">{mail}</a>.',
}
LINKS = {
    "issues": common.FIRST_PR_TO_RADAR,
    "guide": f"{REPO}/blob/main/CONTRIBUTING.md",
    "wrong": f"{REPO}/issues/new?template=wrong-listing.yml",
    "qa": f"{REPO}/discussions/956",
    "security": f"{REPO}/security/advisories/new",
    "mail": "contact.tanbirramim@gmail.com",
}


def text(key: str, tag: str = "p", cls: str = "", id_: str = "", **values: Any) -> str:
    """One keyed element: the English from STRINGS with its {name}s filled, plus the i18n attributes."""
    english = STRINGS[key]
    is_html = "<" in english or "&amp;" in english
    body = english if is_html else esc(english)
    for name, value in values.items():
        body = body.replace(f"{{{name}}}", esc(value))
    attrs = (f' id="{id_}"' if id_ else "") + (f' class="{cls}"' if cls else "")
    attrs += f' data-i18n-html="{key}"' if is_html else f' data-i18n="{key}"'
    if values:
        attrs += f" data-i18n-values='{esc(json.dumps({k: str(v) for k, v in values.items()}))}'"
    return f"<{tag}{attrs}>{body}</{tag}>"


def method_figures(config: dict[str, Any]) -> dict[str, str]:
    """The pipeline settings the method section states, read from scripts/config.toml."""
    issues, safety, policy = config.get("issues", {}), config.get("safety", {}), config.get("policy", {})
    return {
        "languages": common.num(len(config.get("languages", {}))),
        "claim": str(issues.get("claim_within_days", "")),
        "stale": str(issues.get("updated_within_days", "")),
        "ratio": str(round(float(safety.get("min_ratio", 0)) * 100)),
        "refresh": str(policy.get("refresh_days", "")),
    }


def section(slug_id: str, title_key: str, lines: list[str]) -> list[str]:
    return [
        f'    <section class="wrap ab-section" aria-labelledby="ab-{slug_id}">',
        f"      {text(title_key, 'h2', 'h3', id_=f'ab-{slug_id}')}",
        *(f"      {line}" for line in lines),
        "    </section>",
    ]


def render(ctx: common.Context) -> bool:
    figures = method_figures(ctx.config)
    if not all(figures.values()) or figures["languages"] == "0":
        return False
    community = ctx.data("community", {}) or {}
    numbers = ctx.headline  # radar.headline_numbers(), the figures every surface prints
    up = common.up_for(SLUG)
    sections = "".join(
        f'<li><a class="chip" href="{up}{href}"><span data-i18n="{key}">{esc(label)}</span></a></li>'
        for href, key, label in SECTIONS
        if ctx.exists(f"{href}index.html")
    )
    method_links = (
        f'<p class="ab-links"><a class="arrow-link" href="{REPO}#how-issues-are-selected"><span '
        f'data-i18n="about.method">{esc(STRINGS["about.method"])}</span>{ICON_EXTERNAL}</a> '
        f'<a class="arrow-link" href="{REPO}/blob/main/docs/data.md"><span data-i18n="about.data">'
        f"{esc(STRINGS['about.data'])}</span>{ICON_EXTERNAL}</a></p>"
    )
    maker = common.maker_block(ctx, community, slug=SLUG, heading_id="maker-title-about")
    if maker and ctx.exists("community/index.html"):
        # The line to the community sits under the maker card, inside the same section.
        maker[-1:-1] = [f"      {text('about.everyone', cls='ab-everyone')}"]
    body = [
        *common.page_head(TITLE, LEDE, title_key="about.title", lede_key="about.lede"),
        f"    <!-- content:{SLUG} -->",
        *section(
            "what",
            "about.whatTitle",
            [
                text("about.what"),
                text("about.sections", cls="ab-sections-label"),
                f'<ul class="chips ab-sections" role="list">{sections}</ul>',
            ],
        ),
        *section("why", "about.whyTitle", [text("about.why")]),
        *section(
            "how",
            "about.howTitle",
            [
                '<ul class="ab-list" role="list">',
                f"  {text('about.howScan', 'li', languages=figures['languages'])}",
                f"  {text('about.howDrop', 'li', claim=figures['claim'], stale=figures['stale'])}",
                f"  {text('about.howRules', 'li', refresh=figures['refresh'])}",
                f"  {text('about.howSafety', 'li', ratio=figures['ratio'])}",
                f"  {text('about.howHand', 'li')}",
                "</ul>",
                method_links,
            ],
        ),
        *(
            section(
                "counts",
                "about.countsTitle",
                [
                    text(
                        "about.counts",
                        beginner=common.num(numbers["beginner"]),
                        beginnerProjects=common.num(numbers["beginner_projects"]),
                        issues=common.num(numbers["issues"]),
                        projects=common.num(numbers["projects"]),
                        checked=numbers["checked_text"],
                    )
                ],
            )
            if numbers
            else []
        ),
        *maker,
        *section(
            "support",
            "about.supportTitle",
            [
                text("about.star"),
                text("about.contribute", issues=LINKS["issues"], guide=LINKS["guide"]),
                text("about.share"),
            ],
        ),
        *section(
            "contact",
            "about.contactTitle",
            [
                text("about.contactWrong", wrong=LINKS["wrong"]),
                text("about.contactQa", qa=LINKS["qa"]),
                text("about.contactSecurity", security=LINKS["security"]),
                text("about.contactMail", mail=LINKS["mail"]),
            ],
        ),
        f"    <!-- /content:{SLUG} -->",
    ]
    ctx.write_page(
        SLUG,
        common.document(
            slug=SLUG,
            title=TITLE,
            description=DESCRIPTION,
            body=body,
            section="none",
            next_kind="community",
            css="about",
            i18n="about",
            page_type="AboutPage",
            authored=True,
            page_extra={"about": {"@id": common.WEBSITE["@id"]}},
            title_key="about.title",
        ),
    )
    return True
