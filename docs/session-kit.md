# Run a first-PR session

For a club, a class or a study group where several people open their first pull request on the same day. This is the plan for the organiser; the students follow [your first PR](https://radar.tanbirramim.com/first-pr/).

## Before the day

Ask everyone to do this at home, not in the room:

- Git installed and `git --version` working.
- A GitHub account with a verified email. GitHub won't let an unverified account create a repository, and a fork is one, so the first PR is the worst time to find out.
- An editor they already know. The [setup chapter](../guide/02-setup.md) covers the install for each system and how to check it, so link it instead of repeating it.

Bring one laptop per person and a projector or a shared screen. You need a way to show one person's terminal.

## The 90 minutes

| Minutes | What happens |
| --- | --- |
| 15 | Setup check. Everyone runs `git --version` and opens their GitHub profile. Fix the two or three broken installs now, while the rest read the checklist. |
| 15 | Pick an issue and claim it. Each person picks from a filtered list you give them, reads the project's `CONTRIBUTING.md`, and comments the way that project asks. |
| 45 | Make the change and open the pull request. This is the block that runs over: someone's first fork, someone's first commit message, someone's first failing test. Let them get stuck for a few minutes before you step in. |
| 15 | Wrap up. Everyone posts their PR link in the group chat. Explain what happens next: a maintainer reviews, sometimes in a week, and the checklist at [your first PR](https://radar.tanbirramim.com/first-pr/) tracks when it merges. |

## Spreading out

The room is the risk: twenty-five people on one project looks like a raid to the maintainer.

- One issue per person, each from a different project. The [session page](https://radar.tanbirramim.com/session/) deals that list for you: pick the languages and the group size, then share the link so everyone sees the same list. The list changes when Radar checks the issues again, and that can happen during the session, so copy or print it if it has to stay the same.
- If you'd rather let people choose, give them a filtered list like [Python, beginner labels](https://radar.tanbirramim.com/issues/?language=Python&level=beginner) and ask them to check that nobody else in the room has picked the same project.
- No bulk claims. Nobody claims three issues to "save" them for later.
- If someone else takes the issue during the session, the person who lost it picks another one. Do not comment on the other PR, and do not open a second one for the same issue.

## What usually goes wrong

- **A CLA bot asks for a signature.** Some projects want a contributor licence agreement before they review. Check before the session: Radar shows the rules it detects (CLA, DCO, AI policy) next to each issue. If it comes up, the person signs it or picks another project.
- **CI waits for a maintainer.** On a first PR, many projects hold the workflow until someone approves it. Nothing is broken; say so before people start debugging a red X that is not theirs.
- **Someone else claimed it.** Pick another issue. Don't open a second PR for the same one.
- **The fork is out of date.** The branch was made from an old `main`. Sync the fork, or open a fresh branch from the current default branch.
- **Windows line endings.** The diff shows the whole file changed. Set `core.autocrlf` or check the project's `.gitattributes` before committing.

The [newcomer FAQ](../guide/faq.md) answers the questions people ask during the session, with a chapter to read for each one. Send it round at the start.

## After the session

Ask each person to watch their own PR for a week: reply to the review, push the fix, and do not open a second PR for the same thing. That week is where the first contribution becomes a habit, or does not.
