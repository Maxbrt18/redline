import Charts
import RedlineKit
import SwiftUI

/// Every closed week, from Progress.
struct AllWeeks: Hashable {}

/// The reading of a closed week: its dates, the distance run, the target it had when it had
/// one. A zero target is said as such; a missing one is left out.
enum PastWeekReading {
    static func content(of week: Notebook.PastWeek, reference: Day) -> ChartReading.Content {
        let scope = Day(week.monday).map { weekDates(monday: $0, reference: reference) } ?? week.monday
        let qualifier = week.kmTarget.map { "sur \(Numbers.text($0))\u{00a0}km" } ?? "km"
        return .init(scope: scope, figure: Numbers.text(week.kmDone), qualifier: qualifier)
    }

    static func spoken(_ content: ChartReading.Content) -> String {
        "\(content.scope), \(Numbers.spoken(content.figure ?? "")) \(content.qualifier)"
    }
}

/// The days from one Monday to the Sunday of another week, « 31 août au 4 octobre », with
/// the years only where the reference day's year does not say them.
func weeksSpan(from first: Day, to last: Day, reference: Day) -> String {
    let sunday = last.adding(6)
    let french = Date.FormatStyle(timeZone: TimeZone(identifier: "UTC")!).locale(Locale(identifier: "fr_FR"))
    let end = sunday.year == reference.year ? french.day().month(.wide) : french.day().month(.wide).year()
    let start: Date.FormatStyle = first.year != sunday.year ? french.day().month(.abbreviated).year()
        : first.month == sunday.month ? french.day() : french.day().month(.abbreviated)
    return "\(first.date.formatted(start)) au \(sunday.date.formatted(end))"
}

/// The closed weeks on the paper, oldest on the left, with Cycle's marks: the target in a
/// soft casing with its top tick, the narrower ink bar of what was run, a mark on the
/// baseline for a measured zero, no casing where there was no target. Under each week its
/// Monday, with the year where the reference day's does not say it, and the ink underline of
/// the week read. Weeks missing from the record leave a dashed break between their
/// neighbours: no week is drawn that the record does not hold. A touch or a sideways drag
/// picks a week; the reading the caller places under the plot follows it.
struct PastWeeksChart: View {
    /// The weeks drawn, oldest first.
    let weeks: [Notebook.PastWeek]
    let reference: Day
    @Binding var selection: String?
    let spoken: (Notebook.PastWeek) -> String

    private let plot: CGFloat = 132
    /// Room over the highest mark.
    private let headroom: CGFloat = 8

    var body: some View {
        GeometryReader { proxy in
            chart(geometry: WeekBarGeometry(width: proxy.size.width, count: weeks.count))
        }
        .frame(height: plot + labels)
        .dynamicTypeSize(...DynamicTypeSize.xxLarge)
        .accessibilityElement()
        .accessibilityLabel(summary)
        .accessibilityValue(shown.map(spoken) ?? "")
        .accessibilityAdjustableAction { direction in
            guard let at = shownIndex else { return }
            let next = direction == .increment ? min(at + 1, weeks.count - 1) : max(at - 1, 0)
            selection = weeks[next].week
        }
    }

    /// The height under the plot: the underline, the date, the year when one is shown.
    private var labels: CGFloat { weeks.contains(where: showsYear) ? 52 : 36 }

    private var top: Double {
        let highest = weeks.flatMap { [$0.kmDone, $0.kmTarget ?? 0] }.max() ?? 0
        return max(highest, 1) * Double(plot) / Double(plot - headroom)
    }

    private var shown: Notebook.PastWeek? {
        weeks.first { $0.week == selection } ?? weeks.last
    }

    private var shownIndex: Int? {
        weeks.firstIndex { $0.week == shown?.week }
    }

