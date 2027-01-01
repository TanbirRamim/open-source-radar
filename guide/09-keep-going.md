# 9. Keep going

One merged pull request is a great start. What really builds skills and reputation is becoming a regular somewhere.

## Go deeper, not wider

After your first contribution to a project, do another one there. Your second pull request is much faster: you already know the setup, the tests, the conventions and the people. By the fifth, maintainers recognise your name and review you faster.

Signs you are becoming a regular:

- Maintainers mention you on issues in your area.
- You can triage new issues: reproduce them, label them, point out duplicates.
- Other contributors ask you questions.

## Grow your contributions

A natural progression:

1. **Bug fixes and docs** with clear scope.
2. **Tests** for untested areas, and **triage** of new issues.
3. **Small features** that maintainers already agreed on in an issue.
4. **Reviews** of other people's pull requests. Ask the maintainers whether outside reviews are welcome first.
5. **Larger work**: design proposals, refactors, releases. Discuss these before writing code.

## Taking over a stalled pull request

Sometimes a pull request that fixes a real problem goes quiet. Read the whole thread first, to see whose turn it is. If nobody from the project has answered, or the author replied last, the pull request is waiting for a review. Leave that one alone: a second pull request would wait in the same queue.

If the maintainers asked for changes and the author never came back, finishing it can be a good next contribution, as long as you ask first. Leave a friendly comment on the pull request asking if the author is still working on it, and give them about a week to answer. If you hear nothing, or they're happy to hand it over, tell the maintainers there that you'd like to pick it up. To find candidates, look through [Stalled pull requests to adopt](https://radar.tanbirramim.com/adopt/): open pull requests for an open issue that the project answered or marked as waiting for the author, who hasn't been back for two months or more.

Start from the author's branch instead of copying their changes, so their commits stay in the history under their name. With the GitHub CLI, `gh pr checkout 123` (their pull request's number) gets you that branch. If you squash the commits, keep the credit by adding a line like this at the end of the commit message:

```text
Co-authored-by: Sam Example <12345678+sam-example@users.noreply.github.com>
```

Use the author's noreply address (the same kind as yours in [Setup](02-setup.md)), so GitHub links the commit to their profile. The number is the `id` at `https://api.github.com/users/<their-username>`.

Link the old pull request from your new one, and say what you kept and what you changed.

## Programs that pay or mentor contributors

Radar keeps a [list of programs and their deadlines](https://radar.tanbirramim.com/programs/): who can apply, what they pay and the next dates, each checked against the program's own site. You can put every deadline in your calendar from there. The best known ones:

- [Google Summer of Code](https://summerofcode.withgoogle.com): paid, mentored summer projects with open source organizations.
- [Outreachy](https://www.outreachy.org): paid internships for people from groups underrepresented in tech.
- [LFX Mentorship](https://mentorship.lfx.linuxfoundation.org): mentored projects in Linux Foundation and CNCF projects.
- [Hacktoberfest](https://hacktoberfest.com): a yearly October event, open to anyone. Since 2026 it's about building with open source AI, online and at local events.
- If you maintain a project, grants like [NLnet](https://nlnet.nl/funding/) and the [Sovereign Tech Agency](https://www.sovereign.tech/) are on the same page.
- [GitHub Sponsors](https://github.com/sponsors): some maintainers and contributors receive sponsorship once they are established.
- Many foundations and companies run their own programs or bounties; project READMEs usually link to them.

## Showing your work

- Pin your best contributions on your GitHub profile, or list them in a profile README.
- Link specific merged pull requests on your CV, not just your profile: "Fixed an infinite loop in the login prompt (owner/project#1234)".
- Write about what you learned. A short post about debugging a real issue in a real project is interesting to read.

## Starting your own project

When you publish something yourself, the things that made projects welcoming to you apply in reverse: a README with setup steps, a `CONTRIBUTING.md`, a license, issue labels for newcomers, and quick, kind responses to the first people who show up.

## Avoid burnout

- Contribute when it is sustainable for you. Open source is not a job unless someone pays you.
- It is fine to unassign yourself from an issue you cannot finish. Say so on the issue.
- It is fine to take breaks.

## Checklist

- [ ] I picked one project to become a regular in.
- [ ] I have a list of my merged contributions with links.
- [ ] I know which mentorship or paid programs I might apply to, and when they open.

Back to the [guide index](README.md) · Find your next issue in the [issue index](../issues/README.md).

Next: [Reading a codebase](10-reading-a-codebase.md)