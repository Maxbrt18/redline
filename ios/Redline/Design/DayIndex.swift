import RedlineKit
import SwiftUI

extension VerticalAlignment {
    /// The middle of a day's first session: the date beside it centres on it, however many
    /// sessions follow and whichever is unfolded.
    private struct FirstSession: AlignmentID {
        static func defaultValue(in context: ViewDimensions) -> CGFloat { context[VerticalAlignment.center] }
    }

    static let firstSession = VerticalAlignment(FirstSession.self)
}

extension View {
    /// Marks the head a dated row's `DayIndex` centres on, in an `HStack(alignment: .firstSession)`.
    @ViewBuilder func firstSession(_ first: Bool) -> some View {
        if first {
            alignmentGuide(.firstSession) { $0[VerticalAlignment.center] }
        } else {
            self
        }
    }
}

/// A day's weekday over its number, in a column of a fixed width. A training day's date is
/// in ink, a rest's quieter; today's number sits on the red disc, rest or not. A mark, never
/// a button. The caller says which day is today: the date never reads the clock.
///
/// Beside a day: `HStack(alignment: .firstSession) { DayIndex(...).firstSession(true); … }`,
/// with `.firstSession(true)` on the day's first head. At the accessibility sizes the date
/// heads its day on one line (`inline`).
struct DayIndex: View {
    let date: String
    let today: Bool
    let training: Bool
    /// At the accessibility sizes the date heads its day, on one line.
    var inline = false
    /// Across a week the names of the days recede so the numbers form the reading line.
    var inStrip = false
    @ScaledMetric(relativeTo: .title3) private var column: CGFloat = 44
    @ScaledMetric(relativeTo: .title3) private var disc: CGFloat = 32
    private var strong: Bool { today || (training && !inStrip) }

    var body: some View {
        let day = Day(date)
        let weekday = Text(day?.date.formatted(Date.FormatStyle(timeZone: .gmt).locale(Locale(identifier: "fr_FR"))
            .weekday(.abbreviated)) ?? "")
            .font(.caption.weight(strong ? .semibold : .regular))
            .foregroundStyle(strong ? Palette.ink : Palette.muted)
            .lineLimit(1)
        let layout = Group {
            if inline {
                HStack(spacing: Space.xs) { weekday; number(day) }
            } else {
                VStack(spacing: 2) { weekday; number(day) }
                    .frame(width: column)
            }
        }
        layout
            .accessibilityElement(children: .ignore)
            .accessibilityLabel((day?.spelled() ?? date) + (today ? ", aujourd’hui" : ""))
            .accessibilityAddTraits(.isHeader)
    }

    /// The same slot every day, so that the column holds still.
    private func number(_ day: Day?) -> some View {
        Text(day.map { "\($0.day)" } ?? "")
            .figure(.medium, strong ? .done : .planned)
            .foregroundStyle(today ? Palette.onTrack : training ? Palette.ink : Palette.muted)
            .frame(width: disc, height: disc)
            .background {
                if today { Circle().fill(Palette.track) }
            }
    }
}
