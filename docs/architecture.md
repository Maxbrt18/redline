# Architecture: the harness around the model

Redline is a harness: a deterministic service around a language model. The model reads,
reasons, writes prose and proposes changes. The code authenticates, schedules, stores,
validates and delivers. A reply that the model got wrong can be corrected; a fact that
the code lost or invented cannot. So the line between the two is drawn on purpose:

| The model decides | The code decides |
|---|---|
| what to say, in what tone | who may talk to the coach, and when it may speak first |
| what to read before answering | what it is given to read, and how much (the reading level) |
| which facts to record, which plan to propose | whether those facts and that plan are valid, and applied together |
| | what is sent: the reply, the canonical plan, the follow-ups |

Coaching policy itself (the method, the tone, the rules) does not live in the engine.
It lives in the vault: its `CLAUDE.md`, its notes, and its `rulebook.toml`, the rules
in force and their thresholds. The engine applies the rulebook; it does not write it.

## The pieces

```mermaid
flowchart LR
    Meta[Messenger] --> Web[web.py]
    Strava[Strava] --> Web
    App[iOS app] --> Web
    Web --> Inbox[(inbound_messages)]
    Inbox --> Bot[TurnWorker, the one worker]
    Scheduler[ProactiveScheduler] --> Jobs[(proactive_jobs)]
    Plans[(weekly_plans)] --> Cycles[(session_cycles)]
    Cycles --> Scheduler
    Jobs --> Bot
    Strava --> Activity[ActivityPipeline]
    Activity --> DB
    Scheduler --> Closed[closed initiatives]
    Closed --> Delivery[DeliveryService]
    Bot --> Turn[TurnExecutor]
    Turn --> Agent[AgentRunner]
    Agent --> CLI[redline commands]
    CLI --> DB[(PostgreSQL)]
    Turn --> Vault[VaultRepo]
    Vault --> Views[Markdown and CSV views, Git]
    Bot --> Delivery
    Delivery --> Journal[(outbound_deliveries)]
    Delivery --> Messenger[MessengerClient]
```

Webhooks answer quickly and store what they receive. A single worker then serializes
messages, commands and initiatives, so two turns never share an agent session, a
working tree or a delivery. The same web app serves the API of the athlete's iOS app:
the notebook and the guided strength session.

Around this core, `src/redline/analysis/` computes over the ledger (load, signals,
descent, cycles, progression, reviews), `src/redline/integrations/` talks to Strava,
the weather, IGN altimetry and the speech-to-text provider of voice notes.
The layout table of [`AGENTS.md`](../AGENTS.md) lists every package.

## One owner per fact

Each fact has one owner, and nothing copies it:

- **PostgreSQL owns what happened and what is planned**: sessions and pain readings
  (an append-only ledger), the daily state, the weekly plan (append-only revisions),
  capabilities, threads, deadlines, predictions, deliveries, the agent's sessions.
- **The vault owns the reasons**: the athlete's profile, the goals, the decisions and
  their predictions in prose, the corrections, the method, the knowledge base. It is a
  Git repository of Markdown notes, readable in Obsidian.
- **Derived state is computed, never stored**: today's form, the pain trend, the
  week's load. A summary the coach rereads first (`ai/hot-cache.md`) is regenerated,
  not maintained.

The Markdown and CSV files that show PostgreSQL facts in the vault are projections:
regenerated after each change, never edited. A turn that edits one sees it restored.

### Storage

PostgreSQL is mandatory: the service refuses to start without `DATABASE_URL`, and there
is no fallback to files. CI and the deployment run PostgreSQL 17; the service does not
check the version. Its schema, `redline`, follows a few rules:

- tables in the plural, `snake_case`; a UUID `id`; natural keys `*_key`, foreign keys
  `*_id`, civil dates `*_on`, UTC instants `*_at`;
- one column per sports metric, each with an explicit state: `pending`, `known`,
  `unavailable` or `not_applicable`. A `known` value is bounded and immutable (trigger);
- `JSONB` only for validated envelopes whose fields are never queried across rows:
  the commands of a turn, the audit, the Strava distillate, a session's nested
  prescription;
- the closed vocabularies (sleep, life load, statuses…) are English slugs declared once
  in `src/redline/model/vocabulary.py`, which the CHECK constraints are built from;
