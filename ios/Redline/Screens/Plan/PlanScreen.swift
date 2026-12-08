import RedlineKit
import SwiftUI

/// The cycle, Programme's second scale, on paper. The head says what the plan runs to (the
/// goal's race opens the race screen) and whether the cycle holds: the share of the planned
/// volume run so far. Then what changed against the first version, the proposal waiting to
/// be taken, the trame to the horizon (planned in bars, forecast hatched, run in dots), the
/// weeks to come phase by phase, each as sure as it is, and what follows.
struct PlanScreen: View {
    let session: NotebookSession
    /// The view Programme keeps loaded.
    let model: ScreenModel<Notebook.PlanView>
    @Binding var scale: ProgrammeScale

    var body: some View {
        NotebookScreen(title: NotebookTab.programme.title, session: session, model: model) { plan in
            VStack(alignment: .leading, spacing: Space.s) {
                ScalePicker(scale: $scale)
                PlanHero(plan: plan)
            }
        } content: { plan in
            PlanContent(plan: plan, session: session)
        }
    }
}

private struct PlanHero: View {
    let plan: Notebook.PlanView

    var body: some View {
        VStack(alignment: .leading, spacing: Space.m) {
            if let cycle = plan.cycle {
                if let goal = plan.goal {
                    NavigationLink(value: RaceLink()) { Objective(race: goal, when: when(goal: goal)) }
                        .buttonStyle(.plain)
                } else if cycle.kind == .preparation, let race = cycle.race {
                    NavigationLink(value: RaceLink()) { Objective(race: race, when: when(of: cycle)) }
                        .buttonStyle(.plain)
                } else {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(headline(of: cycle)).textRole(.body).fontWeight(.semibold)
                        if let when = when(of: cycle) {
                            Text(when).textRole(.body).foregroundStyle(Palette.muted)
                        }
                    }
                }
                HeldFigure(weeks: plan.trameWeeks(of: cycle))
            } else {
                Text("Le planificateur met un cycle en place à son prochain passage.")
                    .textRole(.secondary).foregroundStyle(Palette.muted)
            }
        }
        .padding(.top, Space.xs)
    }

    /// `Préparation, Semi des Berges`; `Préparation générale, maintenir`.
    private func headline(of cycle: Notebook.PlanCycle) -> String {
        let title = PlanWords.title(of: cycle)
        return cycle.race.map { "\(title), \($0.name)" } ?? title
    }

    /// `Dimanche 21 mars, dans 15 semaines`: the goal's day and the weeks left to it.
    private func when(goal: Notebook.PlanRace) -> String? {
        guard let day = PlanWords.raceDay(goal), let race = Day(goal.date) else { return nil }
        let head = day.prefix(1).uppercased() + day.dropFirst()
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = .gmt
        let left = (calendar.dateComponents([.day], from: Day(.now).date, to: race.date).day ?? 0) / 7
        switch left {
        case ..<1: return "\(head), cette semaine"
        case 1: return "\(head), la semaine prochaine"
        default: return "\(head), dans \(left) semaines"
        }
    }

    /// `Dimanche 6 décembre, dans 8 semaines`; without a race, the cycle's dates.
    private func when(of cycle: Notebook.PlanCycle) -> String? {
        guard let first = cycle.weeks.first, let last = cycle.weeks.last else { return nil }
        guard let race = cycle.race, let day = PlanWords.raceDay(race) else {
            return "Du \(PlanWords.dates(from: first.monday, through: last.monday))"
        }
        let head = day.prefix(1).uppercased() + day.dropFirst()
        guard let index = cycle.weeks.firstIndex(where: { $0.state == .current }) else { return head }
        let left = cycle.weeks.count - index - 1
        switch left {
        case 0: return "\(head), cette semaine"
        case 1: return "\(head), la semaine prochaine"
        default: return "\(head), dans \(left) semaines"
        }
    }
}

/// The head's figure, over the weeks the trame shows: the share of the planned volume the
/// weeks run have run; before the first week is over, where the athlete stands in the plan,
/// to the goal when the horizon runs to it.
private struct HeldFigure: View {
    let weeks: [Notebook.PlanWeek]

