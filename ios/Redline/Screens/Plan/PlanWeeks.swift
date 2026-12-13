import RedlineKit
import SwiftUI

/// The weeks to come, cycle by cycle: the cycle in force first, under the page's own head;
/// each cycle after it under its title and how sure it is. A cycle of several phases folds
/// each phase under a heading on the paper, its weeks in one group when open; the phase of
/// the week the trame settled on opens. A week shows on one line, its key sessions named; a
/// tap unfolds them, each with its shape, and the link that opens the week.
struct ComingWeeks: View {
    let cycles: [(cycle: Notebook.PlanCycle, weeks: [Notebook.PlanWeek])]
    /// The race over the page: a cycle running to it does not name it again.
    let goal: Notebook.PlanRace?
    /// The week a pick on the trame settled on: its phase opens.
    let revealed: String?
    /// The phases opened or closed by hand, by cycle and first week; the others follow
    /// `revealed`.
    @State private var manual: [String: Bool] = [:]
    /// The weeks unfolded, by their label: independent of the trame and of the phases.
    @State private var unfolded: Set<String> = []

    var body: some View {
        VStack(alignment: .leading, spacing: Space.l) {
            ForEach(Array(cycles.enumerated()), id: \.offset) { index, entry in
                if let first = entry.weeks.first {
                    VStack(alignment: .leading, spacing: Space.xs) {
                        if index > 0 {
                            CycleHead(cycle: entry.cycle, weeks: entry.weeks, certainty: first.certainty, goal: goal)
                        }
                        let runs = Self.runs(of: entry.weeks)
                        if entry.cycle.kind == .preparation || runs.count > 1 {
                            VStack(alignment: .leading, spacing: 0) {
                                ForEach(runs, id: \.first?.week) { run in
                                    phase(run, in: entry.cycle)
                                }
                            }
                        } else {
                            rows(entry.weeks).surface()
                        }
                    }
                }
            }
        }
        .onChange(of: revealed) { _, week in
            // An intentional pick opens its phase again, even one closed by hand.
            guard let week, let key = key(holding: week) else { return }
            withAnimation(.easeOut(duration: 0.2)) { manual[key] = nil }
        }
    }

    private func key(_ cycle: Notebook.PlanCycle, _ weeks: [Notebook.PlanWeek]) -> String {
        "\(cycle.weeks.first?.week ?? ""):\(cycle.kind.rawValue):\(weeks.first?.week ?? "")"
    }

    private func key(holding week: String) -> String? {
        for entry in cycles {
            for run in Self.runs(of: entry.weeks) where run.contains(where: { $0.week == week }) {
                return key(entry.cycle, run)
            }
        }
        return nil
    }

