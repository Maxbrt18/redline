import RedlineKit
import SwiftUI

/// Dates on the page itself. The whole row opens Programme, which owns the weekly totals.
struct TodayWeek: View {
    let today: Notebook.TodayView
    @Environment(\.openWeek) private var openWeek

    var body: some View {
        if !today.strip.isEmpty {
            Button { openWeek(today.week) } label: {
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: 0) {
                        ForEach(today.strip, id: \.date) { day in
                            DayIndex(date: day.date, today: day.today, training: !day.rest, inStrip: true)
                                .frame(maxWidth: .infinity)
                        }
                    }
                    HStack {
                        Text(weekLabel).textRole(.secondary).foregroundStyle(Palette.ink)
                        Spacer()
                        SessionChevron(action: .opens)
                    }
                }
                .frame(maxWidth: .infinity, minHeight: 44)
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityElement(children: .ignore)
            .accessibilityAddTraits(.isButton)
            .accessibilityLabel(weekLabel)
            .accessibilityHint("Ouvre la semaine dans Programme")
            .accessibilityCustomContent("Séances", spokenDays)
        }
    }

    private var weekLabel: String {
        guard let monday = Day.monday(of: today.week), let reference = Day(today.date) else { return "Cette semaine" }
        return "Semaine du \(weekDates(monday: monday, reference: reference))"
    }

    private var spokenDays: String {
        today.strip.map { day in
            [Day(day.date)?.spelled() ?? day.date, day.today ? "aujourd’hui" : nil, StripMeasure(day).spoken]
                .compactMap { $0 }.joined(separator: ", ")
        }.joined(separator: ". ")
    }
}
