import Foundation
import Synchronization

/// What lets one connected device keep the answers it reads: the session revokes it when
/// the device signs out or another connection replaces it, so that a read finishing after
/// that keeps nothing and signs nobody out.
public final class DeviceLease: Sendable {
    private let valid = Atomic<Bool>(true)

    public init() {}

    public var isValid: Bool { valid.load(ordering: .acquiring) }

    public func revoke() {
        valid.store(false, ordering: .releasing)
    }
}

/// The reads one reader of a route has started, in order. Only the latest may publish its
/// answer or keep it on the device: an earlier one that finishes later changes nothing.
public final class ReadTickets: Sendable {
    private let last = Mutex(0)

    public init() {}

    /// The ticket of a read about to start; every earlier ticket stops being the latest.
    public func next() -> Int {
        last.withLock { last in
            last += 1
            return last
        }
    }

    public func isLatest(_ ticket: Int) -> Bool {
        last.withLock { $0 == ticket }
    }
}

/// What a read that may have been overtaken brings back.
public enum ReadResult<Value: Sendable>: Sendable {
    /// The server's answer, kept on the device when its route is kept.
    case answer(Value)
    /// A later read started, or the device was disconnected: the answer is dropped.
    case superseded
}
