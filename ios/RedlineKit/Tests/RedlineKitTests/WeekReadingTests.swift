import Foundation
import Testing
@testable import RedlineKit

@Suite("A week's head")
struct WeekReadingTests {
    private func week(_ label: String, current: String = "2026-W41", done: Double = 14.06, target: Double? = 41,
                      runs: (Int, Int) = (2, 5), strength: (Int, Int) = (1, 2)) -> Notebook.WeekView {
        Notebook.WeekView(
            week: label, monday: Day.monday(of: label)!.text, current: current,
            plan: Notebook.WeekPlan(status: "valid", message: ""), sessions: [], extra: [], pending: [],
            totals: Notebook.Totals(kmDone: done, kmTarget: target, runsDone: runs.0, runsPlanned: runs.1, dplus: 27,
                                    strengthDone: strength.0, strengthPlanned: strength.1, load: 0, painPeaks: []),
            strip: [])
    }

    @Test func theCurrentWeekLeadsWithWhatIsRunAndWhatRemains() {
        let reading = WeekReading(week: week("2026-W41"))
        #expect(reading.tense == .current)
        #expect(reading.figure == "14,1")
        #expect(!reading.planned)
        #expect(reading.support == "sur 41 km prévus")
        #expect(reading.count == "2 sorties sur 5, environ 27 km restants")
    }

    @Test func aClosedWeekSaysNothingRemains() {
        let reading = WeekReading(week: week("2026-W40", done: 30, target: 40))
        #expect(reading.tense == .closed)
        #expect(reading.count == "2 sorties sur 5")
    }

    @Test func anOvershootIsAFactWithoutRemainder() {
        let reading = WeekReading(week: week("2026-W41", done: 45.2, target: 41))
        #expect(reading.figure == "45,2")
        #expect(reading.support == "sur 41 km prévus")
        #expect(reading.count == "2 sorties sur 5")
    }

    @Test func aMissingTargetIsNotAZero() {
        #expect(WeekReading(week: week("2026-W41", target: nil)).support == nil)
        #expect(WeekReading(week: week("2026-W41", target: 0)).support == "pas de distance prévue")
        let zero = WeekReading(week: week("2026-W41", done: 0, runs: (0, 0)))
        #expect(zero.figure == "0")
        #expect(zero.count == "Aucune sortie, environ 41 km restants")
    }

    @Test func aWeekToComeLeadsWithItsPlan() {
        let reading = WeekReading(week: week("2026-W43", done: 0, runs: (0, 5), strength: (0, 2)))
        #expect(reading.tense == .upcoming)
        #expect(reading.planned)
        #expect(reading.figure == "41")
        #expect(reading.support == "prévus")
        #expect(reading.count == "5 sorties et 2 renfos prévus")
        let unknown = WeekReading(week: week("2026-W43", done: 0, target: nil, runs: (0, 1), strength: (0, 0)))
        #expect(unknown.figure == nil)
        #expect(unknown.phrase == "Distance pas encore prévue")
        #expect(unknown.count == "1 sortie prévue")
    }

    @Test func aWeekAcrossTheNewYearIsAWeekToCome() {
        #expect(WeekReading(week: week("2027-W01", current: "2026-W53")).tense == .upcoming)
        #expect(WeekReading(week: week("2026-W53", current: "2027-W01")).tense == .closed)
    }

    @Test func anISOWeekStartsOnItsMonday() {
        #expect(Day.monday(of: "2026-W41")?.text == "2026-10-05")
        #expect(Day.monday(of: "2026-W53")?.text == "2026-12-28")
        #expect(Day.monday(of: "2027-W01")?.text == "2027-01-04")
        #expect(Day.monday(of: "2025-W01")?.text == "2024-12-30")
        #expect(Day.monday(of: "2025-W53") == nil)
        #expect(Day.monday(of: "2026-41") == nil)
        #expect(Day.weekNumber(of: "2026-W07") == 7)
    }

    @Test func theDatesSayTheYearOnlyWhenItIsNotObvious() {
        let reference = Day("2026-10-09")!
        #expect(weekDates(monday: Day("2026-10-05")!, reference: reference) == "5 au 11 octobre")
        #expect(weekDates(monday: Day("2026-09-28")!, reference: reference) == "28 sept. au 4 octobre")
        #expect(weekDates(monday: Day("2026-12-28")!, reference: reference) == "28 déc. 2026 au 3 janvier 2027")
        #expect(weekDates(monday: Day("2025-10-06")!, reference: reference) == "6 au 12 octobre 2025")
    }
}