    private func phase(_ weeks: [Notebook.PlanWeek], in cycle: Notebook.PlanCycle) -> some View {
        let key = key(cycle, weeks)
        let open = manual[key] ?? weeks.contains { $0.week == revealed }
        return VStack(alignment: .leading, spacing: 0) {
            Button {
                withAnimation(.easeOut(duration: 0.2)) { manual[key] = !open }
            } label: {
                HStack(alignment: .firstTextBaseline, spacing: Space.s) {
                    Text(weeks.first.map { PlanWords.phaseTitle($0.phase) } ?? "")
                        .textRole(.body).fontWeight(.semibold).foregroundStyle(Palette.ink)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    Text(Self.count(weeks)).textRole(.secondary).foregroundStyle(Palette.muted)
                    Chevron(open: open)
                }
                .frame(minHeight: 44)
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityHint(open ? "Replie la phase" : "Déplie la phase")
            if open {
                rows(weeks).surface().padding(.bottom, Space.xs)
            }
        }
    }

    private func rows(_ weeks: [Notebook.PlanWeek]) -> some View {
        VStack(spacing: 0) {
            ForEach(Array(weeks.enumerated()), id: \.element.week) { index, week in
                if index > 0 { WeekRule() }
                WeekRow(week: week, open: unfolded.contains(week.week)) {
                    withAnimation(.easeOut(duration: 0.2)) {
                        if unfolded.contains(week.week) { unfolded.remove(week.week) } else { unfolded.insert(week.week) }
                    }
                }
            }
        }
    }

    /// `1 semaine`, `5 semaines`.
    static func count(_ weeks: [Notebook.PlanWeek]) -> String {
        weeks.count == 1 ? "1 semaine" : "\(weeks.count) semaines"
    }

    /// A cycle's weeks cut where their phase changes.
    static func runs(of weeks: [Notebook.PlanWeek]) -> [[Notebook.PlanWeek]] {
        var start = 0
        return PlanWords.runs(of: weeks).map { run in
            defer { start += run.count }
            return Array(weeks[start..<start + run.count])
        }
    }
}

/// A cycle after the one in force: its title, its race only when it is not the page's, then
/// how sure it is. A forecast unfolds why it will change.
private struct CycleHead: View {
    let cycle: Notebook.PlanCycle
    let weeks: [Notebook.PlanWeek]
    let certainty: Notebook.PlanWeek.Certainty
    let goal: Notebook.PlanRace?
    @State private var open = false

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(title).textRole(.heading).accessibilityAddTraits(.isHeader)
            if certainty == .forecast {
                Button {
                    withAnimation(.easeOut(duration: 0.2)) { open.toggle() }
                } label: {
                    HStack(alignment: .firstTextBaseline, spacing: Space.xs) {
                        Text(status).frame(maxWidth: .infinity, alignment: .leading)
                        Chevron(open: open)
                    }
                    .textRole(.secondary).foregroundStyle(Palette.muted)
                    .frame(minHeight: 44)
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .accessibilityHint(open ? "Replie l’explication" : "Déplie l’explication")
                if open {
                    Text("Une première version écrite par le moteur. Chaque cycle est réécrit à son "
                         + "ouverture, sur ce que tu auras couru.")
                        .textRole(.secondary).foregroundStyle(Palette.muted)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.bottom, Space.xs)
                }
            } else {
                Text(status).textRole(.secondary).foregroundStyle(Palette.muted)
            }
        }
    }

    private var title: String {
        guard let race = cycle.race, race != goal else { return PlanWords.title(of: cycle) }
        return "\(PlanWords.title(of: cycle)), \(race.name)"
    }

    /// How sure the cycle is, with the day it opens or ends: `Prévisionnel, dès le 2 novembre`.
    private var status: String {
        let opens = weeks.first.map { PlanWords.day($0.monday) } ?? ""
        switch certainty {
        case .forecast: return "Prévisionnel, réécrit à son ouverture le \(opens)"
        case .proposed: return "À valider, à partir du \(opens)"
        default:
            guard let last = weeks.last, let sunday = Day(last.monday)?.adding(6) else { return "En cours" }
            return "Du \(opens) au \(PlanWords.day(sunday.text))"
        }
    }
}

