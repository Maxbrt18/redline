import RedlineKit
import SwiftUI

/// The week in progress: what it has run against what it plans, its key sessions, its long
/// run, and its written program when there is one.
struct ThisWeek: View {
    let week: Notebook.PlanWeek

    var body: some View {
        let done = week.doneKm ?? 0
        VStack(alignment: .leading, spacing: Space.m) {
            HStack(alignment: .firstTextBaseline) {
                Text("Cette semaine").textRole(.heading).accessibilityAddTraits(.isHeader)
                Spacer(minLength: Space.xs)
                Text(PlanWords.dates(from: week.monday, through: week.monday))
                    .textRole(.caption).foregroundStyle(Palette.muted)
            }
            VStack(alignment: .leading, spacing: Space.xs) {
                HStack(alignment: .lastTextBaseline, spacing: Space.xs) {
                    Text(Numbers.text(done)).figure(.large)
                    Text("sur \(Numbers.text(week.volumeKm))\u{00a0}km").textRole(.secondary).foregroundStyle(Palette.muted)
                }
                ProgressView(value: min(done, week.volumeKm), total: max(week.volumeKm, 0.1))
                    .tint(Palette.accent)
            }
            .accessibilityElement(children: .combine)
            ForEach(week.keys, id: \.position) { key in
                Divider()
                KeyLine(key: key)
            }
            if week.longRunKm > 0 {
                Divider()
                VStack(alignment: .leading, spacing: Space.xxs) {
                    HStack(alignment: .firstTextBaseline) {
                        Text("Sortie longue").textRole(.body).fontWeight(.semibold)
                        Spacer(minLength: Space.xs)
                        Text("\(Numbers.text(week.longRunKm))\u{00a0}km").textRole(.secondary).foregroundStyle(Palette.muted)
                    }
                    if let portion = PlanWords.portion(of: week) {
                        Text(portion).textRole(.secondary).foregroundStyle(Palette.muted)
                    }
                }
                .accessibilityElement(children: .combine)
            }
            if week.written {
                Divider()
                NavigationLink(value: WeekLink(label: week.week)) {
                    HStack {
                        Text("Voir la semaine").textRole(.body).fontWeight(.semibold)
                        Spacer(minLength: Space.xs)
                        Image(systemName: "chevron.right").font(.footnote.weight(.semibold))
                    }
                    .foregroundStyle(Palette.accent)
                    .frame(minHeight: 44)
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
            }
        }
        .padding(Space.m)
        .surface()
    }
}

/// The weeks run, folded into one line that opens them: how many, and what they ran
/// against what they planned.
struct RunWeeks: View {
    let weeks: [Notebook.PlanWeek]
    @State private var open = false

    var body: some View {
        let planned = weeks.map(\.volumeKm).reduce(0, +)
        let done = weeks.compactMap(\.doneKm).reduce(0, +)
        VStack(alignment: .leading, spacing: 0) {
            Button {
                withAnimation(.snappy) { open.toggle() }
            } label: {
                HStack(spacing: Space.s) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(weeks.count > 1 ? "\(weeks.count) semaines courues" : "1 semaine courue")
                            .textRole(.body).fontWeight(.semibold)
                        Text(summary(done: done, planned: planned))
                            .textRole(.secondary).foregroundStyle(Palette.muted)
                    }
                    Spacer(minLength: Space.xs)
                    Image(systemName: "chevron.down")
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(Palette.faint)
                        .rotationEffect(.degrees(open ? 180 : 0))
                }
                .padding(Space.m)
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityHint(open ? "Replie les semaines courues" : "Déplie les semaines courues")
            if open {
                VStack(spacing: 0) {
                    ForEach(weeks, id: \.week) { week in
                        Divider()
                        WeekRow(week: week)
                    }
                }
                .padding(.horizontal, Space.m)
            }
        }
        .surface()
    }

    /// `122,9 km sur 126 prévus, 1 hors trame`.
    private func summary(done: Double, planned: Double) -> String {
        let off = weeks.filter { $0.onTrame == false }.count
        let head = "\(Numbers.text(done)) km sur \(Numbers.text(planned)) prévus"
        return off == 0 ? head : "\(head), \(off) hors trame"
    }
}

/// The weeks to come, phase by phase: each phase a titled group with its dates.
struct ComingWeeks: View {
    let weeks: [Notebook.PlanWeek]

    var body: some View {
        VStack(alignment: .leading, spacing: Space.section) {
            ForEach(Array(groups.enumerated()), id: \.offset) { _, group in
                if let first = group.first, let last = group.last {
                    VStack(alignment: .leading, spacing: 0) {
                        SectionTitle(text: PlanWords.phase(first.phase).capitalized(with: Locale(identifier: "fr_FR")),
                                     meta: PlanWords.dates(from: first.monday, through: last.monday))
                        VStack(spacing: 0) {
                            ForEach(Array(group.enumerated()), id: \.element.week) { index, week in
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

    /// The weeks cut where their phase changes.
    private var groups: [[Notebook.PlanWeek]] {
        var start = 0
        return PlanWords.runs(of: weeks).map { run in
            defer { start += run.count }
            return Array(weeks[start..<start + run.count])
        }
    }
}

/// A week on its line: its Monday and whether it deloads, its key sessions, its volume (run
/// against planned once run). A week whose program is written opens it.
private struct WeekRow: View {
    let week: Notebook.PlanWeek

    var body: some View {
        if week.written {
            NavigationLink(value: WeekLink(label: week.week)) { row(chevron: true) }
                .buttonStyle(.plain)
        } else {
            row(chevron: false)
        }
    }

    private func row(chevron: Bool) -> some View {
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
            if chevron {
                Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(Palette.faint)
                    .padding(.top, 4)
            }
        }
        .padding(.vertical, Space.s)
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }

    private var volume: some View {
        VStack(alignment: .trailing, spacing: 0) {
            if week.state == .done, let done = week.doneKm {
                Text(Numbers.text(done)).figure(.medium)
                    .foregroundStyle(week.onTrame == false ? Palette.accent : Palette.ink)
                Text("sur \(Numbers.text(week.volumeKm))").textRole(.caption).foregroundStyle(Palette.muted)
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
