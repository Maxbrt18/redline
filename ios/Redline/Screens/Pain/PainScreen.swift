import Charts
import RedlineKit
import SwiftUI

/// A watched zone, opened from Today's landmarks.
struct PainLink: Hashable {
    let zone: String
    let label: String
}

/// A watched zone's pain, on paper: the week's peak against the ceiling, the readings at
/// effort and on waking on two tracks of one time axis, the athlete's own scale, the peak per
/// week, the wake-up readings left without a figure. Facts, no verdict.
///
/// The zone control sits in the head, over every state of the read: another zone is another
/// route, with its own model, its own placeholder and its own title, so that a zone's data
/// never shows under another's name, and a slow answer for a zone left behind is never shown.
struct PainScreen: View {
    let session: NotebookSession
    let link: PainLink
    @State private var zone: String?
    /// The zones the last answer named: the control keeps them while the next zone loads.
    @State private var zones: [Notebook.ZoneName] = []

    var body: some View {
        let shown = zone ?? link.zone
        let label = zones.first { $0.zone == shown }?.label ?? link.label
        NotebookScreen(title: LocalizedStringKey(label), session: session, model: ScreenModel(.injury(zone: shown)),
                       heading: { $0.label }) {
            if zones.count > 1 {
                ZonePicker(zones: zones, selection: Binding(get: { shown }, set: { zone = $0 }))
                    .padding(.bottom, Space.xs)
            }
        } hero: { view in
            PainHero(view: view)
                .onAppear { zones = view.zones }
                .onChange(of: view.zones) { _, named in zones = named }
        } content: { view in
            PainContent(view: view)
        }
    }
}

/// The zones side by side while their names fit, else a menu that keeps each whole name.
private struct ZonePicker: View {
    let zones: [Notebook.ZoneName]
    @Binding var selection: String

