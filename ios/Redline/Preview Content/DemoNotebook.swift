#if DEBUG
import Foundation
import RedlineKit

/// The notebook of the tests' fictional athlete, served from the bundled contract fixtures:
/// `-RedlineDemo YES` at launch opens every screen without a server. Debug builds only.
enum DemoNotebook {
    static func session() -> NotebookSession {
        let server = try! Server(host: "demo.invalid")
        let strength = FileManager.default.temporaryDirectory.appending(path: "demo-strength")
        return NotebookSession(server: server, store: DemoTokenStore(), transport: DemoTransport(),
                               strengthStore: FileStrengthProgressStore(directory: strength))
    }

    /// The week the reorganisation fixture is about.
    static var reorganizedWeek: String {
        let url = Bundle.main.url(forResource: "reorganize", withExtension: "json")
        let view = url.flatMap { try? JSONDecoder().decode(Notebook.ReorganizeView.self, from: Data(contentsOf: $0)) }
        return view?.week ?? Day(.now).isoWeek
    }
}

/// Answers each route with the fixture of the same name; `week/<label>` and
/// `session/<id>` share one fixture each, and every archive is `entry`. A write is accepted
/// and changes nothing.
/// Every strength link opens the `strength-session` fixture, and its report is accepted.
struct DemoTransport: HTTPTransport {
    func data(for request: URLRequest) async throws -> (Data, URLResponse) {
        switch request.url!.path() {
        case "/strength-session": return try await answer(request, name: "strength-session")
        case "/strength-report":
            return (Data(#"{"status": "accepted"}"#.utf8),
                    HTTPURLResponse(url: request.url!, statusCode: 201, httpVersion: nil, headerFields: nil)!)
        default: break
        }
        let parts = Array(request.url!.pathComponents.dropFirst(2))
        let path = parts.joined(separator: "/")
        let name = if request.httpMethod == "POST" {
            // A write answers as the service does: a revision, the variants, or done.
            switch path {
            case "reorganize/take", "proposals/take": "revised"
            case "reorganize", "answer", "launch": path
            default: "done"
            }
        } else if path == "plan/proposal" {
            "plan-proposal"
        } else if parts.first == "entries" && parts.count > 1 {
            "entry"
        } else {
            parts.first ?? ""
        }
        return try await answer(request, name: name)
    }

    private func answer(_ request: URLRequest, name: String) async throws -> (Data, URLResponse) {
        let fixture = Bundle.main.url(forResource: DemoPlan.fixture(for: name), withExtension: "json")
        try await Task.sleep(for: .milliseconds(300))
        var body = fixture.flatMap { try? Data(contentsOf: $0) } ?? Data(#"{"error": "Pas de démo pour cette page."}"#.utf8)
        if name == "today" { body = DemoDay.variant(of: body) }
        if name == "plan" { body = DemoPlan.variant(of: body) }
        let response = HTTPURLResponse(url: request.url!, statusCode: fixture == nil ? 404 : 200,
                                       httpVersion: nil, headerFields: nil)!
        return (body, response)
    }
}

/// `-RedlineDay done`, `rest` or `key` with the demo turns today's fixture into that moment
/// of the day: every session done, the run's debrief left to answer; nothing planned and
/// nothing asked; or the run a key session of the cycle.
nonisolated private enum DemoDay {
    static let run = (observation: "demo-run", km: 8.35)

    static func variant(of data: Data) -> Data {
        guard let moment = UserDefaults.standard.string(forKey: "RedlineDay"),
              var today = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let sessions = today["sessions"] as? [[String: Any]] else { return data }
        let date = today["date"] as? String ?? ""
        switch moment {
        case "done":
            today["sessions"] = sessions.map { session in
                var session = session
                session["status"] = "done"
                session["fact"] = session["kind"] as? String == "strength" ? strengthFact : runFact(date: date)
                return session
            }
            today["asks"] = [debrief(date: date)]
            today["strip"] = (today["strip"] as? [[String: Any]])?.map { day in
                var day = day
                if day["date"] as? String == date { day["done_km"] = run.km }
                return day
            }
            if var totals = today["totals"] as? [String: Any] {
                totals["km_done"] = (totals["km_done"] as? Double ?? 0) + run.km
                today["totals"] = totals
            }
        case "rest":
            today["sessions"] = [[String: Any]]()
            today["asks"] = [[String: Any]]()
        case "key":
            today["sessions"] = sessions.map { session in
                guard session["kind"] as? String == "run" else { return session }
                var session = session
                session["title"] = "Seuil"
                session["workout"] = "threshold"
                session["targets"] = ["duration_cap_min": 60]
                session["key"] = thresholdKey
                return session
            }
        default:
            return data
        }
        return (try? JSONSerialization.data(withJSONObject: today)) ?? data
    }

    /// The cycle's second threshold of three in the development phase.
    private static var thresholdKey: [String: Any] {
        ["key": ["position": 1, "workout": "threshold", "role": "key", "reps": 3, "rep_seconds": 600,
                 "recovery_seconds": 60, "pace_s": [264.0, 252.0], "rpe": NSNull(), "transition": NSNull()],
         "phase": "development", "rank": 2, "count": 3]
    }

    private static var strengthFact: [String: Any] { ["duration_min": 26, "pains": [Any](), "over": [Any]()] }

    private static func runFact(date: String) -> [String: Any] {
        ["observation_id": run.observation, "kind": "easy", "date": date, "km": run.km, "duration_min": 48,
         "hr_avg": 162, "rpe": 3, "pains": [Any](), "enjoyment": NSNull(), "dplus": 20,
         "started_at": "\(date)T17:34:00", "over": ["hr_avg"]]
    }

    private static func debrief(date: String) -> [String: Any] {
        ["id": "cell:\(run.observation)", "type": "cells", "date": date, "kind": "easy", "km": run.km,
         "fields": ["enjoyment"], "labels": [String: String](), "total": 3, "duration_min": 48,
         "pain_values": [0, 0.5, 1, 1.5, 2, 2.5, 3]]
    }
}

private struct DemoTokenStore: DeviceTokenStore {
    func read() -> String? { "demo" }
    func save(_ token: String) throws {}
    func delete() {}
}

/// `-RedlinePlan proposal` with the demo opens the Plan screen with the proposal fixture
/// waiting to be taken; `-RedlinePlan horizon`, with the cycles forecast after the one in
/// force, every week opening on a week to come.
nonisolated enum DemoPlan {
    static func fixture(for name: String) -> String {
        guard UserDefaults.standard.string(forKey: "RedlinePlan") == "horizon" else { return name }
        switch name {
        case "plan": return "plan-horizon"
        case "week": return "week-outlook"
        default: return name
        }
    }

    static func variant(of data: Data) -> Data {
        guard UserDefaults.standard.string(forKey: "RedlinePlan") == "proposal",
              var plan = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any],
              let url = Bundle.main.url(forResource: "plan-proposal", withExtension: "json"),
              let proposal = (try? JSONSerialization.jsonObject(with: Data(contentsOf: url))) as? [String: Any],
              let weeks = proposal["weeks"] as? [[String: Any]] else { return data }
        plan["proposal"] = ["id": proposal["id"] ?? "", "race": proposal["race"] ?? NSNull(),
                            "weeks": weeks.count, "starts_on": weeks.first?["monday"] ?? "",
                            "peak_km": proposal["peak_km"] ?? 0, "expires_on": proposal["expires_on"] ?? ""]
        return (try? JSONSerialization.data(withJSONObject: plan)) ?? data
    }
}
#endif
