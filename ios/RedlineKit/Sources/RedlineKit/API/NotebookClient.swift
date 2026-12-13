import Foundation

/// What carries a request to the server; tests replace it.
public protocol HTTPTransport: Sendable {
    func data(for request: URLRequest) async throws -> (Data, URLResponse)
}

public struct URLSessionTransport: HTTPTransport {
    private let session: URLSession

    public init(session: URLSession = .shared) {
        self.session = session
    }

    public func data(for request: URLRequest) async throws -> (Data, URLResponse) {
        try await session.data(for: request)
    }
}

/// Why a request to the notebook API failed.
public enum NotebookError: Error, Equatable {
    /// The device token is missing, revoked or expired: the device must connect again.
    /// The message is the server's, in the athlete's language.
    case signedOut(String)
    /// The server refused the request and said why, in the athlete's language.
    case refused(status: Int, message: String)
    /// No answer: no network, a timeout, the server down.
    case unreachable
    /// An answer that is not what the contract declares.
    case unreadable
    /// The read was given up before its answer, because the screen that asked moved on:
    /// nothing failed and there is nothing to say.
    case cancelled
}

/// A read route of the notebook API and the view it serves.
public struct Endpoint<Value: Decodable & Sendable>: Sendable {
    let path: [String]
    var query: [URLQueryItem] = []
    /// Whether the device keeps the answer for the next opening; an old forecast would
    /// mislead, so a forecast is never kept.
    var kept = true

    /// Where the cache keeps this route's last answer; it names the request, query included.
    public var cacheKey: String {
        ([path.joined(separator: "/")] + query.map { "\($0.name)=\($0.value ?? "")" }).joined(separator: "?")
    }
}

public extension Endpoint where Value == Notebook.TodayView {
    static var today: Self { Self(path: ["today"]) }
}

public extension Endpoint where Value == Notebook.WeekView {
    static func week(_ label: String) -> Self { Self(path: ["week", label]) }
}

public extension Endpoint where Value == Notebook.WeeksView {
    static var weeks: Self { Self(path: ["weeks"]) }
}

public extension Endpoint where Value == Notebook.InjuryView {
    /// A watched zone's pain over the last weeks; without a zone, the first one.
    static func injury(zone: String? = nil) -> Self {
        Self(path: ["injury"], query: zone.map { [URLQueryItem(name: "zone", value: $0)] } ?? [])
    }
}

public extension Endpoint where Value == Notebook.SessionView {
    static func session(_ observation: String) -> Self { Self(path: ["session", observation]) }
}

public extension Endpoint where Value == Notebook.RaceView {
    static var race: Self { Self(path: ["race"]) }
}

public extension Endpoint where Value == Notebook.RacePlanView {
    static var racePlan: Self { Self(path: ["race-plan"]) }
}

public extension Endpoint where Value == Notebook.PlanView {
    static var plan: Self { Self(path: ["plan"]) }
}

public extension Endpoint where Value == Notebook.CycleProposalView {
    /// The preparation proposed and still open; a 404 when there is none.
    static var planProposal: Self { Self(path: ["plan", "proposal"], kept: false) }
}

public extension Endpoint where Value == Notebook.HabitsView {
    static var habits: Self { Self(path: ["habits"]) }
}

public extension Endpoint where Value == Notebook.WeekSettingsView {
    static var weekSettings: Self { Self(path: ["week-settings"]) }
}

public extension Endpoint where Value == Notebook.EntriesView {
    /// A page of the archived cards, latest first; `offset` comes from the previous page.
    static func entries(offset: Int = 0) -> Self {
        Self(path: ["entries"], query: offset > 0 ? [URLQueryItem(name: "offset", value: "\(offset)")] : [])
    }
}

public extension Endpoint where Value == Notebook.EntryView {
    static func entry(_ id: String) -> Self { Self(path: ["entries", id]) }
}

public extension Endpoint where Value == Notebook.Forecast? {
    /// The forecast of a session to come: at its place, else the notebook's; around its
    /// start, else the moments of the day. Nil when there is none to give.
    static func weather(date: String, time: String? = nil, place: String? = nil) -> Self {
        let query = [URLQueryItem(name: "date", value: date)]
            + (time.map { [URLQueryItem(name: "time", value: $0)] } ?? [])
            + (place.map { [URLQueryItem(name: "place", value: $0)] } ?? [])
        return Self(path: ["weather"], query: query, kept: false)
    }
}

/// The notebook API, as one connected device.
public struct NotebookClient: Sendable {
    public let server: Server
    private let device: String
    let transport: any HTTPTransport
    private let cache: (any ResponseCache)?
    /// Revoked once this device is no longer the session's: its late answers are not kept.
    public let lease: DeviceLease

