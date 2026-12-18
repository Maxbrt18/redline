"""What the coach reads of a cycle's trame (`redline cycle`) and of the version in force."""

from __future__ import annotations

from .debrief import number

__all__ = ["number"]

KINDS = {"preparation": "Préparation", "general": "Préparation générale",
         "recovery": "Récupération", "rebuild": "Reprise"}
LEVELS = {"progress": "progresser", "maintain": "maintenir", "light": "détente"}
PHASES = {"recovery": "récupération", "development": "développement",
          "specific": "spécifique", "taper": "affûtage", "general": "générale",
          "rebuild": "reprise"}
SECOND = {"development": "dès le développement", "specific": "au spécifique"}

HEADER = ("{kind} « {template} » à partir de la semaine {origin} : départ {start} km/sem, "
          "plus haut volume tenu {held} km/sem.")
HEADER_RETURN = ("  Niveau d'avant la course : {level} km/sem ; le développement y remonte "
                 "chaque semaine, à la rampe.")
HEADER_GOAL = "  Objectif : course du {on:%d/%m/%Y}, {distance} km."
HEADER_CALIBRATION = "  Allures rendues depuis la calibration du {on:%d/%m/%Y}."
NO_CALIBRATION = "  Aucune calibration : les allures attendent un test."
HEADER_GOAL_ESTIMATED = ("  Pas de temps visé : l'allure objectif est l'allure {distance} km "
                         "estimée de la calibration.")
HEADER_TIME = "  Temps disponible : {minutes} min/sem à {pace}/km en footing."
CANDIDATE = ("Candidat « {candidate} » : spécifique {specific} sem., décharge toutes les "
             "{every} sem., deuxième qualité {second}.")
NO_RISK = "  Aucun risque."
RISKS = "  Risques : {risks}."
RISK_TEXT = {
    "window_short": "fenêtre de {value:g} sem. pour {reference:g} au minimum",
    "specific_short": "spécifique de {value:g} sem. pour {reference:g} demandées",
    "time_bound": "le temps disponible plafonne le pic à {value:g} km (la rampe "
                  "permettait {reference:g})",
    "first_unplaced": "{workout} : aucune semaine de construction ne peut porter cette "
                      "première fois avant l'affûtage",
    "below_domain": "plus haut volume tenu {value:g} km, sous le domaine du gabarit "
                    "({reference:g} km)",
    "ramp_bound": "la rampe plafonne le pic à {value:g} km (le gabarit permettait "
                  "{reference:g}) : une générale « progresser » avant la fenêtre ferait partir "
                  "plus haut",
    "no_session_type": "aucun type de séance du catalogue ne sert {intent} ({phase})",
    "few_runs": "{value:g} sorties par semaine, sous le domaine de la méthode "
                "({reference:g} au moins)",
    "runs_above_days": "{value:g} sorties déclarées pour {reference:g} jours ouverts : la "
                       "semaine suit les jours",
}
WEEK = "  {week} {phase}{deload} : {volume:g} km, {runs}{segment}{keys}"
WEEK_LONG_RUN = "SL {long_run}"
DELOAD = " (décharge)"
RACE_WEEK = "course"
LONG_RUN = "{km:g} km"
RECOVERY_RUNS = "footings de {km:g} km au plus"
RECOVERY_RUNS_FREE = "footings seulement"
SEGMENT = " dont {km:g} km {intensity}"
KEYS = " ; {keys}"
KEY = "[{position}] {role}{workout} {dose} {intensity}"
FLAGSHIP = "★ "
#: A key session served from a session type, at its intent's level, and its role.
TYPED = "{workout} {type} niveau {level}{slot}"
SLOT_ROLES = {"hard": " (dure)", "moderate": " (seuil)", "reminder": " (rappel, sur un footing)"}
TEST = "[0] test {protocol} à fond (calibration)"
FIRST = "[{position}] 1re fois : {label}, sur la SL"
DOSE = "{reps} × {duration}, récup {recovery}"
BLOCKS = "{blocks} ;"
BLOCKS_JOINED = " · "
PACE = "à {fast}–{slow}/km"
RPE = "RPE {low}–{high}"
RPE_ONE = "RPE {value}"
#: A pace with the effort the session type aims at next to it.
PACE_AND_RPE = "{pace}, {rpe}"
HEART_RATE = "FC {low}–{high}"
UNCALIBRATED = "(allure à calibrer)"
NO_DURATION = "?"
UNKNOWN_DISTANCE = ("aucune course courue ou abandonnée dont lire la distance : la "
                    "récupération suit une course")
VERSION = ("Cycle en cours : {kind}{level}, version {version} ({cause}), de {start} à "
           "{end}. La semaine se prépare dans son cadre.")
VERSION_LEVEL = " « {level} »"
CAUSES = {"create": "créée pour l'objectif", "replan": "replanifiée",
          "transition": "après le cycle précédent", "level_change": "nouveau niveau",
          "block_end": "bloc suivant", "migration": "reprise de l'existant",
          "extension": "prolongée", "recovered": "récupération écourtée"}