- plans are append-only, with contiguous revisions; every change to a future session
  names the fields it touches and the typed evidence and rule behind it;
- an idempotency key reused with different content is an error, never a silent success.

A CHECK judges one row; an invariant that compares the old row to the new one is a
trigger. `TRIGGERS` in `schema.py` names them all: the history of measures and pain
readings, contiguous and immutable plan revisions, and immutable audit events, proactive
messages and strength links. A test compares that list to `pg_trigger` both ways.

Three roles split the rights: `redline_owner` (no login) owns the schema,
`redline_migrator` takes that role for Alembic, `redline_app` reads and writes the
business tables and nothing else. The audit log is append-only.
`deploy/postgres/init-roles.sh` creates them. The schema is in
`src/redline/storage/schema.py`, its history in `migrations/`.

## A turn

An agent turn is the work of one model, wrapped in a transaction:

1. `web.py` checks the Meta signature and the allowed sender, and stores the message
   (`inbound_messages`, `pending`).
2. `TurnWorker` groups messages sent close together and **triages** them: an empty
   message or an exact greeting or thanks locally (`service/triage_rules.py`), anything
   else by a small model that answers a JSON schema (`TRIAGE_SCHEMA` in
   `service/agent.py`). The result is a reading level, N0 to N3, plus whether the
   message is emotional, whether the plan must be reread before answering
   (`plan_change`), which part of the plan the athlete asks for (`plan_scope`: today,
   next, remaining, full) and an optional holding sentence, delivered while the turn
   runs. A failed or late triage counts as N1.
3. The service injects what that level needs: today's date, a bounded packet of
   PostgreSQL facts, the active plan when the turn may prescribe, the rulebook, the open
   questions.
4. `TurnExecutor` gives the turn a `turn_id` and runs the agent. Every command the agent
   runs carries `REDLINE_TURN_ID`: its writes are **staged** in `turn_commands`, not
   applied. Each staged command is replayed with the ones before it inside a savepoint
   that is rolled back: an inconsistent command is refused at once, and the coach sees
   the error while the turn is still running.