    public init(server: Server, device: String, transport: any HTTPTransport = URLSessionTransport(),
                cache: (any ResponseCache)? = nil, lease: DeviceLease = DeviceLease()) {
        self.server = server
        self.device = device
        self.transport = transport
        self.cache = cache
        self.lease = lease
    }

    /// Trades a link for a device token, which the caller keeps in the keychain.
    public static func connect(
        _ link: NotebookLink, server: Server, transport: any HTTPTransport = URLSessionTransport()
    ) async throws(NotebookError) -> String {
        let request = post(["devices"], body: ["token": link.token], server: server, device: nil)
        let grant = try await send(request, as: Notebook.DeviceGrant.self, transport: transport)
        return grant.device
    }

    /// The route's view from the server; the answer replaces the cached one while this
    /// device is still the session's.
    public func get<Value>(_ endpoint: Endpoint<Value>) async throws(NotebookError) -> Value {
        let (value, data) = try await fetch(endpoint)
        keep(data, of: endpoint)
        return value
    }

    /// The route's view for a reader that may have moved on while it waited: `current` is
    /// asked once the answer has arrived and decoded, and only a current read keeps it on
    /// the device. A failure is thrown whether or not the read is still current.
    public func read<Value>(
        _ endpoint: Endpoint<Value>, while current: @Sendable () -> Bool
    ) async throws(NotebookError) -> ReadResult<Value> {
        let (value, data) = try await fetch(endpoint)
        guard current(), lease.isValid else { return .superseded }
        keep(data, of: endpoint)
        return .answer(value)
    }

    private func fetch<Value: Decodable>(_ endpoint: Endpoint<Value>) async throws(NotebookError) -> (Value, Data) {
        var request = URLRequest(url: Self.url(endpoint.path, query: endpoint.query, server: server))
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue("Bearer \(device)", forHTTPHeaderField: "Authorization")
        let data = try await Self.exchange(request, transport: transport)
        return (try Self.decode(Value.self, from: data), data)
    }

    private func keep<Value>(_ data: Data, of endpoint: Endpoint<Value>) {
        if endpoint.kept, lease.isValid {
            cache?.write(data, for: endpoint.cacheKey)
        }
    }

    /// The route's last answer kept on the device, and when it came; nil if there is none
    /// or if this build no longer reads it.
    public func cached<Value>(_ endpoint: Endpoint<Value>) -> (value: Value, savedAt: Date)? {
        guard endpoint.kept, let kept = cache?.read(endpoint.cacheKey),
              let value = try? JSONDecoder().decode(Value.self, from: kept.data)
        else { return nil }
        return (value, kept.savedAt)
    }

    /// Forgets every cached answer.
    public func clearCache() {
        cache?.clear()
    }

    /// Answers one question of the notebook: `ask` names it (and its field), `value` is
    /// what the page would send. True when the answer went on to the coach.
    public func answer(_ ask: String, value: JSONValue) async throws(NotebookError) -> Bool {
        let request = Self.post(["answer"], body: AnswerBody(ask: ask, value: value), server: server, device: device)
        return try await Self.send(request, as: Notebook.Answered.self, transport: transport).alert
    }

    /// The week's variants for the days stated on the screen, computed by the engine
    /// without the coach. Never kept: it answers what is on screen now.
    public func reorganize(_ week: String, days: [StatedDay]) async throws(NotebookError) -> Notebook.ReorganizeView {
        try await write(["reorganize"], WeekDays(week: week, days: days))
    }

    /// Takes one variant: it becomes the week's next revision.
    public func takeVariant(_ week: String, days: [StatedDay], revision: Int, choice: Int) async throws(NotebookError) -> Int {
        let body = Taken(week: week, days: days, revision: revision, choice: choice)
        let revised: Notebook.Revised = try await write(["reorganize", "take"], body)
        return revised.revision
    }

    /// Keeps the days of a week the coach has not written yet, for the review.
    public func stateDays(_ week: String, days: [StatedDay]) async throws(NotebookError) {
        let _: Notebook.Done = try await write(["days"], WeekDays(week: week, days: days))
    }

    /// Makes a day a weekly habit, from today on; `weekday` is ISO (1 = Monday).
    public func addHabit(_ day: StatedDay, weekday: Int) async throws(NotebookError) {
        let _: Notebook.Done = try await write(["habits"], day.habit(weekday: weekday))
    }

    public func endHabit(_ id: String) async throws(NotebookError) {
        let _: Notebook.Done = try await write(["habits", "end"], ["id": id])
    }

