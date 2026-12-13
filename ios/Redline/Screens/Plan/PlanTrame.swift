import RedlineKit
import SwiftUI

/// The trame on the paper: each week's planned volume in a casing over a common zero
/// baseline, and once the week has begun the narrower ink bar of what it ran. A week not yet
/// in force (forecast, or proposed) is hatched; a flagship session puts an ink star over its
/// week; a week run off the trame's tolerance carries a ring. Under the plot, the red tick
/// of the week in progress and the ink underline of the week inspected, then the phases,
/// each under its weeks.
/// Given a selection, a touch or a sideways drag picks a week without interpolation; the
/// reading the caller places under the plot follows it. Without one the trame is a static
/// overview: no gesture, no marks.
struct TrameBars: View {
    let weeks: [Notebook.PlanWeek]
    var height: CGFloat = 160
    /// Whether a week not yet in force is hatched: not where the proposal is the subject.
    var hatched = true
    /// The week picked, shared with the reading; none, the trame is read only.
    var selection: Binding<String?>?
    /// Called once a pick ends, with the week picked: a tap, the end of a drag, a VoiceOver
    /// step. Never during a drag.
    var settled: ((String) -> Void)?
    /// What VoiceOver says of a week picked.
    var spoken: ((Notebook.PlanWeek) -> String)?

    /// Room over the highest mark for a star.
    private let headroom: CGFloat = 16
    @ScaledMetric(relativeTo: .footnote) private var phaseHeight: CGFloat = 18