NO_WEEK = "  Aucune semaine {week} dans ce cycle."
NO_CYCLE = "Aucun cycle en cours : le planificateur en met un en place à son prochain passage."
NO_START = ("Aucun cycle en cours, et aucun volume couru d'où le faire partir : déclare le "
            "départ de l'athlète (`redline cycle start --km <km> --long-km <km> --decision "
            "...`), d'après ce que tu sais de lui : premier footing de sa vie ou historique "
            "que le registre n'a pas. Le planificateur écrit le cycle à son passage suivant.")
WINDOW_OPEN = ("La fenêtre de préparation de « {race} » ({on:%d/%m/%Y}) {opens} : "
               "une revue du plan propose un candidat (`redline cycle candidates`), "
               "l'athlète le prend.")
#: When the window opens, against the current week.
WINDOW_OPENS = "s'ouvre en {week}"
WINDOW_OPENED = "est ouverte depuis {week}"
UNNAMED_RACE = "l'objectif"
START_DECLARED = ("Départ déclaré : {km:g} km par semaine, sortie longue de {long_km:g} km. "
                  "Le planificateur écrit le cycle à son passage suivant.")
DEFERRED = ("Candidat « {candidate} » retenu : la revue du plan revient le dimanche qui précède "
            "le lundi {monday:%d/%m}, sa première semaine, pour le proposer.")
PROPOSED = ("Candidat « {candidate} » proposé pour « {race} », ouvert jusqu'au {on:%d/%m} : "
            "l'athlète le prend d'un tap, le service lui envoie le résumé.")
LEVELED = "Préparation générale « {level} » à partir de {week}, annoncée à l'athlète."
STAGED = "{done} (appliqué à la fin du tour)"
CANDIDATES_UNAVAILABLE = ("[CANDIDATS indisponibles : calcul en échec, voir les journaux. "
                          "Relance toi-même `redline cycle candidates`.]")
PROPOSAL_OPEN = ("Proposition « {candidate} » envoyée, en attente de l'athlète jusqu'au "
                 "{until:%d/%m/%Y}.")
HYPOTHESES_HOLD = ("  Hypothèses de la préparation : toutes tiennent, le reste de la trame "
                   "est atteignable.")
HYPOTHESES_FALLEN = "  Hypothèses tombées ({outcome}) : {fallen}."
OUTCOMES = {"replan": "replanification : une revue du plan propose une nouvelle version",
            "recalibrate": "allures recalculées, la trame tient",
            "local": "la semaine s'adapte dans ses bornes"}
FALLEN_TEXT = {
    "volume_held": "volume : depuis le départ actuel, la rampe n'atteint que {value} km/sem "
                   "pour un pic de {reference} km/sem",
    "long_run_held": "sortie longue : depuis la plus longue récente, le pas n'atteint que "
                     "{value} km pour une SL de {reference} km",
    "lineage_position": "{workout} : {value} niveau(x) de retard sur son dernier niveau "
                        "prévu, pour {reference} exposition(s) qui progressent encore",
    "firsts": "premières fois : {value} restent à faire pour {reference} place(s) sur les "
              "semaines de construction",
    "availability": "temps disponible : {value} min/sem au lieu de {reference}, une semaine "
                    "restante n'y tient plus ou le pic plafonné pourrait monter",
    "runs_per_week": "jours de course : {value} par semaine au lieu de {reference}, les "
                     "semaines de la trame ne tiennent plus",
    "plan_generation": "moteur du plan : version écrite par la génération {reference}, le "
                       "moteur en est à la {value} ; ce qui change : {changes}",
    "goal_time": "chrono objectif changé",
    "calibration": "nouvelle calibration en vigueur",
}
FALLEN_GOAL = {"on": "la date de la course a changé",
               "distance_km": "la distance de la course a changé",
               "terrain": "le terrain de la course a changé",
               "firsts": "les premières fois que la course exige ont changé"}
