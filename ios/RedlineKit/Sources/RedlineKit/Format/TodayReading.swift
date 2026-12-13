import Foundation

/// What Today shows first and in which order it asks, decided once from Today's view: the
/// head and the page read the same answer. Nothing here sorts by a French label or a list
/// position; sessions keep their ids and questions their typed ids and dates.
public struct TodayReading: Sendable {
    /// What leads the page.
    public enum Lead: Sendable, Equatable {
        /// A run still to do. `held` when a question in Messenger comes before it.
        case run(Notebook.SessionItem, held: Bool)
        /// Today's run, recorded.
        case recorded(Notebook.SessionItem, Notebook.Fact)
        /// A strength session, when no run leads.
        case strength(Notebook.SessionItem)
        /// No session waits today.
        case off(Off)
    }

    /// Why no session leads.
    public enum Off: Sendable, Equatable {
        /// A day without a session in a written week.
        case rest
        /// Everything planned today is settled.
        case finished
        /// The programme cannot be read as written: its message says why.
        case unwritten(String)
    }

    /// A question of Today, with what places it in time.
    public enum Ask: Sendable, Hashable, Identifiable {
        case morning([Notebook.WakeAsk], Notebook.DailyAsk?)
        case cells(Notebook.CellsAsk)
        case heart(Notebook.HrAsk)
        case match(Notebook.MatchAsk)

        public var id: String {
            switch self {
            case .morning(let wakes, let daily): "morning:" + (wakes.map(\.id) + [daily?.id].compactMap { $0 }).joined(separator: "|")
            case .cells(let ask): ask.id
            case .heart(let ask): ask.id
            case .match(let ask): ask.id
            }
        }

        /// The day the question is about.
        public var date: String? {
            switch self {
            case .morning(let wakes, let daily): wakes.first?.date ?? daily?.date
            case .cells(let ask): ask.date
            case .heart(let ask): ask.date
            case .match(let ask): ask.date
            }
        }
    }

    public let lead: Lead
    /// Today's other sessions, runs before strength, each once.
    public let others: [Notebook.SessionItem]
    /// The questions about today, in the order they are asked: the morning, which session an
    /// activity was, the debrief of the run recorded today, then the rest of today's.
    public let current: [Ask]
    /// The questions about an earlier day, the most recent first.
    public let earlier: [Ask]
    /// The earliest later day that holds training, and everything planned that day.
    public let next: [Notebook.SessionItem]
    /// The plan's own message when it waits for an answer or a check: said before anything
    /// that could contradict it.
    public let planMessage: String?

    public init(_ today: Notebook.TodayView) {
        let live = today.sessions.filter { $0.kind != "rest" }
        let ran = live.last { !$0.strength && $0.done && $0.run != nil }
        let lead: Lead
        if today.plan.status == "invalid" {
            lead = .off(.unwritten(today.plan.message))
        } else if let main = live.first(where: { !$0.strength && $0.open }) {
            lead = .run(main, held: main.status == "held")
        } else if let ran, let fact = ran.run {
            lead = .recorded(ran, fact)
        } else if let strength = live.first(where: { $0.strength && $0.open }) {
            lead = .strength(strength)
        } else {
            lead = .off(live.isEmpty ? .rest : .finished)
        }
        self.lead = lead
        let leadID = lead.item?.id
        let rest = live.filter { $0.id != leadID }
        others = rest.filter { !$0.strength } + rest.filter(\.strength)
        planMessage = ["awaiting", "stale"].contains(today.plan.status) && !today.plan.message.isEmpty
            ? today.plan.message : nil
        next = Self.next(after: today)

        let own = Set(live.filter { $0.done && !$0.strength }.compactMap { $0.run.map { "cell:\($0.observationId)" } })
        var current: [Ask] = []
        var earlier: [Ask] = []
        let wakes = today.asks.compactMap { if case .wake(let wake) = $0 { wake } else { nil } }
        let daily = today.asks.lazy.compactMap { if case .daily(let daily) = $0 { daily } else { nil } }.first
        if !wakes.isEmpty || daily != nil { current.append(.morning(wakes, daily)) }
        var matches: [Ask] = [], owned: [Ask] = [], remaining: [Ask] = []
        for ask in today.asks {
            let item: Ask
            switch ask {
            case .match(let match): item = .match(match)
            case .cells(let cells): item = .cells(cells)
            case .hr(let heart): item = .heart(heart)
            case .wake, .daily, .unknown: continue
            }
            guard let date = item.date, date >= today.date else {
                earlier.append(item)
                continue
            }
            switch item {
            case .match: matches.append(item)
            case .cells(let cells) where own.contains(cells.id): owned.append(item)
            default: remaining.append(item)
            }
        }
        // The lead's own debrief before another run's of the same day.
        let leadCell = lead.fact.map { "cell:\($0.observationId)" }
        owned.sort { ($0.id == leadCell ? 0 : 1) < ($1.id == leadCell ? 0 : 1) }
        self.current = current + matches + owned + remaining
        self.earlier = earlier.enumerated()
            .sorted { ($0.element.date ?? "", -$0.offset) > ($1.element.date ?? "", -$1.offset) }
            .map(\.element)
    }

    /// The earliest later day with a session still to do, read from tomorrow, the next days
    /// and further ahead, each session once.
    private static func next(after today: Notebook.TodayView) -> [Notebook.SessionItem] {
        var seen: Set<String> = []
        let later = (today.tomorrow.sessions + today.tomorrow.next + today.ahead).filter { item in
            guard item.date > today.date, item.kind != "rest", item.open, !seen.contains(item.id) else { return false }
            seen.insert(item.id)
            return true
        }
        guard let day = later.map(\.date).min() else { return [] }
        let items = later.filter { $0.date == day }
        return items.filter { !$0.strength } + items.filter(\.strength)
    }
}

