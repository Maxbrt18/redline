import Foundation

extension Notebook.ReorganizeView {
    /// The highest load of any day of any candidate: every miniature of one answer draws on
    /// this scale, so that the candidates compare. Never below 1, so an empty week divides.
    public var loadScale: Double {
        max(variants.flatMap(\.days).map(\.load).max() ?? 0, 1)
    }

    /// What a week not written yet keeps for the review: the days to come touched on the
    /// screen, and those stated before that no habit gives. A past day is never sent.
    public func daysForReview(touched: [String: StatedDay]) -> [StatedDay] {
        days.filter { !$0.past }.compactMap { day in
            touched[day.date] ?? day.stated.flatMap { $0.habit ? nil : StatedDay(date: day.date, state: $0) }
        }
    }
}
