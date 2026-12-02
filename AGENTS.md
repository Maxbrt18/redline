# AGENTS.md — working on the Redline engine

This file is for people and coding agents changing the engine. The coach's own
instructions are not here: they live in each instance's vault (template:
`templates/vault/CLAUDE.md`).

## Layout

| Path | What it holds |
|---|---|
| `src/redline/model/` | pure rules and typed data: workout kinds, activities, the weekly plan, the rulebook, errors |
| `src/redline/storage/` | PostgreSQL: `schema.py`, one repository module per aggregate, projections |
| `src/redline/analysis/` | computations over the ledger (load, signals, descent, cycles) |
| `src/redline/integrations/` | Strava and weather clients, speech-to-text providers (`speech/`) |
| `src/redline/service/` | the Messenger service, agent runners, the notebook API the iOS app calls |
| `src/redline/coach/fr/` | every athlete-facing text: prompts, messages, labels, scales |
| `src/redline/cards/` | PNG cards and charts |
| `src/redline/cli/` | one thin module per command (`redline week-plan` → `redline.cli.week_plan`) |
| `src/redline/evaluation/` | offline coaching and conversation benches |
| `migrations/` | Alembic revisions, frozen once merged |
| `config/` | the example configuration files an operator copies and fills |
| `deploy/` | how to run it on a host: `agent-cli/` (the launcher and its allowlist), `systemd/`, `caddy/`, `postgres/` |
| `tests/` | the suite, with a fictional vault in `tests/fixtures/vault/` |
| `ios/` | the native iPhone app: `RedlineKit/` (Swift package: API client, models, logic) and the SwiftUI app (`Redline/`); see `ios/README.md` |

The engine and the vault are two roots (`redline.model.paths`): code, templates and
fixtures come from `ENGINE_ROOT`; every note an instance reads or writes comes from
`vault_root()` (`VAULT_PATH`, required, never the engine checkout).

## No personal data

The engine is public. No real athlete name, injury, race, place, date of a coaching
history, Strava data or key. Tests use the fictional athlete of `tests/fixtures/vault/`.
Instance values come from `redline.toml`, coaching thresholds from `rulebook.toml`;
neither appears as a literal in the engine. The iOS app's team, bundle prefix and server
host live in `ios/Config/Local.xcconfig`, which Git ignores.

## Language

- Everything developer-facing is English: identifiers, file names, comments, docstrings,
  test names and failure messages, logs, exceptions, argparse `help=`, operator output,
  developer documentation.
- The coach speaks French. What the coach or the athlete reads lives under
  `src/redline/coach/fr/`, and the code calls it by name (`wording.DONE.format(...)`).
  So do the rule texts of `rulebook.default.toml` and the vault templates in `templates/`.
- The iOS app (`ios/`) is the athlete's interface: its words stay inline, in French, next
  to the code that shows them. The app's development region is `fr`, so its inline words
  are already the source of an Xcode string catalogue.
- `tests/test_language.py` (string literals and test failure messages) and
  `tests/test_conventions.py` (comments and docstrings) enforce these rules.

## Comments

A comment states an invariant, a constraint or a non-obvious technical reason, in the
present tense. No dates, no incident stories, no coaching decisions, no emoji: history
belongs in commit messages. `tests/test_conventions.py` enforces it on `src/`,
`deploy/`, `migrations/`, `tests/`, `.github/`, `ios/` and `pyproject.toml`.

## One owner per concept

- Vocabularies (workout kinds, sports, daily states) are declared once in
  `src/redline/model/` and imported, never redeclared.
- Field, column and key lists are derived from the model or the table, not written by
  hand.
- Persisted identifiers are English slugs; French labels are looked up in `coach/fr/`.

## Declare, don't infer

No regex over natural-language prose to make a decision: add a typed field instead. A
regex may validate a format (IDs, dates, slugs).

## Models and data

Parse once at the boundary (Strava, LLM output, config, frontmatter) into frozen
dataclasses and pass typed objects inward. Derived values (pace, zones, weekly load) are
computed, never stored.

What the iOS app reads is declared in `src/redline/model/notebook_views.py`.
`tests/test_notebook_contract.py` holds the real routes and the payloads of
`tests/notebook_payloads.py` to it: change a key there and in its builder together, then run
`python tests/ios_contract.py`, which rewrites the app's Swift models and fixtures from the
same declarations (`tests/test_ios_contract.py` fails while they are stale).

## Failures

Raise the categories of `redline.model.errors` (`InputError`, `ConfigError`,
`ExternalError`, `StorageError`); programming errors stay built-ins. A CLI exits through
`redline.model.entrypoint.run`, never `sys.exit` elsewhere.

## Database

The schema changes only through a new Alembic revision; a merged revision is never
edited and never imports `redline.storage.schema`. `alembic check` must stay clean.
A data migration is rehearsed on a disposable copy before it reaches production.

## The coach's tools

The agent runs commands only through `deploy/agent-cli/redline-agent-cli`, and only those listed
in `deploy/agent-cli/agent-cli-tools.txt` (deny by default). Adding a command means a module in
`src/redline/cli/`, a line in the allowlist and a test.

## Checks

The same commands run locally and in CI:

```bash
ruff check . && mypy && vulture && pytest -q
shellcheck .githooks/pre-commit templates/vault/.githooks/pre-commit \
           deploy/agent-cli/redline-agent-cli deploy/release deploy/postgres/*.sh ios/scripts/install-on-device
```

On a Mac with Xcode, for a change under `ios/`:

```bash
(cd ios/RedlineKit && swift test)
xcodebuild -project ios/Redline.xcodeproj -scheme Redline \
    -destination 'generic/platform=iOS Simulator' CODE_SIGNING_ALLOWED=NO build
xcodebuild -project ios/Redline.xcodeproj -scheme Redline -configuration Release \
    -destination 'generic/platform=iOS Simulator' CODE_SIGNING_ALLOWED=NO build
```

PostgreSQL tests need `TEST_DATABASE_URL`; the card tests need `playwright install
chromium`. Run `git config core.hooksPath .githooks` once to enable the pre-commit hook.

## Changes

A pull request is complete: merged alone, it works, its tests are green and nothing it
starts waits for another one. Do not split a change into several pull requests for the
sake of it; the small steps are its commits, one task each, so the review reads them in
order. No behaviour change hidden in a refactor commit. Commit messages say why, in full
sentences.
