#if DEBUG
import Foundation

/// `-RedlineSession quality` or `long` with the demo turns the session fixture into a session
/// read in full: a key session with its trace, repetitions, zones, previous one and a debrief
/// still open; or a long steady run with its kilometres, a stop and a climb.
nonisolated enum DemoSession {
    static func variant(of data: Data) -> Data {
        guard let name = UserDefaults.standard.string(forKey: "RedlineSession"),
              var session = DemoJSON.object(data) else { return data }
        switch name {
        case "quality": quality(&session)
        case "long": long(&session)
        default: return data
        }
        return DemoJSON.data(session)
    }

    private static let bounds = [128, 142, 156, 170]

    private static func quality(_ session: inout [String: Any]) {
        session["kind"] = "quality"
        session["workout"] = "threshold"
        session["title"] = "Seuil"
        session["quality"] = true
        var fact = session["fact"] as? [String: Any] ?? [:]
        fact["kind"] = "quality"
        fact["km"] = 9.62
        fact["duration_min"] = 52
        fact["moving_s"] = 3060.0
        fact["hr_avg"] = 151
        fact["hr_max"] = 171
        fact["cadence"] = 176
        fact["dplus"] = 64
        fact["rpe"] = NSNull()
        fact["enjoyment"] = NSNull()
        fact["pains"] = [[String: Any]]()
        fact["over"] = [String]()
        fact["reserve"] = NSNull()
        session["fact"] = fact
        session["plan"] = [
            "targets": ["distance_target_km": 10],
            "note": "Échauffement de 15 minutes très facile, puis trois fois huit minutes au seuil, deux minutes de "
                + "trot entre les répétitions. Garde la dernière au même rythme que les deux premières : la séance "
                + "vise la régularité, pas la vitesse. Retour au calme de dix minutes, et note la douleur au réveil.",
            "key": NSNull(),
        ] as [String: Any]
        session["ask"] = [
            "id": "cell:demo", "fields": ["rpe", "reserve"], "labels": [String: String](), "total": 2,
            "duration_min": 52, "pain_values": [Double](), "pain_cap": 2,
        ] as [String: Any]
        let reps: [(Double, Double)] = [(900, 1380), (1500, 1980), (2100, 2580)]
        session["phases"] = [
            phase("warmup", 0, 900, hr: 132), phase("rep", 900, 1380, hr: 163),
            phase("recovery", 1380, 1500, hr: 141), phase("rep", 1500, 1980, hr: 165),
            phase("recovery", 1980, 2100, hr: 143), phase("rep", 2100, 2580, hr: 167),
            phase("cooldown", 2580, 3060, hr: 136),
        ]
        session["reps"] = reps.enumerated().map { index, span in
            [
                "time_s": span.1 - span.0, "dist_m": 1720 + 20 * index, "pace_s": 279 - 2 * index,
                "hr": 163 + 2 * index, "cadence": 182, "dplus": 6, "kind": "rep", "start": span.0, "end": span.1,
                "n": index + 1, "hr_drop": 24 - 2 * index,
            ] as [String: Any]
        }
        session["reading"] = ["last": 275, "fastest_before": 277, "slowest_before": 279, "final_acceleration": false]
        session["series"] = series(duration: 3060, reps: reps, stops: [], climb: false)
        session["hr_bounds"] = bounds
        session["zones"] = ["max": 186, "seconds": [420, 960, 240, 1380, 60]]
        session["previous"] = [
            "date": "2026-09-29", "km": 9.1, "hr_avg": 153, "rpe": 6, "pains": [[String: Any]](),
            "enjoyment": 7, "rep_dplus": 6, "rep_hr": 166,
        ] as [String: Any]
        session["weather"] = ["temp": 14, "feels_like": 13, "humidity": 70, "wind": 9, "wbgt": NSNull(),
                              "conditions": "nuageux"] as [String: Any]
        session["gear"] = ["name": "Route, paire 2", "km": 412, "retire_at_km": 800, "status": "active"] as [String: Any]
    }

    private static func long(_ session: inout [String: Any]) {
        session["kind"] = "long"
        session["workout"] = "long"
        session["title"] = "Sortie longue"
        var fact = session["fact"] as? [String: Any] ?? [:]
        fact["kind"] = "long"
        fact["km"] = 18.4
        fact["duration_min"] = 112
        fact["moving_s"] = 6540.0
        fact["hr_avg"] = 146
        fact["dplus"] = 210
        fact["over"] = [String]()
        session["fact"] = fact
        session["plan"] = ["targets": ["distance_target_km": 18, "hr_cap_bpm": 150], "note": NSNull(),
                           "key": NSNull()] as [String: Any]
        session["km"] = (1...19).map { km in
            let last = km == 19
            return [
                "n": km, "dist_m": last ? 400 : 1000, "moving_s": last ? 146 : 352 + (km % 4) * 3,
                "pace_s": 352 + (km % 4) * 3 + (km > 14 ? 6 : 0), "hr": 139 + km / 2, "cadence": 172,
                "dplus": km % 3 == 0 ? 30 : 4, "dminus": km % 3 == 1 ? 28 : 3,
            ] as [String: Any]
        }
        session["stops"] = ["count": 2, "total_s": 150, "longest_s": 110, "longest_km": 11]
        session["drift"] = ["first": 142, "second": 150]
        session["series"] = series(duration: 6540, reps: [], stops: [[3900, 4010]], climb: true)
        session["hr_bounds"] = bounds
        session["zones"] = ["max": 186, "seconds": [600, 4200, 1600, 140, 0]]
    }

    private static func phase(_ kind: String, _ start: Double, _ end: Double, hr: Int) -> [String: Any] {
        ["time_s": end - start, "dist_m": Int((end - start) / 0.36), "pace_s": 360, "hr": hr, "cadence": 170,
         "dplus": 4, "kind": kind, "start": start, "end": end]
    }

    /// A heart rate every thirty seconds that climbs in the repetitions and stops in a stop.
    private static func series(duration: Int, reps: [(Double, Double)], stops: [[Int]], climb: Bool) -> [String: Any] {
        let times = Array(stride(from: 0, through: duration, by: 30))
        let hearts: [Any] = times.map { time -> Any in
            if stops.contains(where: { $0[0]...$0[1] ~= time }) { return NSNull() }
            if reps.contains(where: { $0.0...$0.1 ~= Double(time) }) { return 161 + time % 7 }
            return 134 + min(time / 400, 12) + time % 5
        }
        let altitudes: [Any] = times.map { time -> Any in
            climb ? 180 + 40 * sin(Double(time) / Double(duration) * 3 * .pi) : 120.0
        }
        return [
            "t": times, "duration": duration, "hr": hearts, "alt": climb ? altitudes : NSNull(),
            "bands": reps.map { [$0.0, $0.1] }, "stops": stops,
        ] as [String: Any]
    }
}
#endif
