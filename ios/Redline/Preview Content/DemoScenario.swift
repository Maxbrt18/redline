#if DEBUG
import Foundation
import RedlineKit

/// What a demo launch reproduces, read once from the launch arguments. `-RedlineLoad` sets
/// how the transport answers in time, `-RedlineCase` what the notebook holds; the last three
/// switches act only with the cases they name. Without them the demo answers as it always did.
nonisolated struct DemoScenario: Sendable {
    enum Load: String, Sendable {
        case slow, warm, offline, failure, partial, raceOrder
    }

    enum Case: String, Sendable {
        case strengthOnly, held, questions, empty, gaps, wide, signedOut, dense
    }

    let load: Load?
    let notebook: Case?
    /// `-RedlinePreviousDay YES`, with `warm` or `offline`: the Today kept on the device is
    /// the previous day's, under its own date.
    let previousDay: Bool
    /// `-RedlineRejectOnce YES`, with `questions`: the first answer is refused.
    let rejectOnce: Bool
    /// `-RedlineFailAfterAnswer YES`, with `questions`: the first Today read after an
    /// accepted answer fails, the next one shows the answer taken.
    let failAfterAnswer: Bool
    /// `-RedlinePlan horizon`: the cycles forecast after the current one.
    let horizon: Bool

    static let launch = DemoScenario(defaults: .standard)

    init(defaults: UserDefaults) {
        load = defaults.string(forKey: "RedlineLoad").flatMap(Load.init)
        notebook = defaults.string(forKey: "RedlineCase").flatMap(Case.init)
        previousDay = defaults.bool(forKey: "RedlinePreviousDay")
        rejectOnce = notebook == .questions && defaults.bool(forKey: "RedlineRejectOnce")
        failAfterAnswer = notebook == .questions && defaults.bool(forKey: "RedlineFailAfterAnswer")
        horizon = defaults.string(forKey: "RedlinePlan") == "horizon"
    }

    /// Each requested ISO week gets its own week, the horizon's outlook at its own week;
    /// without a new switch every label shares the week fixture, as before.
    var weeksByLabel: Bool { load != nil || notebook != nil || horizon }

    /// The device starts with the notebook's last answers kept.
    var seedsCache: Bool { load == .warm || load == .offline }

    /// How the transport answers one read. `index` ranks it among the reads of the same
    /// request, `turn` among those of its route family, both from 0.
    func timing(of route: DemoRoute, index: Int, turn: Int) -> DemoTiming {
        let family = route.family
        switch load {
        case nil:
            return DemoTiming(milliseconds: 300)
        case .slow:
            let delay = switch family {
            case "injury": 1600
            case "race": 2200
            case "weather": 1500
            default: 800
            }
            return DemoTiming(milliseconds: delay)
        case .warm:
            // The kept answer is on screen at once; the refresh comes later.
            return DemoTiming(milliseconds: route.uncached ? 300 : 1500)
        case .offline:
            return DemoTiming(milliseconds: 200, outcome: .unreachable)
        case .failure:
            return index == 0 ? DemoTiming(milliseconds: 500, outcome: .unavailable) : DemoTiming(milliseconds: 300)
        case .partial:
            switch family {
            case "injury" where index == 0: return DemoTiming(milliseconds: 900, outcome: .unavailable)
            case "race": return DemoTiming(milliseconds: 2400)
            case "weather": return DemoTiming(milliseconds: 300, outcome: .null)
            default: return DemoTiming(milliseconds: 300)
            }
        case .raceOrder:
            // Each read of a family finishes after the next one; the third fails late.
            if turn == 2 { return DemoTiming(milliseconds: 2000, outcome: .unreachable) }
            return DemoTiming(milliseconds: turn.isMultiple(of: 2) ? 1600 : 250)
        }
    }
}

/// How the transport answers one read: after how long, and with what.
nonisolated struct DemoTiming: Sendable {
    enum Outcome: Sendable {
        /// The notebook's answer.
        case serve
        /// No answer at all, as without a network.
        case unreachable
        /// The server says it cannot answer now.
        case unavailable
        /// A valid JSON `null`.
        case null
    }

    let delay: Duration
    var outcome = Outcome.serve

    init(milliseconds: Int, outcome: Outcome = .serve) {
        delay = .milliseconds(milliseconds)
        self.outcome = outcome
    }
}

/// A request to the demo, as the notebook API names its routes.
nonisolated struct DemoRoute: Sendable {
    let write: Bool
    /// The path after `/notebook-api`; a strength route is its single segment.
    let parts: [String]
    let query: [String: String]

    init(_ request: URLRequest) {
        let url = request.url!
        let components = url.pathComponents.dropFirst()
        parts = Array(components.first == "notebook-api" ? components.dropFirst() : components)
        // The strength session is fetched by a POST that carries its link's token.
        write = request.httpMethod == "POST" && parts != ["strength-session"]
        let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? []
        query = Dictionary(items.map { ($0.name, $0.value ?? "") }, uniquingKeysWith: { _, last in last })
    }

    init(get parts: String...) {
        write = false
        self.parts = parts
        query = [:]
    }

    var family: String { parts.first ?? "" }
    var path: String { parts.joined(separator: "/") }

    /// The request whole, query included: what the demo counts reads by.
    var key: String {
        ([path] + query.sorted { $0.key < $1.key }.map { "\($0.key)=\($0.value)" }).joined(separator: "?")
    }

    /// The routes whose answer the client never keeps: forecasts and the open proposal.
    var uncached: Bool { family == "weather" || path == "plan/proposal" }

    /// The bundled fixture a read answers with.
    var fixture: String {
        if path == "plan/proposal" { return "plan-proposal" }
        if family == "entries" && parts.count > 1 { return "entry" }
        return family
    }
}

/// The one owner of what changes while a demo runs: how many times each request was read,
/// and the questions path's answers. Concurrent requests reach it one at a time.
actor DemoLedger {
    enum Answer {
        case accepted(alert: Bool)
        case refused
        /// Not a question of the scenario: the plain demo answer.
        case unknown
    }

    private var reads: [String: Int] = [:]
    private var turns: [String: Int] = [:]
    /// The fields answered so far, by question id.
    private(set) var answered: [String: Set<String>] = [:]
    private var refused = false
    private var acceptedOnce = false
    private var todayFails = false

    /// This read's rank among those of the same request and of its family.
    func count(_ route: DemoRoute) -> (index: Int, turn: Int) {
        let index = reads[route.key, default: 0]
        let turn = turns[route.family, default: 0]
        reads[route.key] = index + 1
        turns[route.family] = turn + 1
        return (index, turn)
    }

    /// Records an answer of the questions path; the alert says what the value truly does.
    func answer(_ body: Data?, scenario: DemoScenario) -> Answer {
        guard scenario.notebook == .questions,
              let sent = body.flatMap({ try? JSONSerialization.jsonObject(with: $0) }) as? [String: Any],
              let key = sent["ask"] as? String, let (ask, field) = DemoQuestions.split(key)
        else { return .unknown }
        if scenario.rejectOnce && !refused {
            refused = true
            return .refused
        }
        answered[ask, default: []].insert(field)
        if scenario.failAfterAnswer && !acceptedOnce { todayFails = true }
        acceptedOnce = true
        return .accepted(alert: DemoQuestions.alerts(field: field, value: sent["value"]))
    }

    /// Whether this Today read is the one that fails after an accepted answer.
    func takeTodayFailure() -> Bool {
        defer { todayFails = false }
        return todayFails
    }
}
#endif
