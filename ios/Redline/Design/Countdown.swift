import SwiftUI

/// A race countdown takes the red line in race week only; before, it is a date in ink.
enum Countdown {
    /// The last days before the race, the race day included.
    static let raceWeek = 7

    static func colour(days: Int) -> Color {
        days <= raceWeek ? Palette.accent : Palette.ink
    }
}
