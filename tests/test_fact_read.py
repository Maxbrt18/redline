"""The operational queue of predictions comes from PostgreSQL, not from the Markdown journal."""

import datetime as dt

from conftest import load_script

fact_read = load_script("fact-read")


class Store:
    def prediction_rows(self):
        return [
            {
                "prediction_key": "due-open", "domain": "adherence",
                "probability": 0.7, "due_on": dt.date(2026, 8, 24),
                "status": "open", "brier_score": None, "challenge": None,
                "used_at": None, "statement": "à juger",
            },
            {
                "prediction_key": "future", "domain": "charge",
                "probability": 0.6, "due_on": dt.date(2026, 9, 1),
                "status": "open", "brier_score": None, "challenge": None,
                "used_at": None, "statement": "plus tard",
            },
            {
                "prediction_key": "closed", "domain": "charge",
                "probability": 0.5, "due_on": dt.date(2026, 8, 1),
                "status": "resolved", "brier_score": 0.25, "resolves_kind": "wake-trace",
                "resolves_on": dt.date(2026, 7, 31), "success_op": "<=", "success_value": 1, "challenge": None,
                "used_at": None, "statement": "déjà jugée",
            },
        ]


def test_due_returns_only_open_predictions_that_reached_their_date():
    lines = fact_read.predictions(Store(), due=True, today=dt.date(2026, 8, 24))
    assert lines[0] == "Prédictions échues (1)"
    assert "due-open" in lines[1]
    assert all("future" not in line and "closed" not in line for line in lines)


def test_strength_publishes_the_canonical_fact_without_rebuilding_it():
    class StrengthStore:
        def strength_history(self):
            return [{
                "performed_on": dt.date(2026, 8, 26), "workout": "a",
                "duration_minutes": 60, "pains": {"knee": {"before": 0, "after": 1}},
                "session_key": "w35-mer-ef-2026-08-26",
                "note": "Une série de planche faite sur les deux pieds.",
                "exercises": [{
                    "exercise_slug": "plank-toe", "difficulty": 8,
                    "skipped": False,
                    "sets": [{"side": "both", "set_index": 1, "repetitions": 30}],
                }],
            }]

    lines = fact_read.strength(StrengthStore(), 3)

    text = "\n".join(lines)
    assert "w35-mer-ef-2026-08-26" in text
    assert "douleur knee 0->1/10" in text
    assert "plank-toe · difficulté 8/10 · séries both=30" in text
    assert "Une série de planche faite sur les deux pieds" in text


def test_corrections_accepts_dates_already_normalised_by_the_repository():
    class CorrectionStore:
        def correction_rows(self):
            return [{
                "correction_key": "ef-intermittente",
                "delivered_at": "2026-08-28T05:30:00+00:00",
                "summary": "Le pic intermittent ne suffit pas à retirer l'EF.",
            }]

    lines = fact_read.corrections(CorrectionStore(), 20)

    assert lines == [
        "Corrections enregistrées (1)",
        "ef-intermittente · livrée le 2026-08-28T05:30:00+00:00 · "
        "Le pic intermittent ne suffit pas à retirer l'EF.",
    ]


def test_a_correction_never_announced_in_its_week_says_so():
    class CorrectionStore:
        def correction_rows(self):
            return [
                {"correction_key": "vieille", "delivered_at": None, "revisions": 2,
                 "registered_at": "2026-09-01T08:00:00+00:00",
                 "first_registered_at": "2026-08-20T08:00:00+00:00", "summary": "Récidive."},
                {"correction_key": "recente", "delivered_at": None, "revisions": 0,
                 "registered_at": "2026-10-08T08:00:00+00:00", "summary": "Nouvelle."},
            ]

    lines = fact_read.corrections(CorrectionStore(), 20,
                                  now=dt.datetime(2026, 10, 9, tzinfo=dt.UTC))

    assert lines[1] == ("vieille · non annoncée, délai dépassé · 2 récidive(s) depuis le "
                        "2026-08-20 · Récidive.")
    assert lines[2] == "recente · à annoncer · Nouvelle."


def test_exposures_returns_only_confirmed_facts_by_default():
    class ExposureStore:
        def exposure_rows(self, confirmed_only=False):
            assert confirmed_only
            return [{
                "occurred_on": "2026-09-02", "exposure_type": "cadence",
                "origin": "voluntary", "status": "confirmed", "duration_min": 44,
                "target_value": 172, "target_unit": "spm", "tolerance": "easy",
                "observation_key": "messenger:2026-09-02:ef",
                "exposure_key": "cadence:2026-09-02:ef", "note": "",
            }]

    text = "\n".join(fact_read.exposures(ExposureStore(), 20, False))

    assert "Expositions confirmées (1)" in text
    assert "voluntary" in text and "172 spm" in text


def test_the_predictions_list_the_open_ones_and_calibrate_on_all():
    lines = fact_read.predictions(Store(), today=dt.date(2026, 8, 25))

    assert lines[0] == "Prédictions ouvertes (2)"
    assert all("déjà jugée" not in line for line in lines)
    assert "soldées 1" in lines[-1]


def test_a_correction_summary_is_cut_to_its_opening_unless_asked_whole():
    summary = "Le 29/08, j'ai retiré l'EF sur un pic intermittent. " + "Détail. " * 60

    class CorrectionStore:
        def correction_rows(self):
            return [{"correction_key": "ef", "delivered_at": None, "summary": summary}]

    [_, cut] = fact_read.corrections(CorrectionStore(), 20)
    [_, whole] = fact_read.corrections(CorrectionStore(), 20, full=True)

    assert cut.endswith("…") and "pic intermittent" in cut
    assert len(cut) < len("ef · à annoncer · ") + fact_read.SUMMARY_WIDTH + 1
    assert whole.endswith(summary)


def test_calibration_by_domain_shows_what_the_score_misses():
    lines = fact_read.predictions(Store(), every_one=True, today=dt.date(2026, 8, 25))
    assert "se solde au réveil du 2026-07-31 si <=1" in lines[3]
    assert lines[-2:] == [
        "Calibration adherence · soldées 0 (dont 0 par observation) · void 0 · "
        "échues ouvertes 1 · Brier moyen —",
        "Calibration charge · soldées 1 (dont 1 par observation) · void 0 · "
        "échues ouvertes 0 · Brier moyen 0.250"]