    var body: some View {
        ViewThatFits(in: .horizontal) {
            picker.pickerStyle(.segmented).fixedSize()
            picker.pickerStyle(.menu).tint(Palette.ink)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var picker: some View {
        Picker("Zone", selection: $selection) {
            ForEach(zones, id: \.zone) { Text($0.label).tag($0.zone) }
        }
    }
}

/// A reading strictly above the ceiling: said by its shape, its colour and in words.
private func crossed(_ peak: Double?, cap: Double) -> Bool { (peak ?? 0) > cap }

/// The peak at effort of the week the view is about, raw, against the ceiling.
private struct PainHero: View {
    let view: Notebook.InjuryView

    var body: some View {
        let peak = view.weeks.first { $0.week == view.week }?.peak
        let over = crossed(peak, cap: view.cap)
        let cap = Numbers.text(view.cap)
        LeadingMetric(role: .hero, value: peak.map { Numbers.text($0) },
                      spoken: peak.map { Numbers.spoken(Numbers.text($0)) }) {
            if over {
                Label("au-dessus du plafond de \(cap)", systemImage: "arrow.up.right")
                    .fontWeight(.semibold)
                    .foregroundStyle(Palette.over)
            } else {
                Text("plafond \(cap)")
            }
            Text(peak == nil ? "Pas de mesure cette semaine" : "Pic à l’effort cette semaine")
                .textRole(.secondary)
        }
    }
}

private struct PainContent: View {
    let view: Notebook.InjuryView

    var body: some View {
        VStack(alignment: .leading, spacing: Space.section) {
            PainChart(view: view)
            PainScale(steps: view.scale, cap: view.cap)
            PainWeeks(view: view)
            if !view.missing.isEmpty {
                VStack(alignment: .leading, spacing: 0) {
                    SectionTitle(text: "À renseigner")
                    ForEach(view.missing, id: \.self) { date in
                        let day = Text("Réveil du \(Day(date)?.spelled(weekday: false) ?? date)").textRole(.secondary)
                        let note = Text("sans note chiffrée").textRole(.caption).foregroundStyle(Palette.muted)
                        ViewThatFits(in: .horizontal) {
                            HStack(alignment: .firstTextBaseline) { day; Spacer(minLength: Space.xs); note }
                            VStack(alignment: .leading, spacing: Space.xxs) { day; note }
                        }
                        .padding(.vertical, Space.s)
                    }
                }
            }
        }
        .padding(.bottom, Space.l)
    }
}

/// The vertical scale of a zone's readings, in the server's own units: from zero to the
/// highest of the ceiling, the declared levels and every reading, so that no reading is
/// clipped and no scale is turned into another. Never empty: with nothing above zero it runs
/// to one.
nonisolated struct PainDomain: Equatable {
    let top: Double
    /// The levels the axis names: the declared ones with zero, else whole steps.
    let ticks: [Double]

    init(cap: Double, levels: [Double], readings: [Double]) {
        let values = ([cap] + levels + readings).filter(\.isFinite)
        let highest = max(values.max() ?? 0, 0)
        let top = highest > 0 ? highest : 1
        self.top = top
        let declared = levels.filter { $0.isFinite && $0 >= 0 && $0 <= top }
        if declared.isEmpty {
            let step = max((top / 5).rounded(.up), 1)
            ticks = stride(from: 0, through: top, by: step).map { $0 }
        } else {
            ticks = Array(Set([0] + declared)).sorted()
        }
    }
}

/// The readings on one time axis, a week between two dashed rules, the days to come greyed:
/// at effort above, one dot per rated session (a long run hollow and larger, a reading past
/// the ceiling a triangle pointing up) under the ceiling's red line; on waking below, one
/// square per reading. Each track is named over it, the ceiling beside the effort's; the key
/// under the plot names the shapes when some differ from a plain dot. A chart, it follows the
/// text size up to a cap.
private struct PainChart: View {
    let view: Notebook.InjuryView

    var body: some View {
        let domain = PainDomain(cap: view.cap, levels: view.scale.map(\.value),
                                readings: view.points.map(\.pain) + view.wakes.map(\.pain))
        VStack(alignment: .leading, spacing: Space.xs) {
            HStack(alignment: .firstTextBaseline) {
                Text("À l’effort")
                Spacer(minLength: Space.xs)
                HStack(spacing: 6) {
                    Capsule().fill(Palette.accent).frame(width: 14, height: 2)
                    Text("plafond \(Numbers.text(view.cap))").foregroundStyle(Palette.accent)
                }
            }
            .textRole(.caption).foregroundStyle(Palette.muted)
            effort(domain).frame(height: 150)
                .accessibilityLabel(effortWords)
            if !view.wakes.isEmpty {
                Text("Au réveil").textRole(.caption).foregroundStyle(Palette.muted).padding(.top, Space.xs)
                wakes(domain).frame(height: 64)
                    .accessibilityLabel("Douleur au réveil, \(view.wakes.count) relevés")
            }
            if view.points.contains(where: { $0.long || $0.pain > view.cap }) {
                key
            }
        }
        .dynamicTypeSize(...DynamicTypeSize.xxLarge)
    }

    private var days: Double { Double(7 * max(view.weeks.count, 1) - 1) }

    private func effort(_ domain: PainDomain) -> some View {
        Chart {
            frame(domain)
            RuleMark(y: .value("Plafond", view.cap))
                .foregroundStyle(Palette.accent)
                .lineStyle(StrokeStyle(lineWidth: 2))
            ForEach(Array(view.points.enumerated()), id: \.offset) { _, point in
                let over = point.pain > view.cap
                PointMark(x: .value("Jour", offset(point.date)), y: .value("Douleur", point.pain))
                    .symbol {
                        switch (point.long, over) {
                        case (true, true):
                            UpTriangle().stroke(Palette.accent, style: StrokeStyle(lineWidth: 2.2, lineJoin: .round))
                                .background(UpTriangle().fill(Palette.bg))
                                .frame(width: 14, height: 13)
                        case (true, false):
                            Circle().strokeBorder(Palette.data, lineWidth: 2.4)
                                .background(Palette.bg, in: .circle)
                                .frame(width: 12, height: 12)
                        case (false, true):
                            UpTriangle().fill(Palette.accent).frame(width: 11, height: 10)
                        case (false, false):
                            Circle().fill(Palette.data).frame(width: 8.5, height: 8.5)
                        }
                    }
            }
        }
        .modifier(PainAxes(domain: domain, days: days, weeks: view.weeks, dates: false))
    }

    private func wakes(_ domain: PainDomain) -> some View {
        Chart {
            frame(domain)
            ForEach(Array(view.wakes.enumerated()), id: \.offset) { _, wake in
                PointMark(x: .value("Jour", offset(wake.date)), y: .value("Douleur", wake.pain))
                    .symbol {
                        Rectangle().strokeBorder(Palette.muted, lineWidth: 1.6)
                            .background(Palette.bg)
                            .frame(width: 7, height: 7)
                    }
            }
        }
        .modifier(PainAxes(domain: domain, days: days, weeks: view.weeks, dates: true))
    }

    /// The days to come and the rules between weeks, common to both tracks.
    @ChartContentBuilder private func frame(_ domain: PainDomain) -> some ChartContent {
        let today = offset(view.today)
        if today + 0.5 < days + 0.5 {
            RectangleMark(xStart: .value("Aujourd’hui", today + 0.5), xEnd: .value("Fin", days + 0.5),
                          yStart: .value("Bas", 0), yEnd: .value("Haut", domain.top))
                .foregroundStyle(Palette.ghost.opacity(0.45))
        }
        ForEach(1..<max(view.weeks.count, 1), id: \.self) { week in
            RuleMark(x: .value("Semaine", Double(7 * week) - 0.5))
                .foregroundStyle(Palette.grid)
                .lineStyle(StrokeStyle(lineWidth: 1, dash: [2, 3]))
        }
    }

    /// The shapes the effort track draws, named once under the plot.
    private var key: some View {
        HStack(spacing: Space.s) {
            item("séance") { Circle().fill(Palette.data).frame(width: 8, height: 8) }
            if view.points.contains(where: \.long) {
                item("sortie longue") { Circle().strokeBorder(Palette.data, lineWidth: 2).frame(width: 10, height: 10) }
            }
            if view.points.contains(where: { $0.pain > view.cap }) {
                item("au-dessus du plafond") { UpTriangle().fill(Palette.accent).frame(width: 10, height: 9) }
            }
        }
        .textRole(.caption)
        .foregroundStyle(Palette.muted)
        .padding(.top, Space.xxs)
        .accessibilityHidden(true)
    }

    private func item(_ label: String, @ViewBuilder mark: () -> some View) -> some View {
        HStack(spacing: 6) {
            mark().frame(width: 10)
            Text(label)
        }
    }

    private var effortWords: String {
        let over = view.points.filter { $0.pain > view.cap }.count
        return "Douleur à l’effort de chaque séance sur \(view.weeks.count) semaines, plafond \(Numbers.text(view.cap))"
            + (over > 0 ? ", au-dessus du plafond \(over) fois" : "")
    }

    /// Days since the first Monday shown.
    private func offset(_ date: String) -> Double {
        guard let start = Day(view.start), let day = Day(date) else { return 0 }
        return day.date.timeIntervalSince(start.date) / 86_400
    }
}

/// The axes both tracks share: the same days across, the same scale up, the levels named on
/// the leading edge; the weeks named under the lower track only, which names only the ends of
/// its scale.
private struct PainAxes: ViewModifier {
    let domain: PainDomain
    let days: Double
    let weeks: [Notebook.InjuryWeek]
    let dates: Bool

    func body(content: Content) -> some View {
        content
            .chartXScale(domain: -0.5...(days + 0.5))
            .chartYScale(domain: 0...domain.top)
            .chartYAxis {
                // The short lower track names and rules only the ends of its scale.
                AxisMarks(position: .leading, values: dates ? [0, domain.top] : domain.ticks) { _ in
                    AxisGridLine().foregroundStyle(Palette.grid)
                    AxisValueLabel().foregroundStyle(Palette.muted)
                }
            }
            .chartXAxis {
                if dates {
                    AxisMarks(values: weeks.indices.map { Double(7 * $0) + 3 }) { value in
                        AxisValueLabel {
                            if let middle = value.as(Double.self), weeks.indices.contains(Int(middle) / 7) {
                                Text(weekLabel(weeks[Int(middle) / 7].week)).foregroundStyle(Palette.muted)
                            }
                        }
                    }
                } else {
                    AxisMarks(values: [Double]()) { _ in }
                }
            }
    }
}

/// A triangle pointing up: the mark of a reading above the ceiling.
private nonisolated struct UpTriangle: Shape {
    func path(in rect: CGRect) -> Path {
        Path { path in
            path.move(to: CGPoint(x: rect.midX, y: rect.minY))
            path.addLine(to: CGPoint(x: rect.maxX, y: rect.maxY))
            path.addLine(to: CGPoint(x: rect.minX, y: rect.maxY))
            path.closeSubpath()
        }
    }
}

/// The athlete's scale in their own words, cut by the ceiling's red stroke and its word:
/// what lies beyond it turns red.
private struct PainScale: View {
    let steps: [Notebook.ScaleStep]
    let cap: Double
    /// The figures' column follows the text size.
    @ScaledMetric(relativeTo: .body) private var column: CGFloat = 24

    var body: some View {
        VStack(alignment: .leading, spacing: Space.s) {
            SectionTitle(text: "Ton échelle")
            ForEach(steps, id: \.value) { step in
                HStack(alignment: .firstTextBaseline, spacing: Space.s) {
                    Text(Numbers.text(step.value))
                        .figure(.inline)
                        .foregroundStyle(step.value > cap ? Palette.over : Palette.ink)
                        .frame(minWidth: column, alignment: .leading)
                    Text(step.text).textRole(.secondary).foregroundStyle(Palette.muted)
                }
                if step.value == cap {
                    HStack(spacing: Space.xs) {
                        Capsule().fill(Palette.accent).frame(height: 2)
                        Text("plafond").font(TextRole.caption.font.weight(.semibold)).foregroundStyle(Palette.accent)
                    }
                }
            }
        }
    }
}

/// The peak, the rated sessions and the wake-up reading of each week, latest first: a
/// table while the text is small, one block per week at the accessibility sizes. A peak
/// above the ceiling carries an arrow beside its red figure.
private struct PainWeeks: View {
    let view: Notebook.InjuryView
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        VStack(alignment: .leading, spacing: Space.s) {
            SectionTitle(text: "Par semaine")
            if typeSize.isAccessibilitySize { blocks } else { table }
        }
    }

    private var table: some View {
        Grid(alignment: .trailing, horizontalSpacing: Space.s, verticalSpacing: 0) {
            GridRow {
                Text("Semaine").gridColumnAlignment(.leading)
                Text("Pic")
                Text("Séances")
                Text("Réveil")
            }
            .textRole(.caption)
            .foregroundStyle(Palette.muted)
            .padding(.bottom, Space.xs)
            ForEach(view.weeks.reversed(), id: \.week) { week in
                GridRow(alignment: .firstTextBaseline) {
                    HStack(alignment: .firstTextBaseline, spacing: Space.xs) {
                        Text("\(Int(week.week.suffix(2)) ?? 0)").figure(.inline)
                        if week.week == view.week { Text("en cours").textRole(.caption).foregroundStyle(Palette.muted) }
                    }
                    peak(week)
                    Text("\(week.n)")
                    Text(week.wake.map { Numbers.text($0) } ?? "—")
                }
                .textRole(.secondary)
                .padding(.vertical, Space.s)
                .accessibilityElement(children: .combine)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var blocks: some View {
        ForEach(view.weeks.reversed(), id: \.week) { week in
            VStack(alignment: .leading, spacing: Space.xxs) {
                HStack(alignment: .firstTextBaseline, spacing: Space.xs) {
                    Text("Semaine").textRole(.secondary).foregroundStyle(Palette.muted)
                    Text("\(Int(week.week.suffix(2)) ?? 0)").figure(.inline)
                    if week.week == view.week { Text("en cours").textRole(.caption).foregroundStyle(Palette.muted) }
                }
                HStack(alignment: .firstTextBaseline, spacing: Space.xs) {
                    Text("Pic").foregroundStyle(Palette.muted)
                    peak(week)
                }
                Text("\(week.n) séance\(week.n > 1 ? "s" : ""), réveil \(week.wake.map { Numbers.text($0) } ?? "—")")
                    .foregroundStyle(Palette.muted)
            }
            .textRole(.secondary)
            .padding(.vertical, Space.s)
            .accessibilityElement(children: .combine)
        }
    }

    private func peak(_ week: Notebook.InjuryWeek) -> some View {
        let over = crossed(week.peak, cap: view.cap)
        return HStack(alignment: .firstTextBaseline, spacing: 2) {
            if over {
                Image(systemName: "arrow.up.right")
                    .font(TextRole.caption.font.weight(.bold))
                    .accessibilityLabel("au-dessus du plafond")
            }
            Text(week.peak.map { Numbers.text($0) } ?? "—").figure(.inline)
        }
        .foregroundStyle(over ? Palette.over : Palette.ink)
    }
}
