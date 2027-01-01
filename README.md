<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="art/banner-dark.png">
    <img src="art/banner-light.png" alt="laravel-port-skills: Laravel PHP, Go and Rust" width="100%">
  </picture>
</p>

# laravel-port-skills

[![Newest Laravel releases](https://github.com/AlfonsoCampodonico/laravel-port-skills/actions/workflows/versions.yml/badge.svg)](https://github.com/AlfonsoCampodonico/laravel-port-skills/actions/workflows/versions.yml)
[![Laravel version the skills were checked against](https://img.shields.io/badge/dynamic/json?label=Laravel&query=%24%5B%22port-laravel-to-rust%22%5D.from&url=https%3A%2F%2Fraw.githubusercontent.com%2FAlfonsoCampodonico%2Flaravel-port-skills%2FHEAD%2Fversions.json)](https://github.com/laravel/framework)
[![Laravel for Rust version the skills were checked against](https://img.shields.io/badge/dynamic/json?label=Laravel%20for%20Rust&query=%24%5B%22port-laravel-to-rust%22%5D.to&url=https%3A%2F%2Fraw.githubusercontent.com%2FAlfonsoCampodonico%2Flaravel-port-skills%2FHEAD%2Fversions.json)](https://github.com/laravel/rust)
[![Laravel for Go version the skills were checked against](https://img.shields.io/badge/dynamic/json?label=Laravel%20for%20Go&query=%24%5B%22port-laravel-to-go%22%5D.to&url=https%3A%2F%2Fraw.githubusercontent.com%2FAlfonsoCampodonico%2Flaravel-port-skills%2FHEAD%2Fversions.json)](https://github.com/laravel/go)

> [!NOTE]
> This is an independent, community project. It is not an official or first-party Laravel project, and is not affiliated with, endorsed by, or sponsored by Laravel. "Laravel" is a trademark of its respective owner.

Skills for porting apps between Laravel PHP, [Laravel for Go](https://github.com/laravel/go) and [Laravel for Rust](https://github.com/laravel/rust), for Claude Code, Codex, or Cursor.

| Skill | From | To |
|---|---|---|
| `port-laravel-to-rust` | Laravel PHP 13.50.0 | Laravel for Rust 0.7.0 |
| `port-laravel-to-go` | Laravel PHP 13.50.0 | Laravel for Go 0.7.0 |
| `port-go-to-rust` | Laravel for Go 0.7.0 | Laravel for Rust 0.7.0 |
| `port-rust-to-go` | Laravel for Rust 0.7.0 | Laravel for Go 0.7.0 |

The versions are the ones each skill was checked against. With a newer release, the installed docs win.

They don't transliterate code. Each one keeps the app's behaviour and data (routes, status codes, JSON shapes, validation messages, schema, existing tokens) and lets the code take the target framework's shape.

## Install

### Codex and Cursor

From the project's Git repository, run this once per skill with the GitHub CLI. Both agents read installed skills from `.agents/skills/<skill>/`.

```sh
gh skill install AlfonsoCampodonico/laravel-port-skills port-laravel-to-rust --agent codex --scope project
```

For a manual install, copy the skill's folder from `skills/` into the project's `.agents/skills/`, or into `~/.agents/skills/` for all local projects.

Start a new chat in the project. Use `$port-laravel-to-rust` in Codex or `/port-laravel-to-rust` in Cursor (or another skill's name), followed by a request such as “inventory this app and draft a port plan.”

### Claude Code

Run these commands in Claude Code.

```
/plugin marketplace add AlfonsoCampodonico/laravel-port-skills
/plugin install laravel-port-skills@laravel-port-skills
```

Or copy a folder from `skills/` into `~/.claude/skills/` (every project) or a repo's `.claude/skills/` (one project).

Then ask in plain words, e.g. "port this Laravel app to Laravel Go" or "how does Eloquent's whereHas map to the Rust framework?".

## What they do

1. **Inventory** the source app (`scripts/inventory.sh`): routes with their source, handlers, models, migrations, jobs, policies, packages, custom guards and token formats, and the things that usually need a decision.
2. **Record a baseline**: the source test suite and a fresh schema dump.
3. **Plan** the port: a mapping per item, a package audit, and the gaps, which are left for you to decide.
4. **Scaffold** the target app and strip the skeleton's examples.
5. **Port** in dependency order: config, migrations, models, services, auth, validation, handlers and routes, views, jobs, commands, tests.
6. **Prove parity**: route and schema diffs, ported tests with a mutation check, and an in-process request replay (`scripts/parity/`) that diffs every response against the source app byte for byte, with no servers needed.

Each skill's `references/` maps the source framework's idioms to the target's, lists what doesn't exist yet, and says what survives a cutover on a shared database and `APP_KEY` (sessions, reset links, queued jobs and more do not).

## When the badge is red

Each night a job compares the versions above with the newest releases, patches included, and looks up what the skills cite in the newest source: red means that a skill is behind, listed in an issue, or that a server couldn't be reached, which the job's log says. Run it by hand with `python3 .github/scripts/check_versions.py`, or with "Run workflow" on the [workflow's page](https://github.com/AlfonsoCampodonico/laravel-port-skills/actions/workflows/versions.yml). GitHub stops scheduled jobs after 60 days without activity in the repo, and the badge then keeps its last colour; "Enable workflow" on that page starts them again.

## License

MIT. The references summarise the [laravel/rust-framework](https://github.com/laravel/rust-framework) and [laravel/go](https://github.com/laravel/go) documentation, both MIT licensed by Laravel Holdings Inc.
