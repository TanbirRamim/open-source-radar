# Gleam quickstart

How Gleam projects are usually set up, built and tested. Always prefer the project's own `CONTRIBUTING.md` when it says something different.

Open Gleam issues: [Gleam issue list](https://tanbirramim.github.io/open-source-radar/?language=Gleam)

## Setup

- Install Gleam from [gleam.run](https://gleam.run/getting-started/installing/) or with a version manager such as mise or asdf, using `.tool-versions` when the project has one.
- Most Gleam projects target Erlang/OTP (some also target JavaScript on Node.js or Deno). Check `gleam.toml` for `target = ...` and install Erlang/OTP if needed.
- Check the installation with `gleam --version`.

## Common commands

| Task | Usual command |
| --- | --- |
| Download dependencies | `gleam deps download` |
| Build | `gleam build` |
| Run tests | `gleam test` |
| Format code | `gleam format` |
| Check formatting | `gleam format --check` |
| Type-check only | `gleam check` |

## Tips

- Check `gleam.toml` for dependencies, target runtime (`erlang` vs `javascript`), and project metadata.
- Run `gleam format --check` before committing. Gleam has a single official formatter and most repos enforce it in CI.

## Before you push

- [ ] Tests for the area you changed pass locally (`gleam test`).
- [ ] Formatting passes (`gleam format --check`) and `gleam check` reports no warnings/errors.
- [ ] Your diff contains no unrelated formatting or `manifest.toml` changes.

Back to [all languages](README.md) · [Guide](../guide/README.md)
