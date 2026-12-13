#if DEBUG
import Foundation
import RedlineKit
import Synchronization

/// The notebook of the tests' fictional athlete, served from the bundled contract fixtures:
/// `-RedlineDemo YES` at launch opens every screen without a server. Debug builds only.
/// `DemoScenario` lists the switches that reproduce a load, a failure or a state.
enum DemoNotebook {
    static func session() -> NotebookSession {
        let scenario = DemoScenario.launch
        let server = try! Server(host: "demo.invalid")
        let strength = FileManager.default.temporaryDirectory.appending(path: "demo-strength")
        return NotebookSession(server: server, store: DemoTokenStore(connected: scenario.notebook != .signedOut),
                               cache: scenario.seedsCache ? DemoCache.seeded(for: scenario) : nil,
                               transport: DemoTransport(scenario: scenario, ledger: DemoLedger()),
                               strengthStore: FileStrengthProgressStore(directory: strength))
    }

    /// The day the bundled notebook is about: the Today fixture's date, before any variant.
    /// The real clock still times what the app saves, counts and expires.
    nonisolated static var referenceDay: Day { DemoWeeks.reference }

    /// The week the reorganisation fixture is about.
    static var reorganizedWeek: String {
        let url = Bundle.main.url(forResource: "reorganize", withExtension: "json")
        let view = url.flatMap { try? JSONDecoder().decode(Notebook.ReorganizeView.self, from: Data(contentsOf: $0)) }
        return view?.week ?? Day(.now).isoWeek
    }
}

/// Answers each route with the fixture of the same name; `session/<id>` shares one fixture
/// and every archive is `entry`. A week label shares the week fixture too, unless a scenario
/// switch asks for each week its own. A write is accepted and changes nothing, except an
/// answer of the questions case. Every strength link opens the `strength-session` fixture,
/// and its report is accepted. Writes are never delayed past 300 ms, so never reordered.
nonisolated struct DemoTransport: HTTPTransport {
    let scenario: DemoScenario
    let ledger: DemoLedger

    func data(for request: URLRequest) async throws -> (Data, URLResponse) {
        let route = DemoRoute(request)
        if route.write { return try await write(route, request) }
        let (index, turn) = await ledger.count(route)
        let timing = scenario.timing(of: route, index: index, turn: turn)
        try await Task.sleep(for: timing.delay)
        switch timing.outcome {
        case .unreachable:
            throw URLError(.notConnectedToInternet)
        case .unavailable:
            return reply(request, DemoBody(status: 503, object: ["error": "Le carnet ne répond pas pour l’instant. Réessaie."]))
        case .null:
            return reply(request, DemoBody(status: 200, data: Data("null".utf8)))
        case .serve:
            if route.family == "today", await ledger.takeTodayFailure() { throw URLError(.networkConnectionLost) }
            return reply(request, DemoFixtures.read(route, scenario: scenario, answered: await ledger.answered))
        }
    }

    private func write(_ route: DemoRoute, _ request: URLRequest) async throws -> (Data, URLResponse) {
        try await Task.sleep(for: .milliseconds(300))
        if scenario.load == .offline { throw URLError(.notConnectedToInternet) }
        switch route.path {
        case "strength-report":
            return reply(request, DemoBody(status: 201, object: ["status": "accepted"]))
        case "devices":
            return reply(request, DemoBody(status: 200, object: ["device": "demo-device"]))
        case "answer":
            switch await ledger.answer(request.httpBody, scenario: scenario) {
            case .accepted(let alert):
                return reply(request, DemoBody(status: 200, object: ["status": "ok", "alert": alert]))
            case .refused:
                return reply(request, DemoBody(status: 503, object: ["error": "Réponse non gardée : le carnet était occupé. Réessaie."]))
            case .unknown:
                break
            }
        default:
            break
        }
        // A write answers as the service does: a revision, the variants, or done.
        let name = switch route.path {
        case "reorganize/take", "proposals/take": "revised"
        case "reorganize", "answer", "launch": route.path
        default: "done"
        }
        let body = DemoFixtures.bundled(name)
        guard name == "reorganize", body.status == 200 else { return reply(request, body) }
        return reply(request, DemoBody(status: 200, data: DemoFixtures.weekSessions(in: body.data)))
    }

    private func reply(_ request: URLRequest, _ body: DemoBody) -> (Data, URLResponse) {
        (body.data, HTTPURLResponse(url: request.url!, statusCode: body.status, httpVersion: nil, headerFields: nil)!)
    }
}

