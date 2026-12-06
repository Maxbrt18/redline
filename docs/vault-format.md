# Vault format

The vault is a Git repository of Markdown notes, the coach's memory. Most of it is free:
the coach reads it as prose, and its own `CLAUDE.md` says where things are. This page
lists what the **engine** reads or writes, the contract a vault must keep. `redline
vault-check` checks it; `tests/fixtures/vault/` is a complete, fictional example.

Paths are relative to the vault root and declared once, in
`src/redline/model/vault_layout.py`.

## At the root

| File | Owner | Content |
|---|---|---|
| `redline.toml` | you | the instance: athlete, heart rates, time zone, injuries, capabilities, optional `[ledger]`, `[pace]`, `[transcription]` and `[vault]`. Documented field by field in `config/redline.example.toml`. Required: the service does not start without it |
| `rulebook.toml` | you, optional | the coaching rules in force and their thresholds. Replaces `src/redline/model/rulebook.default.toml` entirely, so it declares every required key, the planner's `cycle_*` thresholds included |
| `cycle_templates.toml` | you, optional | the method each kind of cycle follows. Replaces `src/redline/model/cycle_templates.default.toml` entirely; its `version` must be the engine's |
| `session_types.toml` | you, optional | the catalogue of session types the trames serve. Replaces `src/redline/model/session_types.default.toml` entirely; its `version` must be the engine's |
| `strength.toml` | you, optional | the strength program: exercises, routines, placement, the routine of each dose class. Replaces `src/redline/model/strength.default.toml` entirely; its `version` must be the engine's |
| `CLAUDE.md` | you | the coach's instructions, read at the start of every session. Template: `templates/vault/CLAUDE.md` |
| `AGENTS.md` | you, optional | the same for Codex, which loads it natively |

Changing `CLAUDE.md`, `AGENTS.md` or `redline.toml` starts a new agent session at the
next turn; changing a note does not.

## Written by the engine

These files show PostgreSQL facts. They are regenerated after each change and **never
edited**: a turn that edits one sees it restored.

| Path | Content |
|---|---|
| `ai/hot-cache.md` | the summary the coach reads first; between `<!-- …_START -->` and `<!-- …_END -->` markers, the engine's blocks |
| `athlete/journal/<yyyy>-w<nn>.md` | one note per ISO week; the engine writes the plan between `<!-- WEEK_PLAN_START -->` and `<!-- WEEK_PLAN_END -->`, the rest is the coach's review |
| `athlete/daily.csv` | the daily state: sleep, life load, desire |
| `athlete/instruments.csv` | the weekly instruments |
| `athlete/strength-log.csv` | what was done in each strength session |
| `coaching/current-plan.md` | the cycle version in force, week by week |

The engine creates a week's journal when that week gets a plan.

## Read by the engine

### The strength program: `strength.toml`

One TOML file at the vault root (`redline.model.program`). Why an exercise is there, and
its sources, is prose in `coaching/exercises.md`, one `## <slug>` section each, which no
code reads but the strength tables of `coaching/strength.md` link to; the notes of
`coaching/workouts/` are prose too. No session carries an RPE target: a session's RPE is
computed from its dose and calibrated on the athlete's declared RPE
(`redline.analysis.expected_rpe`).

```toml
version = 1

[placement]
gap_days = { strength = 2 }      # the fewest days to a session of each planned kind, either way
not_eve_of_demanding = true      # never the day before a demanding session
share_day_with = ["easy"]        # easy | demanding: what a strength session may follow on its day

[serve]                          # the routine of each dose class a cycle template names
full = "a"
reduced = "a"                    # the draft adds half_dose: one set fewer, the load kept
minimal = "activation"           # no plyometric nor eccentric exercise: refused otherwise

[habits]
plyometrics_per_week = 1         # the first sessions of a week that keep their plyometrics
reintroduce_after_days = 14      # without strength since: the first session comes back reduced

[[exercise]]
slug = "calf-drop"               # [a-z0-9-], cited by routines, reports and lineages
name = "Single-leg calf drop"
cue = "Five seconds down; up on both feet."
equipment = ["Step"]
target = "soleus"
how = ["Five seconds down, below the step.", "Up on both feet: only the way down counts."]
dose = { measure = "reps", sets = 3, reps = 8, side = "each", rest_s = 90 }
traits = ["eccentric"]           # plyometric | eccentric | isometric
since = "W32"                    # optional: the ISO week it entered the program
progression = { family = "strength-reps", reps = { minimum = 6, maximum = 12, step = 1 } }

[[routine]]
slug = "a"                       # the identifier the plan and the ledger cite
title = "Strength, session A"    # printed at the top of the card
rule = "Stop two reps before failure."
duration_min = 30
exercises = [
  "warmup-a",                    # an exercise with its own dose
  { exercise = "calf-drop", dose = { measure = "reps", sets = 2, reps = 8, side = "each", rest_s = 90 } },
]
variants.degraded = { when = "pain above 2/10", drop = ["calf-drop"], add = ["calf-iso"] }
```

A dose's `measure` is `reps`, `time`, `amrap` or `contacts`; `sets` and the count are a
number or a `[low, high]` range. How many sessions a week serves, and at which dose class,
is each phase's `strength` in `cycle_templates.toml`; the week's draft writes them and
places them by `[placement]`.

### Capabilities: `coaching/capabilities/*.md`

One analysis note per capability declared in `redline.toml`. The frontmatter carries
its identity only; its score and status live in PostgreSQL (`redline fact-write
capability`):

```yaml
---
type: capability
capability_number: 1     # 1 to 9
aliases: [endurance]
---
```

### Decisions and corrections

- `coaching/decisions.md`: prose, one decision per `## ` section. `redline
  decisions-index --find <term>` searches the sections; the predictions they carry live
  in PostgreSQL.
- `coaching/corrections.md`: the coach's errors corrected by the athlete, each a
  dated `## ` or `### ` heading (`## 2030-03-11 — …`) or a table row starting with the
  date. `redline fact-write correction --entry` names one by its title.
- `coaching/corrections-replay.json`, optional: how each correction is replayed, so a
  fixed error stays fixed. A list of objects:

  ```json
  [{"correction": "2030-03-11 — Volume quoted from memory", "replay": "scenario",
    "scenarios": ["volume-is-computed"]}]
  ```

  `replay` is `scenario` (with `scenarios`), `code` (with `carriers`, the files that
  enforce it), `off-bench` (with a `note`: nothing to replay) or `pending` (with a
  `note`: a scenario is still owed). A correction left without a mode for 14 days
  fails `vault-check`.

### Knowledge: `concepts/`, `episodes/`

The notes `redline knowledge-search` indexes: concepts (a synthesis, then what the
sources say) and episodes (a source, a session, an event). Their content is free.

## Checked by `vault-check`

- every frontmatter is valid YAML, and `aliases` a list;
- if `[vault] note_types` is declared in `redline.toml`, every note's `type` is one of
  them;
- every `[[link]]` resolves, and note names are unique;
- the generated views are up to date, and no fact is duplicated in a note;
- with `[[vault.budget]]`, the files paid at each turn stay within their word budget;
- with PostgreSQL: the plans, the observations, the threads, the deadlines, the
  predictions and the capabilities are consistent with their notes.
