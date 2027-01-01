# For maintainers: a badge for your README

If your project is listed on Open Source Radar, a badge in your README or CONTRIBUTING file shows newcomers where to start and links back to Radar.

The easiest way is the [badge page](https://radar.tanbirramim.com/badge/): type `owner/name` and copy the Markdown or HTML.

## Your project's own badge

Every listed project gets a badge at `https://radar.tanbirramim.com/badges/<owner>/<repo>.svg`, with the owner and repository in lowercase. Once Radar has scored the project, the badge shows its welcomeness score out of 100, which mostly comes from the share of pull requests outside contributors opened in the last 90 days that got merged, and how fast ([how the score works](../README.md#how-the-welcomeness-score-works)). Until then it says "listed". The image is rebuilt with every data refresh, so you add it once. If the project leaves the list, the badge stays and says "not listed now" until it's back. After a rename the old address keeps working the same way, and the new one shows the score.

By hand it looks like this, for example for `astral-sh/ruff`:

```markdown
[![Open Source Radar welcomeness score](https://radar.tanbirramim.com/badges/astral-sh/ruff.svg)](https://radar.tanbirramim.com/welcoming/?repo=astral-sh%2Fruff)
```

The badge links to the project on the [welcoming page](https://radar.tanbirramim.com/welcoming/), which shows the parts behind the score and links to the project's open issues on Radar.

## The plain badge

The original badge works for any project and always says "listed". Replace `OWNER%2FREPO` with your repository (for example `astral-sh%2Fruff`):

```markdown
[![Listed on Open Source Radar](https://radar.tanbirramim.com/assets/listed.svg)](https://radar.tanbirramim.com/?repo=OWNER%2FREPO)
```

[![Listed on Open Source Radar](https://radar.tanbirramim.com/assets/listed.svg)](https://radar.tanbirramim.com/)

Both images are small static SVGs served from the Radar site, so they don't depend on a third-party badge service. Older badges that use the shields.io image and `?q=` keep working.

## Is my project listed?

Search for it on the [website](https://radar.tanbirramim.com/) or in the [projects directory](../projects/README.md). A project shows up when it is active, has open issues with a beginner label (`good first issue`, `help wanted` and [common variants](../scripts/config.toml)), and those issues have no assignee and no linked pull request. See [how issues are selected](../README.md#how-issues-are-selected).

Not listed? [Add your project](https://radar.tanbirramim.com/add/) with one line and a pull request, however few stars it has. Listed and would rather not be? If you added it yourself, delete its line in [added-projects.txt](../added-projects.txt). Otherwise [open an issue](https://github.com/TanbirRamim/open-source-radar/issues/new/choose) and it's removed on the next refresh, badge included.

## Help newcomers succeed

A few things that make the difference between a first PR and an abandoned one:

- [Write an issue a newcomer can finish](writing-issues.md) with a clear change, file and test.
- Say how to claim it (comment, a bot, or "just open a PR").
- Reply within a few days, even if it's only "thanks, will look this week".

Reviewing and merging outside pull requests, replying on your beginner issues and having a contributing guide are also what raise the welcomeness score.
