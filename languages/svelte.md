# Svelte quickstart

How Svelte projects are usually set up, built, tested and checked. Always prefer the project's own `CONTRIBUTING.md` when it says something different.

Open Svelte issues: [Svelte issue list](../issues/by-language/svelte.md)

## Setup

- Install Node.js using the version in `.nvmrc`, `.node-version` or `engines` in `package.json`.
- For a new app, run `npx sv create` (the official Svelte CLI). It scaffolds a SvelteKit project on Vite and can add TypeScript, ESLint, Prettier, Vitest and Playwright. Do not scaffold over an existing project.
- In an existing project, enable Corepack when its `package.json` has a `packageManager` field so you use the pinned npm, pnpm or Yarn version. Many Svelte repositories, including Svelte itself, use pnpm.
- Install dependencies with the package manager and lockfile the project already uses.

## Common commands

| Task | Usual command |
| --- | --- |
| Create a new SvelteKit app | `npx sv create` |
| Install dependencies | `npm ci`, `pnpm install --frozen-lockfile` or `yarn install --immutable` (match the lockfile) |
| Start the dev server | `npm run dev` |
| Type-check components | `npm run check` (runs `svelte-check`) |
| Run unit tests | `npm run test` or `npx vitest run` when Vitest is installed |
| Lint and format | `npm run lint` / `npm run format` if defined |
| Build for production | `npm run build` |

## Tips

- Check `package.json`'s `scripts` before running commands; names depend on the scaffold and the project.
- Vite does not type-check by itself. `svelte-check` covers `.svelte` files, including TypeScript in `<script lang="ts">`, so run it before you push.
- Svelte 5 uses runes (`$state`, `$derived`, `$props`). Older projects still use `export let` and `$:`; match whatever the files around your change use.
- In SvelteKit, `src/routes` is file-based routing: `+page.svelte` renders a page and `+page.server.js` / `+page.js` load its data.

## Before you push

- [ ] Tests for the area you changed pass locally.
- [ ] `svelte-check`, formatter and linter pass when the project provides them.
- [ ] Your diff contains no unrelated formatting or lockfile changes.

Back to [all languages](README.md) · [Guide](../guide/README.md)
