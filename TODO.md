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