/// One answer of the demo: its status and its JSON.
nonisolated struct DemoBody: Sendable {
    let status: Int
    let data: Data

    init(status: Int, data: Data) {
        self.status = status
        self.data = data
    }

    init(status: Int, object: Any) {
        self.init(status: status, data: DemoJSON.data(object))
    }
}

/// The answer of a read: the fixture, its `-RedlineDay`, `-RedlinePlan`, `-RedlineSession` and
/// `-RedlineRace` variants, the week asked for, then the case. Every changed answer is decoded
/// by the app's own types before it is served, so a variant that breaks the contract stops the
/// demo at once.
nonisolated enum DemoFixtures {
    static let missing = DemoBody(status: 404, object: ["error": "Pas de démo pour cette page."])

    static func bundled(_ name: String) -> DemoBody {
        let url = Bundle.main.url(forResource: DemoPlan.fixture(for: name), withExtension: "json")
        return url.flatMap { try? Data(contentsOf: $0) }.map { DemoBody(status: 200, data: $0) } ?? missing
    }

    static func read(_ route: DemoRoute, scenario: DemoScenario, answered: [String: Set<String>]) -> DemoBody {
        let name = route.fixture
        var body = bundled(name)
        guard body.status == 200 else { return body }
        if name == "today" { body = DemoBody(status: 200, data: DemoDay.variant(of: body.data)) }
        if name == "plan" { body = DemoBody(status: 200, data: DemoPlan.variant(of: body.data)) }
        if name == "session" { body = DemoBody(status: 200, data: DemoSession.variant(of: body.data)) }
        if name == "reorganize" { body = DemoBody(status: 200, data: weekSessions(in: body.data)) }
        if ["race", "race-plan", "today", "plan"].contains(name) {
            body = DemoBody(status: 200, data: DemoRace.variant(name, of: body.data))
        }
        if name == "week", scenario.weeksByLabel, route.parts.count > 1 {
            guard let week = DemoWeeks.week(route.parts[1]) else { return missing }
            body = DemoBody(status: 200, object: week)
        }
        if let notebook = scenario.notebook, let object = DemoJSON.object(body.data),
           let changed = DemoCase.apply(notebook, to: route, object, answered: answered) {
            body = changed
        }
        check(body, name: name)
        return body
    }

    /// The reorganisation's days hold the week fixture's sessions, so that the editor and
    /// Week show the same days: a session of the week missing from a future day is added, and
    /// a day the written week leaves empty is a rest, as Week reads it.
    static func weekSessions(in data: Data) -> Data {
        guard var view = DemoJSON.object(data), let week = DemoJSON.fixture("week") else { return data }
        let sessions = DemoJSON.list(week["sessions"])
        view["days"] = DemoJSON.list(view["days"]).map { day in
            var day = day
            if DemoJSON.list(day["sessions"]).isEmpty, view["written"] as? Bool == true { day["rest"] = true }
            guard day["past"] as? Bool == false, let date = day["date"] as? String else { return day }
            var held = DemoJSON.list(day["sessions"])
            for session in sessions where session["date"] as? String == date
                && !held.contains(where: { $0["id"] as? String == session["id"] as? String }) {
                held.append(["id": session["id"] ?? "", "title": session["title"] ?? "", "kind": session["kind"] ?? "",
                             "workout": session["workout"] ?? "", "figure": ""])
            }
            day["sessions"] = held
            if !held.isEmpty { day["rest"] = false }
            return day
        }
        return DemoJSON.data(view)
    }

    /// Decodes an answer with the type its route declares.
    static func check(_ body: DemoBody, name: String) {
        guard body.status == 200 else { return }
        let decoder = JSONDecoder()
        let readable = switch name {
        case "today": (try? decoder.decode(Notebook.TodayView.self, from: body.data)) != nil
        case "week": (try? decoder.decode(Notebook.WeekView.self, from: body.data)) != nil
        case "weeks": (try? decoder.decode(Notebook.WeeksView.self, from: body.data)) != nil
        case "injury": (try? decoder.decode(Notebook.InjuryView.self, from: body.data)) != nil
        case "race": (try? decoder.decode(Notebook.RaceView.self, from: body.data)) != nil
        case "race-plan": (try? decoder.decode(Notebook.RacePlanView.self, from: body.data)) != nil
        case "plan": (try? decoder.decode(Notebook.PlanView.self, from: body.data)) != nil
        case "session": (try? decoder.decode(Notebook.SessionView.self, from: body.data)) != nil
        default: true
        }
        assert(readable, "The demo's \(name) answer does not decode as the app's type")
    }
}