    private func chart(geometry: WeekBarGeometry) -> some View {
        // The bars start under the baseline, where the plot clips them: only their tops are round.
        let under = top * 6 / Double(plot)
        let measured = top * 2 / Double(plot)
        return Chart {
            ForEach(weeks, id: \.week) { week in
                if let target = week.kmTarget, target > 0 {
                    BarMark(x: .value("Semaine", week.week), yStart: .value("Bas", -under),
                            yEnd: .value("Prévu", target), width: .fixed(geometry.planned))
                        .foregroundStyle(Palette.ghost)
                        .cornerRadius(Radius.mark)
                    RectangleMark(x: .value("Semaine", week.week), y: .value("Prévu", target),
                                  width: .fixed(geometry.planned), height: .fixed(2))
                        .foregroundStyle(Palette.data)
                }
                if week.kmDone > 0 {
                    BarMark(x: .value("Semaine", week.week), yStart: .value("Bas", -under),
                            yEnd: .value("Couru", max(week.kmDone, measured)), width: .fixed(geometry.actual))
                        .foregroundStyle(Palette.data)
                        .cornerRadius(2)
                } else {
                    // A measured zero is a fact: a short ink mark on the baseline.
                    BarMark(x: .value("Semaine", week.week), yStart: .value("Bas", 0),
                            yEnd: .value("Couru", measured), width: .fixed(geometry.actual))
                        .foregroundStyle(Palette.ink)
                }
            }
            RuleMark(y: .value("Zéro", 0)).foregroundStyle(Palette.grid).lineStyle(StrokeStyle(lineWidth: 1))
        }
        .chartXScale(domain: weeks.map(\.week), range: .plotDimension(padding: 0))
        .chartYScale(domain: 0...top)
        .chartYAxis(.hidden)
        .chartXAxis {
            AxisMarks(values: weeks.map(\.week)) { value in
                AxisValueLabel(centered: true, collisionResolution: .disabled) {
                    if let id = value.as(String.self), let week = weeks.first(where: { $0.week == id }) {
                        label(week, geometry: geometry)
                    }
                }
            }
        }
        .chartPlotStyle { $0.frame(height: plot).clipped() }
        .chartOverlay { proxy in
            GeometryReader { space in
                if let frame = proxy.plotFrame.map({ space[$0] }) {
                    breaks(proxy: proxy, frame: frame)
                    Rectangle().fill(.clear)
                        .contentShape(.rect)
                        .onTapGesture(coordinateSpace: .local) { pick(at: $0.x, proxy: proxy, frame: frame) }
                        .gesture(ChartScrub(changed: { pick(at: $0, proxy: proxy, frame: frame) }, ended: {}))
                }
            }
        }
    }

    private func label(_ week: Notebook.PastWeek, geometry: WeekBarGeometry) -> some View {
        let monday = Day(week.monday)
        return VStack(spacing: 4) {
            Capsule().fill(Palette.ink)
                .frame(width: max(geometry.planned, 8), height: 3)
                .opacity(week.week == shown?.week ? 1 : 0)
            Text(monday.map { $0.date.formatted(Self.dayMonth) } ?? week.monday)
                .textRole(.caption).foregroundStyle(Palette.muted)
                .lineLimit(1).fixedSize()
            if showsYear(week), let monday {
                Text(String(monday.year)).textRole(.caption).foregroundStyle(Palette.muted)
            }
        }
        .padding(.top, 3)
    }

    /// The year under a week whose year the reference day does not say: the first such week
    /// shown, and the first of each year after it.
    private func showsYear(_ week: Notebook.PastWeek) -> Bool {
        guard let index = weeks.firstIndex(of: week), let day = Day(week.monday) else { return false }
        let previous = index > 0 ? Day(weeks[index - 1].monday) : nil
        let crosses = weeks.compactMap { Day($0.monday)?.year }.contains { $0 != reference.year }
        return crosses && (previous == nil || previous?.year != day.year)
    }

    /// A dashed break between two weeks the record does not hold consecutively.
    @ViewBuilder private func breaks(proxy: ChartProxy, frame: CGRect) -> some View {
        ForEach(Array(zip(weeks, weeks.dropFirst())), id: \.1.week) { pair in
            if let before = Day(pair.0.monday), let after = Day(pair.1.monday),
               after.date.timeIntervalSince(before.date) > 7 * 86_400 + 3_600,
               let left = proxy.position(forX: pair.0.week), let right = proxy.position(forX: pair.1.week) {
                let x = frame.minX + (left + right) / 2
                Path { path in
                    path.move(to: CGPoint(x: x, y: frame.minY + headroom))
                    path.addLine(to: CGPoint(x: x, y: frame.maxY))
                }
                .stroke(Palette.faint, style: StrokeStyle(lineWidth: 1, dash: [3, 3]))
                .allowsHitTesting(false)
            }
        }
    }