5. After the call, a projection or capability note edited during the turn is restored
   file by file, without losing the other notes or the commands; so is code (Python, a
   script, the vault's Git hooks or CI), which a turn never writes, and so are
   `rulebook.toml` and `redline.toml`, which only the operator changes. Then all the staged
   commands are applied in **one PostgreSQL transaction**, which repeats the check. A
   transient failure (connection, lock) is retried three times, after 1, 3 and 8
   seconds; a business refusal never is. An invalid command cancels the batch.
6. The vault notes are committed locally, without network. Then the weeks the reply
   depends on, and every week the turn revised, are reread and validated.
7. `TurnWorker` decides whether the canonical plan goes with the prose.
8. `DeliveryService` stores the full envelope (its texts) in
   `outbound_deliveries`, then sends it. A retry resends this envelope, never a new turn.
9. The message moves to `done`. A crash before this point makes it recoverable at the
   next start.
10. After delivery only, the worker regenerates the views, commits and pushes the vault.

An agent error or a refused persistence drops the staged commands and restores the
working tree. Facts already committed are never presented as rolled back because a
projection or a push failed afterwards. If persistence is refused, the prose is still
sent, with a line naming what was not recorded, and no plan goes with it.

A turn may still take more than one model call. If the first attempt fails before any
useful work, the staged commands and the working tree are reset, a continued session is
cleared, and the route's fallback runs ([routing](#routing)). A reply that comes back
empty from a continued session gets one follow-up call in the same session.

`redline week-plan preview` runs the same transaction inside a savepoint that it rolls
back: the coach can explore a change without preparing it.

An attachment (photo, PDF) has its own boundary: the worker downloads a bounded file
into a private temporary folder, runs a **read-only** turn, then deletes the file. The
coach can only name candidate facts; a later message must confirm them.

## The reading ladder

The triage level decides how much the coach reads before answering, and which model
profile answers:

| Level | The athlete asks | The coach reads, in addition |
|---|---|---|
| N0 | social, logistics | nothing |
| N1 | routine: today's session, a debrief, the week | the context packet, the week's plan |
| N2 | a judgment that commits: an increase, a pain to settle, a moved session | the owner note of the subject, the protocols |
| N3 | out of the ordinary: a mechanism, a contradiction, "are you sure?" | the sources, the episode notes, the web |

The level sets what is read, not the length of the answer: a checked correction at N3
can fit in one sentence. The vault's `CLAUDE.md` holds the full ladder; the engine's
template is `templates/vault/CLAUDE.md`.

## Routing

`src/redline/service/routing.py` maps each route to a model, an effort, a timeout and a
session mode, for either provider:

| Route | Codex | Claude | Session |
|---|---|---|---|
| triage | GPT-6 Luna, low | Haiku 5.5, low | isolated, read-only, no fallback |
| N0 | Luna, medium | Sonnet, low | continued |
| N1 | Luna, high | Sonnet, low | continued |
| N2 | GPT-6 Sol, medium | Sonnet, high | continued |
| N3 | Sol, high | Opus, medium | continued |
| `/deep` | Sol, high | Opus, high | forked |
| heavy initiative | Sol, high | Opus, high | isolated |

Each route except triage has one fallback, used only for a failure before any useful
work (a quota, an unavailable model). Once a turn has started, a failure, `/cancel` or
the watchdog is final: no other model redoes the work. N0 to N2 share Sonnet on the
Claude side, so the continued session keeps its cache. The operator overrides any row
in a file named by `REDLINE_ROUTING` ([configuration](configuration.md)).

A session lasts `SESSION_TTL_HOURS` and stays tied to its provider and to the
fingerprint of its instructions (the style prompt, the vault's `CLAUDE.md`,
`AGENTS.md` and `redline.toml`). A change to any of them starts a new session at the
next turn; a commit of notes does not.

Each turn records what produced it in `agent_turns`: the provider, the route, the model,
the effort, the digests of the instructions and of the rulebook, and the engine tree.

## What the agent may do

The agent works in the vault and runs only the commands listed in
`deploy/agent-cli/agent-cli-tools.txt`, through `redline-agent-cli`. The launcher refuses
a command outside the list, a call without a valid `REDLINE_TURN_ID`, an engine that
differs from its deployed commit, and an engine or venv the service account could
write. Claude Code runs with `--restricted --strict-mcp-config`: no settings file, hook
or MCP server written by a turn is ever loaded. Codex runs in its workspace sandbox,
writing only to the vault and `REDLINE_STATE_DIR`. [`SECURITY.md`](../SECURITY.md) lists
what this guarantees and what it does not.

## The cycle and its weeks

Every week is written within a **cycle version**, generated by the engine, never by the
model. The model chooses among what the engine generates; it never writes a week from
memory.

- **Trame.** `src/redline/model/plan_generator.py` writes a whole cycle from frozen inputs
  (`analysis/cycle_inputs.py`): the same inputs, templates and catalogue always give the
  same trame. It lays out each week: phase, deload, volume, long run, quality sessions,
  and key sessions served from the session-type catalogue at their intent's level.
- **Method.** The method is declared, not coded: `cycle_templates.default.toml` (phases,
  slots, deloads, taper, paces by domain) and `session_types.default.toml` (the session
  types and their size by level). An instance replaces either whole with its own
  `cycle_templates.toml` or `session_types.toml`; both are versioned.
- **Versions.** A trame is kept as a cycle version (`cycle_versions`, `cycle_weeks`,
  `cycle_key_sessions`), written once, changed only by its state. One version is in
  force. The planner's pass (`service/postgres_state.py`) keeps one in force: it takes
  over an instance without one, applies the transition due (general preparation,
  recovery, rebuild, the next block), and writes anew a version older than the engine
  holds (`OLDEST_GENERATION`), and a recovery or a rebuild an older engine wrote, from
  its own first week and frozen inputs so each week keeps its place, however many weeks
  it now holds (`cycle_choice.stale`); one the running engine would already have closed
  gives way to the general preparation (`cycle_choice.ended`). A recovery lies between
  two anchors of `[[recovery]]` by the race's effort distance (its km, plus its climb),
  has easy runs only, none past its anchor's minutes, and ends early on the last day of a
  week when every signal is clean (`cycle_transitions`, cause `recovered`). A preparation
  is proposed by the coach
  (`redline cycle propose`) among the engine's candidates and taken by the athlete.
- **Hypotheses.** A preparation's version holds while its hypotheses do
  (`model/hypotheses.py`): volume and long run held, lineage levels, first times, time
  and runs a week, race, goal, calibration, engine generation. A fallen hypothesis asks
  the coach for a plan review.
- **Draft.** `analysis/weekly_draft.py` writes each week's draft from its version: key
  sessions, long run, easy runs to the week's volume, the strength its trame gives it
  (sessions, dose class, traits dropped; served with the routines of `[serve]` in the
  strength program), every session placed on the athlete's days. The coach's first revision of a week amends the draft, each
  difference with its evidence. A week that starts without a revision gets the draft
  itself, decided `by: engine`.
- **Gate.** Every revision is held to the version that holds its week
  (`model/cycle_gate.py`): volume, long run, quality sessions and key sessions at most at
  their level. A week no version holds is refused unless it is closed.

## The plan

The weekly plan belongs to PostgreSQL. `redline week-plan` shows, checks and revises
it:

| `check` and `show` exit code | Meaning |
|---|---|
| 0 | prescribable |
| 1 | absent or invalid: nothing is prescribed |
| 2 | valid, but a dated check waits for an answer: the coach asks it |
| 3 | stale (an effort happened outside the plan): the coach answers but revises before prescribing |

The plan carries the intention (`planned` or `cancelled`); what was done comes from
`session_cycles`, which give each session a stable identity across revisions and match
it to Strava. The plan sent to the athlete is rendered from the stored revision, never
from the model's prose, and only when what remains to do has changed or the athlete asks.

`rulebook.toml`, at the vault root, holds the rules in force (one line each) and their
thresholds; without it, the engine applies `src/redline/model/rulebook.default.toml`. A
vault's rulebook replaces the default entirely, never partly. The service refuses to
start on an invalid rulebook and rereads it when it changes. An increase of a target or
a cap needs a prediction already challenged (`direction=increase`), consumed by one
revision: the refusal is transactional, not an instruction the model may forget.

How a dose moves from one exposure to the next is declared too
(`src/redline/model/progression.py`). The engine's families (the ladder of dose
variables, the criteria an exposure must meet, the ordered rule, the vetoes) live in
`src/redline/model/progression.default.toml`; the instance's lineages (each exercise
followed, its family, bounds, steps and group) live in the `[progression]` table of the
vault's `rulebook.toml`. `redline progression` shows what the engine proposes for
strength, with the clause and the facts behind each move. It is read-only: it writes no
dose.

