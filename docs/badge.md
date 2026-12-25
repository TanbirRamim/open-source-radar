# For maintainers: a badge for your README

If your project is listed on Open Source Radar, a badge in your README or CONTRIBUTING file shows newcomers where to start and links back to Radar.

The easiest way is the [badge page](https://tanbirramim.github.io/open-source-radar/badge/): type `owner/name` and copy the Markdown or HTML.

## Your project's own badge

Every listed project gets a badge at `https://tanbirramim.github.io/open-source-radar/badges/<owner>/<repo>.svg`, with the owner and repository in lowercase. Once Radar has scored the project, the badge shows its welcomeness score out of 100, which mostly comes from the share of pull requests outside contributors opened in the last 90 days that got merged, and how fast ([how the score works](../README.md#how-the-welcomeness-score-works)). Until then it says "listed". The image is rebuilt with every data refresh, twice a day, so you add it once. If the project leaves the list, the badge stays and says "not listed now" until it's back. After a rename the old address keeps working the same way, and the new one shows the score.

By hand it looks like this, for example for `astral-sh/ruff`:

```markdown
[![Open Source Radar welcomeness score](https://tanbirramim.github.io/open-source-radar/badges/astral-sh/ruff.svg)](https://tanbirramim.github.io/open-source-radar/welcoming/?repo=astral-sh%2Fruff)
```

The badge links to the project on the [welcoming page](https://tanbirramim.github.io/open-source-radar/welcoming/), which shows the parts behind the score and links to the project's open issues on Radar.

## The plain badge

The original badge works for any project and always says "listed". Replace `OWNER%2FREPO` with your repository (for example `astral-sh%2Fruff`):

```markdown
[![Listed on Open Source Radar](https://tanbirramim.github.io/open-source-radar/assets/listed.svg)](https://tanbirramim.github.io/open-source-radar/?repo=OWNER%2FREPO)
```

[![Listed on Open Source Radar](https://tanbirramim.github.io/open-source-radar/assets/listed.svg)](https://tanbirramim.github.io/open-source-radar/)

Both images are small static SVGs served from the Radar site, so they don't depend on a third-party badge service. Older badges that use the shields.io image and `?q=` keep working.

## Is my project listed?

Search for it on the [website](https://tanbirramim.github.io/open-source-radar/) or in the [projects directory](../projects/README.md). A project shows up when it is active, has open issues with a beginner label (`good first issue`, `help wanted` and [common variants](../scripts/config.toml)), and those issues have no assignee and no linked pull request. See [how issues are selected](../README.md#how-issues-are-selected).

Not listed but you think it should be? [Open an issue](https://github.com/TanbirRamim/open-source-radar/issues/new). Listed and would rather not be? Ask the same way and it's removed on the next refresh, badge included.

## Help newcomers succeed

A few things that make the difference between a first PR and an abandoned one:

- Write the issue so someone new can start: what to change, where, and how to test it.
- Say how to claim it (comment, a bot, or "just open a PR").
- Reply within a few days, even if it's only "thanks, will look this week".

Reviewing and merging outside pull requests, replying on your beginner issues and having a contributing guide are also what raise the welcomeness score.
