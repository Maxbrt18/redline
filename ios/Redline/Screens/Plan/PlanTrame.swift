import RedlineKit
import SwiftUI

/// The trame: each week's planned volume in a bar over a km scale and, once the week has
/// begun, what it ran: a dot for a week run, a ring when it lies off the trame's tolerance,
/// the bar filled up to the km run for the week in progress.
/// Deloads and the taper are paler; a week not yet in force (forecast, or proposed) is
/// hatched; a flagship session puts a star over its week; a peak the athlete's time caps
/// shows the volume the ramp allowed in a dashed outline. The phases run under it, each
/// under its weeks.
/// Given a selection, a touch or a drag picks a week: its bar goes to ink and a label over
/// the trame, tied to it by a rule, says its volume; with nothing picked it speaks of the
/// week in progress.
struct TrameBars: View {
    let weeks: [Notebook.PlanWeek]
    var height: CGFloat = 150
    /// The peak volume the ramp allowed, when the athlete's time caps it lower.
    var allowed: Double?
    /// Whether a week not yet in force is hatched: not where the proposal is the subject.
    var hatched = true
    /// The week picked, shared with what lists the weeks; none, the trame is read only.
    var selection: Binding<String?>?

    /// Room left over the highest mark for a star.
    private let headroom: CGFloat = 18
    /// The band on the right that carries the scale's figures.
    private let gutter: CGFloat = 26
    /// The room over the bars where the picked week's label stands.
    private let labelHeight: CGFloat = 84

    var body: some View {
        let top = max(weeks.map { max($0.volumeKm, $0.doneKm ?? 0) }.max() ?? 1, allowed ?? 0, 1)
        let peak = weeks.map(\.volumeKm).max()
        let scale = (height - headroom) / top
        let label = selection == nil ? 0 : labelHeight
        VStack(alignment: .leading, spacing: Space.xs) {
            GeometryReader { proxy in
                let plot = max(1, proxy.size.width - gutter)
                let slot = plot / CGFloat(max(weeks.count, 1))
                ZStack(alignment: .topLeading) {
                    ForEach(Self.ticks(top: top), id: \.self) { km in
                        let y = label + height - km * scale
                        Rectangle().fill(Palette.grid).frame(width: plot, height: 1).offset(y: y)
                        Text(Numbers.text(km)).textRole(.caption).foregroundStyle(Palette.faint)
                            .frame(width: gutter - 4, alignment: .trailing)
                            .offset(x: plot + 4, y: y - 8)
                    }
                    if let shown, let index = weeks.firstIndex(where: { $0.week == shown.week }) {
                        let center = slot * (CGFloat(index) + 0.5)
                        let bar = max(3, shown.volumeKm * scale)
                        // The rule stops over the bar, and over its star when it carries one.
                        let clearance: CGFloat = shown.keys.contains { $0.role == .flagship } ? 22 : 4
                        WeekLabel(week: shown, index: index, count: weeks.count)
                            .frame(width: 168, alignment: .leading)
                            .offset(x: min(max(0, center - 20), max(0, plot - 168)))
                        Rectangle().fill(Palette.ink)
                            .frame(width: 1, height: max(0, height - bar - clearance))
                            .offset(x: center, y: label)
                    }
                    HStack(alignment: .bottom, spacing: 0) {
                        ForEach(weeks, id: \.week) { week in
                            column(week, scale: scale, allowed: week.volumeKm == peak ? allowed : nil)
                        }
                    }
                    .frame(width: plot, height: height, alignment: .bottom)
                    .offset(y: label)
                }
                .frame(width: proxy.size.width, height: label + height, alignment: .topLeading)
                .contentShape(.rect)
                // A tap picks a week, a sideways drag runs along them; an upward or downward
                // drag stays the page's scroll.
                .simultaneousGesture(DragGesture(minimumDistance: 0)
                    .onChanged { value in
                        let moved = value.translation
                        guard abs(moved.width) > 6, abs(moved.width) > abs(moved.height) else { return }
                        pick(at: value.location.x, column: slot)
                    }
                    .onEnded { value in
                        let moved = value.translation
                        if abs(moved.width) < 6 && abs(moved.height) < 6 { pick(at: value.location.x, column: slot) }
                    }, including: selection == nil ? .subviews : .all)
            }
            .frame(height: label + height)
            .accessibilityElement()
            .accessibilityLabel(Text(summary))
            .accessibilityValue(Text(shown.map { WeekLabel.spoken($0) } ?? ""))
            .accessibilityAdjustableAction { direction in
                guard let selection, !weeks.isEmpty else { return }
                let at = weeks.firstIndex { $0.week == shown?.week } ?? 0
                let next = direction == .increment ? min(at + 1, weeks.count - 1) : max(at - 1, 0)
                selection.wrappedValue = weeks[next].week
            }
            phases.padding(.trailing, gutter)
        }
    }