    var body: some View {
        let scale = WeekBarScale(values: weeks.flatMap { [$0.volumeKm, $0.doneKm] })
        let plot = height - headroom
        let marks = selection == nil ? 0 : WeekIndexMarks.height + 2
        VStack(alignment: .leading, spacing: Space.xxs) {
            GeometryReader { proxy in
                let geometry = WeekBarGeometry(width: proxy.size.width, count: weeks.count)
                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: 0) {
                        ForEach(weeks, id: \.week) { week in
                            column(week, geometry: geometry, scale: scale, plot: plot)
                        }
                    }
                    .frame(height: height, alignment: .bottom)
                    .overlay(alignment: .bottom) { Rectangle().fill(Palette.grid).frame(height: 1) }
                    if selection != nil {
                        WeekIndexMarks(geometry: geometry, present: weeks.firstIndex { $0.state == .current },
                                       selected: shownIndex)
                    }
                }
                .contentShape(.rect)
                // A tap picks a week, a sideways drag runs along them; an upward or downward
                // drag stays the page's scroll. Without a selection the trame takes no touch.
                .onTapGesture(coordinateSpace: .local) { location in
                    pick(at: location.x, geometry: geometry)
                    settle()
                }
                .gesture(ChartScrub(changed: { pick(at: $0, geometry: geometry) }, ended: settle))
                .allowsHitTesting(selection != nil)
            }
            .frame(height: height + marks)
            .accessibilityElement()
            .accessibilityLabel(Text(summary))
            .accessibilityValue(Text(shown.flatMap { week in spoken?(week) } ?? ""))
            .adjustable(selection != nil) { direction in
                guard let selection, !weeks.isEmpty else { return }
                let at = shownIndex ?? 0
                let next = direction == .increment ? min(at + 1, weeks.count - 1) : max(at - 1, 0)
                selection.wrappedValue = weeks[next].week
                settle()
            }
            phases
        }
    }

    private func pick(at x: CGFloat, geometry: WeekBarGeometry) {
        guard let selection, let index = geometry.index(at: x) else { return }
        let week = weeks[index].week
        if selection.wrappedValue != week { selection.wrappedValue = week }
    }

    private func settle() {
        if let week = shown?.week { settled?(week) }
    }

    /// The week the reading speaks of: the one picked, else the week in progress, else the
    /// first.
    private var shown: Notebook.PlanWeek? {
        guard let selection else { return nil }
        let picked = selection.wrappedValue
        return weeks.first { $0.week == picked } ?? weeks.first { $0.state == .current } ?? weeks.first
    }

    private var shownIndex: Int? {
        shown.flatMap { shown in weeks.firstIndex { $0.week == shown.week } }
    }

    private func column(_ week: Notebook.PlanWeek, geometry: WeekBarGeometry, scale: WeekBarScale,
                        plot: CGFloat) -> some View {
        let casing = scale.height(week.volumeKm, plot: plot) ?? 0
        let ran = week.state == .upcoming ? nil : week.doneKm
        return ZStack(alignment: .bottom) {
            WeekVolumeBar(geometry: geometry, scale: scale, plot: plot, planned: week.volumeKm, actual: ran,
                          provisional: hatched && week.unsure)
            if week.state == .done, week.onTrame == false, let ran, let top = scale.height(ran, plot: plot) {
                // Off the trame, the mark is a ring: its shape says it, not its colour alone.
                Circle().fill(Palette.bg)
                    .overlay(Circle().strokeBorder(Palette.over, lineWidth: 2))
                    .frame(width: 9, height: 9)
                    .offset(y: -(top - 4.5))
            }
            if week.keys.contains(where: { $0.role == .flagship }) {
                Image(systemName: "star.fill")
                    .font(.system(size: 9, weight: .semibold))
                    .foregroundStyle(Palette.ink)
                    .offset(y: -(casing + 3))
            }
        }
        .frame(width: geometry.slot, height: height, alignment: .bottom)
        .accessibilityHidden(true)
    }

    /// The trame in words, for VoiceOver: its length, its peak, and what the weeks measured
    /// ran against their plan. A week run without a measure counts in neither total.
    private var summary: String {
        let peak = Numbers.text(weeks.map(\.volumeKm).max() ?? 0)
        let head = "\(weeks.count) semaines, jusqu’à \(peak) km"
        let measured = weeks.filter { $0.state == .done && $0.doneKm != nil }
        guard !measured.isEmpty else { return head }
        let done = Numbers.text(measured.compactMap(\.doneKm).reduce(0, +))
        let planned = Numbers.text(measured.map(\.volumeKm).reduce(0, +))
        return "\(head) ; \(measured.count) semaines courues, \(done) km sur \(planned) prévus"
    }

    /// Each phase under its weeks, in proportion, a rule at its start.
    private var phases: some View {
        let runs = PlanWords.runs(of: weeks)
        return GeometryReader { proxy in
            HStack(spacing: 0) {
                ForEach(Array(runs.enumerated()), id: \.offset) { _, run in
                    Text(PlanWords.phase(run.phase)).textRole(.caption).foregroundStyle(Palette.muted)
                        .lineLimit(1).minimumScaleFactor(0.75)
                        .padding(.leading, Space.xxs)
                        .frame(width: max(0, proxy.size.width * CGFloat(run.count) / CGFloat(max(weeks.count, 1))),
                               alignment: .leading)
                        .overlay(alignment: .leading) { Rectangle().fill(Palette.grid).frame(width: 1) }
                }
            }
        }
        .frame(height: phaseHeight)
        .dynamicTypeSize(...DynamicTypeSize.xxLarge)
        .accessibilityHidden(true)
    }
}

/// What the trame's casings and bars are, on one line over the plot: the volume run, the
/// trame, and a projection when one is drawn. The rarer marks (a ring, a star, a dashed peak)
/// are said by the reading of their week.
struct TrameLegend: View {
    let weeks: [Notebook.PlanWeek]