extension TodayReading.Lead {
    /// The session that leads, when one does.
    public var item: Notebook.SessionItem? {
        switch self {
        case .run(let item, _), .recorded(let item, _), .strength(let item): item
        case .off: nil
        }
    }

    /// The run recorded today, when it leads.
    public var fact: Notebook.Fact? {
        if case .recorded(_, let fact) = self { fact } else { nil }
    }
}

/// A run's prescription as Today reads it: one figure that leads, the words that qualify it,
/// then the other limits and aims, each with its sign and unit. A duration ceiling leads,
/// then a distance aim, then a distance ceiling; an aim never reads as a ceiling.
public struct TodayPrescription: Equatable, Sendable {
    /// The figure, its prime held to it: `55′`, `12`.
    public let value: String
    /// The unit set on the figure's baseline, when it has one.
    public let unit: String?
    /// What the figure is: « au maximum », « visés ».
    public let qualifier: String
    /// The figure as VoiceOver says it: « 55 minutes ».
    public let spoken: String
    /// The other limits and aims: « FC ≤ 157 bpm », « 12 km visés ».
    public let others: [String]

    public init?(targets: Notebook.Targets, planned: [String] = []) {
        var others: [String] = []
        // A coincident aim and ceiling read once, keeping the binding limit.
        let aim = targets.distanceTargetKm == targets.distanceCapKm ? nil : targets.distanceTargetKm
        if let minutes = targets.durationCapMin {
            value = "\(minutes)′"
            unit = nil
            qualifier = "au maximum"
            spoken = "\(minutes) minutes"
            if let aim { others.append("\(SessionWords.km(aim)) visés") }
            if let cap = targets.distanceCapKm { others.append("≤\u{00A0}\(SessionWords.km(cap))") }
        } else if let aim {
            value = Numbers.text(aim)
            unit = "km"
            qualifier = "visés"
            spoken = "\(Numbers.text(aim)) kilomètres"
            if let cap = targets.distanceCapKm { others.append("≤\u{00A0}\(SessionWords.km(cap))") }
        } else if let cap = targets.distanceCapKm {
            value = Numbers.text(cap)
            unit = "km"
            qualifier = "au maximum"
            spoken = "\(Numbers.text(cap)) kilomètres"
        } else {
            return nil
        }
        if let heart = Self.heart(targets: targets, planned: planned) { others.append(heart) }
        self.others = others
    }

    /// Only the typed limit supplies a ceiling. A zone label can also include a range in bpm.
    public static func heart(targets: Notebook.Targets, planned: [String]) -> String? {
        guard let cap = targets.hrCapBpm else { return planned.first { zoneCode($0) != nil } }
        let limit = "FC ≤\u{00A0}\(cap)\u{00A0}bpm"
        guard let code = planned.lazy.compactMap(zoneCode).first else { return limit }
        return "\(limit), \(code)"
    }

    /// Validate a complete zone measure from the plan, such as Z2 or Z1-Z2, 130-157 bpm.
    /// The displayed code carries no inferred heart rate or training advice.
    public static func zoneCode(_ measure: String) -> String? {
        guard let match = measure.wholeMatch(of: /\s*(Z[1-5])(?:\s*[-–]\s*(Z[1-5]))?(?:,?\s+\d+\s*[-–]\s*\d+\s+bpm)?\s*/)
        else { return nil }
        return String(match.1) + (match.2.map { "–\($0)" } ?? "")
    }
}

/// The optional spoken detail of a date in Today's calendar.
public enum StripMeasure: Equatable, Sendable {
    case done(String)
    case planned(String)
    case rest
    /// A day that holds a session without a measure: its short name when the server gives one.
    case unknown(String?)

    public init(_ day: Notebook.StripDay) {
        if let done = day.doneKm {
            self = .done(Numbers.text(done))
        } else if let planned = day.plannedKm {
            self = .planned(SessionWords.km(planned))
        } else if let label = day.plannedLabel, !label.isEmpty {
            self = .planned(SessionWords.plan(label))
        } else if day.rest {
            self = .rest
        } else {
            self = .unknown(day.abbr.isEmpty ? nil : day.abbr)
        }
    }

    /// What VoiceOver says of the day after its date.
    public var spoken: String {
        switch self {
        case .done(let km): "\(Numbers.spoken(km)) kilomètres faits"
        case .planned(let plan): "prévu \(Numbers.spoken(plan))"
        case .rest: "repos"
        case .unknown(let abbr): abbr.map { "\($0), sans mesure" } ?? "sans mesure"
        }
    }
}

public extension Notebook.TodayView {
    /// The notebook issues one strength offer for the day's first unsettled routine.
    /// Other rows must never start that same routine or open a stale offer.
    var guidedStrengthID: String? {
        guard case .ready(let offer) = strength, offer.date == date, plan.status != "invalid" else { return nil }
        let due = sessions.first { $0.date == date && $0.strength && $0.open }
        return due?.status == "held" ? nil : due?.id
    }
}

private extension Notebook.SessionItem {
    var strength: Bool { kind == "strength" }
    var done: Bool { status == "done" }
    /// Still to do today: neither settled nor called off.
    var open: Bool { !["done", "cancelled"].contains(status) }
    var run: Notebook.Fact? {
        if case .fact(let fact) = fact { fact } else { nil }
    }
}
