#if DEBUG
import Foundation
import RedlineKit

/// The demo's calendar. The bundled notebook is about one day, the date of the Today
/// fixture; a week asked by its label is the week fixture moved to that week, its typed
/// dates shifted and its state made coherent with the reference day. Opaque ids, words and
/// the other fixtures keep their dates.
nonisolated enum DemoWeeks {
    /// The day the bundled notebook is about, read once before any variant.
    static let reference: Day = DemoJSON.fixture("today").flatMap { ($0["date"] as? String).flatMap(Day.init) } ?? Day(.now)

    /// The Monday of an ISO week label (`YYYY-Www`).
    static func monday(of label: String) -> Day? {
        let parts = label.split(separator: "-W").compactMap { Int($0) }
        guard parts.count == 2 else { return nil }
        var iso = Calendar(identifier: .iso8601)
        iso.timeZone = TimeZone(identifier: "UTC")!
        guard let date = iso.date(from: DateComponents(weekday: 2, weekOfYear: parts[1], yearForWeekOfYear: parts[0]))
        else { return nil }
        let monday = Day(date, calendar: iso)
        return monday.isoWeek == label ? monday : nil
    }

    /// The week the app asked for. The horizon example keeps its outlook at its own week.
    static func week(_ label: String) -> [String: Any]? {
        if DemoPlan.horizon, let outlook = DemoJSON.fixture("week-outlook"), outlook["week"] as? String == label {
            return outlook
        }
        guard var week = DemoJSON.fixture("week"),
              let from = (week["monday"] as? String).flatMap(Day.init), let monday = monday(of: label)
        else { return nil }
        let offset = days(from: from, to: monday)
        guard offset != 0 else { return week }
        let current = week["current"] as? String ?? reference.isoWeek
        // ISO labels of four-digit years order as text.
        let future = label > current
        week["week"] = label
        week["monday"] = monday.text
        week["sessions"] = DemoJSON.list(week["sessions"]).map { session in
            var session = shifted(session, by: offset, keys: ["date"])
            if future {
                session["status"] = "planned"
                session["fact"] = NSNull()
                session["entry_id"] = NSNull()
            } else if var fact = session["fact"] as? [String: Any] {
                fact = shifted(fact, by: offset, keys: ["date", "started_at"])
                session["fact"] = fact
            }
            return session
        }
        week["extra"] = future ? [] : DemoJSON.list(week["extra"]).map { shifted($0, by: offset, keys: ["date"]) }
        week["pending"] = future ? [] : DemoJSON.list(week["pending"]).map { shifted($0, by: offset, keys: ["date"]) }
        week["strip"] = DemoJSON.list(week["strip"]).map { day in
            var day = shifted(day, by: offset, keys: ["date"])
            day["today"] = false
            if future { day["done_km"] = NSNull() }
            return day
        }
        if future, var totals = week["totals"] as? [String: Any] {
            for key in ["km_done", "runs_done", "dplus", "strength_done", "load"] { totals[key] = 0 }
            totals["pain_peaks"] = [Any]()
            week["totals"] = totals
        }
        for key in ["review", "next", "outlook"] { week[key] = NSNull() }
        return week
    }

    /// The Today of the day before, as a device that last refreshed then keeps it: the
    /// fields dated today move to the previous day.
    static func previousDay(_ today: [String: Any]) -> [String: Any] {
        guard let text = today["date"] as? String, let day = Day(text) else { return today }
        let before = day.adding(-1).text
        var today = today
        today["date"] = before
        today["sessions"] = DemoJSON.list(today["sessions"]).map { item in
            item["date"] as? String == text ? shifted(item, by: -1, keys: ["date"]) : item
        }
        today["asks"] = DemoJSON.list(today["asks"]).map { ask in
            ask["date"] as? String == text ? shifted(ask, by: -1, keys: ["date"]) : ask
        }
        today["strip"] = DemoJSON.list(today["strip"]).map { day in
            var day = day
            day["today"] = day["date"] as? String == before
            return day
        }
        if var tomorrow = today["tomorrow"] as? [String: Any] {
            tomorrow["date"] = text
            tomorrow["sessions"] = [Any]()
            tomorrow["next"] = [Any]()
            today["tomorrow"] = tomorrow
        }
        return today
    }

    /// Moves the dates under `keys` by `offset` days; a date and time keeps its time.
    static func shifted(_ object: [String: Any], by offset: Int, keys: Set<String>) -> [String: Any] {
        var object = object
        for key in keys {
            guard let text = object[key] as? String, let day = Day(String(text.prefix(10))) else { continue }
            object[key] = day.adding(offset).text + text.dropFirst(10)
        }
        return object
    }

    static func days(from start: Day, to end: Day) -> Int {
        Int((end.date.timeIntervalSince(start.date) / 86_400).rounded())
    }
}

/// The bundled fixtures as JSON objects, for the variants to change before the real types
/// decode them.
nonisolated enum DemoJSON {
    static func fixture(_ name: String) -> [String: Any]? {
        Bundle.main.url(forResource: name, withExtension: "json").flatMap { object(try? Data(contentsOf: $0)) }
    }

    static func object(_ data: Data?) -> [String: Any]? {
        data.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]
    }

    static func data(_ object: Any) -> Data {
        (try? JSONSerialization.data(withJSONObject: object)) ?? Data("null".utf8)
    }

    static func list(_ value: Any?) -> [[String: Any]] {
        value as? [[String: Any]] ?? []
    }
}
#endif
