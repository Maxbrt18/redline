"""The words of a plan page written for a runner the instance does not follow
(`redline.service.plan_page`): an operator command, never one the coach is told of."""

LANG = "fr"
TITLE = "Plan · {race}"
RACE_DEFAULT = "Course du {date}"
KICKER = "Préparation · {distance} km {terrain}"
TERRAINS = {"road": "sur route", "trail": "en trail"}
FOR = "Pour {name}"
WRITTEN = "Écrit le {date} sur tes chiffres du moment · {weeks} semaines jusqu'à la course"

BEFORE_TITLE = "Avant de commencer"
BEFORE = (
    "Ce plan est fixe : il ne voit pas tes sorties. Toutes les trois ou quatre semaines, "
    "renvoie tes kilomètres et ta plus longue sortie : il sera réécrit sur ta forme du "
    "moment, au même lien.",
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
PACES_WAIT = ("Les allures des séances viendront du test {protocol} : note tes deux temps et "
              "renvoie-les, le plan sera réécrit avec elles. D'ici là, chaque séance dit son "
              "effort en mots.")
PACES_FROM = "Calculées sur tes efforts à fond du {dates}."

OVERVIEW_TITLE = "Le cycle en un coup d'œil"
WEEKS_TITLE = "Semaine par semaine"
WEEK = "Semaine {number}"
WEEK_DATES = "du {first} au {last}"
WEEK_KM = "{km} km"
DELOAD = "allégée"
CURRENT = "cette semaine"
KEY = "séance clé"
REST = "Repos"
KM = "{km} km"
TEST_NOTE = "Note tes deux temps et renvoie-les : le plan sera réécrit avec tes allures."
FOOTER = "Écrit avec Redline, la méthode d'un coach appliquée à tes chiffres."
PACE_ONE = "{pace}/km"
