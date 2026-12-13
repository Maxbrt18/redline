#if DEBUG
import Foundation
import RedlineKit

/// What each `-RedlineCase` changes in the notebook, applied after the fixture's ordinary
/// variants: the smallest witness of a state the designs must hold. Values are fictional.
nonisolated enum DemoCase {
    /// The read's answer under the case; nil keeps it as it is.
    static func apply(_ notebook: DemoScenario.Case, to route: DemoRoute, _ object: [String: Any],
                      answered: [String: Set<String>]) -> DemoBody? {
        var object = object
        let reference = DemoWeeks.reference
        let ownWeek = route.family == "week" && object["week"] as? String == reference.isoWeek
        switch (notebook, route.fixture) {
        case (.strengthOnly, "today"):
            object["sessions"] = DemoJSON.list(object["sessions"]).filter { $0["kind"] as? String == "strength" }
            DemoDay.planStrip(&object, workout: "strength")
            object["asks"] = [Any]()
            object["extra"] = [Any]()
        case (.held, "today"), (.held, "week") where ownWeek:
            object["sessions"] = runsOfTheDay(object) { session in session["status"] = "held" }
        case (.questions, "today"):
            DemoDay.finishRun(&object)
            object["asks"] = DemoQuestions.asks(date: object["date"] as? String ?? reference.text, answered: answered)
        case (.empty, "today"):
            object["pain"] = ["cap": painCap(object), "zones": [Any]()]
            object["race"] = NSNull()
            object["totals"] = withoutPainPeaks(object["totals"])
            // Without a watched zone nothing asks for a zone's pain.
            object["asks"] = [Any]()
        case (.empty, "week"):
            object["totals"] = withoutPainPeaks(object["totals"])
        case (.empty, "weeks"):
            object["weeks"] = [Any]()
        case (.empty, "injury"):
            return DemoBody(status: 404, object: ["error": "Aucune zone suivie."])
        case (.empty, "race"):
            object = ["race": NSNull(), "plan": NSNull(), "milestones": [Any](), "capabilities": [Any]()]
        case (.empty, "plan"):
            object["cycle"] = NSNull()
            object["proposal"] = NSNull()
            object["goal"] = NSNull()
            object["horizon"] = [Any]()
            object["changes"] = [Any]()
        case (.gaps, "today"):
            object["pain"] = DemoGaps.todayPain(cap: painCap(object))
        case (.gaps, "week") where ownWeek:
            if var totals = object["totals"] as? [String: Any] {
                totals["pain_peaks"] = DemoGaps.peaks
                object["totals"] = totals
            }
        case (.gaps, "weeks"):
            object["weeks"] = DemoGaps.weeks
        case (.gaps, "injury"):
            object = DemoGaps.injury(zone: route.query["zone"])
        case (.wide, "today"), (.wide, "week") where ownWeek:
            DemoWide.apply(&object)
        case (.dense, "week") where ownWeek:
            DemoDense.apply(&object)
        default:
            return nil
        }
        return DemoBody(status: 200, object: object)
    }

    /// The runs of the reference day changed by `change`, the other sessions as they are.
    static func runsOfTheDay(_ object: [String: Any], _ change: (inout [String: Any]) -> Void) -> [[String: Any]] {
        DemoJSON.list(object["sessions"]).map { session in
            guard session["kind"] as? String == "run", session["date"] as? String == DemoWeeks.reference.text else { return session }
            var session = session
            change(&session)
            return session
        }
    }

    private static func painCap(_ today: [String: Any]) -> Double {
        (today["pain"] as? [String: Any])?["cap"] as? Double ?? DemoQuestions.cap
    }

    private static func withoutPainPeaks(_ totals: Any?) -> Any {
        guard var totals = totals as? [String: Any] else { return totals ?? NSNull() }
        totals["pain_peaks"] = [Any]()
        return totals
    }
}

/// `-RedlineCase questions`: today's run done with its debrief, and an older run's debrief
/// asking fields of the same names. A pain above the cap waits for a confirmation; the fuel
/// formats are a multiple choice. An answer moves its own question on at the next read.
nonisolated enum DemoQuestions {
    static let cap = 2.0
    static let current = "cell:\(DemoDay.run.observation)"
    static let older = "cell:demo-older-run"

    static func asks(date: String, answered: [String: Set<String>]) -> [[String: Any]] {
        let painValues = stride(from: 0.0, through: 4.0, by: 0.5).map { $0 }
        let before = Day(date)?.adding(-2).text ?? date
        let asked: [(id: String, date: String, kind: String, km: Double, minutes: Int, fields: [String])] = [
            (current, date, "easy", DemoDay.run.km, 48, ["pain:knee", "rpe", "fuel_formats"]),
            (older, before, "long", 16.2, 104, ["pain:knee", "rpe"]),
        ]
        return asked.compactMap { ask in
            let open = ask.fields.filter { !(answered[ask.id]?.contains($0) ?? false) }
            guard !open.isEmpty else { return nil }
            return ["id": ask.id, "type": "cells", "date": ask.date, "kind": ask.kind, "km": ask.km, "fields": open,
                    "labels": ["pain:knee": "Genou"], "total": ask.fields.count, "duration_min": ask.minutes,
                    "pain_values": painValues, "pain_cap": cap]
        }
    }

    /// The question and the field an answer's key names (`<question id>:<field>`).
    static func split(_ key: String) -> (ask: String, field: String)? {
        for ask in [current, older] where key.hasPrefix(ask + ":") {
            return (ask, String(key.dropFirst(ask.count + 1)))
        }
        return nil
    }

    /// Whether the value alerts the coach: a pain above the cap does, nothing else.
    static func alerts(field: String, value: Any?) -> Bool {
        field.hasPrefix("pain:") && (value as? Double ?? 0) > cap
    }
}

