"""The weekly plan as the coach and the athlete read it: journal, hot-cache, readback."""

from __future__ import annotations

#: A due precondition, as served to the coach before it prescribes.
GATE_REASON = (
    "contrôle daté du {due} non levé — DEMANDE À L'ATHLÈTE AVANT TOUTE PRESCRIPTION : "
    "{question} ; à défaut : {on_fail}. Le contrôle ne se lève qu'en enregistrant une "
    "révision dont la raison porte SA réponse, jamais en le retirant du programme.")

DISTANCE_TARGET_AND_CAP = "cible {target} km, plafond {cap} km"
DISTANCE_CAP = "plafond {cap} km"
DISTANCE_TARGET = "cible {target} km"
DURATION_CAP = "plafond {minutes} min"
CADENCE = "cadence ~{cadence}{unit}"
CADENCE_UNIT = " pas/min"
CARBS = "glucides {grams} g/h"
#: How a named sugar mix reads after the target.
CARBS_MIX = {"glucose": "glucose", "glucose_fructose": "glucose-fructose"}
#: The relief a run allows, as the athlete reads it before leaving.
RELIEF_BOTH_CAP = "D+ et D- {cap} m au plus"
DPLUS_CAP = "D+ {cap} m au plus"
DPLUS_TARGET = "D+ ~{target} m"
DPLUS_TARGET_AND_CAP = "D+ ~{target} m, {cap} m au plus"
DMINUS_CAP = "D- {cap} m au plus"
#: What a run's climbs ask, by `ClimbIntent` slug.
CLIMB_INTENTS = {
    "easy": "montées à effort facile, marche si tu veux",
    "run_slow": "montées toutes en courant, aussi lentement qu'il faut, la FC peut monter",
    "race_effort": "montées à ton effort de course",
    "hard": "les côtes sont tes répétitions",
    "power_hike": "marche vite dès {grade} %, cours facile en dessous",
}
#: What a run's descents ask, by `DescentIntent` slug.
DESCENT_INTENTS = {
    "relaxed": "descentes relâchées",
    "held": "descentes retenues ou marchées",
    "worked": "descentes travaillées",
}
EFFORTS = "efforts prescrits : allure et FC suivent la consigne, pas un plafond"
#: The typed dose of a session of repetitions: « 5 × 7 min, récup 2 min, à 4:35/km ».
REPS = "{reps} × {duration}"
RECOVERY = ", récup {duration}"
REP_PACE = ", à {pace}/km"
MINUTES = "{minutes} min"
SECONDS = "{seconds} s"
METRES = "{metres} m"
KILOMETRES = "{km} km"
#: A block of a session served in blocks: its repetitions, then what it runs.
BLOCK_REPEATED = "{repeat} × ({segments})"
SEGMENT = "{length} {effort}"
SEGMENTS_JOINED = " puis "
SEGMENT_RECOVERY = ", récup {length} {kind}"
#: The effort a segment is run at, by its domain (`vocabulary.PaceDomain`).
DOMAINS = {
    "steady": "en allure soutenue",
    "first_threshold": "au premier seuil",
    "effort_marathon": "à l'allure marathon",
    "effort_half": "à l'allure semi",
    "effort_10k": "à l'allure 10 km",
    "effort_5k": "à l'allure 5 km",
    "effort_3k": "à l'allure 3 km",
    "goal_pace": "à l'allure objectif",
    "by_duration": "à l'effort de sa durée",
    "sprint": "en sprint relâché",
}
#: The portion a long run ends on, held at its effort or rising to it.
PORTION = "dont les {km} derniers km {effort}"
PORTION_RISING = "finir en progressif sur les {km} derniers km, jusqu'{effort}"
#: How a segment is recovered from, by its kind (`vocabulary.RecoveryKind`); a float
#: recovery is run at its domain's effort.
RECOVERY_KINDS = {"jog": "trot", "walk": "marche"}

DONE = "fait"
WITH_TRANSITION = ", transition {label}"
SESSION_LINE = "- **{day} {date}** : {title} ({status})"

JOURNAL_TITLE = "## Programme actif — révision {revision}"
JOURNAL_COMPUTED = "Calculé le `{computed_at}` · Motif : {reason}"
VOLUME_TARGET = "Volume couru visé : ~{km} km"
#: The journal must not claim that every gate holds the program: an observation is asked
#: and holds nothing.
GATE_SECTIONS = {
    "before": ("**Pré-conditions** (aucune séance retenue ne se prescrit tant qu'une "
               "révision ne porte pas la réponse) :"),
    "after": "**Observations** (à poser le jour dit ; elles ne retiennent aucune séance) :",
}
GATE_LINE = "- **{day}/{month}** : {question} → à défaut, {on_fail}"
ATTENTION = "**Points d'attention** : "
GENERATED = "Ce bloc est généré depuis le programme typé canonique. Ne pas l'éditer à la main."

