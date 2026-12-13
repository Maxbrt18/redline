import Foundation

extension Day {
    /// The Monday of an ISO week named as the API names it (`YYYY-Www`); nil for another text
    /// or a week the year does not have.
    public static func monday(of label: String) -> Day? {
        guard let match = label.wholeMatch(of: /(\d{4})-W(\d{2})/),
              let year = Int(match.1), let week = Int(match.2), week >= 1
        else { return nil }
        var iso = Calendar(identifier: .iso8601)
        iso.timeZone = TimeZone(identifier: "UTC")!
        guard let date = iso.date(from: DateComponents(hour: 12, weekday: 2, weekOfYear: week, yearForWeekOfYear: year))
        else { return nil }
        let monday = Day(date, calendar: iso)
        return monday.isoWeek == label ? monday : nil
    }

    /// The week's number in its year, from its label: 41 for `2026-W41`.
    public static func weekNumber(of label: String) -> Int? {
        label.wholeMatch(of: /\d{4}-W(\d{2})/).flatMap { Int($0.1) }
    }
}

/// A week's dates in words: « 5 au 11 octobre », « 28 sept. au 4 octobre » across two
/// months. The year is said when the week straddles two years, or lies in another year than
/// the reference day.
public func weekDates(monday: Day, reference: Day) -> String {
    let sunday = monday.adding(6)
    let french = Date.FormatStyle(timeZone: TimeZone(identifier: "UTC")!).locale(Locale(identifier: "fr_FR"))
    if monday.year != sunday.year {
        return "\(monday.date.formatted(french.day().month(.abbreviated).year())) au "
            + sunday.date.formatted(french.day().month(.wide).year())
    }
    let end = monday.year == reference.year ? french.day().month(.wide) : french.day().month(.wide).year()
    if monday.month == sunday.month {
        return "\(monday.day) au \(sunday.date.formatted(end))"
    }
    return "\(monday.date.formatted(french.day().month(.abbreviated))) au \(sunday.date.formatted(end))"
}

/// What a week's head says, from its totals: one figure with its words, then one line that
/// counts. A week to come leads with what is planned; a week begun or closed with what is
/// run. Nothing is computed that the totals do not hold: no share, no verdict, and an
/// overshoot of the planned distance is a fact like any other.
public struct WeekReading: Equatable, Sendable {
    public enum Tense: Sendable { case closed, current, upcoming }

    public let tense: Tense
    /// The figure, formatted; nil when the head leads with a phrase instead.
    public let figure: String?
    /// The figure is a plan, not a fact.
    public let planned: Bool
    /// The words beside the figure: « sur 41 km prévus », « prévus ».
    public let support: String?
    /// The phrase that leads when there is no figure to give.
    public let phrase: String?
    /// The count of outings, and what remains while the week is open.
    public let count: String?

    public init(week: Notebook.WeekView) {
        let totals = week.totals
        tense = week.week < week.current ? .closed : week.week == week.current ? .current : .upcoming
        let target = totals.kmTarget
        switch tense {
        case .upcoming:
            planned = true
            if let target, target > 0 {
                figure = Numbers.text(target)
                support = "prévus"
                phrase = nil
            } else {
                figure = nil
                support = nil
                phrase = target == nil ? "Distance pas encore prévue" : "Pas de distance prévue"
            }
            count = Self.plannedCount(runs: totals.runsPlanned, strength: totals.strengthPlanned)
        case .closed, .current:
            planned = false
            figure = Numbers.text(totals.kmDone)
            support = target.map { $0 > 0 ? "sur \(Numbers.text($0)) km prévus" : "pas de distance prévue" }
            phrase = nil
            var parts = [Self.doneCount(done: totals.runsDone, planned: totals.runsPlanned)]
            if tense == .current, let target, target > totals.kmDone {
                let left = (target - totals.kmDone).rounded()
                if left >= 1 { parts.append("environ \(Numbers.text(left, digits: 0)) km restants") }
            }
            count = parts.joined(separator: ", ")
        }
    }

    /// « 2 sorties sur 5 », « 1 sortie », « Aucune sortie ».
    static func doneCount(done: Int, planned: Int) -> String {
        let head = done == 0 && planned == 0 ? "Aucune sortie" : "\(done) \(done > 1 ? "sorties" : "sortie")"
        return planned > 0 ? "\(head) sur \(planned)" : head
    }

    /// « 5 sorties et 2 renfos prévus », « 1 sortie prévue », nil when nothing is planned.
    static func plannedCount(runs: Int, strength: Int) -> String? {
        let runWords = runs > 0 ? "\(runs) \(runs > 1 ? "sorties" : "sortie")" : nil
        let strengthWords = strength > 0 ? "\(strength) \(strength > 1 ? "renfos" : "renfo")" : nil
        switch (runWords, strengthWords) {
        case let (run?, strength?): return "\(run) et \(strength) prévus"
        case let (run?, nil): return "\(run) \(runs > 1 ? "prévues" : "prévue")"
        case let (nil, strength?): return "\(strength) \(strength.hasSuffix("s") ? "prévus" : "prévu")"
        case (nil, nil): return nil
        }
    }
}