    var body: some View {
        HStack(spacing: Space.s) {
            if weeks.contains(where: { $0.state != .upcoming && $0.doneKm != nil }) {
                item("Couru") {
                    UnevenRoundedRectangle(topLeadingRadius: 1, topTrailingRadius: 1).fill(Palette.data)
                        .frame(width: 5, height: 11)
                }
            }
            item("Trame du cycle") {
                UnevenRoundedRectangle(topLeadingRadius: 2, topTrailingRadius: 2).fill(Palette.ghost)
                    .overlay(alignment: .top) { Rectangle().fill(Palette.data).frame(height: 2) }
                    .frame(width: 10, height: 11)
            }
            if weeks.contains(where: \.unsure) {
                item("Prévisionnel") {
                    let shape = UnevenRoundedRectangle(topLeadingRadius: 2, topTrailingRadius: 2)
                    Hatch().stroke(Palette.faint, lineWidth: 1).clipShape(shape)
                        .overlay(shape.stroke(Palette.faint, style: StrokeStyle(lineWidth: 1, dash: [3, 2])))
                        .frame(width: 10, height: 11)
                }
            }
        }
        .textRole(.caption)
        .foregroundStyle(Palette.muted)
        .lineLimit(1)
        .minimumScaleFactor(0.85)
        .accessibilityHidden(true)
    }

    private func item(_ label: String, @ViewBuilder mark: () -> some View) -> some View {
        HStack(spacing: 6) {
            mark().frame(width: 10)
            Text(label)
        }
    }
}

/// The reading of a week of the trame, under the plot: its dates; what it ran against the
/// trame once begun, else its planned volume, lighter; then only what the phase line over
/// the plot cannot say: another phase, a deload, a flagship, a week run off the trame or
/// without a measure. The hatching and its key say a week not yet in force; VoiceOver says it
/// in words.
enum TrameReading {
    static func content(of week: Notebook.PlanWeek, phase: Notebook.PlanWeek.Phase?,
                        reference: Day) -> ChartReading.Content {
        let scope = Day(week.monday).map { weekDates(monday: $0, reference: reference) } ?? week.monday
        var about: [String] = []
        if week.phase != phase { about.append(PlanWords.phaseTitle(week.phase)) }
        if week.deload { about.append(about.isEmpty ? "Décharge" : "décharge") }
        if week.keys.contains(where: { $0.role == .flagship }) {
            about.append(about.isEmpty ? "Séance phare" : "séance phare")
        }
        let scopeDetail = about.isEmpty ? nil : about.joined(separator: ", ")
        let trame = "sur \(Numbers.text(week.volumeKm))\u{00a0}km"
        switch week.state {
        case .done, .current:
            var detail: String?
            if week.doneKm == nil { detail = "pas de mesure" } else if week.onTrame == false { detail = "hors trame" }
            return .init(scope: scope, scopeDetail: scopeDetail, figure: week.doneKm.map { Numbers.text($0) },
                         qualifier: trame, valueDetail: detail)
        default:
            return .init(scope: scope, scopeDetail: scopeDetail, figure: Numbers.text(week.volumeKm),
                         qualifier: "km prévus", planned: true)
        }
    }

    /// The reading in one sentence, for VoiceOver, with what the hatching shows.
    static func spoken(_ content: ChartReading.Content, unsure: Bool = false) -> String {
        let value = content.figure.map { "\(Numbers.spoken($0)) \(content.qualifier)" } ?? "inconnu, \(content.qualifier)"
        let certainty = unsure ? "prévisionnel" : nil
        return [content.scope, content.scopeDetail, value, content.valueDetail, certainty].compactMap { $0 }
            .joined(separator: ", ")
    }
}

extension Notebook.PlanWeek {
    /// The week belongs to a cycle not yet in force: forecast, or waiting to be taken.
    var unsure: Bool { certainty == .forecast || certainty == .proposed }
}

/// Diagonal strokes across a rectangle, for what is not yet sure.
private nonisolated struct Hatch: Shape {
    var spacing: CGFloat = 4

    func path(in rect: CGRect) -> Path {
        var path = Path()
        var x = rect.minX - rect.height
        while x < rect.maxX {
            path.move(to: CGPoint(x: x, y: rect.maxY))
            path.addLine(to: CGPoint(x: x + rect.height, y: rect.minY))
            x += spacing
        }
        return path
    }
}