JOURNAL_SKELETON = """\
# Bilan {week} ({span})

> Les séances restent dans le registre. Le programme opérationnel est la révision PostgreSQL
> `{week}` ; ce journal recevra la lecture de fin de semaine.

{block}

## Intention d'ouverture

## Ressenti de l'athlète

## Bilan de clôture

## Lecture du coach
"""

HOT_CACHE = ("- **Semaine en cours — {week} · plan typé r{revision}** : {sessions}. "
             "PostgreSQL → `athlete/journal/{file}.md`. Trame du cycle jamais prescriptible.")
HOT_CACHE_CAP = " ≤{cap} km"

#: One line per session a revision touched.
DIFF = {
    "added": "{session} : AJOUTÉE le {day} ({title})",
    "moved": "{session} : DÉPLACÉE du {old_day} au {day}",
    "cancelled": "{session} : ANNULÉE le {day} ({title})",
    "modified": "{session} : MODIFIÉE le {day} ({title})",
    "removed": "{session} : RETIRÉE de la révision (elle était le {day})",
}
NO_SESSION = "AUCUNE SÉANCE"
WEEK_DAY = "{day} : {sessions}"
SESSION_STATUS = " ({status})"
FIRST_REVISION = "rien (première révision)"
NOTHING_CHANGED = ("AUCUNE séance ajoutée, annulée, déplacée ni modifiée. Si le message de "
                   "l'athlète demandait un changement, cette révision ne le porte pas.")
READBACK_SAVED = "{week} révision {revision} enregistrée et validée."
READBACK_CHANGES = "Ce qui change depuis {since} :"
READBACK_WEEK = "RELIS LA SEMAINE AVANT DE RÉPONDRE. Elle est maintenant :"
READBACK_VOLUME = "- Volume couru visé : ~{km} km"
READBACK_ATTENTION = "ATTENTION :"
READBACK_CHECK = ("Chaque fait du message de l'athlète doit se retrouver ci-dessus. Un jour "
                  "marqué AUCUNE SÉANCE est un oubli tant que tu n'as pas vérifié qu'il est "
                  "voulu.")
ORPHAN_DAY = ("{day} ne porte plus que des annulations ({titles}) et aucune séance à la "
              "place. Voulu, ou remplaçante oubliée ?")

GAP_UNREADABLE = "Écart aux {days} jours : lecture du registre impossible ({name})."
SNAPSHOT_UNREADABLE = ("État au moment de décider : lecture du registre impossible "
                       "({name}) ; la révision part sans cet instantané.")

GAP_TITLE = "Écart aux {days} jours (règle n8, informatif, jamais bloquant) :"

PREVIEW_VALID = "SIMULATION VALIDÉE — aucun changement préparé ou enregistré."

CHANGE_STAGED = "CHANGEMENT PRÉPARÉ — application en fin de tour encore requise."

NO_PLAN = "{week} : aucun programme"

PLAN_VALID = "{week} : révision {revision} valide, {sessions} entrée(s)"

AWAITING_ATHLETE = "{week} : en attente de la réponse de l'athlète :"

ARBITRATION_REQUIRED = (
    "{week} : arbitrage obligatoire, activité non rattachée apparue depuis la révision — "
    "le programme reste lisible, mais rien ne se prescrit avant une révision")

# The plan as Messenger shows it to the athlete.
MESSENGER_NOTHING = "rien de prévu"
MESSENGER_DONE = " (fait)"
MESSENGER_AT = " à {time}"
MESSENGER_PLACE = "lieu "
MESSENGER_DAY = "{weekday} {day:%d/%m}"
MESSENGER_NOTHING_UNTIL_SUNDAY = "Rien de prévu d'ici dimanche."
MESSENGER_NOTHING_TODAY = "Rien de prévu aujourd'hui."
MESSENGER_NEXT = "Prochaine séance, {day} : "
MESSENGER_CANCELLED = "{day} : {title} annulé"
MESSENGER_MOVED = "{title} passe de {before} à {after}"
#: A session whose only change is its note or a field the text message does not show.
MESSENGER_NOTE_ONLY = "consigne précisée"
MESSENGER_REMOVED = "{day} : {title} retiré"
MESSENGER_ONE_CHANGE = "Changement au programme : {change}."
MESSENGER_CHANGES = "Changements au programme :"
MESSENGER_TODAY = "Aujourd'hui : "
MESSENGER_TODAY_HELD = "Aujourd'hui : {titles}, en attente de ta réponse."
MESSENGER_REST_OF_WEEK = "La suite de la semaine :"
MESSENGER_WEEK = "Programme du {first:%d/%m} au {last:%d/%m} :"

