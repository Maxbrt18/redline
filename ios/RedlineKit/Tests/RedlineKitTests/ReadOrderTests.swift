import Foundation
import Testing
@testable import RedlineKit

/// Holds every request until the test answers it, in the order the test chooses; a request
/// whose task is cancelled while it waits throws, as `URLSession` does.
actor GatedTransport: HTTPTransport {
    private var waiting: [Int: CheckedContinuation<(Data, URLResponse), any Error>] = [:]
    private var arrived = 0
    private var cancelled: Set<Int> = []

    func data(for request: URLRequest) async throws -> (Data, URLResponse) {
        let index = arrived
        arrived += 1
        return try await withTaskCancellationHandler {
            try await withCheckedThrowingContinuation { continuation in
                if cancelled.contains(index) {
                    continuation.resume(throwing: URLError(.cancelled))
                } else {
                    waiting[index] = continuation
                }
            }
        } onCancel: {
            Task { await self.cancel(index) }
        }
    }

    /// Waits until `count` requests have arrived.
    func requests(_ count: Int) async {
        while arrived < count || waiting.count + cancelled.count < count { await Task.yield() }
    }

    func answer(_ index: Int, status: Int = 200, body: String) {
        let response = HTTPURLResponse(url: URL(string: "https://coach.example.org")!, statusCode: status,
                                       httpVersion: nil, headerFields: nil)!
        waiting.removeValue(forKey: index)?.resume(returning: (Data(body.utf8), response))
    }

    func fail(_ index: Int) {
        waiting.removeValue(forKey: index)?.resume(throwing: URLError(.notConnectedToInternet))
    }

    private func cancel(_ index: Int) {
        cancelled.insert(index)
        waiting.removeValue(forKey: index)?.resume(throwing: URLError(.cancelled))
    }
}

struct ReadOrderTests {
    let server = try! Server(host: "coach.example.org")
    let cache = FileResponseCache(directory: FileManager.default.temporaryDirectory.appending(path: UUID().uuidString))

    private func weeks(_ km: Double) -> String {
        #"{"weeks": [{"week": "2026-W40", "monday": "2026-09-28", "km_done": \#(km), "km_target": 40, "review": null}]}"#
    }

    private func keptKm(_ client: NotebookClient) -> Double? {
        client.cached(.weeks)?.value.weeks.first?.kmDone
    }

    @Test func anEarlierReadFinishingLastChangesNothing() async throws {
        let transport = GatedTransport()
        let client = NotebookClient(server: server, device: "d3v1ce", transport: transport, cache: cache)
        let tickets = ReadTickets()
        let first = tickets.next()
        let older = Task { try await client.read(.weeks) { tickets.isLatest(first) } }
        await transport.requests(1)
        let second = tickets.next()
        let newer = Task { try await client.read(.weeks) { tickets.isLatest(second) } }
        await transport.requests(2)
        await transport.answer(1, body: weeks(41))
        guard case .answer(let fresh) = try await newer.value else { Issue.record("the latest read was dropped"); return }
        #expect(fresh.weeks.first?.kmDone == 41)
        await transport.answer(0, body: weeks(12))
        guard case .superseded = try await older.value else { Issue.record("an overtaken read published"); return }
        #expect(keptKm(client) == 41)
    }

    @Test func anEarlierFailureAfterANewerAnswerKeepsTheAnswer() async throws {
        let transport = GatedTransport()
        let client = NotebookClient(server: server, device: "d3v1ce", transport: transport, cache: cache)
        let tickets = ReadTickets()
        let first = tickets.next()
        let older = Task { try await client.read(.weeks) { tickets.isLatest(first) } }
        await transport.requests(1)
        let second = tickets.next()
        let newer = Task { try await client.read(.weeks) { tickets.isLatest(second) } }
        await transport.requests(2)
        await transport.answer(1, body: weeks(41))
        _ = try await newer.value
        await transport.fail(0)
        await #expect(throws: NotebookError.unreachable) { try await older.value }
        #expect(!tickets.isLatest(first))
        #expect(keptKm(client) == 41)
    }

    @Test func aCancelledReadSaysSoAndKeepsNothing() async throws {
        let transport = GatedTransport()
        let client = NotebookClient(server: server, device: "d3v1ce", transport: transport, cache: cache)
        let read = Task { try await client.read(.weeks) { true } }
        await transport.requests(1)
        read.cancel()
        await #expect(throws: NotebookError.cancelled) { try await read.value }
        #expect(keptKm(client) == nil)
    }

    @Test func aReadFinishingAfterSignOutKeepsNothing() async throws {
        let transport = GatedTransport()
        let lease = DeviceLease()
        let client = NotebookClient(server: server, device: "d3v1ce", transport: transport, cache: cache, lease: lease)
        let read = Task { try await client.read(.weeks) { true } }
        let plain = Task { try await client.get(.weeks) }
        await transport.requests(2)
        lease.revoke()
        cache.clear()
        await transport.answer(0, body: weeks(41))
        await transport.answer(1, body: weeks(41))
        guard case .superseded = try await read.value else { Issue.record("a revoked device published"); return }
        #expect(try await plain.value.weeks.first?.kmDone == 41)
        #expect(keptKm(client) == nil)
    }

    @Test func aForecastIsNeverKept() async throws {
        let transport = GatedTransport()
        let client = NotebookClient(server: server, device: "d3v1ce", transport: transport, cache: cache)
        let endpoint = Endpoint.weather(date: "2026-10-09")
        let read = Task { try await client.read(endpoint) { true } }
        await transport.requests(1)
        await transport.answer(0, body: "null")
        guard case .answer(let forecast) = try await read.value else { Issue.record("the forecast was dropped"); return }
        #expect(forecast == nil)
        #expect(cache.read(endpoint.cacheKey) == nil)
    }

    @Test func anUnreadableAnswerKeepsTheOldOne() async throws {
        cache.write(Data(weeks(38).utf8), for: Endpoint.weeks.cacheKey)
        let transport = GatedTransport()
        let client = NotebookClient(server: server, device: "d3v1ce", transport: transport, cache: cache)
        let read = Task { try await client.read(.weeks) { true } }
        await transport.requests(1)
        await transport.answer(0, body: #"{"weeks": "nope"}"#)
        await #expect(throws: NotebookError.unreadable) { try await read.value }
        #expect(keptKm(client) == 38)
    }
}
