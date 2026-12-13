#if DEBUG
import Foundation
import RedlineKit

/// `-RedlineRace` with the demo, one or more of these, separated by commas: `matched` gives
/// the cycle's goal the race's name and date; `week`, `day` and `past` move the race to six
/// days ahead, to today and to yesterday; `none` leaves milestones without a dated race;
/// `noPace` drops the agreed pace; `flat` and `noProfile` flatten or empty the profile;
/// `night` starts at night and finishes after midnight; `mixed` scores capabilities on
/// different scales and dates; `exact` gives the model no error. Values are fictional.
nonisolated enum DemoRace {
    private static let fixtureDay = "2026-11-26"
    private static let name = "Trail des Crêtes"

    private static var flags: Set<String> {
        Set((UserDefaults.standard.string(forKey: "RedlineRace") ?? "").split(separator: ",").map(String.init))
    }

    static func variant(_ fixture: String, of data: Data) -> Data {
        let flags = flags
        guard !flags.isEmpty else { return data }
        var data = data
        if let day = moved(flags), var text = String(data: data, encoding: .utf8) {
            text = text.replacingOccurrences(of: fixtureDay, with: day.date.text)
            data = Data(text.utf8)
        }
        guard var object = DemoJSON.object(data) else { return data }
        switch fixture {
        case "race": race(&object, flags)
        case "race-plan": object["plan"] = plan(object["plan"], flags); night(&object, flags)
        case "today": object["race"] = flags.contains("none") ? NSNull() : race(object["race"], flags)
        case "plan" where flags.contains("matched"):
            object["goal"] = ["name": name, "date": moved(flags)?.date.text ?? fixtureDay]
        default: return data
        }
        return DemoJSON.data(object)
    }

    /// The race's day when a flag moves it, with its days left.
    private static func moved(_ flags: Set<String>) -> (date: Day, days: Int)? {
        let reference = DemoWeeks.reference
        if flags.contains("week") { return (reference.adding(6), 6) }
        if flags.contains("day") { return (reference, 0) }
        if flags.contains("past") { return (reference.adding(-1), -1) }
        return nil
    }

    private static func race(_ object: inout [String: Any], _ flags: Set<String>) {
        if flags.contains("none") {
            object["race"] = NSNull()
            object["plan"] = NSNull()
            var milestones = DemoJSON.list(object["milestones"]).filter { $0["kind"] as? String != "race" }
            milestones.append(["date": DemoWeeks.reference.adding(2).text, "label": "Sortie longue", "kind": "session", "km": 18])
            object["milestones"] = milestones
        } else {
            object["race"] = race(object["race"], flags)
            object["plan"] = plan(object["plan"], flags)
        }
        if flags.contains("night") {
            object["milestones"] = DemoJSON.list(object["milestones"]).map { item in
                guard item["kind"] as? String == "race" else { return item }
                var item = item
                item["start_time"] = "21:30"
                return item
            }
        }
        if flags.contains("mixed") {
            object["capabilities"] = [
                ["label": "Genou", "icon": "run", "score": 3, "scale": 5, "number": 5, "evaluated_on": "2026-10-04"],
                ["label": "Descente longue et technique", "icon": "descent", "score": 2, "scale": 4, "number": 6,
                 "evaluated_on": "2026-09-20"],
                ["label": "Ravitaillement", "icon": "food", "score": 4, "scale": 5, "number": 7, "evaluated_on": "2026-10-04"],
            ]
        }
    }

    private static func race(_ value: Any?, _ flags: Set<String>) -> Any {
        guard var race = value as? [String: Any] else { return value ?? NSNull() }
        if flags.contains("matched") { race["name"] = name }
        if let moved = moved(flags) { race["days"] = moved.days }
        if flags.contains("night") { race["start_time"] = "21:30" }
        return race
    }

    private static func plan(_ value: Any?, _ flags: Set<String>) -> Any {
        guard var plan = value as? [String: Any] else { return value ?? NSNull() }
        if flags.contains("noPace") { plan["pace_s_per_km"] = NSNull() }
        if flags.contains("exact") { plan["model_error"] = [0.0, 0.0] }
        if flags.contains("noProfile") { plan["profile"] = [[Double]]() }
        if flags.contains("flat") {
            plan["profile"] = (plan["profile"] as? [[Double]] ?? []).map { [$0.first ?? 0, 320] }
            plan["climbs"] = [Any]()
            plan["dplus_m"] = 12
            plan["dminus_m"] = 12
            plan["dplus_band_m"] = NSNull()
        }
        if flags.contains("night"), let start = plan["start"] as? String {
            plan["start"] = String(start.prefix(10)) + "T21:30"
        }
        return plan
    }

    /// The forecast of a night start: every passage's hours from the start to one in the
    /// morning, under a night sky. The finish at the agreed pace falls after them, so that
    /// a faster pace brings its forecast and a slower one takes it away.
    private static func night(_ object: inout [String: Any], _ flags: Set<String>) {
        guard flags.contains("night"), let passages = (object["weather"] as? [Any])?.count,
              let start = (object["plan"] as? [String: Any])?["start"] as? String, let day = Day(String(start.prefix(10)))
        else { return }
        let hours = (21...25).map { hour in
            let date = hour < 24 ? day : day.adding(1)
            return ["time": String(format: "%@T%02d:00", date.text, hour % 24), "temp": 4 - (hour - 21), "feels": 1 - (hour - 21),
                    "rain": 0, "wind": 8, "code": 0, "day": false] as [String: Any]
        }
        object["weather"] = Array(repeating: hours, count: passages)
    }
}
#endif
