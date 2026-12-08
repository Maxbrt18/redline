import RedlineKit
import SwiftUI

/// The weeks to come, cycle by cycle: each cycle under its title and how sure it is; a
/// cycle of several phases folds each phase in its own surface, the phase of the week
/// selected open. A week shows on one line, its key sessions named; selected, it unfolds
/// them, each with its shape, and the link that opens it.
struct ComingWeeks: View {
    let cycles: [(cycle: Notebook.PlanCycle, weeks: [Notebook.PlanWeek])]
    /// The week the trame and the list hold selected.
    @Binding var selected: String?
    /// The phases opened or closed by hand, by their first week; the others follow the
    /// selection.
    @State private var opened: [String: Bool] = [:]

    var body: some View {
        VStack(alignment: .leading, spacing: Space.section) {
            ForEach(Array(cycles.enumerated()), id: \.offset) { _, entry in
                if let first = entry.weeks.first {
                    VStack(alignment: .leading, spacing: Space.s) {
                        CycleHead(cycle: entry.cycle, weeks: entry.weeks, certainty: first.certainty)
                        let runs = Self.runs(of: entry.weeks)
                        if entry.cycle.kind == .preparation || runs.count > 1 {
                            ForEach(runs, id: \.first?.week) { run in
                                phase(run)
                            }
                        } else {
                            rows(entry.weeks).surface()
                        }
                    }
                }
            }
        }
    }

    private func phase(_ weeks: [Notebook.PlanWeek]) -> some View {
        let key = weeks.first?.week ?? ""
        let open = opened[key] ?? weeks.contains { $0.week == selected }
        return VStack(spacing: 0) {
            Button {
                withAnimation(.snappy) {
                    opened[key] = !open
                    if open, weeks.contains(where: { $0.week == selected }) { selected = nil }
                }
            } label: {
                HStack(spacing: Space.s) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(weeks.first.map { PlanWords.phase($0.phase).capitalized(with: Locale(identifier: "fr_FR")) } ?? "")
                            .textRole(.body).fontWeight(.semibold)
                        Text(Self.summary(of: weeks)).textRole(.secondary).foregroundStyle(Palette.muted)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    Chevron(open: open)
                }
                .padding(.horizontal, Space.m).padding(.vertical, Space.s)
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityHint(open ? "Replie la phase" : "Déplie la phase")
            if open {
                Divider()
                rows(weeks)
            }
        }
        .surface()
    }

    private func rows(_ weeks: [Notebook.PlanWeek]) -> some View {
        VStack(spacing: 0) {
            ForEach(Array(weeks.enumerated()), id: \.element.week) { index, week in
                if index > 0 { Divider().padding(.leading, Space.m) }
                WeekRow(week: week, open: selected == week.week) {
                    withAnimation(.snappy) { selected = selected == week.week ? nil : week.week }
                }
            }
        }
    }

    /// `6 semaines, de 50 à 67 km`.
    static func summary(of weeks: [Notebook.PlanWeek]) -> String {
        let volumes = weeks.map(\.volumeKm)
        let low = Numbers.text((volumes.min() ?? 0).rounded()), high = Numbers.text((volumes.max() ?? 0).rounded())
        let count = weeks.count == 1 ? "1 semaine" : "\(weeks.count) semaines"
        return low == high ? "\(count), \(low) km" : "\(count), de \(low) à \(high) km"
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

/// A cycle over its weeks: its title on one line, then how sure it is.
private struct CycleHead: View {
    let cycle: Notebook.PlanCycle
    let weeks: [Notebook.PlanWeek]
    let certainty: Notebook.PlanWeek.Certainty

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(cycle.race.map { "\(PlanWords.title(of: cycle)), \($0.name)" } ?? PlanWords.title(of: cycle))
                .textRole(.heading).lineLimit(1)
            Text(status).textRole(.secondary).foregroundStyle(Palette.muted)
        }
        .accessibilityElement(children: .combine)
    }

    /// How sure the cycle is, with the day it ends or opens: `En cours, jusqu’au 13 décembre`.
    private var status: String {
        let opens = weeks.first.map { PlanWords.day($0.monday) } ?? ""
        switch certainty {
        case .forecast: return "Prévisionnel, réécrit à son ouverture le \(opens)"
        case .proposed: return "À valider, à partir du \(opens)"
        default:
            guard let last = weeks.last, let sunday = Day(last.monday)?.adding(6) else { return "En cours" }
            return "En cours, jusqu’au \(PlanWords.day(sunday.text))"
        }
    }
}

/// A week on its line: its Monday as a calendar shows it, what it holds in words, its
/// volume. Open, its key sessions with their shape, and the link to the week.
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
                    NavigationLink(value: WeekLink(label: week.week)) {
                        HStack(spacing: Space.xs) {
                            Text("Voir la semaine du \(PlanWords.monday(week.monday))")
                            Image(systemName: "chevron.right").font(.footnote.weight(.semibold))
                        }
                        .textRole(.body).fontWeight(.semibold)
                        .padding(.horizontal, Space.m).padding(.vertical, Space.xs)
                        .background(Palette.panel, in: .capsule)
                    }
                    .buttonStyle(.plain)
                }
                .padding(.leading, Space.m + 44 + Space.s)
                .padding(.trailing, Space.m)
                .padding(.bottom, Space.m)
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
            Text(caption).textRole(.secondary).foregroundStyle(Palette.muted)
                .lineLimit(2)
                .frame(maxWidth: .infinity, alignment: .leading)
            HStack(alignment: .lastTextBaseline, spacing: 2) {
                Text(Numbers.text(week.volumeKm)).figure(.medium, .planned)
                Text("km").textRole(.caption).foregroundStyle(Palette.muted)
            }
            .fixedSize()
            Chevron(open: open)
        }
        .padding(.horizontal, Space.m).padding(.vertical, Space.s)
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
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

    /// `Cette semaine, 6,6 km courus`; `Décharge, 1 séance : Seuil`;
    /// `4 séances : Seuil, Côtes, Allure semi`.
    private var caption: String {
        if week.state == .current {
            return "Cette semaine, \(Numbers.text(week.doneKm ?? 0)) km courus"
        }
        let names = week.keys.reduce(into: [String]()) { found, key in
            let name = Notebook.kinds[key.workout]?.name ?? PlanWords.name(of: key)
            if !found.contains(name) { found.append(name) }
        }
        let count = week.keys.count
        let sessions = count == 0 ? "Sans séance clé"
            : "\(count) séance\(count > 1 ? "s" : "") : \(names.joined(separator: ", "))"
        return week.deload ? "Décharge, \(sessions.prefix(1).lowercased() + sessions.dropFirst())" : sessions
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
