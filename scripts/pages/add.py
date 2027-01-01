"""The page for project owners: site/add/, "Add your project".

An owner types a project, and assets/add.js asks GitHub in the browser what scripts/check_added.py will ask
once there is a pull request: what is fine, what is missing and how to fix it. Then the page gives the line for
added-projects.txt and opens the file in GitHub's own editor. The rules and the sentences come from
radar.listing_rules() as JSON, and one list of cases tests the page, the check and the scan
(scripts/added_test_cases.json). Without JavaScript the page still says what a project needs and links the file.

English only, like /adopt/: the text is for people who run projects on GitHub.
"""

from __future__ import annotations

import added

from . import common
from .common import Context, esc

SLUG = "add"
TITLE = "Add your project"
DESCRIPTION = (
    "Run an open source project? Add it to Open Source Radar with one line and a pull request, however few stars "
    "it has. Radar then shows its free issues to people who look for a first one."
)
LEDE = (
    "You run an open source project and have work for newcomers? Put it on Radar, however few stars it has. It "
    "takes one line in a file and a pull request."
)
EDIT_URL = f"{common.REPO_URL}/edit/main/{added.FILE_NAME}"
FILE_URL = f"{common.REPO_URL}/blob/main/{added.FILE_NAME}"
# Readable from a browser, unlike a page of github.com. Tells which lines a new one goes between.
RAW_URL = f"https://raw.githubusercontent.com/TanbirRamim/open-source-radar/main/{added.FILE_NAME}"
FORM_URL = f"{common.REPO_URL}/issues/new?template=add-project.yml"
RULES_URL = f"{common.REPO_URL}#how-issues-are-selected"


def rules_json(ctx: Context) -> str:
    return common.script_json({**ctx.listing_rules, "raw": RAW_URL})


def check_section() -> list[str]:
    return [
        '    <section class="wrap add-check" aria-labelledby="add-check-title">',
        '      <h2 class="visually-hidden" id="add-check-title">Check your project</h2>',
        '      <form class="add-form" id="add-form">',
        '        <div class="field">',
        '          <label for="add-repo">Your project on GitHub</label>',
        '          <input id="add-repo" name="repo" type="text" autocomplete="off" autocapitalize="off" '
        'spellcheck="false" placeholder="owner/repo" aria-describedby="add-hint">',
        "        </div>",
        '        <button type="submit" class="btn btn-primary" id="add-run">Check it</button>',
        '        <p class="add-hint" id="add-hint">A link to it works too. Your browser asks GitHub directly, and '
        "Radar keeps nothing.</p>",
        "      </form>",
        '      <div class="add-result" id="add-result" hidden>',
        '        <h3 class="h3" id="add-verdict" tabindex="-1"></h3>',
        '        <p class="add-text" id="add-explain"></p>',
        '        <ul class="issue-check-list" id="add-checks" role="list" hidden></ul>',
        '        <div id="add-issues" hidden>',
        '          <h4 class="h4">What Radar could list today</h4>',
        '          <ul class="add-issues" id="add-issue-list" role="list"></ul>',
        '          <p class="note">This page doesn\'t read comments. The refresh does, and leaves out an issue that '
        "somebody asked for in one.</p>",
        "        </div>",
        '        <div class="add-line" id="add-step" hidden>',
        '          <h4 class="h4">Your line</h4>',
        '          <div class="add-copy">',
        '            <code id="add-line"></code>',
        '            <button type="button" class="btn btn-quiet" data-copy-from="add-line">Copy</button>',
        '            <span class="visually-hidden" role="status" data-copy-status></span>',
        "          </div>",
        '          <p class="add-text" id="add-place"></p>',
        f'          <p><a class="btn btn-primary" href="{esc(EDIT_URL)}">Open the list on GitHub'
        f"{common.ICON_EXTERNAL}</a></p>",
        '          <ol class="steps add-steps">',
        '            <li>GitHub asks for a copy of your own first. Press "Fork this repository".</li>',
        '            <li>Paste the line in its place. Press "Commit changes...", then "Propose changes".</li>',
        '            <li>GitHub shows what you changed. Press "Create pull request", and once more on the page after '
        "it.</li>",
        "          </ol>",
        "        </div>",
        "      </div>",
        '      <p class="visually-hidden" role="status" id="add-status"></p>',
        "    </section>",
    ]