    /// The week the athlete declares, from today on: both values, a nil one no longer
    /// declared (the days open, the engine's long-run days hold).
    public func setWeekSettings(runsPerWeek: Int?, longRunWeekdays: [Int]?) async throws(NotebookError) {
        let _: Notebook.Done = try await write(["week-settings"],
                                               WeekSettings(runsPerWeek: runsPerWeek, longRunWeekdays: longRunWeekdays))
    }

    /// Hands the request to the coach, with the days stated and what the notebook computed.
    public func askCoach(_ week: String, days: [StatedDay], wish: String, context: String) async throws(NotebookError) {
        let _: Notebook.Done = try await write(["reorganize", "ask"], Asked(week: week, days: days, wish: wish, context: context))
    }

    public func takeProposal(_ id: String) async throws(NotebookError) -> Int {
        let revised: Notebook.Revised = try await write(["proposals", "take"], ["id": id])
        return revised.revision
    }

    /// The athlete takes the preparation proposed; a conflict when it is no longer open.
    public func takeCycleProposal(_ id: String) async throws(NotebookError) {
        let _: Notebook.Done = try await write(["plan", "proposal", "take"], ["id": id])
    }

    public func dismissProposals(_ week: String) async throws(NotebookError) {
        let _: Notebook.Done = try await write(["proposals", "dismiss"], ["week": week])
    }

    func write<Value: Decodable>(_ path: [String], _ body: some Encodable) async throws(NotebookError) -> Value {
        try await Self.send(Self.post(path, body: body, server: server, device: device), as: Value.self, transport: transport)
    }

    /// Revokes this device's token on the server.
    public func signOut() async throws(NotebookError) {
        let request = Self.post(["logout"], body: [String: String](), server: server, device: device)
        _ = try await Self.send(request, as: JSONValue.self, transport: transport)
    }

    /// Each segment is escaped on its own: a `/` inside one never adds a level.
    private static func url(_ path: [String], query: [URLQueryItem] = [], server: Server) -> URL {
        var segment = CharacterSet.urlPathAllowed
        segment.remove("/")
        var components = URLComponents(url: server.baseURL, resolvingAgainstBaseURL: false)!
        components.percentEncodedPath = (["notebook-api"] + path)
            .map { "/" + ($0.addingPercentEncoding(withAllowedCharacters: segment) ?? "") }
            .joined()
        components.queryItems = query.isEmpty ? nil : query
        return components.url!
    }

    private static func post(_ path: [String], body: some Encodable, server: Server, device: String?) -> URLRequest {
        var request = URLRequest(url: url(path, server: server))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        if let device {
            request.setValue("Bearer \(device)", forHTTPHeaderField: "Authorization")
        }
        request.httpBody = try? JSONEncoder().encode(body)
        return request
    }

    private static func send<Value: Decodable>(
        _ request: URLRequest, as type: Value.Type, transport: any HTTPTransport
    ) async throws(NotebookError) -> Value {
        try decode(type, from: try await exchange(request, transport: transport))
    }

    private static func exchange(_ request: URLRequest, transport: any HTTPTransport) async throws(NotebookError) -> Data {
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await transport.data(for: request)
        } catch {
            throw Self.cancelled(error) ? .cancelled : .unreachable
        }
        guard let status = (response as? HTTPURLResponse)?.statusCode else { throw .unreadable }
        guard (200..<300).contains(status) else {
            let message = (try? JSONDecoder().decode(ServerMessage.self, from: data))?.error ?? ""
            throw status == 401 ? .signedOut(message) : .refused(status: status, message: message)
        }
        return data
    }

    private static func cancelled(_ error: any Error) -> Bool {
        error is CancellationError || (error as? URLError)?.code == .cancelled
    }

    private static func decode<Value: Decodable>(_ type: Value.Type, from data: Data) throws(NotebookError) -> Value {
        do {
            return try JSONDecoder().decode(type, from: data)
        } catch {
            throw .unreadable
        }
    }
}

private struct WeekDays: Encodable {
    let week: String
    let days: [StatedDay]
}

/// A nil value is left out of the body: the server reads it as not declared.
private struct WeekSettings: Encodable {
    let runsPerWeek: Int?
    let longRunWeekdays: [Int]?

    enum CodingKeys: String, CodingKey {
        case runsPerWeek = "runs_per_week"
        case longRunWeekdays = "long_run_weekdays"
    }
}

private struct Taken: Encodable {
    let week: String
    let days: [StatedDay]
    let revision: Int
    let choice: Int
}

private struct Asked: Encodable {
    let week: String
    let days: [StatedDay]
    let wish: String
    let context: String
}

private struct AnswerBody: Encodable {
    let ask: String
    let value: JSONValue
}

/// The body of every refusal: `{"error": "..."}`.
private struct ServerMessage: Decodable {
    let error: String
}
