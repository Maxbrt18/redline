import Foundation

/// The horizontal geometry of a chart of weekly volumes: one slot per week, the planned
/// casing about 60% of its slot and never wider than `plannedCap`, the actual bar half the
/// casing, so that an overshoot stays visible around a narrower bar. Cycle and Progrès
/// both read it, whatever draws the marks.
public struct WeekBarGeometry: Equatable, Sendable {
    public static let plannedShare = 0.6
    public static let plannedCap = 32.0
    public static let actualShare = 0.5

    /// The plot's width, in points.
    public let width: Double
    /// The number of weeks the plot holds.
    public let count: Int

    public init(width: Double, count: Int) {
        self.width = width.isFinite ? max(width, 0) : 0
        self.count = max(count, 0)
    }

    /// The width of one week's slot; zero when there is no week to place.
    public var slot: Double { count == 0 ? 0 : width / Double(count) }
    /// The width of the planned casing.
    public var planned: Double { min(slot * Self.plannedShare, Self.plannedCap) }
    /// The width of the actual bar.
    public var actual: Double { planned * Self.actualShare }

    /// The centre of a week's slot, from the plot's leading edge.
    public func center(of index: Int) -> Double {
        slot * (Double(index) + 0.5)
    }

    /// The week under a horizontal position, clamped to the first and the last week, for a
    /// finger that scrubs past either end; nil when the plot holds no week.
    public func index(at x: Double) -> Int? {
        guard count > 0, slot > 0, x.isFinite else { return count > 0 ? 0 : nil }
        return min(max(Int((x / slot).rounded(.down)), 0), count - 1)
    }
}

/// The vertical scale of a chart of weekly volumes: a common zero baseline in km, topped by
/// the largest value planned or done, so that no bar runs past the plot.
public struct WeekBarScale: Equatable, Sendable {
    /// The value at the top of the plot; zero when every value is zero or unknown.
    public let top: Double

    public init(values: [Double?]) {
        top = values.compactMap { $0 }.filter(\.isFinite).max().map { max($0, 0) } ?? 0
    }

    /// The height of a value in a plot `plot` points high: nil for an unknown value, which
    /// leaves a gap; zero for a measured zero, which the chart marks on its baseline.
    public func height(_ value: Double?, plot: Double) -> Double? {
        guard let value, value.isFinite else { return nil }
        guard top > 0, plot > 0 else { return 0 }
        return min(max(value, 0) / top, 1) * plot
    }
}