    var body: some View {
        let run = weeks.filter { $0.state == .done }
        let planned = run.map(\.volumeKm).reduce(0, +)
        let done = run.compactMap(\.doneKm).reduce(0, +)
        HStack(alignment: .lastTextBaseline, spacing: Space.s) {
            if planned > 0 {
                HStack(alignment: .lastTextBaseline, spacing: 0) {
                    Text("\(Int((done / planned * 100).rounded()))").figure(.hero)
                    Text("%").figure(.large)
                }
                VStack(alignment: .leading, spacing: 0) {
                    Text("du volume prévu couru").foregroundStyle(Palette.muted)
                    Text("\(Numbers.text(done)) km sur \(Numbers.text(planned))").fontWeight(.semibold)
                }
                .textRole(.secondary)
            } else if let index = weeks.firstIndex(where: { $0.state == .current }) {
                Text("\(index + 1)").figure(.hero)
                Text("semaine sur \(weeks.count)").textRole(.secondary).foregroundStyle(Palette.muted)
            } else if let first = weeks.first {
                Text("\(weeks.count)").figure(.hero)
                Text("semaines à partir du \(PlanWords.day(first.monday))")
                    .textRole(.secondary).foregroundStyle(Palette.muted)
            }
        }
        .accessibilityElement(children: .combine)
    }
}

private struct PlanContent: View {
    let plan: Notebook.PlanView
    let session: NotebookSession
    @State private var showingProposal = false
    /// The week picked on the trame or in the list, which the other follows.
    @State private var selected: String?
    @Environment(\.reloadScreen) private var reload

    var body: some View {
        VStack(alignment: .leading, spacing: Space.section) {
            if let cycle = plan.cycle, !plan.changes.isEmpty {
                ChangesBanner(cycle: cycle, changes: plan.changes)
            }
            if let proposal = plan.proposal {
                ProposalBanner(proposal: proposal) { showingProposal = true }
            }
            if let cycle = plan.cycle {
                let kept = plan.held(cycle)
                trame(cycle, weeks: plan.trameWeeks(of: cycle))
                if !plan.horizon.isEmpty {
                    FirstVersionNote()
                }
                ComingWeeks(cycles: [(cycle, kept.filter { $0.state != .done })]
                            + plan.horizon.map { ($0, $0.weeks) },
                            selected: $selected)
                Text(PlanWords.next(of: plan.horizon.last ?? cycle)).textRole(.secondary)
                    .foregroundStyle(Palette.muted)
            }
        }
        .sheet(isPresented: $showingProposal) {
            ProposalSheet(session: session) { await reload() }
        }
    }

    private func trame(_ cycle: Notebook.PlanCycle, weeks: [Notebook.PlanWeek]) -> some View {
        let capped = cycle.risks.first { $0.kind == .timeBound }
        return VStack(alignment: .leading, spacing: Space.s) {
            SectionTitle(text: plan.goal == nil || plan.horizon.isEmpty ? "La trame" : "Jusqu’à l’objectif",
                         meta: "km par semaine")
            TrameBars(weeks: weeks, allowed: capped?.reference, selection: $selected)
            TrameLegend(weeks: weeks)
            if !cycle.risks.isEmpty {
                VStack(alignment: .leading, spacing: Space.xs) {
                    ForEach(Array(cycle.risks.enumerated()), id: \.offset) { _, risk in
                        HStack(alignment: .firstTextBaseline, spacing: Space.s) {
                            if risk.kind == .timeBound {
                                RoundedRectangle(cornerRadius: 2)
                                    .strokeBorder(Palette.muted, style: StrokeStyle(lineWidth: 1.2, dash: [3, 2]))
                                    .frame(width: 14, height: 10)
                                    .accessibilityHidden(true)
                            }
                            Text(PlanWords.risk(risk)).textRole(.secondary)
                        }
                    }
                }
                .padding(Space.m)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(Palette.panel, in: .rect(cornerRadius: Radius.surface))
            }
        }
    }
}

private extension Notebook.PlanView {
    /// The cycle's weeks the horizon leaves it: a general block gives way to the goal's
    /// preparation from its first week.
    func held(_ cycle: Notebook.PlanCycle) -> [Notebook.PlanWeek] {
        guard let first = horizon.first?.weeks.first?.week else { return cycle.weeks }
        return cycle.weeks.filter { $0.week < first }
    }

    /// The weeks the trame shows: the cycle's, then the horizon's to the goal.
    func trameWeeks(of cycle: Notebook.PlanCycle) -> [Notebook.PlanWeek] {
        held(cycle) + horizon.flatMap(\.weeks)
    }
}

/// The race the cycle aims at, on its own surface: its name, its day, the days left in the
/// red line. It opens the race screen.
private struct Objective: View {
    let race: Notebook.PlanRace
    let when: String?

    var body: some View {
        HStack(spacing: Space.s) {
            VStack(alignment: .leading, spacing: 2) {
                Text("Objectif").font(.footnote.weight(.semibold)).foregroundStyle(Palette.muted)
                Text(race.name).textRole(.heading)
                if let when { Text(when).textRole(.secondary).foregroundStyle(Palette.muted) }
            }
            Spacer(minLength: Space.xs)
            if let days {
                Text("J-\(days)").figure(.large).foregroundStyle(Countdown.colour(days: days))
            }
            Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(Palette.faint)
        }
        .padding(Space.m)
        .surface()
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }

