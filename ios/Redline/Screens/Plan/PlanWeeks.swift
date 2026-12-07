import RedlineKit
import SwiftUI

/// The weeks to come, cycle by cycle and phase by phase: each phase a titled group with its
/// dates. A cycle not yet in force says so on its first group: forecast, or waiting to be
/// taken. Every week opens: its program once written, the engine's draft before.
struct ComingWeeks: View {
    let cycles: [(cycle: Notebook.PlanCycle, weeks: [Notebook.PlanWeek])]

    var body: some View {
        VStack(alignment: .leading, spacing: Space.section) {
            ForEach(Array(groups.enumerated()), id: \.offset) { _, group in
                if let first = group.weeks.first, let last = group.weeks.last {
                    VStack(alignment: .leading, spacing: 0) {
                        if let cycle = group.heads {
                            CycleHead(cycle: cycle, certainty: first.certainty)
                        }
                        SectionTitle(text: PlanWords.phase(first.phase).capitalized(with: Locale(identifier: "fr_FR")),
                                     meta: PlanWords.dates(from: first.monday, through: last.monday))
                        VStack(spacing: 0) {
                            ForEach(Array(group.weeks.enumerated()), id: \.element.week) { index, week in
                                if index > 0 { Divider() }
                                WeekRow(week: week)
                            }
                        }
                        .padding(.horizontal, Space.m)
                        .surface()
                    }
                }
            }
        }
    }

    /// Each cycle's weeks cut where their phase changes; the first group of a cycle not in
    /// force carries its head.
    private var groups: [(heads: Notebook.PlanCycle?, weeks: [Notebook.PlanWeek])] {
        cycles.flatMap { cycle, weeks in
            var start = 0
            return PlanWords.runs(of: weeks).map { run in
                defer { start += run.count }
                let unsure = start == 0 && [.forecast, .proposed].contains(weeks[0].certainty)
                return (unsure ? cycle : nil, Array(weeks[start..<start + run.count]))
            }
        }
    }
}

/// A cycle not yet in force, over its weeks: its title and how sure it is.
private struct CycleHead: View {
    let cycle: Notebook.PlanCycle
    let certainty: Notebook.PlanWeek.Certainty

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Space.s) {
            Text(cycle.race.map { "\(PlanWords.title(of: cycle)), \($0.name)" } ?? PlanWords.title(of: cycle))
                .textRole(.secondary).fontWeight(.semibold)
            Spacer(minLength: Space.xs)
            Text(certainty == .proposed ? "À valider" : "Prévisionnel v1")
                .font(.caption2.weight(.semibold)).textCase(.uppercase)
                .padding(.horizontal, Space.xs).padding(.vertical, 3)
                .overlay(Capsule().strokeBorder(Palette.muted, style: StrokeStyle(lineWidth: 1, dash: [3, 2])))
                .foregroundStyle(Palette.muted)
        }
        .padding(.bottom, Space.xs)
        .accessibilityElement(children: .combine)
    }
}

/// A week on its line: its Monday and whether it deloads, its key sessions, its volume (run
/// against planned once run). It opens the week.
private struct WeekRow: View {
    let week: Notebook.PlanWeek

    var body: some View {
        NavigationLink(value: WeekLink(label: week.week)) { row }
            .buttonStyle(.plain)
    }

    private var row: some View {
        HStack(alignment: .top, spacing: Space.s) {
            VStack(alignment: .leading, spacing: 2) {
                Text(PlanWords.monday(week.monday)).textRole(.secondary).fontWeight(.semibold)
                if week.deload {
                    Text("Décharge").font(.caption2.weight(.semibold)).textCase(.uppercase)
                        .foregroundStyle(Palette.muted)
                        .lineLimit(1).minimumScaleFactor(0.8)
                }
            }
            .frame(width: 64, alignment: .leading)
            VStack(alignment: .leading, spacing: Space.s) {
                ForEach(week.keys, id: \.position) { key in
                    KeyLine(key: key, compact: true)
                }
                if week.keys.isEmpty {
                    Text("Sans séance clé").textRole(.secondary).foregroundStyle(Palette.muted)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .layoutPriority(1)
            volume.fixedSize()
            Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(Palette.faint)
                .padding(.top, 4)
        }
        .padding(.vertical, Space.s)
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }

    private var volume: some View {
        VStack(alignment: .trailing, spacing: 0) {
            if week.state == .done, let done = week.doneKm {
                let off = week.onTrame == false
                Text(Numbers.text(done)).figure(.medium)
                    .foregroundStyle(off ? Palette.over : Palette.ink)
                Text(off ? "hors trame, sur \(Numbers.text(week.volumeKm))" : "sur \(Numbers.text(week.volumeKm))")
                    .textRole(.caption).foregroundStyle(off ? Palette.over : Palette.muted)
            } else {
                Text(Numbers.text(week.volumeKm)).figure(.medium, .planned)
                Text("km").textRole(.caption).foregroundStyle(Palette.muted)
            }
        }
    }
}

/// A key session: its shape, its name and dose, then how hard it goes and how it recovers;
/// on a week's line, how hard alone, the shape showing the recoveries. A flagship carries
/// the red star.
struct KeyLine: View {
    let key: Notebook.PlanKey
    var compact = false

    var body: some View {
        VStack(alignment: .leading, spacing: Space.xxs) {
            if !key.bars.isEmpty {
                KeyProfile(bars: key.bars).padding(.bottom, 2)
            }
            HStack(alignment: .firstTextBaseline, spacing: 5) {
                if key.role == .flagship {
                    Image(systemName: "star.fill").font(.caption).foregroundStyle(Palette.accent)
                        .accessibilityLabel("Séance phare")
                }
                Text(PlanWords.name(of: key))
                    .font(compact ? TextRole.secondary.font.weight(.semibold) : TextRole.body.font.weight(.semibold))
            }
            if let detail = PlanWords.detail(of: key, recovery: !compact) {
                Text(detail).textRole(compact ? .caption : .secondary).foregroundStyle(Palette.muted)
            }
            if !compact {
                ForEach(PlanWords.blockLines(of: key), id: \.self) { line in
                    Text(line).textRole(.secondary).foregroundStyle(Palette.muted)
                }
            }
        }
        .accessibilityElement(children: .combine)
    }
}

/// A key session's shape: each stretch of work a bar as long as it lasts, each recovery a
/// low step after it, all on one scale, so that 3 × 10′ reads longer than 6 × 45″ and a
/// ladder shows its steps.
struct KeyProfile: View {
    let bars: [Notebook.PlanKey.Bar]
    /// The repetitions' colour, and the recoveries': ink and pale on paper, the surface's own
    /// on the day's card.
    var work = Palette.data
    var ease = Palette.ghost

    /// Points per minute of the session.
    private let perMinute: CGFloat = 2.4
    private let height: CGFloat = 9

    var body: some View {
        HStack(alignment: .bottom, spacing: 1.5) {
            ForEach(Array(bars.enumerated()), id: \.offset) { _, bar in
                RoundedRectangle(cornerRadius: 2).fill(work)
                    .frame(width: max(3, CGFloat(bar.work) / 60 * perMinute), height: height)
                if bar.recovery > 0 {
                    RoundedRectangle(cornerRadius: 1).fill(ease)
                        .frame(width: max(3, CGFloat(bar.recovery) / 60 * perMinute), height: 3)
                }
            }
        }
        .frame(height: height, alignment: .bottom)
        .accessibilityHidden(true)
    }
}
