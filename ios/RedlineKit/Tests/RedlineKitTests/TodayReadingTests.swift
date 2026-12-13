import Foundation
import Testing
@testable import RedlineKit

@Suite("Today's reading")
struct TodayReadingTests {
    /// The fictional Today fixture, changed by `change` before it is decoded.
    private func today(_ change: (inout [String: Any]) -> Void = { _ in }) throws -> Notebook.TodayView {
        let url = try #require(Bundle.module.url(forResource: "today", withExtension: "json", subdirectory: "Fixtures"))
        var object = try #require(try JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: Any])
        change(&object)
        return try JSONDecoder().decode(Notebook.TodayView.self, from: JSONSerialization.data(withJSONObject: object))
    }

    private func sessions(_ object: [String: Any]) -> [[String: Any]] {
        object["sessions"] as? [[String: Any]] ?? []
    }

    private func session(_ id: String, date: String, kind: String = "run", status: String = "planned",
                         targets: [String: Any] = [:]) -> [String: Any] {
        ["id": id, "date": date, "title": id, "kind": kind, "workout": kind == "strength" ? "strength" : "easy",
         "status": status, "start_time": NSNull(), "location": NSNull(), "note": NSNull(), "planned": [String](),
         "fact": NSNull(), "entry_id": NSNull(), "transition": NSNull(), "change": NSNull(), "targets": targets,
         "key": NSNull()]
    }

    private func cells(_ id: String, date: String) -> [String: Any] {
        ["id": id, "type": "cells", "date": date, "kind": "easy", "km": 8.0, "fields": ["rpe"], "labels": [String: String](),
         "total": 1, "duration_min": 48, "pain_values": [0, 1, 2], "pain_cap": 2]
    }

    private func fact(_ observation: String, date: String) -> [String: Any] {
        ["observation_id": observation, "kind": "easy", "date": date, "km": 8.35, "duration_min": 48, "hr_avg": 150.0,
         "rpe": NSNull(), "pains": [Any](), "enjoyment": NSNull(), "dplus": NSNull(), "started_at": NSNull(), "over": [String]()]
    }

    @Test func aPlannedRunLeadsAndStrengthFollows() throws {
        let reading = TodayReading(try today())
        guard case .run(let run, let held) = reading.lead else { Issue.record("a run should lead"); return }
        #expect(run.kind == "run")
        #expect(!held)
        #expect(reading.others.map(\.kind) == ["strength"])
    }

    @Test func aHeldRunStillLeadsAndSaysSo() throws {
        let reading = TodayReading(try today { object in
            object["sessions"] = sessions(object).map { session in
                var session = session
                if session["kind"] as? String == "run" { session["status"] = "held" }
                return session
            }
        })
        guard case .run(_, let held) = reading.lead else { Issue.record("the held run should lead"); return }
        #expect(held)
        #expect(reading.others.count == 1)
    }

    @Test func strengthLeadsWhenItIsTheOnlySession() throws {
        let reading = TodayReading(try today { object in
            object["sessions"] = sessions(object).filter { $0["kind"] as? String == "strength" }
        })
        guard case .strength(let item) = reading.lead else { Issue.record("strength should lead"); return }
        #expect(item.kind == "strength")
        #expect(reading.others.isEmpty)
    }

    @Test func anInvalidProgrammeIsNeitherRestNorAnInstruction() throws {
        let reading = TodayReading(try today { object in
            object["plan"] = ["status": "invalid", "message": "Le programme est en cours de réécriture."]
        })
        #expect(reading.lead == .off(.unwritten("Le programme est en cours de réécriture.")))
        #expect(reading.others.count == 2)
    }

    @Test func aCancelledRunIsNotAnInstruction() throws {
        let reading = TodayReading(try today { object in
            object["sessions"] = sessions(object).map { session in
                var session = session
                if session["kind"] as? String == "run" { session["status"] = "cancelled" }
                return session
            }
        })
        guard case .strength = reading.lead else { Issue.record("strength should lead"); return }
        #expect(reading.others.map(\.status) == ["cancelled"])
    }

