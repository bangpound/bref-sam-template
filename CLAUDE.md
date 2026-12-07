# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Is

A [Cookiecutter](https://cookiecutter.readthedocs.io/) template that generates a Symfony 8.2 application configured to run on AWS Lambda using [Bref](https://bref.sh/) and [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html) instead of the Serverless Framework.

## Template Usage

```bash
sam init --location gh:bangpound/bref-sam-template --output-dir project --name sam-bref-demo --architecture arm64
cd project/sam-bref-demo
sam build
sam deploy
```

Requires SAM CLI from Homebrew, `uv tool install aws-sam-cli`, or pip. The SAM CLI native installer has no Python interpreter and refuses to run the template's Python hooks (`hooks/*.py`), so `sam init` fails there. CI's e2e workflow uses `setup-sam` with `use-installer: false` for the same reason. Keep the README's Requirements section in sync with this.

## Repository Structure

- `cookiecutter.json` — Template variables: `project_name`, `project_slug`, `runtime`, `architectures`, `php_version`, `aws_region`. The `_bref_layers` and `_extensions` fields are populated/used at generation time.
- `{{ cookiecutter.project_slug }}/` — The generated project template. Jinja2 syntax is used throughout these files.
- `extensions/bref_layers.py` — Custom Jinja2 extension providing two template functions:
  - `bref_php_layer_name(archs, php_version, suffix=None)` — builds the Bref layer name (e.g., `arm-php-85`; the optional suffix is unused since Bref 3.0's single layer per PHP version)
  - `bref_layer_version(layers, layer_name, aws_region)` — looks up the layer version from the fetched layers data
- `hooks/pre_prompt.py` — Fetches `layers.json` from the Bref GitHub repo and populates `cookiecutter.json` with available AWS regions and layer ARN data. Also validates that Composer is installed.
- `hooks/post_gen_project.py` — Runs `composer create-project` in the generated project directory, then verifies `bref/bref`, `bref/symfony-bridge` and `symfony/framework-bundle` landed in `vendor/` (flex can fail to install them while `create-project` still exits 0).

## Generated Project Architecture

The generated Symfony project (`{{ cookiecutter.project_slug }}/`) contains:

- `template.yaml` — SAM template. `Globals.Function` sets `Runtime`, `APP_ENV=prod`, and the single `PhpLayer`. Resources:
  - `WebFunction` — HTTP handler (`public/index.php`), `BREF_RUNTIME: Bref\FpmRuntime\Main`, HttpApi `DefaultRoute` event, timeout 28s (under API Gateway's 29s limit)
  - `ConsoleFunction` — Symfony console runner (`bin/console`), `BREF_RUNTIME: Bref\ConsoleRuntime\Main`, timeout 120s
  - `WebLogGroup` / `ConsoleLogGroup` — explicit log groups for each function
- `Makefile` — SAM build targets. `build-ConsoleFunction` and `build-WebFunction` both call `protobuild`, which copies app files to `$ARTIFACTS_DIR`, runs `composer install --classmap-authoritative --no-dev`, then `$(MAKE) -C $(ARTIFACTS_DIR) artifact` to warm the Symfony cache for prod. Recipes must stay POSIX `sh` compatible (no `pushd`/bash-isms): `/bin/sh` is dash on Linux builders.
- `bin/remote-console` — Bash script that invokes `ConsoleFunction` remotely via `sam remote invoke`, passing CLI args as a JSON event and pretty-printing the output.
- `composer.json` — Uses `symfony/skeleton` with `flex-require` to install `bref/bref`, `bref/symfony-bridge`, and core Symfony components. Targets Symfony 8.2 (`extra.symfony.require`), which needs PHP >= 8.4.1, so `php_version` offers only 85 and 84. When bumping Symfony, pick a maintained minor: Composer blocks versions with security advisories, and an EOL minor will eventually fail to install.

## Key Design Points

- Both Lambda functions use `BuildMethod: makefile`, so `sam build` delegates to the `Makefile` targets rather than using a built-in runtime builder.
- Bref 3.0 ships one layer per PHP version; FPM vs console is selected per function by the `BREF_RUNTIME` env var, not by separate layers. The layer ARN is the `PhpLayer` SAM parameter, with its default computed at template generation time, so it can be overridden at deploy time.
- The `_bref_layers` field in `cookiecutter.json` is empty by default — `hooks/pre_prompt.py` fetches and injects the real data from the Bref repo before the template is rendered.
- `composer.json` is listed in `_copy_without_render` so Jinja2 does not process it.

## Running Tests

Always use `uv` to run tests — never use `python` or `pip` directly:

```bash
uv run python -m unittest discover -s tests -v
```

CI (`.github/workflows/test.yml`) runs the same suite on Python 3.11–3.13 for every push to `main` and every PR. `tests/test_cfn_lint.py` renders every architecture × PHP version and lints it with cfn-lint (the engine behind `sam validate --lint`). `.github/workflows/e2e.yml` runs `sam init --location` + `sam validate --lint` + `sam build` per PHP version on every push/PR and weekly, then `scripts/smoke_test_build.py` boots both functions in Bref's public `bref/php-XX:<major>` image (no AWS credentials) using the handler and `BREF_RUNTIME` from the built template; keep its PHP matrix in step with `php_version`.

Install dev dependencies:
```bash
uv sync --group dev
```

## Updating the Bref Version

The Bref tag is hardcoded in `hooks/pre_prompt.py`:
```python
populate_layer_choices("refs/tags/3.0.17")
```
Update this tag when upgrading to a new Bref release. On a major bump (e.g. 4.x), also change `bref/bref` in `{{ cookiecutter.project_slug }}/composer.json` (`^3.0` today); a test enforces that the two majors match. `.github/workflows/bref-release.yml` runs `scripts/check_bref_release.py` weekly and fails when a newer stable Bref release exists.


<!-- BEGIN BEADS INTEGRATION v:1 profile:minimal hash:1105d646 -->
## Beads Issue Tracker

This project uses **bd (beads)** for issue tracking. Run `bd prime` to see full workflow context and commands.

### Quick Reference

```bash
bd ready              # Find available work
bd show <id>          # View issue details
bd update <id> --claim  # Claim work
bd close <id>         # Complete work
```

### Rules

- Use `bd` for ALL task tracking — do NOT use TodoWrite, TaskCreate, or markdown TODO lists
- Run `bd prime` for detailed command reference and session close protocol
- Use `bd remember` for persistent knowledge — do NOT use MEMORY.md files

**Architecture in one line:** issues live in a local Dolt DB; sync uses `refs/dolt/data` on your git remote; `.beads/issues.jsonl` is a passive export. See https://github.com/gastownhall/beads/blob/main/docs/core-concepts/sync-concepts.md for details and anti-patterns.

## Agent Context Profiles

The managed Beads block is task-tracking guidance, not permission to override repository, user, or orchestrator instructions.

- **Conservative (default)**: Use `bd` for task tracking. Do not run git commits, git pushes, or Dolt remote sync unless explicitly asked. At handoff, report changed files, validation, and suggested next commands.
- **Minimal**: Keep tool instruction files as pointers to `bd prime`; use the same conservative git policy unless active instructions say otherwise.
- **Team-maintainer**: Only when the repository explicitly opts in, agents may close beads, run quality gates, commit, and push as part of session close. A current "do not commit" or "do not push" instruction still wins.

## Session Completion

This protocol applies when ending a Beads implementation workflow. It is subordinate to explicit user, repository, and orchestrator instructions.

1. **File issues for remaining work** - Create beads for anything that needs follow-up
2. **Run quality gates** (if code changed) - Tests, linters, builds
3. **Update issue status** - Close finished work, update in-progress items
4. **Handle git/sync by active profile**:
   ```bash
   # Conservative/minimal/default: report status and proposed commands; wait for approval.
   git status

   # Team-maintainer opt-in only, unless current instructions forbid it:
   git pull --rebase
   git push
   git status
   ```
5. **Hand off** - Summarize changes, validation, issue status, and any blocked sync/commit/push step

**Critical rules:**
- Explicit user or orchestrator instructions override this Beads block.
- Do not commit or push without clear authority from the active profile or the current user request.
- If a required sync or push is blocked, stop and report the exact command and error.
<!-- END BEADS INTEGRATION -->
