import Foundation
import Observation
import RedlineKit

/// A view the notebook reads for one day: a copy kept for another day is not today's.
protocol NotebookDated {
    /// The day the view is about, as the API writes it.
    var notebookDay: String { get }
}

extension Notebook.TodayView: NotebookDated {
    var notebookDay: String { date }
}

/// A read that runs beside a screen's own and follows its lifecycle: loaded at once with
/// it, pulled and retried with it.
protocol ScreenRead: AnyObject, Sendable {
    func load(with session: NotebookSession) async
}

/// One route's view on a screen: the copy kept on the device at once, then the server's.
/// Reads overtake one another: only the latest publishes, keeps its answer on the device or
/// says it failed. A read given up because the screen moved on changes nothing.
@Observable
final class ScreenModel<Value: Decodable & Sendable>: ScreenRead {
    enum Phase: Equatable {
        /// Nothing read yet.
        case empty
        /// The first read is on its way, with nothing to show.
        case loading
        /// The device's copy, not yet confirmed by the server.
        case kept
        /// A read is on its way over a value already shown.
        case refreshing
        /// The server's answer.
        case current
        /// The last read failed; the value shown is the last one received.
        case retained
        /// The first read failed and there is nothing to show.
        case failed
        /// The server says there is no such thing (a 404): nothing is missing.
        case absent
    }

    private(set) var value: Value?
    /// When the value shown was last confirmed: received, or saved on the device.
    private(set) var savedAt: Date?
    /// The value shown is the device's copy, not yet confirmed by the server.
    private(set) var fromCache = false
    /// Why the latest read failed; nil once one succeeds. A cancelled read never sets it.
    private(set) var error: NotebookError?
    private(set) var loading = false
    /// The device's copy of a view about another day than the reference one: withheld from
    /// `value`, so that no live action acts on it; a screen may show it dated and read-only.
    private(set) var dated: (value: Value, savedAt: Date)?
    let endpoint: Endpoint<Value>
    @ObservationIgnored private let accepts: (Value, Day) -> Bool
    /// A 404 confirms there is nothing: the value shown before goes with it.
    @ObservationIgnored private let clearsOnAbsence: Bool
    @ObservationIgnored private let tickets = ReadTickets()
    /// The device the shown value was read with: another one starts from nothing.
    @ObservationIgnored private var lease: DeviceLease?

    /// `accepts` says whether a copy kept on the device still fits the screen's context on
    /// the reference day; a dated view (Today) fits its own day only by default.
    /// `clearsOnAbsence` is for a route whose 404 means the thing no longer exists, not that
    /// it could not be read: the value shown, kept or received, gives way to the absence.
    init(_ endpoint: Endpoint<Value>, accepts: ((Value, Day) -> Bool)? = nil, clearsOnAbsence: Bool = false) {
        self.endpoint = endpoint
        self.clearsOnAbsence = clearsOnAbsence
        self.accepts = accepts ?? { value, day in
            (value as? any NotebookDated).map { $0.notebookDay == day.text } ?? true
        }
    }

    var phase: Phase {
        if value != nil {
            if loading { return .refreshing }
            if error != nil { return .retained }
            return fromCache ? .kept : .current
        }
        if loading { return .loading }
        if case .refused(404, _)? = error { return .absent }
        return error == nil ? .empty : .failed
    }

    /// Why there is nothing to show, in the athlete's words; nil while there is a value.
    var failure: String? {
        guard value == nil, let error else { return nil }
        return NotebookSession.words(for: error)
    }

    /// The last read failed and the value shown is an older one.
    var stale: Bool { value != nil && error != nil }

    /// Whether the value depends on the reference day.
    var followsDay: Bool { Value.self is any NotebookDated.Type }

    func load(with session: NotebookSession) async {
        guard case .signedIn(let client) = session.state else { return }
        if lease !== client.lease { reset(for: client) }
        let day = session.referenceDay
        if value == nil, dated == nil, let kept = client.cached(endpoint) {
            if accepts(kept.value, day) {
                value = kept.value
                savedAt = kept.savedAt
                fromCache = true
            } else {
                dated = kept
            }
        }
        let ticket = tickets.next()
        loading = true
        let result: Result<ReadResult<Value>, NotebookError>
        do {
            result = .success(try await client.read(endpoint) { [tickets] in tickets.isLatest(ticket) })
        } catch {
            result = .failure(error)
        }
        // A later read owns the loading state and what is shown.
        guard tickets.isLatest(ticket) else { return }
        loading = false
        // A device signed out or replaced meanwhile: its answers and its refusals are void.
        guard session.owns(client) else { return }
        switch result {
        case .success(.answer(let fresh)):
            value = fresh
            savedAt = .now
            fromCache = false
            error = nil
            dated = nil
        case .success(.superseded), .failure(.cancelled):
            break
        case .failure(.signedOut(let message)):
            session.forget(saying: message.isEmpty ? nil : message)
        case .failure(let failure):
            if clearsOnAbsence, case .refused(404, _) = failure {
                value = nil
                savedAt = nil
                fromCache = false
                dated = nil
            }
            error = failure
        }
    }

    /// Reads the view again for the reference day: a value about another day stops being
    /// shown as current while the new day is read.
    func follow(_ session: NotebookSession) async {
        if followsDay, let shown = value, let savedAt, !accepts(shown, session.referenceDay) {
            dated = (shown, savedAt)
            value = nil
            self.savedAt = nil
            fromCache = false
        }
        await load(with: session)
    }

    private func reset(for client: NotebookClient) {
        lease = client.lease
        value = nil
        savedAt = nil
        fromCache = false
        error = nil
        dated = nil
    }
}