NO_LIMIT = "sans limite"
#: What each generation of the plan engine changes in a trame, by its number
#: (`redline.model.plan_generator.PLAN_GENERATION`): the athlete decides with it in hand.
GENERATIONS = {
    1: "les séances clés servent un type de séance au niveau de leur intention, qui "
       "progresse d'une exposition à l'autre ; chaque semaine remplit ses créneaux (qualité "
       "dure, seuil, rappel sur un footing) en faisant tourner les types ; la semaine se "
       "construit sur les jours de course déclarés",
    2: "toutes les séances du catalogue sont servies, en blocs quand elles en ont plusieurs : "
       "les mixtes en préparation générale, en rotation mixte, mixte, mono à partir de cinq "
       "sorties ; les fartleks, alternances et blocs à l'allure course en spécifique ; chaque "
       "segment a son allure, rendue de son domaine",
    3: "la sortie longue prend des formats : à son plafond de durée, elle gagne en intensité "
       "(fin progressive jusqu'au premier seuil, facile, fin à l'effort marathon, en "
       "rotation) ; en spécifique semi, une fin à l'allure objectif ; en spécifique "
       "marathon, longue facile, longue avec allure objectif, longue facile ; les côtes "
       "courtes à partir de cinq sorties par semaine",
    4: "en développement, la séance dure alterne mixte, mixte et une séance VO2 (1000 m ou "
       "400 m à l'effort 5 km à 3 km) ; la seconde qualité est toujours un seuil, plus facile "
       "que la dure, entre l'effort marathon et l'effort semi en spécifique ; un marathon à "
       "quatre sorties ou moins prend des intervalles de seuil pour sa qualité ; le trail et "
       "l'ultra gagnent un seuil en seconde qualité",
    5: "la sortie longue prend ses formats dès qu'elle ne peut plus grandir, que la limite "
       "soit sa durée ou sa part du volume ; en préparation générale, elle monte à 30 % du "
       "volume ; en spécifique semi, marathon, trail et ultra, elle continue de monter d'un "
       "pas par semaine vers sa part du volume, les footings raccourcissant autour",
    6: "la préparation générale « détente » sert une qualité de premier seuil, facile, dont "
       "le niveau ne monte pas ; la trame signale quand la rampe, et non le gabarit, plafonne "
       "le pic d'une préparation",
    7: "chaque semaine dit son renfo selon sa phase : deux séances en préparation générale "
       "et en développement, une en spécifique et à l'affûtage, une série de moins à charge "
       "égale en semaine allégée et à l'affûtage, sans excentrique à l'affûtage ni séance "
       "à moins de quatre jours de la course ; après une course, une activation puis une "
       "séance réduite",
    8: "la récupération après une course n'a plus de sortie longue, seulement des footings "
       "d'une heure au plus ; sa durée et son volume suivent la distance d'effort de la "
       "course (son dénivelé compte), sur une ligne entre deux distances repères plutôt "
       "que par tranche",
    9: "la préparation générale qui suit une récupération s'ouvre sur une semaine de reprise, "
       "au volume de départ, sans qualité ; une semaine de décharge garde ses sorties et "
       "sert sa qualité dans le créneau du seuil, un niveau plus bas, jamais la séance dure",
    10: "la sortie longue ne prend une fin active qu'au plafond calculé sur le pic proposé : "
        "choisir un pic plus bas ne fait plus apparaître de travail soutenu plus tôt",
}
#: The vault's note of the version in force (`redline.storage.projector.project_cycle`).
NOTE_HEADER = ("# Plan en cours\n\n"
               "Projection de la version du cycle en cours, régénérée depuis PostgreSQL : ne "
               "pas l'éditer. `redline cycle show` en donne les allures du jour.\n")
NOTE_CYCLE = "\n{title}, version {version} ({cause}), de {start} à {end}.\n"
NOTE_RACE = "Course : {race}, le {on:%d/%m/%Y}.\n"
NOTE_TABLE = ("\n| Semaine | Phase | Volume au plus | SL au plus | Qualités | Séances clés |\n"
              "|---|---|---|---|---|---|\n")
NOTE_ROW = "| {week} | {phase}{deload} | {volume:g} km | {long_run} | {qualities} | {keys} |\n"


def long_run_cell(long_run_km: float, run_km_max: float | None, recovery: bool) -> str:
    """A week's long run in words: its km, the race in race week, or a recovery week's
    easy runs and the longest of them."""
    if recovery:
        return RECOVERY_RUNS.format(km=run_km_max) if run_km_max is not None \
            else RECOVERY_RUNS_FREE
    return LONG_RUN.format(km=long_run_km) if long_run_km else RACE_WEEK


def week_runs(long_run_km: float, run_km_max: float | None, recovery: bool) -> str:
    """What a week's line says of its runs: its long run, or a recovery week's easy runs."""
    cell = long_run_cell(long_run_km, run_km_max, recovery)
    return cell if recovery else WEEK_LONG_RUN.format(long_run=cell)


def generation_changes(frozen: int, engine: int) -> str:
    """What the generations after `frozen`, up to `engine`, change, oldest first."""
    return " ; ".join(GENERATIONS[generation] for generation in range(frozen + 1, engine + 1))


def note(kind: str, level: str, version: int, cause: str, weeks: list[tuple],
         race: tuple[str, object] | None) -> str:
    """The vault's note of the version in force: `weeks` holds, for each week, its label,
    phase, deload, volume, long run, longest recovery run, qualities and key sessions in
    words."""
    title = KINDS[kind] + (f" « {LEVELS[level]} »" if level else "")
    text = NOTE_HEADER + NOTE_CYCLE.format(title=title, version=version, cause=CAUSES[cause],
                                           start=weeks[0][0], end=weeks[-1][0])
    if race is not None:
        text += NOTE_RACE.format(race=race[0], on=race[1])
    text += NOTE_TABLE
    for week, phase, deload, volume, long_run, run_max, qualities, keys in weeks:
        text += NOTE_ROW.format(week=week, phase=PHASES[phase], deload=DELOAD if deload else "",
                                volume=volume,
                                long_run=long_run_cell(long_run, run_max, phase == "recovery"),
                                qualities=qualities, keys=keys or "—")
    return text
