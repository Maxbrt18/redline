import Foundation

/// How a reps set is counted on the live screen: the figure is a dial the athlete drags,
/// up for more, down for fewer, one count per `step` points. It starts at the bottom of the
/// prescribed range and runs past both ends, so a set below or above the range needs no
/// other control. The opening pain reading uses the same dial, held to its scale.
public enum StrengthDial {
    /// Short enough to cross a 15-count range in one thumb's travel, long enough that a
    /// count is never skipped by a tremor.
    public static let step: Double = 26
    public static let bounds = 0...999

    /// The count a drag reaches from `start`; `dy` is the drag's vertical travel, downward
    /// positive as the screen measures it.
    public static func count(from start: Int, dragged dy: Double, within limits: ClosedRange<Int> = bounds) -> Int {
        let moved = Int((-dy / step).rounded())
        return min(limits.upperBound, max(limits.lowerBound, start + moved))
    }

    /// Whether a count leaves or enters the prescribed range: the dial marks it with a
    /// firmer tick than an ordinary step.
    public static func crossesEdge(from old: Int?, to new: Int?, range: ClosedRange<Int>) -> Bool {
        guard let old, let new else { return false }
        return range.contains(old) != range.contains(new)
    }
}
