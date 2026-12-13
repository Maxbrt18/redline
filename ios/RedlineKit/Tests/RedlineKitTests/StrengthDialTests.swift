import Testing
@testable import RedlineKit

struct StrengthDialTests {
    @Test func draggingUpCountsMoreAndDownCountsFewer() {
        #expect(StrengthDial.count(from: 12, dragged: -StrengthDial.step * 5) == 17)
        #expect(StrengthDial.count(from: 12, dragged: StrengthDial.step * 3) == 9)
    }

    @Test func lessThanHalfAStepKeepsTheCount() {
        #expect(StrengthDial.count(from: 12, dragged: -StrengthDial.step * 0.4) == 12)
        #expect(StrengthDial.count(from: 12, dragged: -StrengthDial.step * 0.6) == 13)
    }

    @Test func theDialStopsAtItsBounds() {
        #expect(StrengthDial.count(from: 2, dragged: StrengthDial.step * 10) == 0)
        #expect(StrengthDial.count(from: 995, dragged: -StrengthDial.step * 10) == 999)
    }

    @Test func aScaleHoldsTheDialToItsEnds() {
        #expect(StrengthDial.count(from: 8, dragged: -StrengthDial.step * 5, within: 0...10) == 10)
        #expect(StrengthDial.count(from: 1, dragged: StrengthDial.step * 3, within: 0...10) == 0)
    }

    @Test func onlyAStepThroughAnEndOfTheRangeCrossesIt() {
        let range = 12...20
        #expect(StrengthDial.crossesEdge(from: 20, to: 21, range: range))
        #expect(StrengthDial.crossesEdge(from: 12, to: 11, range: range))
        #expect(StrengthDial.crossesEdge(from: 11, to: 12, range: range))
        #expect(!StrengthDial.crossesEdge(from: 14, to: 15, range: range))
        #expect(!StrengthDial.crossesEdge(from: 22, to: 23, range: range))
        #expect(!StrengthDial.crossesEdge(from: nil, to: 12, range: range))
    }
}