    private func pick(at x: CGFloat, column: CGFloat) {
        guard let selection, !weeks.isEmpty else { return }
        let week = weeks[min(max(0, Int(x / column)), weeks.count - 1)].week
        if selection.wrappedValue != week { selection.wrappedValue = week }
    }

    /// The week the label speaks of: the one picked, else the week in progress.
    private var shown: Notebook.PlanWeek? {
        guard let selection else { return nil }
        let picked = selection.wrappedValue
        return weeks.first { $0.week == picked } ?? weeks.first { $0.state == .current }
    }

    /// The scale's round values under the top: every 10 km up to 40, then every 20, then 50.
    static func ticks(top: Double) -> [Double] {
        let step: Double = top <= 40 ? 10 : top <= 100 ? 20 : 50
        return stride(from: step, through: top, by: step).map { $0 }
    }

    private func column(_ week: Notebook.PlanWeek, scale: CGFloat, allowed: Double?) -> some View {
        let bar = max(3, week.volumeKm * scale)
        let shape = RoundedRectangle(cornerRadius: Radius.mark)
        let picked = selection != nil && week.week == shown?.week
        return ZStack(alignment: .bottom) {
            if let allowed, allowed > week.volumeKm {
                shape.strokeBorder(Palette.muted, style: StrokeStyle(lineWidth: 1, dash: [3, 2]))
                    .frame(height: allowed * scale)
            }
            if picked {
                shape.fill(week.state == .current ? Palette.muted : Palette.ink).frame(height: bar)
            } else if hatched && week.unsure {
                shape.fill(Palette.panel).frame(height: bar)
                Hatch().stroke(week.deload || week.phase == .taper ? Palette.grid : Palette.ghost, lineWidth: 1.5)
                    .clipShape(shape).frame(height: bar)
            } else {
                shape.fill(week.state == .upcoming && (week.deload || week.phase == .taper) ? Palette.panel : Palette.ghost)
                    .frame(height: bar)
            }
            if week.state == .current {
                UnevenRoundedRectangle(bottomLeadingRadius: Radius.mark, bottomTrailingRadius: Radius.mark)
                    .fill(Palette.ink)
                    .frame(height: min(bar, (week.doneKm ?? 0) * scale))
            }
            if week.state == .done, let done = week.doneKm {
                // Off the trame, the mark is a ring: its shape says it, not its colour alone.
                Circle().fill(week.onTrame == false ? Palette.bg : Palette.ink)
                    .overlay(Circle().strokeBorder(week.onTrame == false ? Palette.over : Palette.ink, lineWidth: 2.5))
                    .frame(width: 9, height: 9)
                    .background(Circle().fill(Palette.bg).padding(-2))
                    .offset(y: -(done * scale - 4.5))
            }
            if week.keys.contains(where: { $0.role == .flagship }) {
                Image(systemName: "star.fill")
                    .font(.caption2)
                    .foregroundStyle(Palette.accent)
                    .offset(y: -(max(bar, (allowed ?? 0) * scale) + 4))
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottom)
        .padding(.horizontal, weeks.count > 12 ? 1.5 : 2.5)
    }

    private var summary: String {
        let run = weeks.filter { $0.state == .done }
        let planned = Numbers.text(run.map(\.volumeKm).reduce(0, +))
        let done = Numbers.text(run.compactMap(\.doneKm).reduce(0, +))
        let peak = Numbers.text(weeks.map(\.volumeKm).max() ?? 0)
        let head = "\(weeks.count) semaines, jusqu’à \(peak) km"
        return run.isEmpty ? head : "\(head) ; \(run.count) courues, \(done) km sur \(planned) prévus"
    }

    /// Each phase under its weeks, in proportion.
    private var phases: some View {
        let runs = PlanWords.runs(of: weeks)
        return GeometryReader { proxy in
            HStack(spacing: 0) {
                ForEach(Array(runs.enumerated()), id: \.offset) { _, run in
                    Text(PlanWords.phase(run.phase)).textRole(.caption).foregroundStyle(Palette.muted)
                        .lineLimit(1).minimumScaleFactor(0.8)
                        .padding(.leading, Space.xxs)
                        .frame(width: max(0, proxy.size.width * CGFloat(run.count) / CGFloat(max(weeks.count, 1))),
                               alignment: .leading)
                        .overlay(alignment: .leading) { Rectangle().fill(Palette.grid).frame(width: 1) }
                }
            }
        }
        .frame(height: 18)
        .accessibilityHidden(true)
    }
}

/// The picked week over the trame: where it stands, its volume, its Monday and phase.
private struct WeekLabel: View {
    let week: Notebook.PlanWeek
    let index: Int
    let count: Int

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(week.state == .current ? "Cette semaine" : "Semaine \(index + 1) sur \(count)")
                .font(TextRole.caption.font.weight(.semibold)).foregroundStyle(Palette.muted)
            HStack(alignment: .lastTextBaseline, spacing: 3) {
                Text(Numbers.text(figure)).figure(.large)
                Text(week.state == .done ? "km courus" : "km prévus").textRole(.caption).foregroundStyle(Palette.muted)
            }
            Text(line).textRole(.caption).foregroundStyle(Palette.muted).lineLimit(1)
        }
        .accessibilityHidden(true)
    }

    private var figure: Double { week.state == .done ? week.doneKm ?? 0 : week.volumeKm }

    /// `4 janv., développement`; `7 déc., 6,6 km courus`.
    private var line: String {
        let monday = PlanWords.monday(week.monday)
        if week.state == .current { return "\(monday), \(Numbers.text(week.doneKm ?? 0)) km courus" }
        return "\(monday), \(PlanWords.phase(week.phase))\(week.deload ? ", décharge" : "")"
    }

    /// What VoiceOver says of the picked week.
    static func spoken(_ week: Notebook.PlanWeek) -> String {
        "Semaine du \(PlanWords.day(week.monday)), \(Numbers.text(week.volumeKm)) km prévus"
    }
}


