// Minimal, dependency-free localization for the static site.
(() => {
  "use strict";

  const messages = {
    en: {
      // Site chrome (scripts/chrome.py): header, What next and footer.
      "skipContent": "Skip to content",
      "nav.issues": "Find issues",
      "nav.programs": "Programs",
      "nav.maintainers": "For maintainers",
      "nav.menu": "Menu",
      "scaffold.title": "This page is on its way",
      "scaffold.body": "We are putting it together from checked sources. Meanwhile, these pages are ready:",
      "nav.home": "Home",
      "nav.learn": "Learn",
      "nav.events": "Events",
      "nav.resources": "Resources",
      "nav.stories": "Stories",
      "nav.community": "Community",
      "nav.tracked": "Tracked",
      "announce.label": "Deadlines",
      "announce.all": "All deadlines",
      "announce.closes": "{program}: applications close {date}",
      "announce.opens": "{program}: applications open {date}",
      "announce.starts": "{program} starts {date}",
      "announce.expected": "expected",
      "footer.about": "A free map of open source for people starting out: issues you can take today, programs that mentor or pay you, events, and the people who did it first. No accounts, no tracking.",
      "footer.groupAround": "Around you",
      "footer.source": "Source code on GitHub",
      "go.communityWhy": "The people who build Radar, and how to join them",
      "go.eventsWhy": "Conferences, sprints and online sessions",
      "go.learnWhy": "How contributing works, step by step",
      "go.resourcesWhy": "Guides, courses and tools we checked",
      "go.storiesWhy": "How other people made their first contribution",
      "nav.myPrs": "Tracked issues",
      "nav.myPrsCount": "Tracked issues: {count}",
      "chrome.offsite": "(on GitHub)",
      "chrome.untranslated": "This page is in English for now. <a href=\"https://github.com/TanbirRamim/open-source-radar/issues?q=is%3Aissue+is%3Aopen+label%3Atranslation\">Help translate it</a>.",
      "footer.mapLabel": "Site map",
      "footer.groupFind": "Find issues",
      "footer.groupPr": "Your PRs",
      "footer.groupMaintain": "Maintainers",
      "footer.groupAbout": "About Radar",
      "footer.allIssues": "All issues",
      "footer.translateRadar": "Help translate Radar",
      "next.title": "What next",
      "go.issuesWhy": "Unclaimed issues you can start today",
      "go.forYouWhy": "Issues in your languages, or bigger ones in projects you know",
      "go.firstPr": "Your first PR, step by step",
      "go.firstPrWhy": "Claim it, fork, open the PR, handle review",
      "go.firstPrWhyTake": "How to take one of these",
      "go.myPrsWhy": "Where each one stands and what to do next",
      "go.myPrsFooter": "Tracked issues",
      "go.nextStepFormat": "Next: {step}",
      "go.stepClaim": "comment to claim it",
      "go.stepPr": "open your pull request",
      "go.stepReview": "answer review comments",
      "go.maintainersWhy": "A badge for your README and how listing works",
      "go.add": "Add your project",
      "go.addWhy": "One line and a pull request, no minimum number of stars",
      "go.maintainersWhyBadge": "Get your project's badge",
      "go.programs": "Programs and deadlines",
      "go.programsWhy": "GSoC, Outreachy, LFX and more",
      "go.start": "Five picks for a first PR",
      "go.startWhy": "Pick a language you know a little",
      "go.startWhyForYou": "No repos yet? Pick a language you know a little",
      "go.startWhyFirstPr": "Haven't picked one yet? Start here",
      "go.beginnerWhy": "One page per language and topic",
      "go.docsWhy": "Writing work, often fixable in the browser",
      "go.welcoming": "Projects that welcome new contributors",
      "go.welcomingWhy": "They review outside PRs quickly",
      "go.welcomingIssues": "Beginner issues, most welcoming first",
      "go.welcomingIssuesWhy": "Issues from these projects",
      "go.calendar": "Deadlines in your calendar",
      "go.calendarWhy": "One feed with every program date",
      "go.gsocDates": "GSoC dates and who can apply",
      "go.gsocDatesWhy": "Checked against the official timeline",
      "go.gsoc": "Practise in past GSoC orgs",
      "go.gsocWhy": "Beginner issues from recent GSoC organisations",
      "go.funding": "Funding for your own project",
      "go.fundingWhy": "Grants and funds that pay maintainers",
      "go.nextStep": "Your next step",
      "go.nextStepWhy": "Bigger issues in projects you know",
      "go.nextStepWhyPrograms": "Merged a PR already? Projects that merged it come first",
      "go.cv": "Put your PRs on your CV",
      "go.cvWhy": "Link the ones that were merged",
      "go.contributor": "Your open source CV",
      "go.contributorWhy": "Your merged PRs on one page",
      "go.card": "Make a card for a merged PR",
      "go.cardWhy": "An image to download and post",
      "go.adoptWhy": "Finish a fix someone else started",
      "go.practice": "Practise a PR first",
      "go.practiceWhy": "A safe repo made for a first PR",
      "go.teach": "Teach a group",
      "go.teachWhy": "A 90-minute plan and a class list",
      "go.preview": "Preview what newcomers see",
      "go.previewWhy": "Your project's issues as a newcomer sees them",
      "go.howPickedWhy": "Which labels count and what drops an issue",
      "go.score": "Your welcoming score",
      "go.scoreWhy": "How often and how fast you merge outside PRs",
      "go.leaveOut": "Fix or remove a listing",
      "go.leaveOutWhy": "Wrong details, or a project that should not be here",
      "go.statsWhy": "The latest numbers",
      "go.projectPagesWhy": "Every project with a free beginner issue",
      "go.reportWhy": "The year in charts, from Radar's own data",
      "go.statsArchive": "Earlier months",
      "go.statsArchiveWhy": "One snapshot per month",
      "go.statsPrev": "The month before",
      "go.statsPrevWhy": "Compare the numbers",
      "go.filterThese": "Filter these on the issue list",
      "go.filterTheseWhy": "Sort for a first PR, then track or save",
      "go.report": "Tell us about the broken link",
      "meta.title": "Open Source Radar: find an open source issue you can start today",
      "meta.description": "Open, unclaimed, beginner-friendly issues from active open source projects, sorted by language and topic and refreshed automatically. Plus a complete guide to your first contribution.",
      "meta.ogDescription": "Find an open source issue you can start today: unclaimed, beginner-friendly issues from active projects, refreshed automatically.",
      "meta.imageAlt": "Open Source Radar: find your next open source contribution.",
      skip: "Skip to issues",
      brandHome: "Open Source Radar home",
      mainNav: "Main",
      "nav.guide": "Contribution guide",
      "nav.projects": "Projects directory",
      "nav.quickstarts": "Language quickstarts",
      "nav.star": "Star",
      "nav.starLabel": "Star Open Source Radar on GitHub",
      "starNudge.merged": "Radar is built by people like you. A <a href=\"https://github.com/TanbirRamim/open-source-radar\">star</a> helps the next beginner find it.",
      "starNudge.never": "Starring is never needed for a claim, review or merge.",
      "firstPr.shareLabel": "Tell your friends:",
      "season.opens": "{name}: applications open {when}.",
      "season.closes": "{name}: applications close {when}.",
      "season.starts": "{name} starts {when}.",
      "season.until": "{name} is on until {date}.",
      "season.gsoc": "Get ready with beginner issues in past GSoC orgs",
      "season.firstPr": "Your first PR, step by step",
      "season.beginner": "Show beginner issues",
      "season.all": "All programs and deadlines",
      "locale.label": "Interface language",
      theme: "Switch color theme",
      "hero.title": "Find an open source issue you can start today",
      "hero.lede": "Open issues with no assignee and no linked pull request, from projects active in the last two months. Checked against GitHub again through the day.",
      "query.label": "Equivalent GitHub search",
      "query.copy": "Copy",
      "query.copied": "Copied",
      "share.copy": "Copy link to these filters",
      "share.copied": "Link copied",
      "shortcuts.title": "Keyboard shortcuts",
      "shortcuts.enabled": "Enable single-character shortcuts",
      "shortcuts.search": "Jump to the search box",
      "shortcuts.clear": "Clear the search, press again to leave it",
      "shortcuts.next": "Next / previous issue",
      "shortcuts.hide": "Hide the focused issue's project",
      "shortcuts.project": "Show only the focused issue's project",
      "shortcuts.save": "Save or unsave the focused issue",
      "saved.announceOn": "{title} saved.",
      "saved.announceOff": "{title} removed from saved.",
      "shortcuts.reset": "Reset all filters",
      "shortcuts.help": "Show this list",
      "shortcuts.close": "Close",
      "query.run": "Run this search on GitHub",
      "filters.label": "Filter issues",
      "filters.search": "Search",
      "filters.searchPlaceholder": "Title, repo or label",
      "filters.language": "Language",
      "filters.allLanguages": "All languages",
      "filters.topic": "Topic",
      "filters.allTopics": "All topics",
      "topic.web": "Web development",
      "topic.devtools": "Developer tools",
      "topic.ai-ml": "AI and machine learning",
      "topic.data": "Data and databases",
      "topic.cloud-devops": "Cloud, DevOps and infrastructure",
      "topic.security": "Security and privacy",
      "topic.mobile": "Mobile and desktop apps",
      "topic.games-graphics": "Games and graphics",
      "topic.systems": "Systems and embedded",
      "topic.docs-education": "Documentation and education",
      "topic.science": "Science and research",
      "topic.robotics": "Robotics",
      "topic.finance-web3": "Finance and Web3",
      "topic.accessibility": "Accessibility",
      "filters.level": "Level",
      "filters.anyLabel": "Any label",
      "filters.beginner": "Beginner labels",
      "filters.helpWanted": "Help wanted",
      "filters.kind": "Kind of work",
      "kind.docs": "Documentation",
      "kind.translation": "Translation",
      "kind.design": "Design",
      "kind.accessibility": "Accessibility",
      "kind.tests": "Tests",
      "kind.code": "Code",
      "filters.rules": "Project rules",
      "filters.any": "Any",
      "filters.noAi": "No AI restriction detected",
      "filters.noCla": "No CLA detected",
      "filters.noDco": "No DCO detected",
      "filters.simple": "No AI rules, CLA or DCO detected",
      "filters.hasGuide": "Has a contributing guide",
      "filters.sort": "Sort",
      "filters.recent": "Recently updated",
      "filters.newest": "Newest issues",
      "filters.stars": "Most starred project",
      "filters.quiet": "Fewest comments",
      "filters.open": "Most open issues",
      "filters.merges": "Fastest to merge outside PRs",
      "filters.best": "Best match for a first PR",
      "filters.welcoming": "Most welcoming project",
      "welcome.chip": "Welcoming · {score}",
      "welcome.why": "Why this score",
      "welcome.part.mergeRate": "Merge rate",
      "welcome.part.mergeSpeed": "Merge speed",
      "welcome.part.replies": "Maintainer replies",
      "welcome.part.recentCommit": "Commits in the last 30 days",
      "welcome.part.contributing": "Contributing guide",
      "welcome.how": "How the score works",
      "welcome.repoFact": "Welcoming {score} of 100",
      "filters.activity": "Last activity",
      "filters.anyTime": "Any time",
      "filters.days7": "Past 7 days",
      "filters.days30": "Past 30 days",
      "filters.days90": "Past 90 days",
      "filters.signals": "Signals",
      "filters.noComments": "No comments yet",
      "filters.replied": "Maintainer replied",
      "filters.noClosedPr": "No earlier closed PR",
      "filters.mergesFast": "When merged, usually within 3 days",
      "filters.welcomingOnly": "Welcoming projects only",
      "filters.returning": "Projects with returning contributors",
      "filters.docs": "Documentation issues",
      "filters.small": "Smaller projects (under 1,000 stars)",
      "filters.saved": "Saved issues",
      "filters.savedCount": "Saved issues ({n})",
      "filters.clear": "Clear filters",
      "backToTop": "Back to top",
      "results.label": "Issues",
      "results.empty": "No issues match these filters.",
      "empty.try": "Or drop just one filter:",
      "empty.drop": "Remove {name} ({count})",
      "before.title": "Before you pick an issue",
      "before.free": "<strong>Check it is still free.</strong> Open the issue and look for new comments, assignees or linked pull requests. The list says when Radar last checked.",
      "before.rules": "<strong>Read the project's rules.</strong> Look at its contributing guide, pull request template and any AI policy. Badges here are detected automatically and can be wrong.",
      "before.reproduce": "<strong>Reproduce before you fix.</strong> Confirm the problem on your machine, then write a test that fails before your change.",
      "before.small": "<strong>Keep it small.</strong> Change only what the issue needs, run the project's checks, and explain what you changed in plain words.",
      "before.readGuide": "Read the full contribution guide",
      "nav.firstPr": "Your first PR",
      "nav.forYou": "Match my GitHub",
      "hero.forYou": "Find issues that match your GitHub",
      "paths.title": "Start here",
      "paths.newWho": "New to open source",
      "paths.newWhat": "Your first PR, step by step",
      "paths.trackWho": "Working on a PR",
      "paths.trackWhat": "Track it until it merges",
      "paths.welcomingWho": "Don't want to wait",
      "paths.welcomingWhat": "Projects that merge PRs fast",
      "paths.nextWho": "Done a few PRs",
      "paths.nextWhat": "Bigger issues in projects you know",
      "paths.programsWho": "Programs and deadlines",
      "paths.programsWhat": "GSoC, Outreachy, LFX and more",
      "paths.docsWho": "Not only code",
      "paths.docsWhat": "Documentation issues",
      "paths.maintainersWho": "Maintainers",
      "paths.maintainersWhat": "A badge for your README",
      "paths.teachWho": "Teachers and clubs",
      "paths.teachWhat": "Teach from the guide",
      "firstPr.metaTitle": "You picked an issue. Now what? | Open Source Radar",
      "firstPr.metaDescription": "A short checklist for your first open source pull request: claim the issue, fork, branch, run the tests, open the PR and handle review.",
      "firstPr.ogTitle": "You picked an issue. Now what?",
      "firstPr.ogDescription": "Claim it, fork, branch, run the tests, make a small change, open the PR, handle review.",
      "firstPr.title": "You picked an issue. Now what?",
      "firstPr.lede": "Here's what to do from here until it's merged. Nobody gets it perfect the first time, and maintainers know that. Each step links to the longer guide chapter if you want more detail.",
      "firstPr.claim": "<strong>Say you're on it.</strong> Leave a short comment on the issue, something like \"Hi, I'd like to work on this. My plan is to ...\". Some projects assign you, some just want a PR. If the contributing guide says to wait for a reply, wait. Never open a PR on an issue someone else already claimed. <a href=\"https://github.com/TanbirRamim/open-source-radar/blob/main/guide/07-communication.md#claiming-an-issue\">Claiming an issue</a>",
      "firstPr.rules": "<strong>Read the rules first.</strong> Five minutes in CONTRIBUTING.md saves you a closed PR. Look for a CLA to sign, a DCO sign-off, an AI policy and the PR template. <a href=\"https://github.com/TanbirRamim/open-source-radar/blob/main/guide/06-rules-before-you-start.md\">Rules before you start</a>",
      "firstPr.fork": "<strong>Fork, clone, branch.</strong> Fork on GitHub, clone your fork, then make a branch for this one issue (<code>git switch -c fix-typo-in-readme</code>). Don't work on main. <a href=\"https://github.com/TanbirRamim/open-source-radar/blob/main/guide/05-first-pull-request.md#1-fork-and-clone\">Fork and clone</a>, <a href=\"https://github.com/TanbirRamim/open-source-radar/blob/main/guide/02-setup.md\">Setup</a>",
      "firstPr.run": "<strong>Get it running before you change anything.</strong> Build it and run the tests as they are. If that fails, that's a good question to ask on the issue, not a dead end. <a href=\"https://github.com/TanbirRamim/open-source-radar/blob/main/guide/05-first-pull-request.md#3-build-it-and-run-the-tests-before-changing-anything\">Build and test first</a>, <a href=\"https://github.com/TanbirRamim/open-source-radar/blob/main/guide/10-reading-a-codebase.md\">Reading a codebase</a>",
      "firstPr.change": "<strong>Make the smallest change that fixes it.</strong> Reproduce the problem, add a test if the project has tests, fix only what the issue asks for, then run the checks again. <a href=\"https://github.com/TanbirRamim/open-source-radar/blob/main/guide/05-first-pull-request.md#6-make-the-smallest-change-that-fixes-it\">Smallest change</a>",
      "firstPr.pr": "<strong>Open the pull request.</strong> Push your branch, open the PR against the project, fill in the template, write \"Fixes #123\" so the issue links up, and say in plain words what you changed and how you tested it. <a href=\"https://github.com/TanbirRamim/open-source-radar/blob/main/guide/07-communication.md#writing-a-pull-request-description\">Writing a PR description</a>",
      "firstPr.review": "<strong>Handle review, and be patient.</strong> Change requests are normal, they mean someone cares. Push fixes to the same branch. If CI fails, read the log before asking. If nobody answers in a week, one polite ping is fine. <a href=\"https://github.com/TanbirRamim/open-source-radar/blob/main/guide/08-reviews.md\">Reviews</a>",
      "firstPr.stuckTitle": "Stuck?",
      "firstPr.stuckHelp": "Words like CLA, DCO or \"upstream\" are in the <a href=\"https://github.com/TanbirRamim/open-source-radar/blob/main/guide/glossary.md\">glossary</a>, and the <a href=\"https://github.com/TanbirRamim/open-source-radar/blob/main/guide/faq.md\">newcomer FAQ</a> covers the usual worries. You can also ask in <a href=\"https://github.com/TanbirRamim/open-source-radar/discussions\">Discussions</a>, someone will help.",
      "firstPr.practice": "Never made a PR at all and want to practice first? <a href=\"https://github.com/firstcontributions/first-contributions\">first-contributions</a> walks you through a safe practice PR. Then come back and <a href=\"../#start\">pick a real one</a>.",
      "firstPr.progress": "{done} of {total} steps done",
      "firstPr.reset": "Start over",
      "firstPr.stepDone": "Done",
      "firstPr.stepLink": "Link to this step",
      "firstPr.mineTitle": "My first PRs",
      "firstPr.mineFind": "Pick one from the <a href=\"../\">full list</a>, <a href=\"../for-you/\">issues that match your GitHub</a> or <a href=\"../beginner/\">beginner issues by language</a>.",
      "firstPr.checkNow": "Check now",
      "firstPr.checking": "Checking GitHub…",
      "firstPr.checked": "Checked {ago}",
      "firstPr.checkedJustNow": "Checked just now",
      "firstPr.notChecked": "Not checked yet",
      "firstPr.rateLimited": "GitHub's limit of 60 lookups an hour is used up. Radar checks again after {time}.",
      "firstPr.checkFailed": "Couldn't check GitHub right now. Your list is still saved here. Try again in a few minutes.",
      "firstPr.missing": "GitHub can't find this issue anymore. It may have been deleted or moved to a private repo.",
      "firstPr.issueFailed": "GitHub didn't answer for this issue. Radar tries again later.",
      "firstPr.stepsLabel": "Progress",
      "firstPr.stepTracked": "Tracked",
      "firstPr.stepClosed": "Closed without merge",
      "firstPr.nextComment": "Next: comment to claim it",
      "firstPr.nextFork": "Next: fork the repo and start a branch",
      "firstPr.nextCompare": "Next: open your pull request",
      "firstPr.nextReview": "Next: watch your PR for review comments",
      "firstPr.nextReviewLinked": "Next: watch the linked PR for review comments",
      "firstPr.nextClosed": "Read why it was closed",
      "firstPr.findAnother": "Find another issue",
      "firstPr.trackedOn": "tracked {date}",
      "firstPr.prLink": "PR #{number}",
      "firstPr.prOpened": "opened {date}",
      "firstPr.prMerged": "merged {date}",
      "firstPr.prClosed": "closed {date}",
      "firstPr.prBy": "by {author}",
      "firstPr.otherMerged": "Someone else's {pr} for this issue was merged, so it may already be fixed.",
      "firstPr.mergedMine": "Merged. Your change is part of {repo} now.",
      "firstPr.mergedOther": "A pull request for this issue was merged.",
      "firstPr.mergedNext": "Your next step: issues in projects you already know",
      "firstPr.share": "Copy link to your PR",
      "firstPr.copied": "Link copied",
      "firstPr.markDone": "Mark done",
      "firstPr.doneByYou": "You marked this done.",
      "firstPr.remove": "Remove",
      "firstPr.removed": "Removed {title}.",
      "firstPr.restored": "{title} is back in your list.",
      "firstPr.undo": "Undo",
      "firstPr.addPr": "Add your PR link",
      "firstPr.prUrlLabel": "Link to your pull request",
      "firstPr.prUrlInvalid": "That's not a pull request link. Paste one like https://github.com/owner/repo/pull/123.",
      "firstPr.prNotFound": "GitHub can't find a pull request at that link.",
      "firstPr.prChange": "Change the link",
      "firstPr.prClear": "Remove the link",
      "firstPr.save": "Save",
      "firstPr.cancel": "Cancel",
      "firstPr.userLabel": "Your GitHub username",
      "firstPr.userHelp": "Optional. With it, only pull requests you opened count. It stays in this browser.",
      "firstPr.userInvalid": "That isn't a GitHub username. Use the name from your profile link, like octocat.",
      "firstPr.userSet": "Only pull requests by {login} count.",
      "firstPr.userChange": "Change",
      "firstPr.importHelp": "Opened a pull request already? Radar can look up yours from the last 3 months on GitHub and track the issues they fix. Your username stays in this browser.",
      "firstPr.importButton": "Find my PRs",
      "firstPr.importNone": "Radar found no pull requests by {login} from the last 3 months that fix an issue in another project.",
      "firstPr.importDone": "Added the issues your pull requests fix.",
      "firstPr.importFailed": "Couldn't search GitHub right now. Try again in a minute.",
      "session.metaTitle": "Deal issues for a session | Open Source Radar",
      "session.metaDescription": "Deal beginner issues from different projects to a group.",
      "session.ogDescription": "One beginner issue for each person, each from a different open source project.",
      "session.title": "Deal issues for a session",
      "session.lede": "Give each person a beginner issue from a different project. Share the link and everyone sees the same list until Radar checks the issues again. Copy or print the list to keep it.",
      "session.languages": "Languages (pick none for all)",
      "session.count": "Group size",
      "session.deal": "Deal",
      "session.results": "Assignments",
      "session.copy": "Copy as Markdown",
      "session.print": "Print",
      "session.loading": "Loading issues…",
      "session.loadFailed": "Could not load issues. Try refreshing the page.",
      "session.fewer": "Found {count} of {requested} issues. Try selecting more languages.",
      "session.ready": "Dealt {count} issues, one per project.",
      "session.none": "No open beginner issues in {languages} right now.",
      "session.choose": "Pick another language and press Deal.",
      "session.off": "No open beginner issues right now",
      "session.below": "Your list is below",
      "session.noList": "There is no list in this link. Ask for the full link, or make a new list with the form below.",
      "session.copied": "Assignments copied as Markdown.",
      "forYou.metaTitle": "Your first or next PR, matched to your GitHub | Open Source Radar",
      "forYou.metaDescription": "Type a GitHub username and get open issues in the languages and topics you already work with: beginner issues for a first PR, and issues in projects you've already merged in for the next one.",
      "forYou.title": "Your first or next PR, matched to your GitHub",
      "forYou.lede": "Type a GitHub username. Radar reads the languages and topics of its public repositories and picks open issues that fit, from projects that merge outside pull requests. You get beginner issues for a first PR. If you've already had PRs merged elsewhere, you get issues in those projects first, then bigger ones.",
      "forYou.label": "GitHub username",
      "forYou.submit": "Find issues",
      "forYou.remember": "Remember on this device",
      "forYou.privacy": "Your browser asks GitHub directly: it reads the account's public repositories and stars, and searches for its merged pull requests. Radar never sees your username, and the lookup is forgotten when you close the tab, unless you choose to remember it on this device. If the account you look up has starred Radar, this browser keeps a note not to ask for a star.",
      "forYou.emptyBrowse": "You can still browse every beginner issue:",
      "forYou.how": "How the matching works",
      "forYou.loading": "Looking up {login} on GitHub…",
      "forYou.found": { one: "{count} beginner issue for {login}, one per project.", other: "{count} beginner issues for {login}, one per project." },
      "forYou.resultTitle": "Beginner issues for {login} | Open Source Radar",
      "forYou.resultTitleNext": "Issues for {login} | Open Source Radar",
      "forYou.foundNext": { one: "{count} issue for {login}, one per project.", other: "{count} issues for {login}, one per project." },
      "forYou.foundKnown": { one: "{count} issue for {login}, in a project you've merged in.", other: "{count} issues for {login}, starting with projects you've merged in." },
      "forYou.facts": { one: "{repos} public repo, {starred} starred", other: "{repos} public repos, {starred} starred" },
      "forYou.factsOrg": { one: "Organization, {repos} public repo", other: "Organization, {repos} public repos" },
      "forYou.orgNote": "{login} is an organization, so these picks come from the languages of its public repositories.",
      "forYou.historyLabel": "Your open source so far:",
      "forYou.history": "{prs} in {projects} since {since}.",
      "forYou.historyCapped": "{prs} outside your own GitHub account. The latest {shown} are in {projects}.",
      "forYou.prs": { one: "{count} merged PR", other: "{count} merged PRs" },
      "forYou.projects": { one: "{count} project", other: "{count} projects" },
      "forYou.historyAll": "See them on GitHub",
      "forYou.topProjects": "Projects with the most merged PRs",
      "forYou.projectPrs": { one: "{count} PR", other: "{count} PRs" },
      "forYou.projectPrsLatest": "{count} of the latest {shown}",
      "forYou.historyRateUntil": "GitHub's search limit is used up, so merged PRs aren't counted and this starts with first issues. Try again after {time}.",
      "forYou.historyRate": "GitHub's search limit is used up, so merged PRs aren't counted and this starts with first issues. Try again in a minute.",
      "forYou.historyMissing": "GitHub search can't see {login}'s pull requests, so this starts with first issues.",
      "forYou.historyFailed": "Couldn't count {login}'s merged PRs, so this starts with first issues.",
      "forYou.mode": "Issues to show",
      "forYou.modeFirst": "First issues",
      "forYou.modeNext": "Next step",
      "forYou.modeAll": "Everything",
      "forYou.hintFirst": "Beginner-labeled issues in your languages, one per project",
      "forYou.hintNext": "Projects you've merged in first, then your languages, with bigger issues moved up",
      "forYou.hintNextBig": "Projects you've merged in first, then bigger issues in your languages",
      "forYou.hintNextNew": "Beginner and help wanted issues in your languages, bigger ones moved up",
      "forYou.hintAll": "Projects you've merged in first, then beginner and help wanted issues in your languages",
      "forYou.hintAllNew": "Beginner and help wanted issues in your languages",
      "forYou.known": "In projects you already know",
      "forYou.knownNone": { one: "Radar has nothing to suggest from the project you've merged in right now.", other: "Radar has nothing to suggest from the {count} projects you've merged in right now." },
      "forYou.knownNoneLatest": { one: "Radar has nothing to suggest from the project of your latest {shown} merged PRs right now.", other: "Radar has nothing to suggest from the {count} projects of your latest {shown} merged PRs right now." },
      "forYou.knownSkipped": "Your language choices hide the issues from projects you've merged in.",
      "forYou.knownHidden": "The projects you've merged in that have open issues are hidden on this device.",
      "forYou.knownShow": "Show them",
      "forYou.knownSearch": "See their open issues on GitHub",
      "forYou.filters": "Narrow your picks",
      "forYou.filterDocs": "Docs issues",
      "forYou.filterQuiet": "Nobody's on it yet",
      "forYou.filterSmall": "Small projects",
      "forYou.filteredEmpty": "No picks match these filters.",
      "forYou.clearFilters": "Clear filters",
      "forYou.languages": "Languages to match",
      "forYou.languageRepos": { one: "{count} repo", other: "{count} repos" },
      "forYou.languageStarred": "starred",
      "forYou.countStars": "Count repos I starred",
      "forYou.topics": "Topics:",
      "forYou.copyLink": "Copy link to these picks",
      "forYou.copied": "Link copied",
      "forYou.another": "Try another username",
      "forYou.otherGroup": "Matched on topics or stars",
      "forYou.groupCount": { one: "{count} issue", other: "{count} issues" },
      "forYou.showMore": "Show {count} more",
      "forYou.showHelpWanted": "Show help wanted issues too",
      "forYou.noBeginner": "No beginner issues in {language} right now.",
      "forYou.whyLanguage": { one: "You write {language} in {count} repo", other: "You write {language} in {count} repos" },
      "forYou.whyStarredLanguage": "You star {language} projects",
      "forYou.whyRelated": "{language}, close to your {related}",
      "forYou.whyStarred": "You starred this project",
      "forYou.whyTopics": "Shares your topics: {topics}",
      "forYou.whyKnown": { one: "Your PR was merged here in {month}", other: "{count} of your PRs were merged here, last in {month}" },
      "forYou.whyKnownLatest": { one: "{count} of your latest {shown} PRs was merged here, in {month}", other: "{count} of your latest {shown} PRs were merged here, last in {month}" },
      "forYou.whyComesBack": "Outside contributors come back here",
      "forYou.whyMergeDay": "When merged, usually within a day",
      "forYou.whyMergeDays": { one: "When merged, usually in about {count} day", other: "When merged, usually in about {count} days" },
      "forYou.enterName": "Type a GitHub username first.",
      "forYou.invalid": "That doesn't look like a GitHub username. They use letters, numbers and single hyphens.",
      "forYou.notFound": "There's no GitHub user called {login}. Check the spelling and try again.",
      "forYou.rateLimitedUntil": "GitHub limits how often a browser can ask without signing in, and that limit is used up for now. Try again after {time}.",
      "forYou.rateLimited": "GitHub limits how often a browser can ask without signing in, and that limit is used up for now. Try again in a little while.",
      "forYou.network": "Couldn't reach GitHub. Check your connection and try again.",
      "forYou.failed": "GitHub didn't answer properly. Try again in a minute.",
      "forYou.dataFailed": "Couldn't load Radar's issue list. Reload the page to try again.",
      "forYou.noRepos": "{login} has no public repositories yet, so there's nothing to match on.",
      "forYou.noReposKnown": "{login} has no public repositories, so there's nothing to match languages on.",
      "forYou.noLanguages": "GitHub can't tell the main language of any of {login}'s public repositories, so there's nothing to match on.",
      "forYou.noMatches": "Nothing on Radar matches {login}'s languages right now. The list changes through the day.",
      "forYou.languagePage": "Beginner issues in {language}",
      "forYou.allBeginner": "All languages and topics",
      "start.title": "New here? Start with these",
      "start.lede": "Pick a language you know a little. These five have beginner labels, quiet threads and maintainers who merge outside pull requests.",
      "start.language": "Language I know",
      "start.anyLanguage": "Any language",
      "start.comfort": "How much have you done?",
      "start.new": "This is my first PR",
      "start.some": "I've done one or two",
      "start.after": "Picked one? Here's what to do next",
      "start.how": "How does Radar pick these issues?",
      "start.empty": "Nothing great here right now. Try another language, or switch to \"I've done one or two\".",
      "pick.fresh": "Opened in the last two weeks",
      "pick.quiet": "Nobody's on it yet",
      "pick.docs": "Docs",
      "pick.small": "Small project, under 1,000 stars",
      "pick.returning": "Contributors come back here",
      "pick.mergeDay": "When merged, usually within a day",
      "pick.mergeDays": "When merged, usually within 3 days",
      "pick.busy": "Busy thread, read it first",
      "pick.stalls": "Outside PRs rarely merged lately",
      "pick.attempts": "{count} earlier PRs for this were closed",
      "pick.wait": "A maintainer asked to wait",
      "footer.loading": "Data is collected from the GitHub API by an open source workflow.",
      "footer.suggest": "Suggest a project or improve the guide",
      "footer.selection": "How issues are selected",
      "footer.feeds": "Beginner issue RSS feeds",
      "footer.adopt": "Stalled pull requests to adopt",
      "footer.digest": "Weekly digest",
      "footer.llms": "AI assistant summary (llms.txt)",
      "footer.stats": "Beginner issue statistics",
      "footer.report": "State of beginner issues 2026",
      "footer.projectPages": "Project pages and README cards",
      "footer.faq": "Newcomer FAQ",
      "faq.title": "Questions people ask",
      "faq.whatQ": "What is Open Source Radar?",
      "faq.whatA": "A free list of open, unclaimed issues from active open source projects on GitHub, searchable by language, topic and level. It also has a step-by-step guide to a first pull request, issue picks matched to your GitHub profile, and dates for programs like GSoC and Outreachy.",
      "faq.unclaimedQ": "How do you decide an issue is unclaimed?",
      "faq.unclaimedA": "An issue must be unlocked, unassigned and have no linked open or merged pull request. Radar reads the last ten comments. The main list leaves an issue out when someone asked to work on it in the last 21 days, or a maintainer gave it to them, unless they gave it back or a maintainer said anyone may send a pull request. It also leaves an issue out when a maintainer says the work is done, or a comment points to the merged pull request that did it. The start picks are stricter: any claim in those 21 days counts, even one that was given back, and so does a thread where that period is not fully checked. They take at most one issue per owner.",
      "faq.refreshQ": "How often is the list updated?",
      "faq.refreshA": "Several times a day. Each check asks GitHub about every listed issue again and drops the ones that were claimed or closed in the meantime. The list shows when the last check was.",
      "faq.claimQ": "How do I claim an issue?",
      "faq.claimA": "Open the issue on GitHub, read the project's contributing guide and leave a short comment asking to work on it. Start once a maintainer agrees, or right away if the project says no assignment is needed.",
      "faq.dataQ": "Can I use the data?",
      "faq.dataA": "Yes. The full dataset is public at <a href=\"{data}\">data/issues.json</a>. See <a href=\"https://github.com/TanbirRamim/open-source-radar/blob/main/docs/data.md\">docs/data.md</a> for how to use it, and please link back to this project when you publish something built on it.",
      "footer.glossary": "Open source glossary",
      "footer.browse": "Beginner issues by language and topic",
      "footer.made": "Made by <a href=\"https://tanbirramim.com\" rel=\"me\">Tanbir Ramim</a> (<a href=\"https://github.com/TanbirRamim\" rel=\"me\">GitHub</a>,&nbsp;<a href=\"https://www.linkedin.com/in/tanbirramim/\" rel=\"me\">LinkedIn</a>)",
      "footer.openSource": "Radar is open source, <a href=\"https://github.com/TanbirRamim/open-source-radar/blob/main/LICENSE\">MIT</a>",
      "footer.aboutRadar": "How Radar works and who makes it",
      "footer.star": "<a href=\"https://github.com/TanbirRamim/open-source-radar\">Star it on GitHub</a> if it helped you",
      "footer.releases": "What's new: release notes and contributor thanks",
      "listed.metaTitle": "Badge for maintainers | Open Source Radar",
      "listed.title": "A badge for your README",
      "listed.lede": "Is your project on Open Source Radar? Add a badge to your README or CONTRIBUTING file that sends new contributors straight to your open beginner issues.",
      "listed.repoLabel": "Your repository (owner/name)",
      "listed.invalid": "That doesn't look like owner/name, so the badge links to the Radar home page for now.",
      "listed.copy": "Copy",
      "listed.copied": "Copied",
      "listed.how": "Radar lists projects that have open issues labeled for newcomers, like <code>good first issue</code>. Not listed yet? <a href=\"../add/\">Add your project</a>.",
      "listed.markdown": "Markdown",
      "listed.html": "HTML",
      "listed.scoreIntro": "Every listed project also gets a badge of its own. Once Radar has scored the project, the badge shows its welcomeness score out of 100. It updates by itself and stays if the project leaves the list, saying “not listed now”, so you only add it once. <a href=\"../welcoming/\">How the score works and what raises it</a>.",
      "listed.statusEmpty": "This is the plain badge. Type your repository above to see your project's own badge.",
      "listed.checking": "Checking Radar's list…",
      "listed.statusScored": "{repo} scores {score} out of 100 right now. The badge links to its score and open issues on Radar.",
      "listed.statusListed": "Radar lists {repo} but has no score for it right now, so its badge says “listed”.",
      "listed.statusFew": "Radar lists {repo} but can't score it yet, so its badge says “listed” for now. Scoring needs at least {min} pull requests from outside contributors in the last 90 days, and it had {prs}.",
      "listed.statusNoMerges": "Radar lists {repo} but doesn't score it, so its badge says “listed”. None of the {prs} pull requests outside contributors opened there in the last 90 days got merged.",
      "listed.statusBusy": "Radar lists {repo} but doesn't score it, so its badge says “listed”. It gets more pull requests in 90 days than Radar reads for one project.",
      "listed.statusElsewhere": "Radar lists {repo} but can't score it, so its badge says “listed”. Changes from outside can land there without GitHub's merge button, so Radar can't count them.",
      "listed.statusFewAuthors": "Radar lists {repo} but can't score it yet, so its badge says “listed” for now. Scoring needs merged pull requests from at least {min} outside contributors in the last 90 days, and it had them from {authors}.",
      "listed.statusTeam": "Radar lists {repo} but doesn't score it, so its badge says “listed”. Only its own team can open pull requests there, so there are none from outside to count.",
      "listed.statusNotListed": "{repo} isn't listed on Radar right now, so this is the plain badge. Radar lists active projects with open, unclaimed issues labeled for newcomers.",
      "listed.statusUnknown": "Couldn't check Radar's list right now, so this is the plain badge. Reload the page to try again.",
      "badge.checkTitle": "Is this issue ready for a newcomer?",
      "badge.checkIntro": "Paste a GitHub issue URL to see what a newcomer would need. For the full advice, see <a href=\"https://github.com/TanbirRamim/open-source-radar/blob/main/docs/writing-issues.md\">how to write an issue a newcomer can finish</a>.",
      "badge.checkUrl": "GitHub issue URL",
      "badge.checkPlaceholder": "https://github.com/owner/repo/issues/123",
      "badge.checkRun": "Check",
      "badge.checkLoading": "Checking the issue…",
      "badge.checkResults": "What a newcomer will find in {issue}:",
      "badge.checkInvalid": "That doesn't look like a GitHub issue URL. Use https://github.com/owner/repo/issues/123.",
      "badge.checkRateLimit": "GitHub's public API is rate limited right now. Try again later.",
      "badge.checkMissing": "That issue couldn't be loaded. Check the URL, or the issue may be private.",
      "badge.checkPullRequest": "That link points to a pull request, not an issue.",
      "badge.checkError": "Couldn't reach GitHub right now. Try again later.",
      "badge.checkPass": "Passed",
      "badge.checkFail": "Needs work",
      "badge.checkLabel": "Has a newcomer label",
      "badge.checkUnassigned": "Not assigned",
      "badge.checkLocation": "Names a file or shows code",
      "badge.checkDone": "Says how to know it's done",
      "badge.checkClaim": "Says how to claim it",
      "badge.checkDetail": "Has a few sentences of detail",
      "badge.checkTipLabel": "Add a newcomer label such as \"good first issue\".",
      "badge.checkTipUnassigned": "Leave the issue unassigned so two people don't start it.",
      "badge.checkTipLocation": "Name a file or folder to open, or include a code block.",
      "badge.checkTipDone": "Say what 'done' looks like, or give a check to run.",
      "badge.checkTipClaim": "Say how a newcomer should claim the issue before starting.",
      "badge.checkTipDetail": "Add a few sentences explaining the change and why it matters.",
      "issue.onlyProject": "Only this project",
      "issue.labels": "Issue labels",
      "issue.rules": "Project rules",
      "time.today": "updated today",
      "time.yesterday": "updated yesterday",
      "time.days": "updated {count} days ago",
      "time.year": "updated {count} year ago",
      "time.years": "updated {count} years ago",
      "time.months": "updated {count} months ago",
      "time.updatedPrefix": "updated",
      "time.openedPrefix": "opened",
      "time.pushedPrefix": "pushed",
      "title.issue": "issue",
      "title.issues": "issues",
      "summary.match": "<strong>{issues}</strong> issues in <strong>{projects}</strong> projects match.",
      "summary.matchProject": {  one: "<strong>{issues}</strong> issue in <strong>{projects}</strong> project matches.", other: "<strong>{issues}</strong> issues in <strong>{projects}</strong> project match."  },
      "summary.loading": "Loading issues…",
      "feed.language": "RSS feed for {name} beginner issues",
      "feed.quickstart": "{name} quickstart",
      "feed.topic": "RSS feed for {name} beginner issues",
      "repo.stars": "{count} stars",
      "repo.forks": "{count} forks",
      "repo.openOne": "{count} open newcomer issue",
      "repo.openMany": "{count} open newcomer issues",
      "repo.guide": "Contributing guide",
      "repo.showAll": "Show all projects",
      "issue.onlyAria": "Show only issues from {name}",
      "issue.hideProject": "Hide project",
      "issue.claimCopy": "Copy claim comment",
      "issue.claimCopied": "Copied: fill in your plan",
      "issue.claimTitle": "Copies a short comment with room for your plan. Fill it in, then paste it on the issue.",
      "issue.fork": "Fork",
      "issue.more": "More",
      "issue.moreTitle": "Fork, track, save or filter by {name}",
      "issue.forkTitle": "Make your own copy of {name} on GitHub to work in. Usually the next step after a maintainer assigns you.",
      "tracker.track": "Track this",
      "tracker.trackTitle": "Track your progress on this issue",
      "tracker.status.tracked": "Tracking",
      "tracker.status.claimed": "Claimed",
      "tracker.status.forked": "Forked",
      "tracker.status.pr": "PR opened",
      "tracker.status.merged": "Merged",
      "tracker.status.done": "Done",
      "tracker.claimedIt": "I've claimed it",
      "tracker.next": "Next: {status}",
      "tracker.nextTitle": "Move status to {status}",
      "tracker.nextForkTitle": "Mark as {status} and open the fork page on GitHub",
      "tracker.stop": "Stop tracking",
      "tracker.empty": "You're not tracking any issues yet. Press Track this on an issue and it shows up here.",
      "issue.hideAria": "Hide issues from {name} on this device",
      "issue.unhideAria": "Show {name} again",
      "issue.save": "Save",
      "issue.saved": "Saved",
      "issue.saveTitle": "Keep this issue in your Saved issues list on this device",
      "hidden.count": { one: "{n} project hidden on this device.", other: "{n} projects hidden on this device." },
      "hidden.show": "Show them again",
      "starNudge.engaged": "Finding Radar useful? A <a href=\"https://github.com/TanbirRamim/open-source-radar\">star on GitHub</a> helps other beginners find it.",
      "starNudge.dismiss": "Dismiss",
      "saved.unlisted": { one: "{n} saved issue is no longer listed (closed, claimed or not open for work right now).", other: "{n} saved issues are no longer listed (closed, claimed or not open for work right now)." },
      "saved.forget": "Forget them",
      "saved.copy": "Copy as a Markdown checklist",
      "saved.copied": "Link copied",
      "saved.forgotten": { one: "Forgot {n} saved issue.", other: "Forgot {n} saved issues." },
      "hidden.announcement": "{name} hidden.",
      "hidden.unhidden": "{name} is visible again.",
      "issue.searchLabel": "Search for \"{name}\"",
      "issue.moreLabels": "+{count} more",
      "issue.beginner": "Beginner label",
      "issue.helpWanted": "Help wanted",
      "issue.oneComment": "1 comment",
      "issue.comments": "{count} comments",
      "issue.newSinceVisit": "New since your last visit",
      "issue.maintainerReplied": "Maintainer replied",
      "issue.maintainerRepliedTitle": "One of the last ten comments is from a repository owner, member or collaborator.",
      "badge.aiRestricted": "AI restricted",
      "badge.aiDisclose": "Disclose AI use",
      "badge.aiPolicy": "AI policy",
      "badge.dco": "DCO sign-off",
      "badge.guide": "Contributing guide",
      "badge.closedPr": "Earlier PR closed",
      "badge.teamFirst": "Join the team first",
      "badge.teamFirstTitle": "Only the project's own team can open pull requests here. Its guide says how to join.",
      "filters.more": "More filters",
      "filters.fewer": "Fewer filters",
      "filters.moreCount": "More filters ({count} on)",
      "glossary.cla": "What a CLA is, in the glossary",
      "glossary.dco": "What a DCO sign-off is, in the glossary",
      "glossary.helpWanted": "What help wanted means, in the glossary",
      "more": "Show {shown} more of {remaining}",
      "more.initial": "Show more issues",
      "load.error": "The issue list could not be loaded. Reload the page, or browse the lists on GitHub.",
      "load.retry": "Try again",
      "load.browse": "Browse the lists on GitHub",
      "footer.updated": "Last checked against GitHub on {date} UTC.",
      "list.checked": "Last checked against GitHub {age}.",
      "footer.stale": "This data may be out of date.",
      // Contributor page (site/contributor/).
      "contributor.metaTitle": "Open source CV from a GitHub username | Open Source Radar",
      "contributor.metaDescription": "For any GitHub username: merged pull requests outside their own GitHub account, by project. Read from GitHub in your browser, ready to share or print.",
      "contributor.ogTitle": "Open source CV from a GitHub username",
      "contributor.ogDescription": "For any GitHub username: merged pull requests outside their own GitHub account, by project. Read from GitHub in your browser, ready to share or print.",
      "contributor.title": "Open source CV",
      "contributor.lede": "Enter a GitHub username to see their open source work.",
      "contributor.label": "GitHub username",
      "contributor.submit": "Show",
      "contributor.resultsLabel": "Merged pull requests by project",
      "contributor.onRadar": "On Radar",
      "contributor.mergedCount": { one: "{count} merged PR", other: "{count} merged PRs" },
      "contributor.projectCount": { one: "{count} project", other: "{count} projects" },
      "contributor.summary": "{prs} in {projects} since {month}",
      "contributor.prs": "Pull requests",
      "contributor.prNumber": "Pull request #{number}",
    },
  };

  // Locales the site speaks. English is above; each other one lives in assets/i18n/<code>.js and is
  // loaded only for readers who use it (the head script that scripts/chrome.py stamps adds it before
  // this file runs). Keep in step with LOCALES in scripts/chrome.py (pinned by site_i18n.test.mjs).
  const SUPPORTED = ["en", "it", "de", "es", "hi", "pt", "fr", "ja", "bn", "ko", "zh", "tr", "th", "id", "pl", "uk", "vi"];

  // Merge whatever is loaded: core locale files (globalThis.RadarLocales) and page dictionaries
  // (each assets/i18n/pages/<page>.js pushes one object, locale code to strings, onto globalThis.RadarI18nPages).
  // Objects are merged in place, so a locale that arrives late fills the same object t() reads.
  const scope = globalThis;
  function merge(dictionary) {
    for (const [code, strings] of Object.entries(dictionary || {})) {
      if (!SUPPORTED.includes(code) || !strings || typeof strings !== "object") continue;
      messages[code] = Object.assign(messages[code] || {}, strings);
    }
  }
  merge(scope.RadarLocales);
  (scope.RadarI18nPages || []).forEach(merge);

  function storedLocale() {
    try { return localStorage.getItem("radar-locale"); } catch (error) { return null; }
  }

  // Browsers list the user's languages in order of preference, so use the first one we have
  // instead of only the top one (someone with ["pa", "hi"] should get Hindi, not English).
  const browserLocales = (navigator.languages?.length ? navigator.languages : [navigator.language || "en"])
    .map((tag) => tag.split("-")[0].toLowerCase());
  const requested = storedLocale() || browserLocales.find((code) => SUPPORTED.includes(code)) || "en";
  const locale = SUPPORTED.includes(requested) ? requested : "en";
  messages[locale] = messages[locale] || {};

  const pluralRules = new Intl.PluralRules(locale);

  // A message can be an object of plural forms (one, few, many, other) for languages like Polish,
  // where "2 months" and "5 months" take different words. Callers pass the raw number as `n`.
  function t(key, values = {}, only = null) {
    let template = (only ? messages[only][key] : messages[locale][key] ?? messages.en[key]) ?? key;
    if (typeof template === "object") template = template[(only ? new Intl.PluralRules(only) : pluralRules).select(values.n)] ?? template.other;
    return template.replace(/\{(\w+)\}/g, (_, name) => values[name] ?? `{${name}}`);
  }

  // Site locale -> guide/<folder>/ with a translated README.md. Checked by scripts/site_i18n.test.mjs.
  const guideFolders = { bn: "bn", es: "es", hi: "hi", id: "id", it: "it", pl: "pl", pt: "pt-BR", vi: "vi" };

  let resolveReady;
  const ready = typeof Promise === "function" ? new Promise((resolve) => { resolveReady = resolve; }) : null;
  // Page scripts call t() any time; `ready` resolves once the page's own text is in this locale.
  scope.RadarI18n = { locale, t, messages, guideFolders, supported: SUPPORTED, ready, extend: merge };
  if (typeof window !== "undefined" && window !== scope) window.RadarI18n = scope.RadarI18n;

  const CONTROLS = "a[href], button, input, select, textarea";

  // `shipped` is set when the locale file came in late: the page's text as it was before its scripts ran.
  function apply(shipped = null) {
    // The shared header, "What next" and footer (marked data-chrome, written by scripts/chrome.py) follow
    // the reader's locale on every page, even when the page itself stays English.
    const inChrome = (element) => typeof element.closest === "function" && element.closest("[data-chrome]") !== null;
    // Pages other than the home page (first-pr/) are only translated into some locales; when this one
    // is missing any of the page's keys, the page renders in English, so say so in <html lang>.
    // Only the page's own text counts, not what a script has added by the time a late file is in.
    const pageKeys = [...document.querySelectorAll("[data-i18n], [data-i18n-html]")]
      .filter((element) => !inChrome(element) && (!shipped || shipped.has(element)))
      .map((element) => element.dataset.i18n ?? element.dataset.i18nHtml);
    const pageLocale = pageKeys.every((key) => Object.hasOwn(messages[locale], key)) ? locale : "en";
    const root = document.documentElement;
    // Pages marked data-i18n-fragments are English with a few keyed bits (beginner pages), so the
    // page keeps its own lang and only a translated element gets a lang of its own.
    const translateFragments = root.dataset?.i18nFragments !== undefined;
    const markFragment = (element) => {
      if (translateFragments && pageLocale !== root.lang) element.lang = pageLocale;
    };
    if (!translateFragments) root.lang = pageLocale;
    // A page that falls back to English stays all English, so one translated line can't sit in it.
    const pageT = (key, values) => (pageLocale === locale ? t(key, values) : t.call(null, key, values, "en"));
    // By the time a late file is in, the page's scripts have been at work. Text a script has replaced
    // stays, like the number of issues in place of "Loading issues…". So do the longer texts of a page
    // that stays English: they need no new words, and first-pr/ has tick boxes in them. In another
    // language those are written again, and the script puts its part back on radar:i18n-ready.
    const staysEnglish = shipped !== null && pageLocale === "en";
    const replaced = (element) => shipped?.has(element) && shipped.get(element) !== element.textContent;
    // The link or box with keyboard focus goes out with the old text, so remember which one it was.
    const focused = document.activeElement;
    const focusHome = focused?.closest?.("[data-i18n-html]");
    const focusIndex = focusHome ? [...focusHome.querySelectorAll(CONTROLS)].indexOf(focused) : -1;
    // data-i18n-values='{"n":"1,795"}' fills {n} in the message: numbers that come from the data.
    const valuesOf = (element) => {
      try { return JSON.parse(element.dataset.i18nValues || "{}"); } catch (error) { return {}; }
    };
    document.querySelectorAll("[data-i18n]").forEach((element) => {
      if (replaced(element)) return;
      if (inChrome(element)) {
        element.textContent = t(element.dataset.i18n, valuesOf(element));
        return;
      }
      element.textContent = pageT(element.dataset.i18n, valuesOf(element));
      markFragment(element);
    });
    document.querySelectorAll("[data-i18n-html]").forEach((element) => {
      if (inChrome(element)) {
        element.innerHTML = t(element.dataset.i18nHtml, valuesOf(element));
        return;
      }
      if (staysEnglish) return;
      element.innerHTML = pageT(element.dataset.i18nHtml, valuesOf(element));
      markFragment(element);
    });
    // The chrome is in the reader's language; say so where the page around it is in another one.
    const pageLang = translateFragments ? root.lang || "en" : pageLocale;
    if (typeof document.querySelectorAll === "function") {
      document.querySelectorAll("[data-chrome]").forEach((element) => {
        if (pageLang !== locale) element.setAttribute?.("lang", locale);
      });
      // "This page is in English for now": only on pages meant to be translated that fell back.
      if (!translateFragments && pageLocale !== locale) {
        document.querySelectorAll(".untranslated").forEach((element) => { element.hidden = false; });
      }
    }
    for (const [attribute, dataName] of [["aria-label", "i18nAriaLabel"], ["title", "i18nTitle"], ["placeholder", "i18nPlaceholder"], ["content", "i18nContent"]]) {
      document.querySelectorAll(`[data-${dataName.replace(/[A-Z]/g, letter => `-${letter.toLowerCase()}`)}]`).forEach((element) => {
        element.setAttribute(attribute, t(element.dataset[dataName]));
      });
    }

    document.querySelectorAll("#guide-link, .guide-link").forEach((link) => {
      const folder = guideFolders[locale];
      if (folder) link.href = `https://github.com/TanbirRamim/open-source-radar/blob/main/guide/${folder}/README.md`;
    });

    // The language picker is in the shared header on every page.
    const select = document.getElementById("locale-select");
    if (select) {
      select.value = locale;
      select.addEventListener("change", () => {
        try { localStorage.setItem("radar-locale", select.value); } catch (error) { /* storage unavailable */ }
        location.reload();
      });
    }

    // site.js fills a few lines itself (the tracked count, "Next: ..."); it redoes them in this locale.
    if (typeof document.dispatchEvent === "function" && typeof CustomEvent === "function") {
      document.dispatchEvent(new CustomEvent("radar:i18n-ready", { detail: { locale } }));
    }
    if (focusIndex > -1) {
      // The same element if a script put it back, else the one in its place. A translation can have fewer links.
      const controls = [...focusHome.querySelectorAll(CONTROLS)];
      (focused.isConnected ? focused : controls[focusIndex] ?? controls.at(-1))?.focus({ preventScroll: true });
    }
    if (resolveReady) resolveReady(locale);
  }

  // The locale file is normally in by now (it starts loading from <head>). If it is still on its way,
  // wait for it rather than paint English and then switch.
  const pending = scope.RadarLocaleScript;
  if (locale !== "en" && !(scope.RadarLocales && scope.RadarLocales[locale]) && pending && pending.addEventListener) {
    const shipped = new Map([...document.querySelectorAll("[data-i18n], [data-i18n-html]")].map((element) => [element, element.textContent]));
    const go = () => { merge(scope.RadarLocales); apply(shipped); };
    pending.addEventListener("load", go, { once: true });
    pending.addEventListener("error", go, { once: true });
  } else {
    apply();
  }
})();
