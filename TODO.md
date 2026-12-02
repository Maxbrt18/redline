# TODO

Ideas for the engine, waiting to be picked up. Add a line as soon as an idea comes; sort it
later. When an item starts, it leaves this file for its branch; when it is dropped, delete
it (the reason goes in the commit message).

The engine is public: no athlete name, race, place, date, injury or Strava data here. An
item about one instance (a goal time, a race to declare) belongs in that instance's vault.

## Ideas

- Warn when a trail goal is declared without `firsts`: the generator then places no
  reconnaissance before the race.
- Make the coach write more naturally in Messenger: its messages read stiff and odd today.
  Review the prompts and wording under `src/redline/coach/fr/` for tone.
- Let the coach propose one more run a week (G7 of the session-types design) when the gate,
  pain and mornings have stayed green for several weeks. A proposal only: the runs a week
  stay the athlete's declaration.
- Give long run formats to the 10 km specific block and to the trail templates: their long
  run stays easy since `[[long_run_format]]` covers only the general and development phases.
- Let races of priority B and C shape the plan: today only the A goal's preparation does,
  and a B race inside it gets neither a lighter week before it nor a recovery after it.
- Hold the week's volume when the gate is red (rule po): the draft writes the trame's
  volume whatever the gate says; only a lineage's level rise is vetoed. Changing what po
  means is a coaching decision first.
- Plan the strength sessions from the cycle: the draft copies the week before's, and a
  first week has none.
- Move the draft's literals to the templates' `[week]` table: the warm-up and cool-down
  around a key session (4 km), the shortest easy run (4 km), the easy runs of a week whose
  week before says nothing (2).
- Rename `session_cycles` (a session's life, planned to done): "cycle" now also names a
  training cycle, and the prompts' "le réalisé appartient au cycle" reads both ways.
- Stop asking a migration for each new quality intent: `KEY_WORKOUTS` maps an intent to a
  session kind held by a CHECK constraint (`mixed` took 0028, `vo2` 0030).
- Lift the cycle orchestration out of `service/postgres_state.py` (`_materialize_cycle`,
  `_regenerate`, `_ask_replan`, `_materialize_week`) into a module of its own.
- Use this skill to check the app UI: `https://github.com/dickwu/apple-design-skill`