/// What the trame's marks mean.
struct TrameLegend: View {
    let weeks: [Notebook.PlanWeek]

    var body: some View {
        HStack(spacing: Space.m) {
            item("prévu") { RoundedRectangle(cornerRadius: 2).fill(Palette.ghost).frame(width: 9, height: 13) }
            if weeks.contains(where: \.unsure) {
                item("prévisionnel") {
                    let shape = RoundedRectangle(cornerRadius: 2)
                    shape.fill(Palette.panel)
                        .overlay(Hatch().stroke(Palette.ghost, lineWidth: 1.5).clipShape(shape))
                        .frame(width: 9, height: 13)
                }
            }
            if weeks.contains(where: { $0.state == .done || $0.state == .current }) {
                item("couru") { Circle().fill(Palette.ink).frame(width: 9, height: 9) }
            }
            if weeks.contains(where: { $0.onTrame == false }) {
                item("hors trame") { Circle().strokeBorder(Palette.over, lineWidth: 2.5).frame(width: 9, height: 9) }
            }
            if weeks.contains(where: { $0.keys.contains { $0.role == .flagship } }) {
                item("séance phare") {
                    Image(systemName: "star.fill").font(.caption2).foregroundStyle(Palette.accent)
                }
            }
        }
        .textRole(.caption)
        .foregroundStyle(Palette.muted)
        .accessibilityHidden(true)
    }

    private func item(_ label: String, @ViewBuilder mark: () -> some View) -> some View {
        HStack(spacing: 6) {
            mark()
            Text(label)
        }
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