    @Test func aSingleStrengthOfferHasOneEligibleLaunchTarget() throws {
        let day = try today { object in
            let date = object["date"] as? String ?? ""
            object["sessions"] = [session("done", date: date, kind: "strength", status: "done"),
                                  session("first", date: date, kind: "strength"),
                                  session("second", date: date, kind: "strength")]
        }
        #expect(day.guidedStrengthID == "first")
        let stale = try today { object in
            var strength = object["strength"] as? [String: Any] ?? [:]
            strength["date"] = "2026-10-08"
            object["strength"] = strength
        }
        #expect(stale.guidedStrengthID == nil)
    }

    @Test func todaysDebriefComesBeforeAnOlderOneWhichStaysEarlier() throws {
        let reading = TodayReading(try today { object in
            let date = object["date"] as? String ?? ""
            object["sessions"] = sessions(object).map { session in
                guard session["kind"] as? String == "run" else { return session }
                var session = session
                session["status"] = "done"
                session["fact"] = fact("own", date: date)
                return session
            }
            object["asks"] = [cells("cell:older", date: "2026-10-07"), cells("cell:other", date: date),
                              cells("cell:own", date: date),
                              ["id": "wake:knee", "type": "wake", "zone": "knee", "label": "Genou", "date": date,
                               "after_effort": false, "levels": [Any]()]]
        })
        guard case .recorded(_, let fact) = reading.lead else { Issue.record("the run should be recorded"); return }
        #expect(fact.observationId == "own")
        #expect(reading.current.map(\.id) == ["morning:wake:knee", "cell:own", "cell:other"])
        #expect(reading.earlier.map(\.id) == ["cell:older"])
    }

    @Test func anOlderQuestionNeverBecomesCurrentBecauseARunIsPlanned() throws {
        let reading = TodayReading(try today())
        #expect(reading.current.isEmpty)
        #expect(reading.earlier.map(\.date) == ["2026-10-07"])
    }

    @Test func theNextTrainingDayHoldsAllItsSessionsOnce() throws {
        let reading = TodayReading(try today { object in
            object["sessions"] = [Any]()
            object["asks"] = [Any]()
            let strength = session("sat-renfo", date: "2026-10-10", kind: "strength")
            let run = session("sun-long", date: "2026-10-11", targets: ["distance_target_km": 16])
            let restDay = session("sat-rest", date: "2026-10-10", kind: "rest")
            let done = session("sat-done", date: "2026-10-10", status: "done")
            object["tomorrow"] = ["date": "2026-10-10", "plan": "valid", "sessions": [restDay, strength, done], "next": [run]]
            object["ahead"] = [run, strength, session("sat-run", date: "2026-10-10")]
        })
        #expect(reading.lead == .off(.rest))
        #expect(reading.next.map(\.id) == ["sat-run", "sat-renfo"])
    }

    @Test func aFinishedDayIsNotARest() throws {
        let reading = TodayReading(try today { object in
            object["sessions"] = sessions(object).filter { $0["kind"] as? String == "strength" }.map { session in
                var session = session
                session["status"] = "done"
                return session
            }
        })
        #expect(reading.lead == .off(.finished))
        #expect(reading.others.count == 1)
    }

    @Test func theDurationCapLeadsAsAMaximumAndKeepsTheWeeksFigure() throws {
        let targets = Notebook.Targets(distanceTargetKm: 9, distanceCapKm: nil, durationCapMin: 55, hrCapBpm: 157,
                                       carbsTargetGH: nil)
        let prescription = try #require(TodayPrescription(targets: targets))
        #expect(prescription.value == "55′")
        #expect(prescription.qualifier == "au maximum")
        #expect(prescription.spoken == "55 minutes")
        #expect(prescription.others == ["9\u{00A0}km visés", "FC ≤\u{00A0}157\u{00A0}bpm"])
        // The strip's plan for the same session keeps its sign and the same figure.
        let strip = Notebook.StripDay(date: "2026-10-09", letter: "V", abbr: "EF", today: true, doneKm: nil, plannedKm: nil,
                                      plannedLabel: "≤55′", long: false, rest: false)
        #expect(StripMeasure(strip) == .planned("≤\u{00A0}55′"))
    }