    /// The week whose column is nearest the finger, without interpolation.
    private func pick(at x: CGFloat, proxy: ChartProxy, frame: CGRect) {
        let local = x - frame.minX
        let nearest = weeks.min { first, second in
            abs((proxy.position(forX: first.week) ?? .infinity) - local)
                < abs((proxy.position(forX: second.week) ?? .infinity) - local)
        }
        if let nearest, nearest.week != selection { selection = nearest.week }
    }

    /// The plot in words: its span, its weeks, the breaks in the record.
    private var summary: String {
        guard let first = weeks.first.flatMap({ Day($0.monday) }), let last = weeks.last.flatMap({ Day($0.monday) })
        else { return "Semaines terminées" }
        let held = weeks.count
        let span = (last.date.timeIntervalSince(first.date) / (7 * 86_400)).rounded() + 1
        let missing = Int(span) - held
        return "Kilomètres courus devant le prévu, \(held) semaines du \(weeksSpan(from: first, to: last, reference: reference))"
            + (missing > 0 ? ", \(missing) sans relevé" : "")
    }

    private static let dayMonth = Date.FormatStyle(timeZone: TimeZone(identifier: "UTC")!)
        .locale(Locale(identifier: "fr_FR")).day().month(.abbreviated)
}

/// The key over the plot: only the marks it draws.
struct PastWeeksKey: View {
    let weeks: [Notebook.PastWeek]

    var body: some View {
        HStack(spacing: Space.s) {
            item("Couru") {
                UnevenRoundedRectangle(topLeadingRadius: 1, topTrailingRadius: 1).fill(Palette.data)
                    .frame(width: 5, height: 11)
            }
            if weeks.contains(where: { ($0.kmTarget ?? 0) > 0 }) {
                item("Prévu") {
                    UnevenRoundedRectangle(topLeadingRadius: 2, topTrailingRadius: 2).fill(Palette.ghost)
                        .overlay(alignment: .top) { Rectangle().fill(Palette.data).frame(height: 2) }
                        .frame(width: 10, height: 11)
                }
            }
        }
        .textRole(.caption)
        .foregroundStyle(Palette.muted)
        .accessibilityHidden(true)
    }

    private func item(_ label: String, @ViewBuilder mark: () -> some View) -> some View {
        HStack(spacing: 6) {
            mark().frame(width: 10)
            Text(label)
        }
    }
}

/// Every closed week, newest first, in one group: the week's dates and what it ran against
/// its target open the week; a week with a review carries its own link to it, right under.
struct AllWeeksScreen: View {
    let session: NotebookSession

    var body: some View {
        NotebookScreen(title: "Semaines terminées", session: session, model: ScreenModel(.weeks)) { _ in
            EmptyView()
        } content: { view in
            if view.weeks.isEmpty {
                Text("Aucune semaine terminée pour l’instant.").textRole(.secondary).foregroundStyle(Palette.muted)
            } else {
                VStack(spacing: 0) {
                    ForEach(Array(view.weeks.enumerated()), id: \.element.week) { index, week in
                        if index > 0 { InsetRule() }
                        rows(week)
                    }
                }
                .buttonStyle(.plain)
                .surface()
                .padding(.bottom, Space.l)
            }
        }
    }

    @ViewBuilder private func rows(_ week: Notebook.PastWeek) -> some View {
        let reading = PastWeekReading.content(of: week, reference: session.referenceDay)
        NavigationLink(value: WeekLink(label: week.week)) {
            ChevronRow(text: reading.scope, value: "\(reading.figure ?? "–") \(reading.qualifier)")
                .padding(.horizontal, Space.m)
        }
        if let review = week.review {
            let number = Day.weekNumber(of: week.week)
            NavigationLink(value: EntryLink(id: review, title: number.map { "Bilan de la semaine \($0)" } ?? "Bilan du coach")) {
                ChevronRow(text: "Lire le bilan")
                    .padding(.horizontal, Space.m)
                    .padding(.top, -Space.s)
                    .accessibilityLabel("Lire le bilan du \(reading.scope)")
            }
        }
    }
}

/// The hairline between two targets of one group, from the text's leading edge to the
/// group's trailing edge.
struct InsetRule: View {
    @Environment(\.displayScale) private var scale

    var body: some View {
        Rectangle().fill(Palette.grid).frame(height: 1 / scale)
            .padding(.leading, Space.m)
            .accessibilityHidden(true)
    }
}