## Initiatives and delivery

The scheduler turns facts into jobs with a stable key: the Strava debrief, the morning
message (which carries the day's sentinel signals), the weekly and monthly reviews, a check-in after a silence, missing ledger
cells, the waking trace, a missed session, a premortem, a decision challenge, a race
countdown, gear wear, the day's strength session, a correction. `ProactiveKind` in
`src/redline/model/vocabulary.py` holds the full list, and `service/proactive_kinds.py`
declares per kind how long a job stays relevant, whether it takes the heavy route, whether
it starts from a blank session rather than a copy of the conversation, and whether it must
speak.

Each job has a priority flag and an expiry. There is no daily cap, but an initiative goes
out only from `PROACTIVE_ACTIVE_START` until midnight (one ready later is held until the
next opening), and, unless its job is a priority, at least `PROACTIVE_MIN_GAP_HOURS`
after the previous one.

- Jobs that need no judgment (a check-in after a silence, missing ledger cells, a missed
  session, a gut review, gear wear, the waking trace, an operator message) are rendered
  by code, without the model: `CLOSED_KINDS` in `service/proactive_messages.py`.
- The others are turns that answer `{send, text}`: `send=false` is a deliberate silence.
- A job is acknowledged only after an effective delivery. A failed job gets at most
  three attempts, spaced out; it is marked `failed` with its cause after the third, or as
  soon as the next attempt would come after the time its kind stays relevant. A job
  still pending at its expiry is marked `failed` too. The weekly review of a week
  without a valid plan also opens a repair job, which must leave a valid revision.
- Before preparing and before sending, an initiative checks that no message is waiting
  and no reactive turn is running; a resumed conversation holds the prepared envelope
  without a new turn.

The Strava webhook wakes the scheduler, which captures the activity and its laps at once
(`strava_activity_intakes`); the descent and the heat index are enrichments that may
fail without losing the capture. The debrief goes out at the first sign the athlete is
done (the activity renamed, the ratings given in the notebook, a message), otherwise
after `STRAVA_DEBRIEF_DELAY`.

Messenger has no idempotency key, so delivery chooses at most once: an envelope found
`sending` after a crash is not replayed blindly, and the ambiguity is logged. A
partial delivery is not replayed either.

## Conversation memory

The latest exchanges, the open questions and their reviews live in
`conversation_messages` and `conversation_questions`, injected at each turn. A question
exists only if the coach declared it (`redline fact-write ask`) and its exact text was
delivered; prose alone opens none. A reply quoted in Messenger is injected as targeted
context. `redline fact-read conversation --query` searches past exchanges.

## The notebook

The notebook is the iOS app (`ios/`): it shows today's steps, the coming days, the week
and its sessions, the pain over time and the race countdown, and collects in one tap
what the ledger still lacks: ratings, the waking trace, sleep and life load. It computes
everything at read time from the plan and the ledger, and stores no figure of its own.
It also carries the reorganization of the week, the coach's proposals to take or
dismiss, habits, the answers to open questions, the race plan, the weather and the
archive of reviews and strength sessions. What it reads is declared in `src/redline/model/notebook_views.py`.
Access is a device token, kept in the app's keychain and sent as a bearer token, bought
with a one-time link that `/carnet` sends over Messenger and the athlete pastes into the
app; it is revocable from the app or with `/carnet-revoquer`. The server serves no page:
the app's routes are under `/notebook-api/`, without HTTP cache or CORS.

## The strength session

The strength program is one typed file, `strength.toml` at the vault root, which
replaces the engine's `strength.default.toml` (`model/program.py`): exercises with their
dose, traits and lineage, routines, where a session may go (`[placement]`, read by the
gate and the reorganisation through `Placement.breaches`), the routine of each dose class
(`[serve]`) and how a week spreads them (`[habits]`). How many sessions a week serves,
and at which dose, is a phase's `strength` in the cycle templates, frozen in the trame.
A strength session in the plan is validated against the program when the revision is
written: an unknown exercise blocks the revision, not the morning. Its announcement (`/renfo`, or the morning's `strength_card` job) is a text
written from the typed plan, without the model, and files the resolved session in the
notebook. The iOS app opens it from Today and guides the session
set by set, offline if need be: the link is an opaque token of 192 bits, of which
PostgreSQL keeps only the hash, valid seven days and revocable. The report it sends
back is written in one transaction (claim, daily quota, session, message to the coach)
and completes the planned session when one session and one report share the date and
the routine.

## Projections and Git

Each fact change marks `projection_states` dirty. The projector regenerates every view
under a PostgreSQL lock and acknowledges the state only when all generators succeed. A
turn makes only a local commit; regeneration, the commit of projections and the push
happen after delivery, or during maintenance every ten minutes. A push that fails leaves
a valid local commit and is retried.

## Where to change what

| To change | Edit |
|---|---|
| the coaching method, a rule, the tone | the vault (`CLAUDE.md`, its notes, `rulebook.toml`) |
| a text the service injects | `src/redline/coach/fr/prompts/`; when it is injected: `service/prompts.py` |
| whether a reply goes out, and with what | `service/worker.py` |
| the shape of the plan | `model/weekly_plan.py`; its Messenger rendering: `service/plans.py` |
| how a dose progresses | the families: `model/progression.default.toml`; the lineages: `[progression]` in the vault's `rulebook.toml` |
| how a fact is stored | its aggregate in `storage/repository/` |
| when an initiative runs | `service/proactive.py` |
| a model or an effort | the operator's `REDLINE_ROUTING` file |

## The evaluation bench

`redline evaluate-coaching` and `redline evaluate-conversation` judge the coach's
wording on fixed scenarios (`src/redline/evaluation/coaching-scenarios.json` and
`conversation-scenarios.json`), with real model calls,
outside CI. Their verdict never holds back a Messenger reply: delivery depends only on
the deterministic checks above.
