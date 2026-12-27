# Write an issue a newcomer can finish

A newcomer might know the language but have no idea where your project keeps its
templates. Give them a file to open, a small change to make, a way to check it
and a way to tell others they're working on it.

## Before

> Improve the search page when there are no results.

## After

> **Show a clear message when search finds nothing**
>
> In `templates/search.html`, replace the blank area below the search box with
> “No matches. Try a different search.” when the results list is empty.
> Leave the results themselves and the search logic alone.
>
> Run `npm start` with the sample data. Search for `zzzz123` and check that the
> message appears. Search for `apple` and check that results replace the message.
>
> Comment “I'm working on this” before starting. If someone has already claimed
> it, please pick another issue.

## So Radar lists it

- Add `good first issue`, or another newcomer label from [`scripts/config.toml`](../scripts/config.toml).
- Leave it unassigned and without a linked pull request until someone starts.
- Once someone claims it in a comment, Radar hides it for 21 days so nobody else picks it up.

The full rules are in [how issues are selected](../README.md#how-issues-are-selected).

## Copy this template

```markdown
## What should change?
[Describe what happens now and what should happen instead.]

## Where to start
[Link the file or function. Say what to leave alone.]

## How to check
[Give the command or steps, sample input and expected result.]

## How to claim
[Say whether to comment, use a bot command or open a PR directly.]
```