/// `-RedlineCase gaps`: uneven closed weeks, nil and zero targets, a missing week and a
/// real zero; two watched zones, an unknown peak between known ones, and pains above 3 on
/// a five-level scale.
nonisolated enum DemoGaps {
    private static let reference = DemoWeeks.reference

    /// The week `back` weeks before the reference one, and its Monday.
    private static func week(_ back: Int) -> (label: String, monday: Day) {
        let monday = DemoWeeks.monday(of: reference.isoWeek)?.adding(-7 * back) ?? reference.adding(-7 * back)
        return (monday.isoWeek, monday)
    }

    static var weeks: [[String: Any]] {
        let closed: [(back: Int, done: Double, target: Double?)] = [
            (1, 41.3, 40), (2, 12.0, nil), (4, 0, 30), (5, 52.6, 0), (6, 18.4, 36),
        ]
        return closed.map { row in
            let week = week(row.back)
            return ["week": week.label, "monday": week.monday.text, "km_done": row.done,
                    "km_target": row.target ?? NSNull(), "review": NSNull()]
        }
    }

    static var peaks: [[String: Any]] {
        [["zone": "knee", "label": "Genou", "peak": 0.0], ["zone": "ankle", "label": "Cheville", "peak": 1.5]]
    }

    static func todayPain(cap: Double) -> [String: Any] {
        let (previous, current) = (week(1).label, reference.isoWeek)
        return ["cap": cap, "zones": [
            ["zone": "knee", "label": "Genou", "weeks": [["week": previous, "peak": 4.0], ["week": current, "peak": 0.0]]],
            ["zone": "ankle", "label": "Cheville", "weeks": [["week": previous, "peak": NSNull()], ["week": current, "peak": 1.5]]],
        ]]
    }

    /// The zone asked for, else the first; `(weeks back, weekday from 0, pain, long)` per point.
    static func injury(zone: String?) -> [String: Any] {
        let zones = [("knee", "Genou"), ("ankle", "Cheville")]
        let (slug, label) = zones.first { $0.0 == zone } ?? zones[0]
        let points: [(back: Int, day: Int, pain: Double, long: Bool)]
        let peaks: [(back: Int, peak: Double?, n: Int)]
        if slug == "knee" {
            points = [(3, 2, 1.0, false), (1, 1, 2.0, false), (1, 5, 4.0, true), (0, 1, 0.0, false)]
            peaks = [(3, 1.0, 1), (2, nil, 0), (1, 4.0, 2), (0, 0.0, 1)]
        } else {
            points = [(2, 3, 2.0, false), (0, 1, 1.5, false)]
            peaks = [(3, nil, 0), (2, 2.0, 1), (1, nil, 0), (0, 1.5, 1)]
        }
        return [
            "zone": slug, "label": label, "zones": zones.map { ["zone": $0.0, "label": $0.1] }, "cap": DemoQuestions.cap,
            "start": week(3).monday.text, "today": reference.text, "week": reference.isoWeek,
            "points": points.map { point in
                ["date": week(point.back).monday.adding(point.day).text, "pain": point.pain,
                 "kind": point.long ? "long" : "easy", "long": point.long]
            },
            "wakes": [["date": week(1).monday.adding(6).text, "pain": 1.5], ["date": reference.adding(-1).text, "pain": 0.0]],
            "weeks": peaks.map { row in
                ["week": week(row.back).label, "peak": row.peak ?? NSNull(), "n": row.n, "wake": NSNull()]
            },
            "missing": [week(2).monday.adding(2).text],
            "scale": [(1, "Pas gênante."), (2, "Présente, sans gêner la foulée."), (3, "Gêne la foulée."),
                      (4, "Oblige à ralentir."), (5, "Oblige à arrêter.")].map { ["value": Double($0.0), "text": $0.1] },
        ]
    }
}

