"""What the weekly and monthly reviews read and write: the engine's part of the dossier,
the journal sections it fills and the notes of its corrections to the model."""

from __future__ import annotations

ENGINE_VERDICTS = "VERDICTS DU MOTEUR, déjà écrits (permis EF : écart à ton choix scellé) :"

ENGINE_VERDICT = "- {key} · {outcome} · couru {actual} min pour {chosen} min choisies"

ENGINE_VOID = "- {key} · void ({reason}) · {why}"

VOID_SKIPPED = "séance non courue"

VOID_UNMEASURED = "durée non mesurée"

OUTCOMES = {"true": "tenue", "false": "réfutée", "void": "void"}

TO_JUDGE = (
    "PRÉDICTIONS À JUGER ({count}) : un verdict pour chacune dans `verdicts`, adossé au "
    "registre. Les prédictions liées à une mesure se soldent seules et n'y sont pas.")

TO_JUDGE_LINE = "- {key} · échéance {due_on} · {statement}"

NOTHING_TO_JUDGE = "PRÉDICTIONS À JUGER : aucune."

PREPARED = (
    "PRÉDICTIONS PRÉPARÉES ({count}) : donne seulement leur probabilité dans "
    "`probabilities` ; le moteur les écrit d'après le programme final. Une sortie longue "
    "que tu retires du programme garde sa prédiction sans effet.")

PREPARED_LINE = "- {key} · {statement}"

#: The domain of a prepared long-run prediction, as the coach's predictions name it.
BODY_DOMAIN = "corps"

LONG_RUN_STATEMENT = (
    "Après la sortie longue « {title} » du {date}, la trace {zone} au réveil du lendemain "
    "reste au plus à {maximum}.")

LONG_RUN_STATEMENT_ANY = (
    "Après la sortie longue « {title} » du {date}, la trace au réveil du lendemain reste au "
    "plus à {maximum}.")

NO_VERDICT = "sans verdict"

CONTROLS = (
    "SORTIES STRAVA DE LA SEMAINE, verdict du moteur au débrief ; médiane des {weeks} "
    "semaines précédentes entre parenthèses. Un écart ouvre une hypothèse, jamais une "
    "preuve ; l'allure en descente sur ses segments habituels n'est pas calculée.")

CONTROL_LINE = ("- {date} · {name} · {verdict} · pauses {pause} % ({pause_median} %) · note "
                "{note} car. ({note_median}){target}")

CONTROL_TARGET = " · {done} km pour {target} km prévus"

NO_CONTROL = "aucune sortie Strava cette semaine."

#: The fuelled sessions of the closing week, as the athlete declared them.
FUEL = "CARBURANT DE LA SEMAINE (séances ravitaillées, déclaré par ⟨athlète⟩) :"
FUEL_LINE = "- {on} · {session} · cible {target} g/h · pris {taken} · troubles digestifs {gut}"
FUEL_GUT = "{value}/10"
UNDECLARED = "non déclaré"

UNKNOWN = "?"

THREADS = "FILS OUVERTS :"

THREAD_LINE = "- {key} · relance {follow_up}{due} · {body}"

THREAD_DUE = " (DUE)"

NO_FOLLOW_UP = "aucune"

MESSAGES = "MESSAGES DE ⟨athlète⟩ DEPUIS LE DERNIER BILAN, ses mots :"

MESSAGE_LINE = "- {sent_at} · {body}"

MESSAGES_CUT = "- … {count} message(s) plus ancien(s) non repris."

DECISIONS = "DERNIÈRES DÉCISIONS (`coaching/decisions.md`, titres) :"

ADHERENCE = "OBSERVANCE, dernières lignes (`coaching/adherence.md`) :"

PROOFS = "BANQUE DE PREUVES (`coaching/mental-bank.md`) :"

PROOF_QUOTED = " · DÉJÀ CITÉE le {quoted_on}"

TABLE_LINE = "- {cells}"

MONTH_HEADER = (
    "[DOSSIER DU RECUL MENSUEL, calculé par le service avant ce tour, invisible pour "
    "l'athlète. Totaux, mouvement des capacités, trame du cycle et signaux de calibration "
    "sont déjà calculés : cite-les, ne les recalcule pas.]")

HOT_CACHE_SECTIONS = "HOT-CACHE, sections réécrivables dans `hot_cache` : {headings}"

MONTH_TOTALS = ("MOIS {month} : {km} km, D+ {dplus} m, {runs} sorties, {sessions} séances "
                "en tout.")

MONTH_CAPABILITIES = "CAPACITÉS SUR LE MOIS :"

MONTH_CAPABILITY = "- {slug} · {start} → {end}{still}"

STILL_TWO_MONTHS = " · IMMOBILE depuis {days} jours : point du recul"

MONTH_CALIBRATION = "CALIBRATION, signaux calculés :"

OPTIMISTIC = ("- réfutées surtout optimistes (optimistes sur réfutées) : {domains}. Attaque en "
              "premier la décision active de ces domaines au prochain rituel de confrontation.")

OPTIMISTIC_DOMAIN = "{domain} {optimistic}/{refuted}"

VOID_SHARE = ("- {void} void sur {settled} soldées ce mois-ci ({share} %) : plus d'un "
              "cinquième, relis comment les dernières prédictions ont été écrites.")

NO_CALIBRATION_SIGNAL = "- aucun signal."

JOURNAL_TITLE = "# Bilan {week}"

CLOSING_HEADING = "Bilan de clôture"

READING_HEADING = "Lecture du coach"

OPENING_HEADING = "Intention d'ouverture"

CORRECTION_NOTE = (
    "[CORRECTION DU BILAN, invisible : le moteur a refusé ta sortie précédente, rien n'est "
    "écrit. Rends l'objet complet, corrigé sur ces points seulement :\n{refusals}\n"
    "Ta sortie précédente :\n{previous}]")

#: The load the draft adds to the closing week, which the engine refuses without a
#: challenged increase prediction.
RISES = ("HAUSSE DE CHARGE du brouillon sur la semaine close : {rises}. Une hausse que le "
         "plan garde exige `increase`.")

#: Ends a review's dossier: the `fact-write` commands a review writes, with the
#: parser's own options.
SYNTAX_HEADER = "SYNTAXE fact-write (une ligne par écriture, sans redline ni fact-write) :"
