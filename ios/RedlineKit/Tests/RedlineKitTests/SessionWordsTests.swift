import Testing
@testable import RedlineKit

@Suite("A session on its line")
struct SessionWordsTests {
    @Test func theGenericEasyRunAndStrengthReadInFull() {
        #expect(SessionWords.name(title: "EF, permis accompagné", kind: "run", workout: "easy") == "Endurance")
        #expect(SessionWords.name(title: "EF", kind: "run", workout: "easy") == "Endurance")
        #expect(SessionWords.name(title: "Renfo, séance unique", kind: "strength", workout: "strength") == "Renforcement")
    }

    @Test func aGuidedRoutineKeepsOneTitleAndItsVariant() {
        #expect(SessionWords.strengthTitle("Renfo A") == "Renforcement A")
        #expect(SessionWords.strengthTitle("Renfo du coureur") == "Renforcement du coureur")
        #expect(SessionWords.strengthTitle("Renforcement B") == "Renforcement B")
        #expect(SessionWords.strengthTitle("Activation") == "Activation")
        #expect(SessionWords.strengthTitle("") == "Renforcement")
    }

    @Test func aKnownLabelKeepsItsKindsName() {
        #expect(SessionWords.name(title: "Seuil, 3 × 10 min", kind: "run", workout: "threshold") == "Seuil")
        #expect(SessionWords.name(title: "SL", kind: "run", workout: "long") == "Sortie longue")
    }

    @Test func aTitleOfTheCoachsOwnStaysUpToItsComma() {
        #expect(SessionWords.name(title: "Sortie longue vallonnée, relances au train", kind: "run", workout: "long")
            == "Sortie longue vallonnée")
        #expect(SessionWords.name(title: "Seuil court", kind: "run", workout: "threshold") == "Seuil court")
        // The words decide nothing: an easy label on another workout stays as written.
        #expect(SessionWords.name(title: "EF", kind: "run", workout: "threshold") == "EF")
        #expect(SessionWords.name(title: "Footing libre", kind: "run", workout: "unknown-slug") == "Footing libre")
    }

    @Test func anAmountHoldsItsUnitAndAZeroIsAMeasure() {
        #expect(SessionWords.km(8.35) == "8,4\u{00A0}km")
        #expect(SessionWords.km(0) == "0\u{00A0}km")
        #expect(SessionWords.minutes(48) == "48\u{00A0}min")
        #expect(SessionWords.minutes(0) == "0\u{00A0}min")
    }

    @Test func aCapKeepsItsSignApartAndItsUnitHeld() {
        #expect(SessionWords.plan("≤55 min") == "≤\u{00A0}55\u{00A0}min")
        #expect(SessionWords.plan("≤12,5 km") == "≤\u{00A0}12,5\u{00A0}km")
        #expect(SessionWords.plan("16 km") == "16\u{00A0}km")
        #expect(SessionWords.plan("") == "")
    }
}