/// `-RedlineLoad warm` and `offline`: the device starts with the root screens' last answers,
/// kept under the client's own keys in the demo's temporary folder, saved a while ago by
/// the real clock. Forecasts and the open proposal are never kept, as on a device.
nonisolated enum DemoCache {
    static func seeded(for scenario: DemoScenario) -> FileResponseCache {
        let directory = FileManager.default.temporaryDirectory.appending(path: "demo-notebook-cache")
        try? FileManager.default.removeItem(at: directory)
        let cache = FileResponseCache(directory: directory)
        let reference = DemoWeeks.reference.isoWeek
        let clock = Day(.now).isoWeek
        var seeds: [(key: String, route: DemoRoute)] = [
            (Endpoint.today.cacheKey, DemoRoute(get: "today")),
            (Endpoint.plan.cacheKey, DemoRoute(get: "plan")),
            (Endpoint.week(reference).cacheKey, DemoRoute(get: "week", reference)),
            (Endpoint.weeks.cacheKey, DemoRoute(get: "weeks")),
            (Endpoint.injury().cacheKey, DemoRoute(get: "injury")),
            (Endpoint.race.cacheKey, DemoRoute(get: "race")),
        ]
        // Until Programme opens on the reference week, it asks for the clock's.
        if clock != reference { seeds.append((Endpoint.week(clock).cacheKey, DemoRoute(get: "week", clock))) }
        var stamped: Set<URL> = []
        for seed in seeds {
            var body = DemoFixtures.read(seed.route, scenario: scenario, answered: [:])
            guard body.status == 200 else { continue }
            var savedAt = Date.now.addingTimeInterval(-20 * 60)
            if seed.route.family == "today", scenario.previousDay, let today = DemoJSON.object(body.data) {
                body = DemoBody(status: 200, object: DemoWeeks.previousDay(today))
                savedAt = Date.now.addingTimeInterval(-26 * 3600)
            }
            cache.write(body.data, for: seed.key)
            let files = (try? FileManager.default.contentsOfDirectory(at: directory, includingPropertiesForKeys: nil)) ?? []
            for file in files where !stamped.contains(file) {
                try? FileManager.default.setAttributes([.modificationDate: savedAt], ofItemAtPath: file.path())
                stamped.insert(file)
            }
        }
        return cache
    }
}

