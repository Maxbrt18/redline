import RedlineKit
import SwiftUI

/// Plan: the cycle in force, on paper. The head says what the cycle is for and whether it
/// holds: the share of the planned volume run so far. Then the proposal waiting to be taken,
/// the trame (planned in bars, run in dots), the week in progress, the weeks run folded into
/// one line, the weeks to come phase by phase, and what follows the cycle.
struct PlanScreen: View {
    let session: NotebookSession

    var body: some View {
        NotebookScreen(title: NotebookTab.plan.title, session: session,
                       model: ScreenModel(.plan), onTrack: false, settings: true) { plan in
            PlanHero(plan: plan)
        } content: { plan in
            PlanContent(plan: plan, session: session)
        }
        .navigationDestination(for: WeekLink.self) { link in
            WeekScreen(session: session, label: link.label, root: false)
        }
    }
}

private struct PlanHero: View {
    let plan: Notebook.PlanView

    var body: some View {
        VStack(alignment: .leading, spacing: Space.m) {
            if let cycle = plan.cycle {
                VStack(alignment: .leading, spacing: 2) {
                    Text(headline(of: cycle)).textRole(.body).fontWeight(.semibold)
                    if let when = when(of: cycle) {
                        Text(when).textRole(.body).foregroundStyle(Palette.muted)
                    }
                }
                HeldFigure(weeks: cycle.weeks)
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

/// The head's figure: the share of the planned volume the weeks run have run; before the
/// first week is over, where the athlete stands in the cycle.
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
    @Environment(\.reloadScreen) private var reload

    var body: some View {
        VStack(alignment: .leading, spacing: Space.section) {
            if let proposal = plan.proposal {
                ProposalBanner(proposal: proposal) { showingProposal = true }
            }
            if let cycle = plan.cycle {
                trame(cycle)
                if let current = cycle.weeks.first(where: { $0.state == .current }) {
                    ThisWeek(week: current)
                }
                let run = cycle.weeks.filter { $0.state == .done }
                if !run.isEmpty {
                    RunWeeks(weeks: run)
                }
                ComingWeeks(weeks: cycle.weeks.filter { $0.state == .upcoming })
                Text(PlanWords.next(of: cycle)).textRole(.secondary).foregroundStyle(Palette.muted)
            }
        }
        .sheet(isPresented: $showingProposal) {
            ProposalSheet(session: session) { await reload() }
        }
    }

    private func trame(_ cycle: Notebook.PlanCycle) -> some View {
        let capped = cycle.risks.first { $0.kind == .timeBound }
        return VStack(alignment: .leading, spacing: Space.s) {
            SectionTitle(text: "La trame", meta: "km par semaine")
            TrameBars(weeks: cycle.weeks, allowed: capped?.reference)
            TrameLegend(weeks: cycle.weeks)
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
                    .background(Palette.track, in: .capsule)
                    .foregroundStyle(Palette.onTrack)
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