    /// The days from today to the race.
    private var days: Int? {
        guard let day = Day(race.date) else { return nil }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = .gmt
        return calendar.dateComponents([.day], from: Day(.now).date, to: day.date).day.flatMap { $0 >= 0 ? $0 : nil }
    }
}

/// The proposal waiting for the athlete, in ink: one tap opens it whole.
private struct ProposalBanner: View {
    let proposal: Notebook.PlanProposalSummary
    let open: () -> Void

    var body: some View {
        Button(action: open) {
            VStack(alignment: .leading, spacing: Space.xs) {
                Text("Proposition en attente").font(TextRole.caption.font.weight(.semibold))
                    .foregroundStyle(Palette.onDoneAlert)
                Text(proposal.race.map { "Préparation, \($0.name)" } ?? "Préparation")
                    .textRole(.heading)
                Text("\(proposal.weeks) semaines à partir du \(PlanWords.day(proposal.startsOn)), "
                     + "jusqu’à \(Numbers.text(proposal.peakKm))\u{00a0}km par semaine. "
                     + "Elle t’attend jusqu’au \(PlanWords.day(proposal.expiresOn)).")
                    .textRole(.secondary).opacity(0.86)
                Text("Voir la proposition").textRole(.body).bold()
                    .padding(.horizontal, Space.m).padding(.vertical, Space.s)
                    .background(Palette.accent, in: .capsule)
                    .foregroundStyle(Palette.bg)
                    .padding(.top, Space.xxs)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(Space.m)
            .foregroundStyle(Palette.onDone)
            .background(Palette.done, in: .rect(cornerRadius: Radius.card))
        }
        .buttonStyle(.plain)
    }
}

/// What the cycle opened in place of its forecast changed, in ink, while its first week
/// runs: each week moved, its volume before and now, the key sessions it had before. It
/// stays until the athlete says it is read, once per cycle.
private struct ChangesBanner: View {
    let cycle: Notebook.PlanCycle
    let changes: [Notebook.PlanWeekChange]
    @AppStorage("plan.readChanges") private var read = ""

    var body: some View {
        if read != key {
            VStack(alignment: .leading, spacing: Space.xs) {
                Text("Ton plan a bougé").font(TextRole.caption.font.weight(.semibold))
                    .foregroundStyle(Palette.onDoneAlert)
                Text(PlanWords.title(of: cycle)).textRole(.heading)
                Text("Le cycle s’est écrit à son ouverture, sur ce que tu as couru. "
                     + "Ce qui change par rapport à la première version :")
                    .textRole(.secondary).opacity(0.86)
                VStack(alignment: .leading, spacing: Space.xxs) {
                    ForEach(changes, id: \.week) { change in
                        Text(line(change)).textRole(.secondary)
                    }
                }
                .padding(.top, Space.xxs)
                Button("Compris") { read = key }
                    .textRole(.body).bold()
                    .padding(.horizontal, Space.m).padding(.vertical, Space.s)
                    .background(Palette.accent, in: .capsule)
                    .foregroundStyle(Palette.bg)
                    .buttonStyle(.plain)
                    .padding(.top, Space.xxs)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(Space.m)
            .foregroundStyle(Palette.onDone)
            .background(Palette.done, in: .rect(cornerRadius: Radius.card))
        }
    }

    /// The cycle, by its first week and its kind.
    private var key: String { "\(cycle.weeks.first?.week ?? ""):\(cycle.kind.rawValue)" }

    /// A week changed: its volume before and now, and the key sessions it had before.
    private func line(_ change: Notebook.PlanWeekChange) -> String {
        var text = "Semaine du \(PlanWords.day(change.monday)) : "
            + "\(Numbers.text(change.volumeKmBefore)) → \(Numbers.text(change.volumeKm))\u{00a0}km"
        if change.keysChanged {
            let before = change.keysBefore.map { PlanWords.name(of: $0) }
            text += before.isEmpty ? ", des séances clés en plus"
                : ", séances clés revues (avant : \(before.joined(separator: ", ")))"
        }
        return text
    }
}

/// What the horizon is: a first version of the whole plan, rewritten as it comes.
private struct FirstVersionNote: View {
    var body: some View {
        Label {
            Text("Une première version de tout ton plan, écrite par le moteur. Les semaines hachurées "
                 + "changeront : chaque cycle est réécrit à son ouverture, sur ce que tu auras couru.")
        } icon: {
            Image(systemName: "pencil.and.outline")
        }
        .textRole(.secondary)
        .padding(Space.m)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Palette.panel, in: .rect(cornerRadius: Radius.surface))
    }
}