# What the coach reads in place of a plan that cannot be served.
CANONICAL_MISSING = "ABSENT OU INVALIDE"
ACTIVE_MISSING = ("ABSENTE OU INVALIDE : ne prescris aucune séance. Une réparation dédiée est "
                  "programmée par le service ; ne la fais pas ici")

TAPER_UNREADABLE = ("Affûtage : lecture du registre impossible ({name}), la baisse du "
                    "volume n'est pas contrôlée pour cette révision.")

DRAFT_UNREADABLE = ("Brouillon : lecture du registre impossible ({name}), la semaine n'est pas "
                    "contrôlée contre lui.")

CYCLE_UNREADABLE = ("Cycle : lecture du registre impossible ({name}), la semaine n'est pas "
                    "contrôlée contre sa version.")

PROGRESSION_UNREADABLE = ("Progression : lecture du registre impossible ({name}), les doses "
                          "de qualité ne sont pas contrôlées contre leur plafond.")

GUT_UNREADABLE = ("Entraînement digestif : lecture du registre impossible ({name}), les "
                  "cibles de glucides ne sont pas contrôlées contre leur plafond.")

PAIN_RULES_UNREADABLE = ("Règles n3 et n4 : lecture du registre impossible ({name}), la "
                         "qualité et le volume ne sont pas contrôlés pour cette révision.")

FREQUENCY_ABOVE = ("Fréquence : {qualities} séance(s) de qualité sur {days} jour(s) de course, "
                   "la semaine n'en porte que {allowed}. La révision passe car elle n'ajoute "
                   "rien ; transforme la qualité à venir la moins prioritaire en footing.")

DRAFT_TEST = "Test {protocol} à fond"
DRAFT_EVIDENCE = "draft:{week} écrit par le moteur depuis la version du cycle"
DRAFT_REASON = "Brouillon du moteur pour {week}, dans les bornes de la version du cycle."
DRAFT_STRENGTH_BACK = ("Renfo : dernière séance faite le {day:%d/%m}, la première de la semaine "
                       "revient réduite, sans excentrique ni pliométrie.")
DRAFT_STRENGTH_FIRST = ("Renfo : aucune séance faite dans le registre, la première de la semaine "
                        "arrive réduite, sans excentrique ni pliométrie.")
DRAFT_HELD = ("{title} du {day:%d/%m} annulée : la règle {rule} retire la qualité jusqu'au "
              "{end:%d/%m}.")
DRAFT_FEWER_RUNS = ("Sorties : {fewer} de moins que les {runs} prévues, le volume laissé aux EF "
                    "n'en fait pas d'au moins {minutes} min.")
DRAFT_ANCHOR_ALONE = ("{title} : remplacée par un footing, la séance repère ({anchor}) est la "
                      "seule séance soutenue de la semaine.")
DRAFT_LONG_EASY_ANCHOR = ("Sortie longue : facile de bout en bout, la semaine porte la séance "
                          "repère ({anchor}).")
DRAFT_LONG_CARRIES = ("{title} : remplacée par un footing, la fin de la sortie longue porte le "
                      "travail spécifique de la semaine.")
DRAFT_SECOND_KEEPS = ("Sortie longue : facile de bout en bout, la deuxième qualité porte le "
                      "travail de seuil de la semaine.")
DRAFT_FREQUENCY = ("{title} : remplacée par du facile, {days} jours de course ne portent que "
                   "{allowed} qualité(s).")
DRAFT_REMINDER = ("Rappel : servi sur le plat, ou retiré, {days} jours de course ne portent "
                  "pas le rappel en côte.")
DRAFT_ABOVE = ("Volume : les séances estimées font {summed:g} km pour {bound:g} km dans la "
               "trame ; la cible reste celle de la trame, l'écart vient des estimations.")
DRAFT_DEFICIT = ("Volume : {missing:g} km de la trame sans place cette semaine, la cible "
                 "descend à ce que les séances portent ; rien ne les rattrape.")
DRAFT_WINDOW = ("{title} : aucun jour libre entre le {first:%d/%m} et le {last:%d/%m}, les "
                "seuls où cette séance tombe avant la course ; retirée du brouillon.")
DRAFT_NO_EASY = ("Footing : aucun cette semaine, ce que laissent les séances clés et la "
                 "longue ne fait pas {minutes} min ; la semaine n'en invente pas.")
DRAFT_PAST = "{sessions} : jour déjà passé quand le brouillon s'écrit, annulé."
DRAFT_DROPPED = ("Placement : {sessions} sans place dans les jours de la semaine, retiré du "
                 "brouillon.")