/// A week on its line: its Monday as a calendar shows it, what it holds in words, its
/// volume. Open, its key sessions with their shape, its long run, then the link to the week,
/// apart from the line that folds.
private struct WeekRow: View {
    let week: Notebook.PlanWeek
    let open: Bool
    let toggle: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Button(action: toggle) { line }
                .buttonStyle(.plain)
                .accessibilityHint(open ? "Replie la semaine" : "Montre ses séances clés")
            if open {
                VStack(alignment: .leading, spacing: Space.s) {
                    ForEach(week.keys, id: \.position) { key in
                        KeyLine(key: key, compact: true)
                    }
                    if week.longRunKm > 0 {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Sortie longue \(Numbers.text(week.longRunKm))\u{00a0}km")
                                .font(TextRole.secondary.font.weight(.semibold))
                            if let portion = PlanWords.portion(of: week) {
                                Text(portion).textRole(.caption).foregroundStyle(Palette.muted)
                            }
                        }
                        .accessibilityElement(children: .combine)
                    }
                    NavigationLink(value: WeekLink(label: week.week)) {
                        HStack(spacing: Space.xs) {
                            Text("Voir la semaine").textRole(.body).fontWeight(.semibold).foregroundStyle(Palette.ink)
                            Image(systemName: "chevron.right").font(.footnote.weight(.semibold))
                                .foregroundStyle(Palette.faint)
                        }
                        .frame(minHeight: 44)
                        .contentShape(.rect)
                    }
                    .buttonStyle(.plain)
                    .navigationLinkIndicatorVisibility(.hidden)
                }
                .padding(.leading, Space.m + 44 + Space.s)
                .padding(.trailing, Space.m)
                .padding(.bottom, Space.xxs)
            }
        }
    }

    private var line: some View {
        HStack(spacing: Space.s) {
            VStack(spacing: 0) {
                Text(day).figure(.medium)
                Text(month).textRole(.caption).foregroundStyle(Palette.muted)
            }
            .frame(width: 44)
            VStack(alignment: .leading, spacing: 2) {
                ViewThatFits(in: .horizontal) {
                    HStack(alignment: .firstTextBaseline, spacing: Space.xs) {
                        title.frame(maxWidth: .infinity, alignment: .leading)
                        volume
                    }
                    VStack(alignment: .leading, spacing: 2) {
                        title
                        volume
                    }
                }
                if let detail {
                    Text(detail).textRole(.secondary).foregroundStyle(Palette.muted)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            Chevron(open: open)
        }
        .padding(.horizontal, Space.m).padding(.vertical, Space.xs)
        .frame(minHeight: 56)
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }

    private var title: some View {
        Text(names.isEmpty ? "Sans séance clé" : names.joined(separator: ", "))
            .textRole(.body).fontWeight(names.isEmpty ? .regular : .semibold)
            .foregroundStyle(names.isEmpty ? Palette.muted : Palette.ink)
            .fixedSize(horizontal: false, vertical: true)
    }

    /// The week's planned volume, as a plan reads in the week: in words, the unit attached.
    private var volume: some View {
        Text("\(Numbers.text(week.volumeKm))\u{00a0}km").textRole(.body).monospacedDigit()
            .foregroundStyle(Palette.muted).fixedSize()
    }

    /// `4`, `1er`.
    private var day: String {
        guard let monday = Day(week.monday) else { return "" }
        return monday.day == 1 ? "1er" : "\(monday.day)"
    }

    /// `janv.`.
    private var month: String {
        Day(week.monday)?.date.formatted(Date.FormatStyle(timeZone: .gmt).locale(Locale(identifier: "fr_FR")).month(.abbreviated)) ?? ""
    }

    /// The kinds of its key sessions, each once: `Seuil, Côtes`.
    private var names: [String] {
        week.keys.reduce(into: [String]()) { found, key in
            let name = Notebook.kinds[key.workout]?.name ?? PlanWords.name(of: key)
            if !found.contains(name) { found.append(name) }
        }
    }

    /// What the names do not say: the week in progress and what it ran, a deload, a flagship,
    /// a count the names fold: `Cette semaine, 14,1 km courus`; `Décharge`; `2 séances clés`.
    private var detail: String? {
        var parts: [String] = []
        if week.state == .current {
            parts.append(week.doneKm.map { "Cette semaine, \(Numbers.text($0))\u{00a0}km courus" } ?? "Cette semaine")
        }
        if week.deload { parts.append(parts.isEmpty ? "Décharge" : "décharge") }
        if week.keys.contains(where: { $0.role == .flagship }) {
            parts.append(parts.isEmpty ? "Séance phare" : "séance phare")
        }
        if week.keys.count > names.count {
            parts.append("\(week.keys.count) séances clés")
        }
        return parts.isEmpty ? nil : parts.joined(separator: ", ")
    }
}

/// The line between two weeks of a group, one physical pixel in `grid`, from their words.
private struct WeekRule: View {
    @Environment(\.displayScale) private var scale

    var body: some View {
        Rectangle().fill(Palette.grid).frame(height: 1 / scale)
            .padding(.leading, Space.m + 44 + Space.s)
            .accessibilityHidden(true)
    }
}

/// The disclosure mark of a line that folds: down when closed, up when open.
private struct Chevron: View {
    let open: Bool

    var body: some View {
        Image(systemName: "chevron.down")
            .font(.footnote.weight(.semibold))
            .foregroundStyle(Palette.faint)
            .rotationEffect(.degrees(open ? 180 : 0))
            .accessibilityHidden(true)
    }
}


/// A key session: its shape, its name and dose, then how hard it goes and how it recovers;
/// on a week's line, how hard alone, the shape showing the recoveries. A flagship carries
/// the ink star the trame draws over its week.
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
                    Image(systemName: "star.fill").font(.caption).foregroundStyle(Palette.ink)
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
