import Foundation

public extension Notebook.PlanKey {
    /// One stretch of a key session's shape: its work and the recovery after it, in seconds.
    struct Bar: Hashable, Sendable {
        public let work: Int
        public let recovery: Int

        public init(work: Int, recovery: Int) {
            self.work = work
            self.recovery = recovery
        }
    }

    /// The pace a stretch given in metres is drawn at when it has none: 5 min/km.
    static let shapePaceS = 300.0

    /// The key session's shape, in the order it runs: each repetition of its dose, or each
    /// segment of its blocks with the recovery after it; none after the last. A stretch
    /// given in metres lasts what its pace band's middle gives it.
    var bars: [Bar] {
        if let blocks {
            var found: [Bar] = []
            for block in blocks {
                for _ in 0..<max(block.repeat, 0) {
                    for segment in block.segments {
                        let recovery = segment.recovery.map {
                            Self.seconds($0.seconds, $0.metres, $0.paceS)
                        } ?? 0
                        found.append(Bar(work: Self.seconds(segment.seconds, segment.metres,
                                                            segment.paceS),
                                         recovery: recovery))
                    }
                }
            }
            if let last = found.last { found[found.count - 1] = Bar(work: last.work, recovery: 0) }
            return found
        }
        guard let reps, let repSeconds, reps > 0 else { return [] }
        return (0..<reps).map {
            Bar(work: repSeconds, recovery: $0 < reps - 1 ? recoverySeconds ?? 0 : 0)
        }
    }

    private static func seconds(_ seconds: Int?, _ metres: Int?, _ pace: [Double]?) -> Int {
        if let seconds { return seconds }
        guard let metres else { return 0 }
        let paceS = pace.map { $0.reduce(0, +) / Double(max($0.count, 1)) } ?? shapePaceS
        return Int((Double(metres) / 1000 * paceS).rounded())
    }
}