/// `-RedlineCase wide`: long words and large figures, and a second run in the day.
nonisolated enum DemoWide {
    static func apply(_ object: inout [String: Any]) {
        var sessions: [[String: Any]] = []
        for session in DemoCase.runsOfTheDay(object, { session in
            session["title"] = "Sortie longue vallonnée avec relances au train de course"
            session["note"] = "Pars doucement sur les dix premiers kilomètres, garde les relances pour les montées du milieu "
                + "et reviens au calme sur le plat : si le genou parle avant la mi-parcours, raccourcis sans attendre."
            session["planned"] = ["≤2 h 45", "RPE 3-4", "Z1-Z2, 130-157 bpm", "D+ 1 250 m"]
            session["targets"] = ["duration_cap_min": 165, "hr_cap_bpm": 157]
            session["start_time"] = "07:30"
            session["location"] = "Forêt domaniale, parking du carrefour des Quatre-Chênes"
        }) {
            sessions.append(session)
            guard session["kind"] as? String == "run", session["date"] as? String == DemoWeeks.reference.text,
                  !sessions.contains(where: { $0["id"] as? String == "demo-second-run" }) else { continue }
            var second = session
            second["id"] = "demo-second-run"
            second["title"] = "Footing de récupération en fin de journée, très facile"
            second["note"] = NSNull()
            second["planned"] = ["≤40 min", "RPE 2"]
            second["targets"] = ["duration_cap_min": 40]
            second["start_time"] = "18:45"
            second["location"] = NSNull()
            sessions.append(second)
        }
        object["sessions"] = sessions
        if var totals = object["totals"] as? [String: Any] {
            totals["km_done"] = 142.8
            totals["km_target"] = 168
            totals["dplus"] = 3480
            object["totals"] = totals
        }
        object["strip"] = DemoJSON.list(object["strip"]).map { day in
            guard day["date"] as? String == DemoWeeks.reference.text else { return day }
            var day = day
            day["planned_label"] = "≤2 h 45"
            day["planned_km"] = 38.5
            return day
        }
    }
}
/// A full week of training: five runs, two strength sessions, a double day done and one
/// to come, two rests, today among them. Its totals add up its own sessions.
nonisolated enum DemoDense {
    static func apply(_ week: inout [String: Any]) {
        let sessions = DemoJSON.list(week["sessions"])
        guard let run = sessions.first(where: { $0["status"] as? String == "done" }),
              let planned = sessions.first(where: { $0["kind"] as? String == "run" && $0["status"] as? String == "planned" }),
              let strength = sessions.first(where: { $0["kind"] as? String == "strength" })
        else { return }
        let monday = (week["monday"] as? String).flatMap(Day.init) ?? DemoWeeks.reference
        func day(_ offset: Int) -> String { monday.adding(offset).text }
        func done(_ base: [String: Any], id: String, offset: Int, title: String, workout: String, km: Double,
                  minutes: Int, over: [String]) -> [String: Any] {
            var session = base
            session["id"] = id
            session["date"] = day(offset)
            session["title"] = title
            session["workout"] = workout
            if var fact = base["fact"] as? [String: Any] {
                fact["observation_id"] = "dense-\(id)"
                fact["date"] = day(offset)
                fact["kind"] = workout
                fact["km"] = km
                fact["duration_min"] = minutes
                fact["over"] = over
                fact["started_at"] = "\(day(offset))T07:10:00+02:00"
                session["fact"] = fact
            }
            return session
        }
        var threshold = done(run, id: "dense-wed-threshold", offset: 2, title: "Seuil, 3 × 10 min", workout: "threshold",
                             km: 10.2, minutes: 55, over: [])
        threshold["planned"] = ["3 × 10 min au seuil", "récupération 2 min"]
        threshold["targets"] = ["duration_cap_min": 60]
        var strengthDone = strength
        strengthDone["id"] = "dense-wed-strength"
        strengthDone["date"] = day(2)
        strengthDone["status"] = "done"
        strengthDone["fact"] = ["duration_min": 25, "pains": [Any](), "over": [Any]()]
        strengthDone["entry_id"] = "dense-strength-report"
        // Today rests: the week's next session is on Saturday, a double day.
        var saturday = planned
        saturday["id"] = "dense-sat-easy"
        saturday["date"] = day(5)
        saturday["targets"] = ["duration_cap_min": 45, "hr_cap_bpm": 157]
        saturday["planned"] = ["≤45 min", "RPE 2-3", "Z1-Z2, 130-157 bpm"]
        var saturdayStrength = strength
        saturdayStrength["id"] = "dense-sat-strength"
        saturdayStrength["date"] = day(5)
        var long = planned
        long["id"] = "dense-sun-long"
        long["date"] = day(6)
        long["title"] = "Sortie longue, vallonnée"
        long["workout"] = "long"
        long["targets"] = ["distance_target_km": 16]
        long["planned"] = ["16 km", "RPE 3", "Z2"]
        long["note"] = "Les côtes au train, sans forcer."
        week["sessions"] = [
            run,
            threshold, strengthDone,
            done(run, id: "dense-thu-easy", offset: 3, title: "EF, permis accompagné", workout: "easy", km: 6.8,
                 minutes: 40, over: []),
            saturday, saturdayStrength,
            long,
        ]
        if var totals = week["totals"] as? [String: Any] {
            let km = 8.35 + 10.2 + 6.8
            totals["km_done"] = km
            totals["km_target"] = 48
            totals["runs_done"] = 3
            totals["runs_planned"] = 5
            totals["strength_done"] = 1
            totals["strength_planned"] = 2
            totals["dplus"] = 140
            week["totals"] = totals
        }
    }
}
#endif
