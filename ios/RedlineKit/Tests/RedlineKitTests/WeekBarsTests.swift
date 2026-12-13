import Testing
@testable import RedlineKit

struct WeekBarsTests {
    @Test func theCasingTakesSixtyPercentOfItsSlotUpToItsCap() {
        let narrow = WeekBarGeometry(width: 300, count: 13)
        #expect(abs(narrow.planned - 300.0 / 13 * 0.6) < 0.001)
        #expect(abs(narrow.actual - narrow.planned / 2) < 0.001)
        let wide = WeekBarGeometry(width: 360, count: 4)
        #expect(wide.planned == WeekBarGeometry.plannedCap)
        #expect(wide.actual == 16)
    }

    @Test func anEmptyPlotHasNoWidthAndNoWeek() {
        let empty = WeekBarGeometry(width: 300, count: 0)
        #expect(empty.slot == 0 && empty.planned == 0)
        #expect(empty.index(at: 120) == nil)
        let flat = WeekBarGeometry(width: .nan, count: 6)
        #expect(flat.slot == 0)
        #expect(flat.index(at: 10) == 0)
    }

    @Test func aFingerPastEitherEndPicksTheEndWeek() {
        let geometry = WeekBarGeometry(width: 300, count: 6)
        #expect(geometry.index(at: -40) == 0)
        #expect(geometry.index(at: 0) == 0)
        #expect(geometry.index(at: 149) == 2)
        #expect(geometry.index(at: 300) == 5)
        #expect(geometry.index(at: 900) == 5)
        #expect(geometry.center(of: 0) == 25)
    }

    @Test func anUnknownValueIsAGapAndAMeasuredZeroIsAFact() {
        let scale = WeekBarScale(values: [40, nil, 0, 44.5])
        #expect(scale.top == 44.5)
        #expect(scale.height(nil, plot: 120) == nil)
        #expect(scale.height(0, plot: 120) == 0)
        #expect(scale.height(44.5, plot: 120) == 120)
        #expect(scale.height(80, plot: 120) == 120)
    }

    @Test func aScaleOfZerosNeverDividesByZero() {
        let scale = WeekBarScale(values: [0, nil, 0])
        #expect(scale.top == 0)
        #expect(scale.height(0, plot: 120) == 0)
        #expect(WeekBarScale(values: []).height(12, plot: 120) == 0)
    }
}