    @Test func anEasyRunShowsTheCapAndZoneOnce() throws {
        let run = try #require(try today().sessions.first { $0.workout == "easy" })
        let reading = try #require(TodayPrescription(targets: run.targets, planned: run.planned))
        #expect(reading.value == "55′")
        #expect(reading.qualifier == "au maximum")
        #expect(reading.others == ["FC ≤\u{00A0}157\u{00A0}bpm, Z1–Z2"])
    }

    @Test func aZoneIsOnlyAFormattedMeasureAndCannotSetTheHeartLimit() {
        let targets = Notebook.Targets(hrCapBpm: 151)
        let plan = ["RPE 2-3", "Z2 143-157 bpm"]
        #expect(TodayPrescription.heart(targets: targets, planned: plan) == "FC ≤\u{00A0}151\u{00A0}bpm, Z2")
        #expect(TodayPrescription.heart(targets: .init(), planned: plan) == "Z2 143-157 bpm")
        #expect(TodayPrescription.heart(targets: .init(), planned: ["RPE 2-3"]) == nil)
        #expect(TodayPrescription.zoneCode("Z1 – Z2") == "Z1–Z2")
        #expect(TodayPrescription.zoneCode("Z2 after the warmup") == nil)
        #expect(TodayPrescription.zoneCode("Z7") == nil)
    }

    @Test func anAimEqualToItsCapKeepsTheLimitOnce() throws {
        let targets = Notebook.Targets(distanceTargetKm: 8, distanceCapKm: 8)
        let reading = try #require(TodayPrescription(targets: targets))
        #expect(reading.value == "8" && reading.qualifier == "au maximum")
        #expect(reading.others.isEmpty)
    }

    @Test func aDistanceAimIsNeverReadAsACeiling() throws {
        let aim = try #require(TodayPrescription(targets: Notebook.Targets(distanceTargetKm: 12, distanceCapKm: 14,
                                                                           durationCapMin: nil, hrCapBpm: nil, carbsTargetGH: nil)))
        #expect(aim.value == "12" && aim.unit == "km" && aim.qualifier == "visés")
        #expect(aim.others == ["≤\u{00A0}14\u{00A0}km"])
        let cap = try #require(TodayPrescription(targets: Notebook.Targets(distanceTargetKm: nil, distanceCapKm: 14,
                                                                           durationCapMin: nil, hrCapBpm: nil, carbsTargetGH: nil)))
        #expect(cap.qualifier == "au maximum")
        #expect(TodayPrescription(targets: Notebook.Targets(distanceTargetKm: nil, distanceCapKm: nil, durationCapMin: nil,
                                                            hrCapBpm: 150, carbsTargetGH: nil)) == nil)
    }

    @Test func plannedKilometresAreDistinctFromADateOrDuration() {
        let day = Notebook.StripDay(date: "2026-10-11", letter: "D", abbr: "SL", today: false, doneKm: nil,
                                   plannedKm: 16.5, plannedLabel: nil, long: true, rest: false)
        #expect(StripMeasure(day) == .planned(SessionWords.km(16.5)))
        #expect(StripMeasure(day).spoken == "prévu 16,5\u{00A0}km")
    }

    @Test func theStripKeepsAZeroAndTellsRestFromUnknown() {
        func day(done: Double? = nil, rest: Bool = false, abbr: String = "EF") -> Notebook.StripDay {
            Notebook.StripDay(date: "2026-10-06", letter: "M", abbr: abbr, today: false, doneKm: done, plannedKm: nil,
                              plannedLabel: nil, long: false, rest: rest)
        }
        #expect(StripMeasure(day(done: 0)) == .done("0"))
        #expect(StripMeasure(day(rest: true, abbr: "repos")) == .rest)
        #expect(StripMeasure(day()) == .unknown("EF"))
    }
}