def needs_section(ctx: Context) -> list[str]:
    rules = ctx.listing_rules
    languages = len(rules["languages"])
    return [
        '    <section class="wrap section" aria-labelledby="add-needs-title">',
        '      <h2 class="h2" id="add-needs-title">What a project needs</h2>',
        '      <ul class="add-list">',
        "        <li>It is public, not a fork and not archived, and anyone can open issues and pull requests.</li>",
        "        <li>It has an open source license.</li>",
        f"        <li>It had a push in the last {rules['pushedDays']} days.</li>",
        f"        <li>GitHub says it is mostly one of the {languages} languages Radar covers.</li>",
        "        <li>It has an open issue with a label like <code>good first issue</code> or <code>help wanted</code> "
        "that nobody has taken.</li>",
        "      </ul>",
        '      <p class="add-text">There is no minimum number of stars. If something is missing, you can still add the '
        f'project: it shows up once that is put right. <a href="{esc(RULES_URL)}">All the rules for issues</a> are in '
        "the README.</p>",
        "    </section>",
    ]


def gets_section() -> list[str]:
    return [
        '    <section class="wrap section" aria-labelledby="add-gets-title">',
        '      <h2 class="h2" id="add-gets-title">What you get</h2>',
        '      <p class="add-text">Radar shows your open issues themselves, not only a link to your project, and takes '
        "one off once somebody is on it. People see your contributing guide and your rules before they start. While "
        'you have a free beginner issue, your project also has a page of its own, with a <a href="../badge/">badge</a> '
        "for your README.</p>",
        '      <p class="add-text">Radar shows your issues to people who look for a first one. It can\'t promise '
        "that somebody picks one up. "
        f'<a href="{common.REPO_URL}/blob/main/docs/writing-issues.md">A clear issue</a> helps most.</p>',
        "    </section>",
    ]


def after_section() -> list[str]:
    return [
        '    <section class="wrap section" aria-labelledby="add-after-title">',
        '      <h2 class="h2" id="add-after-title">After your pull request</h2>',
        '      <ol class="steps add-steps">',
        "        <li><strong>A check runs.</strong> It looks at the same things as this page, and at the comments too. "
        'Its summary is under "Checks". What your project still needs doesn\'t make it fail. On a first pull request '
        "it may wait until it is started by hand.</li>",
        "        <li><strong>After the merge, the next full refresh lists your issues.</strong> The issue list says "
        '<a href="../issues/">when it was last checked</a>.</li>',
        "        <li><strong>After that, you just keep your issues as you do now.</strong> New ones with the label "
        "show up, and closed or assigned ones go.</li>",
        "        <li><strong>To leave, delete the line the same way.</strong> The next full refresh takes the project "
        "off. If GitHub doesn't show that you belong to the project, say in the pull request how you do. Radar's own "
        "search also finds projects from 200 stars, so for a bigger one, "
        f'<a href="{esc(common.REPO_URL)}/issues/new?template=wrong-listing.yml">open an issue</a> too.</li>',
        "      </ol>",
        f'      <p class="add-text">Rather not open a pull request? <a href="{esc(FORM_URL)}">Ask with the form</a> '
        f'instead. <a href="{esc(FILE_URL)}">See the list</a> as it is now.</p>',
        "    </section>",
    ]


def render(ctx: Context) -> bool:
    # A render without the rules (a test of another page, say) has nothing to check against.
    if not ctx.listing_rules:
        return False
    body = [
        *common.page_head(TITLE, LEDE),
        *check_section(),
        *gets_section(),
        *needs_section(ctx),
        *after_section(),
        f'    <script type="application/json" id="add-rules">{rules_json(ctx)}</script>',
    ]
    ctx.write_page(
        SLUG,
        common.document(
            slug=SLUG,
            title=TITLE,
            description=DESCRIPTION,
            body=body,
            section="maintainers",
            next_kind="add",
            css="add",
            scripts=("add.js",),
            html_attrs="data-i18n-fragments",
        ),
    )
    return True
