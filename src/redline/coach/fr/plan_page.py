"""The words of a plan page written for a runner the instance does not follow
(`redline.service.plan_page`): an operator command, never one the coach is told of."""

LANG = "fr"
TITLE = "Plan, {race}"
RACE_DEFAULT = "Course du {date}"
KICKER = "Préparation {distance} km {terrain}"
TERRAINS = {"road": "sur route", "trail": "en trail"}
FOR = "Pour {name}"
RACE_ON = "Course le {date}"
WRITTEN = "Écrit le {date} sur tes réponses"
WEEKS_UNIT = "semaines de plan"
KM_UNIT = "km"
LEGEND_VOLUME = "Volume de la semaine"
LEGEND_DELOAD = "Semaine allégée"
EDIT = "Modifier mes réponses"

BEFORE_TITLE = "Avant de commencer"
BEFORE = (
    "Ce plan est fixe : il ne voit pas tes sorties. Toutes les trois ou quatre semaines, "
    "mets à jour tes kilomètres et ta plus longue sortie : il sera réécrit à partir de la "
    "semaine suivante, les semaines passées restent comme elles étaient.",
    "Footing : facile, tu peux parler en phrases complètes. La plupart de tes kilomètres "
    "se courent ainsi, même quand le plan semble lent.",
    "Une séance manquée ne se rattrape pas : reprends le plan au jour suivant.",
    "Une douleur qui change ta foulée, ou qui revient d'une sortie à l'autre : arrête la "
    "séance, remplace la suivante par du repos, et consulte si elle dure.",
)

PACES_TITLE = "Tes allures"
PACE_EASY = "Footing"
PACE_EASY_VALUE = "vers {pace}/km, ou plus lent"
PACE_FIRST = "Premier seuil, le haut du facile"
PACE_THRESHOLD = "Seuil"
PACE_GOAL = "Allure objectif"
PACE_VALUE = "{fast}–{slow}/km"
PACES_WORDS = ("Les séances sans allure chiffrée se courent à la sensation qu'elles décrivent. "
               "Deux efforts à fond ajoutés à tes réponses les mettent en chiffres.")
PACES_FROM = "Calculées sur tes efforts à fond du {dates}."

OVERVIEW_TITLE = "Le cycle en un coup d'œil"
WEEKS_TITLE = "Semaine par semaine"
WEEK = "Semaine {number}"
WEEK_DATES = "Du {first} au {last}"
PHASE = "Phase {phase}"
WEEK_KM = "{km} km"
DELOAD = "allégée"
CURRENT = "Cette semaine"
KEY = "séance clé"
REST = "Repos"
WARM_UP = "Échauffement : {km} km en footing"
COOL_DOWN = "Retour au calme : {km} km en footing"
STRENGTH_MINUTES = "Environ {minutes} min"
KM = "{km} km"
FOOTER = "Écrit avec Redline, la méthode d'un coach appliquée à tes chiffres."
PACE_ONE = "{pace}/km"

FORM_TITLE = "Ton plan"
FORM_INTRO = ("Réponds une fois : le plan s'écrit de la semaine prochaine à ta course. Tu "
              "pourras revenir changer tes réponses ; les semaines passées restent comme "
              "elles étaient.")
FORM_ERRORS = "Quelques réponses sont à revoir."
BACK = "Revoir mon plan"
SUBMIT = "Écrire mon plan"
SUBMIT_AGAIN = "Réécrire mon plan"

NAME = ("Ton prénom", "Facultatif, pour la page.")
RACE_SECTION = "Ta course"
RACE_DATE = ("Date", "")
RACE_DISTANCE = ("Distance (km)", "21,1 pour un semi, 42,2 pour un marathon.")
RACE_TERRAIN = ("Terrain", "")
TERRAIN_CHOICES = {"road": "Route", "trail": "Trail"}
GOAL_TIME = ("Temps visé", "Facultatif, H:MM:SS ou MM:SS : il donne ton allure objectif.")
RACE_NAME = ("Nom de la course", "Facultatif.")
RUNNING_SECTION = "Où tu en es"
WEEKLY_KM = ("Kilomètres par semaine", "Ta moyenne des quatre dernières semaines.")
LONGEST_KM = ("Plus longue sortie (km)", "Sur les quatre dernières semaines.")
HELD_KM = ("Plus gros volume tenu (km par semaine)",
           "Facultatif : sur un mois, s'il était plus haut qu'aujourd'hui.")
EASY_PACE = ("Allure de footing (min/km)", "M:SS, une allure où tu peux parler, par exemple 6:15.")
WEEK_SECTION = "Ta semaine"
RUNS = ("Sorties par semaine", "")
DAYS = ("Jours où tu peux courir", "")
LONG_DAYS = ("Jours possibles pour la sortie longue", "Facultatif.")
EFFORTS_SECTION = "Tes allures (facultatif)"
EFFORTS_HINT = ("Deux efforts à fond récents, sur le plat, de 2 à 20 minutes chacun, dont "
                "les durées diffèrent d'au moins 5 minutes : par exemple un 1 200 m et un "
                "3 600 m, ou deux courses. Un fractionné ou les kilomètres d'une même sortie "
                "ne comptent pas. Sans eux, les séances de seuil se courent à la sensation.")
EFFORT = "Effort {number}"
EFFORT_DISTANCE = "Distance (m)"
EFFORT_TIME = "Temps"
EFFORT_DATE = "Date"

REQUIRED = "À remplir."
NUMBER = "Un nombre entre {low} et {high}."
CLOCK_FORMAT = "Au format {format}."
DATE_FORMAT = "Une date."
DAYS_NEEDED = "Coche au moins un jour."
EFFORT_PARTIAL = "Remplis la distance, le temps et la date, ou laisse tout vide."
EFFORTS_PAIR = "Il en faut deux, ou aucun."
REFUSALS = {
    "no_template": "Pas de préparation pour cette distance sur ce terrain.",
    "race_too_soon": "La course doit tomber après la semaine prochaine.",
    "efforts_unfit": ("Ces efforts ne donnent pas d'allures : il faut deux efforts à fond de "
                      "2 à 20 minutes, à 5 minutes d'écart au moins, courus ces dernières "
                      "semaines."),
}
#: Why the efforts fit no critical speed (`EffortsGap`); `{low}`, `{high}` and `{spread}`
#: are the fit's bounds in minutes.
EFFORTS_GAPS = {
    "count": "Il faut deux efforts, ou aucun.",
    "date": "Les efforts doivent avoir été courus ces dernières semaines, pas après aujourd'hui.",
    "duration": "Chaque effort doit durer entre {low} et {high} minutes.",
    "spread": ("Leurs durées doivent différer d'au moins {spread} minutes, par exemple 4 et "
               "12 minutes."),
    "not_farther": "L'effort le plus long en temps doit aussi être le plus long en distance.",
    "short_not_faster": ("Ton effort le plus long est couru aussi vite ou plus vite que le "
                         "plus court : ils ne peuvent pas être tous les deux à fond. Vérifie "
                         "les chiffres, ou laisse les efforts vides."),
}
UNAVAILABLE = "Le plan ne peut pas être écrit pour le moment. Réessaie dans quelques minutes."
