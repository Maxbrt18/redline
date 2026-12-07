import RedlineKit
import SwiftUI

/// The trame: each week's planned volume in a bar and, once the week has begun, what it ran:
/// a dot for a week run, red when it lies off the trame's tolerance, the bar filled in red
/// up to the km run for the week in progress.
/// Deloads and the taper are paler; a week not yet in force (forecast, or proposed) is
/// hatched; a flagship session puts a star over its week; a peak the
/// athlete's time caps shows the volume the ramp allowed in a dashed outline. The phases run
/// under it, each under its weeks.
struct TrameBars: View {
    let weeks: [Notebook.PlanWeek]
    var height: CGFloat = 150
    /// The peak volume the ramp allowed, when the athlete's time caps it lower.
    var allowed: Double?
    /// Whether a week not yet in force is hatched: not where the proposal is the subject.
    var hatched = true

    /// Room left over the highest mark for a star.
    private let headroom: CGFloat = 18

    var body: some View {
        let top = max(weeks.map { max($0.volumeKm, $0.doneKm ?? 0) }.max() ?? 1, allowed ?? 0, 1)
        let peak = weeks.map(\.volumeKm).max()
        let scale = (height - headroom) / top
        VStack(alignment: .leading, spacing: Space.xs) {
            HStack(alignment: .bottom, spacing: 0) {
                ForEach(weeks, id: \.week) { week in
                    column(week, scale: scale, allowed: week.volumeKm == peak ? allowed : nil)
                }
            }
            .frame(height: height, alignment: .bottom)
            .overlay(alignment: .bottom) { Rectangle().fill(Palette.grid).frame(height: 1) }
            .accessibilityElement()
            .accessibilityLabel(Text(summary))
            phases
        }
    }

    private func column(_ week: Notebook.PlanWeek, scale: CGFloat, allowed: Double?) -> some View {
        let bar = max(3, week.volumeKm * scale)
        let shape = RoundedRectangle(cornerRadius: Radius.mark)
        return ZStack(alignment: .bottom) {
            if let allowed, allowed > week.volumeKm {
                shape.strokeBorder(Palette.muted, style: StrokeStyle(lineWidth: 1, dash: [3, 2]))
                    .frame(height: allowed * scale)
            }
            if week.state == .current {
                shape.fill(Palette.bg).frame(height: bar)
                UnevenRoundedRectangle(bottomLeadingRadius: Radius.mark, bottomTrailingRadius: Radius.mark)
                    .fill(Palette.accent)
                    .frame(height: min(bar, (week.doneKm ?? 0) * scale))
                shape.strokeBorder(Palette.accent, lineWidth: 1.5).frame(height: bar)
            } else if hatched && week.unsure {
                shape.fill(Palette.panel).frame(height: bar)
                Hatch().stroke(week.deload || week.phase == .taper ? Palette.grid : Palette.ghost, lineWidth: 1.5)
                    .clipShape(shape).frame(height: bar)
            } else {
                shape.fill(week.state == .upcoming && (week.deload || week.phase == .taper) ? Palette.panel : Palette.ghost)
                    .frame(height: bar)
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
        .padding(.horizontal, 2.5)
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
            if weeks.contains(where: { $0.state == .done }) {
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