/// `-RedlineDay done`, `rest` or `key` with the demo turns today's fixture into that moment
/// of the day: every session done, the run's debrief left to answer; nothing planned and
/// nothing asked; or the run a key session of the cycle.
nonisolated enum DemoDay {
    static let run = (observation: "demo-run", km: 8.35)

    static func variant(of data: Data) -> Data {
        guard let moment = UserDefaults.standard.string(forKey: "RedlineDay"),
              var today = DemoJSON.object(data), let sessions = today["sessions"] as? [[String: Any]] else { return data }
        let date = today["date"] as? String ?? ""
        switch moment {
        case "done":
            finishRun(&today)
            today["sessions"] = DemoJSON.list(today["sessions"]).map { session in
                guard session["kind"] as? String == "strength" else { return session }
                var session = session
                session["status"] = "done"
                session["fact"] = strengthFact
                return session
            }
            let cap = (today["pain"] as? [String: Any])?["cap"] as? Double ?? DemoQuestions.cap
            today["asks"] = [debrief(date: date, cap: cap)]
        case "rest":
            today["sessions"] = [[String: Any]]()
            today["asks"] = [[String: Any]]()
            planStrip(&today, workout: "rest")
        case "key":
            let minutes = 60
            today["sessions"] = sessions.map { session in
                guard session["kind"] as? String == "run" else { return session }
                var session = session
                session["title"] = "Seuil"
                session["workout"] = "threshold"
                session["note"] = NSNull()
                session["targets"] = ["duration_cap_min": minutes]
                session["planned"] = ["≤\(minutes) min"]
                session["key"] = thresholdKey
                return session
            }
            planStrip(&today, workout: "threshold", minutes: minutes)
        default:
            return data
        }
        return DemoJSON.data(today)
    }

    /// An alternative demo day replaces the fixture's run in both the lead and the calendar.
    static func planStrip(_ today: inout [String: Any], workout: String, minutes: Int? = nil) {
        today["strip"] = DemoJSON.list(today["strip"]).map { day in
            guard day["today"] as? Bool == true else { return day }
            var day = day
            day["rest"] = workout == "rest"
            day["abbr"] = Notebook.kinds[workout]?.short ?? workout
            day["planned_km"] = NSNull()
            day["planned_label"] = minutes.map { "≤\($0)′" as Any } ?? NSNull()
            return day
        }
    }

    /// Today's runs done as the demo run, counted in the strip and the week's totals.
    static func finishRun(_ today: inout [String: Any]) {
        let date = today["date"] as? String ?? ""
        var finished = false
        today["sessions"] = DemoJSON.list(today["sessions"]).map { session in
            guard session["kind"] as? String == "run", session["status"] as? String != "done" else { return session }
            var session = session
            session["status"] = "done"
            session["fact"] = runFact(date: date)
            finished = true
            return session
        }
        guard finished else { return }
        today["strip"] = DemoJSON.list(today["strip"]).map { day in
            var day = day
            if day["date"] as? String == date { day["done_km"] = run.km }
            return day
        }
        if var totals = today["totals"] as? [String: Any] {
            totals["km_done"] = (totals["km_done"] as? Double ?? 0) + run.km
            today["totals"] = totals
        }
    }

    /// The cycle's second threshold of three in the development phase.
    private static var thresholdKey: [String: Any] {
        ["key": ["position": 1, "workout": "threshold", "role": "key", "reps": 3, "rep_seconds": 600,
                 "recovery_seconds": 60, "pace_s": [264.0, 252.0], "rpe": NSNull(), "transition": NSNull(),
                 "blocks": NSNull()],
         "phase": "development", "rank": 2, "count": 3]
    }

    private static var strengthFact: [String: Any] { ["duration_min": 26, "pains": [Any](), "over": [Any]()] }

    private static func runFact(date: String) -> [String: Any] {
        ["observation_id": run.observation, "kind": "easy", "date": date, "km": run.km, "duration_min": 48,
         "hr_avg": 162, "rpe": 3, "pains": [Any](), "enjoyment": NSNull(), "dplus": 20,
         "started_at": "\(date)T17:34:00", "over": ["hr_avg"]]
    }

    private static func debrief(date: String, cap: Double) -> [String: Any] {
        ["id": "cell:\(run.observation)", "type": "cells", "date": date, "kind": "easy", "km": run.km,
         "fields": ["enjoyment"], "labels": [String: String](), "total": 3, "duration_min": 48,
         "pain_values": [0, 0.5, 1, 1.5, 2, 2.5, 3], "pain_cap": cap]
    }
}

/// The device token, in memory: `-RedlineCase signedOut` starts without one, so that the
/// connection screen opens; a link pasted there is traded with the demo transport.
nonisolated private final class DemoTokenStore: DeviceTokenStore {
    private let token: Mutex<String?>

    init(connected: Bool) {
        token = Mutex(connected ? "demo" : nil)
    }

    func read() -> String? { token.withLock { $0 } }
    func save(_ token: String) throws { self.token.withLock { $0 = token } }
    func delete() { token.withLock { $0 = nil } }
}

/// `-RedlinePlan proposal` with the demo opens the Plan screen with the proposal fixture
/// waiting to be taken; `-RedlinePlan horizon`, with the cycles forecast after the one in
/// force and the week to come's outlook at its own week.
nonisolated enum DemoPlan {
    static var horizon: Bool { UserDefaults.standard.string(forKey: "RedlinePlan") == "horizon" }

    static func fixture(for name: String) -> String {
        guard horizon else { return name }
        switch name {
        case "plan": return "plan-horizon"
        case "week": return "week-outlook"
        default: return name
        }
    }

    static func variant(of data: Data) -> Data {
        guard UserDefaults.standard.string(forKey: "RedlinePlan") == "proposal",
              var plan = DemoJSON.object(data), let proposal = DemoJSON.fixture("plan-proposal"),
              let weeks = proposal["weeks"] as? [[String: Any]] else { return data }
        plan["proposal"] = ["id": proposal["id"] ?? "", "race": proposal["race"] ?? NSNull(),
                            "weeks": weeks.count, "starts_on": weeks.first?["monday"] ?? "",
                            "peak_km": proposal["peak_km"] ?? 0, "expires_on": proposal["expires_on"] ?? ""]
        return DemoJSON.data(plan)
    }
}
#endif
