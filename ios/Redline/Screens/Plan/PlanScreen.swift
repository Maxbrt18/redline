import RedlineKit
import SwiftUI

/// The cycle, Programme's second scale, on paper. Under the picker, the race the plan runs to,
/// which opens the race screen. Then what waits for the athlete when something does: what
/// changed against the first version, a proposal to read. Then where the athlete stands, the
/// phase and the week in the cycle, over the trame to the horizon and the dated reading of
/// the week inspected; then what the weeks run add up to, and the weeks to come phase by
/// phase, each as sure as it is.
struct PlanScreen: View {
    let session: NotebookSession
    /// The view Programme keeps loaded.
    let model: ScreenModel<Notebook.PlanView>
    @Binding var scale: ProgrammeScale

    var body: some View {
        NotebookScreen(title: NotebookTab.programme.title, session: session, model: model) {
            ScalePicker(scale: $scale)
        } hero: { plan in
            PlanHero(plan: plan, today: session.referenceDay)
        } content: { plan in
            PlanContent(plan: plan, session: session)
        }
    }
}

/// The race the plan runs to, as one quiet link: its name, its day, and in race week the
/// days left. Without a race the head stays empty: the phase line names the cycle.
private struct PlanHero: View {
    let plan: Notebook.PlanView
    let today: Day

    var body: some View {
        if let race = plan.objective {
            NavigationLink(value: RaceLink()) { Objective(race: race, today: today) }
                .buttonStyle(.plain)
                .navigationLinkIndicatorVisibility(.hidden)
                .padding(.top, Space.xs)
        }
    }
}

/// The race, its day under it, the way the week's dates sit under the picker. A countdown
/// only in race week, where it takes the red line; a race past reads as its date alone.
private struct Objective: View {
    let race: Notebook.PlanRace
    let today: Day

    var body: some View {
        HStack(alignment: .center, spacing: Space.s) {
            VStack(alignment: .leading, spacing: 2) {
                Text(race.name).textRole(.heading)
                if let day {
                    Text(day).textRole(.secondary).foregroundStyle(Palette.muted)
                }
            }
            Spacer(minLength: Space.xs)
            if let days, days <= Countdown.raceWeek {
                Text("J-\(days)").figure(.medium).foregroundStyle(Countdown.colour(days: days))
            }
            Image(systemName: "chevron.right")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(Palette.faint)
        }
        .frame(minHeight: 44)
        .contentShape(.rect)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(spoken)
        .accessibilityHint("Ouvre la course")
    }

    /// `Dimanche 6 décembre`.
    private var day: String? {
        PlanWords.raceDay(race).map { $0.prefix(1).uppercased() + $0.dropFirst() }
    }

    /// The days from the reference day to the race; nil once it is past.
    private var days: Int? {
        guard let day = Day(race.date) else { return nil }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = .gmt
        return calendar.dateComponents([.day], from: today.date, to: day.date).day.flatMap { $0 >= 0 ? $0 : nil }
    }

    private var spoken: String {
        var words = "Objectif, \(race.name)"
        if let day { words += ", \(day)" }
        if let days, days <= Countdown.raceWeek {
            words += days == 0 ? ", aujourd’hui" : days == 1 ? ", demain" : ", dans \(days) jours"
        }
        return words
    }
}

private struct PlanContent: View {
    let plan: Notebook.PlanView
    let session: NotebookSession
    @State private var showingProposal = false
    /// The week inspected on the trame; none, the week in progress.
    @State private var selected: String?
    /// The week a pick settled on: its phase opens in the weeks to come.
    @State private var revealed: String?
    @Environment(\.reloadScreen) private var reload

    var body: some View {
        VStack(alignment: .leading, spacing: Space.section) {
            if let cycle = plan.cycle, !plan.changes.isEmpty {
                ChangesSection(cycle: cycle, changes: plan.changes)
            }
            if let proposal = plan.proposal {
                ProposalSection(proposal: proposal) { showingProposal = true }
            }
            if let cycle = plan.cycle {
                trame(cycle, weeks: plan.trameWeeks(of: cycle))
                coming(cycle)
            } else {
                VStack(alignment: .leading, spacing: Space.xxs) {
                    Text("Pas de cycle en cours").textRole(.title)
                    Text("Le planificateur en met un en place à son prochain passage.")
                        .textRole(.secondary).foregroundStyle(Palette.muted)
                }
            }
        }
        .sheet(isPresented: $showingProposal) {
            ProposalSheet(session: session) { await reload() }
        }
    }

    /// Where the athlete stands, the key of the trame, the trame, then right under it the
    /// week inspected and what the weeks over add up to.
    private func trame(_ cycle: Notebook.PlanCycle, weeks: [Notebook.PlanWeek]) -> some View {
        let phase = cycle.current?.phase
        let reading = { (week: Notebook.PlanWeek) in
            TrameReading.content(of: week, phase: phase, reference: session.referenceDay)
        }
        let readings = weeks.map(reading)
        let shown = weeks.firstIndex { $0.week == selected }
            ?? weeks.firstIndex { $0.state == .current } ?? (weeks.isEmpty ? nil : 0)
        return VStack(alignment: .leading, spacing: 0) {
            PhaseLine(cycle: cycle, named: plan.objective != nil)
                .padding(.bottom, Space.m)
            TrameLegend(weeks: weeks)
                .padding(.bottom, Space.xs)
            TrameBars(weeks: weeks, selection: $selected,
                      settled: { revealed = $0 },
                      spoken: { TrameReading.spoken(reading($0), unsure: $0.unsure) })
            if let shown {
                NavigationLink(value: WeekLink(label: weeks[shown].week)) {
                    WeekSelectionLabel(content: readings[shown], reserving: readings, opens: true)
                }
                .buttonStyle(.plain)
                .navigationLinkIndicatorVisibility(.hidden)
                .accessibilityHint("Ouvre la semaine")
                .padding(.top, Space.s)
            }
            if let completed = CompletedWeeks(weeks: weeks) {
                completed.padding(.top, Space.s)
            }
        }
    }

    /// The weeks to come, the cycle in force first, then the horizon's; what follows last.
    private func coming(_ cycle: Notebook.PlanCycle) -> some View {
        let cycles = [(cycle, plan.held(cycle).filter { $0.state != .done })] + plan.horizon.map { ($0, $0.weeks) }
        let open = revealed ?? cycle.current?.week
        return TitledSection(title: "À venir") {
            if cycles.contains(where: { !$0.1.isEmpty }) {
                ComingWeeks(cycles: cycles, goal: plan.objective, revealed: open)
            }
            if !cycle.risks.isEmpty {
                Risks(risks: cycle.risks)
            }
            Text(PlanWords.next(of: plan.horizon.last ?? cycle)).textRole(.secondary)
                .foregroundStyle(Palette.muted)
        }
    }
}

/// The phase the week in progress belongs to, at the scale of a session's title, and that
/// week's place in the cycle in force. A cycle of a single kind names itself; without a race
/// over it, its dates follow. Before the cycle opens or once it is over, the cycle and its
/// period.
private struct PhaseLine: View {
    let cycle: Notebook.PlanCycle
    /// The race over the page already says where the cycle goes.
    let named: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            ViewThatFits(in: .horizontal) {
                HStack(alignment: .firstTextBaseline, spacing: Space.s) {
                    title
                    Spacer(minLength: Space.xs)
                    position
                }
                VStack(alignment: .leading, spacing: 2) {
                    title
                    position
                }
            }
            if let period {
                Text(period).textRole(.secondary).foregroundStyle(Palette.muted)
            }
        }
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isHeader)
    }

    private var title: some View {
        Text(heading).textRole(.title).fixedSize(horizontal: false, vertical: true)
    }

    private var position: some View {
        Text(ordinal).textRole(.secondary).foregroundStyle(Palette.muted).fixedSize()
    }

    private var heading: String {
        guard let current = cycle.current, cycle.kind == .preparation else { return PlanWords.title(of: cycle) }
        return PlanWords.phaseTitle(current.phase)
    }

    /// `Semaine 5 sur 13`; before or after the cycle, its length.
    private var ordinal: String {
        let count = cycle.weeks.count
        guard let index = cycle.weeks.firstIndex(where: { $0.state == .current }) else {
            return count == 1 ? "1 semaine" : "\(count) semaines"
        }
        return "Semaine \(index + 1) sur \(count)"
    }

    /// The cycle's dates, when nothing over the line gives them.
    private var period: String? {
        guard !named || cycle.current == nil, let first = cycle.weeks.first, let last = cycle.weeks.last else { return nil }
        return "Du \(PlanWords.dates(from: first.monday, through: last.monday))"
    }
}

/// The risks the cycle carries, in plain words after the weeks they shape.
private struct Risks: View {
    let risks: [Notebook.PlanRisk]

    var body: some View {
        VStack(alignment: .leading, spacing: Space.xs) {
            ForEach(Array(risks.enumerated()), id: \.offset) { _, risk in
                Text(PlanWords.risk(risk)).textRole(.secondary).foregroundStyle(Palette.ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}

/// What the weeks over have run against the trame, in one quiet line under the reading: only
/// the weeks with a measure count, and the line says so when some have none. A single week
/// over says nothing the reading does not.
private struct CompletedWeeks: View {
    let over: Int
    let measured: [Notebook.PlanWeek]

    init?(weeks: [Notebook.PlanWeek]) {
        let over = weeks.filter { $0.state == .done }
        let measured = over.filter { $0.doneKm != nil }
        guard over.count > 1, !measured.isEmpty else { return nil }
        self.over = over.count
        self.measured = measured
    }

    var body: some View {
        let done = Numbers.text(measured.compactMap(\.doneKm).reduce(0, +))
        let planned = Numbers.text(measured.map(\.volumeKm).reduce(0, +))
        let weeks = measured.count == over ? "\(over) semaines terminées" : "\(measured.count) semaines mesurées sur \(over)"
        Text("\(weeks) : \(done) sur \(planned)\u{00a0}km")
            .textRole(.secondary).foregroundStyle(Palette.muted)
            .fixedSize(horizontal: false, vertical: true)
    }
}

extension Notebook.PlanView {
    /// The race the plan runs to: the goal, else the race of the preparation in force.
    var objective: Notebook.PlanRace? {
        goal ?? cycle.flatMap { $0.kind == .preparation ? $0.race : nil }
    }

    /// The cycle's weeks the horizon leaves it: a general block gives way to the goal's
    /// preparation from its first week.
    func held(_ cycle: Notebook.PlanCycle) -> [Notebook.PlanWeek] {
        guard let first = horizon.first?.weeks.first?.week else { return cycle.weeks }
        return cycle.weeks.filter { $0.week < first }
    }

    /// The weeks the trame shows, in ISO order: the cycle's, then the horizon's to the goal.
    func trameWeeks(of cycle: Notebook.PlanCycle) -> [Notebook.PlanWeek] {
        (held(cycle) + horizon.flatMap(\.weeks)).sorted { $0.week < $1.week }
    }
}

extension Notebook.PlanCycle {
    /// The week in progress, when the cycle holds it.
    var current: Notebook.PlanWeek? { weeks.first { $0.state == .current } }
}

/// The proposal waiting for the athlete: what it is, from when, how high it goes and until
/// when it waits. One tap opens it whole, in a sheet; reading it writes nothing.
private struct ProposalSection: View {
    let proposal: Notebook.PlanProposalSummary
    let open: () -> Void

    var body: some View {
        TitledSection(title: "Proposition du coach") {
            Button(action: open) {
                HStack(spacing: Space.s) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(proposal.race.map { "Préparation, \($0.name)" } ?? "Préparation")
                            .textRole(.body).fontWeight(.semibold).foregroundStyle(Palette.ink)
                        Text("\(proposal.weeks) semaines à partir du \(PlanWords.day(proposal.startsOn)), "
                             + "jusqu’à \(Numbers.text(proposal.peakKm))\u{00a0}km par semaine")
                            .textRole(.secondary).foregroundStyle(Palette.muted)
                        Text("Elle t’attend jusqu’au \(PlanWords.day(proposal.expiresOn))")
                            .textRole(.secondary).foregroundStyle(Palette.muted)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    Image(systemName: "chevron.right")
                        .font(.footnote.weight(.semibold))
                        .foregroundStyle(Palette.faint)
                        .accessibilityHidden(true)
                }
                .padding(.horizontal, Space.m).padding(.vertical, Space.s)
                .frame(minHeight: 56)
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityHint("Ouvre la proposition")
            .surface()
        }
    }
}

/// What the cycle opened in place of its forecast changed, while its first week runs: each
/// week moved, its volume before and now, the key sessions it had before. It stays until the
/// athlete says it is read, once per cycle; showing it marks nothing.
private struct ChangesSection: View {
    let cycle: Notebook.PlanCycle
    let changes: [Notebook.PlanWeekChange]
    @AppStorage("plan.readChanges") private var read = ""
    @Environment(\.displayScale) private var displayScale

    var body: some View {
        if read != key {
            TitledSection(title: "Ton plan a bougé") {
                Text("Le cycle s’est réécrit à son ouverture, sur ce que tu as couru.")
                    .textRole(.secondary).foregroundStyle(Palette.muted)
                    .fixedSize(horizontal: false, vertical: true)
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(changes, id: \.week) { change in
                        row(change)
                        rule
                    }
                    Button {
                        withAnimation(.easeOut(duration: 0.2)) { read = key }
                    } label: {
                        Text("Compris").textRole(.body).fontWeight(.semibold).foregroundStyle(Palette.ink)
                            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                            .padding(.horizontal, Space.m)
                            .contentShape(.rect)
                    }
                    .buttonStyle(.plain)
                    .accessibilityHint("Masque ces changements pour ce cycle")
                }
                .surface()
            }
        }
    }

    private var rule: some View {
        Rectangle().fill(Palette.grid).frame(height: 1 / displayScale)
            .padding(.leading, Space.m)
            .accessibilityHidden(true)
    }

    /// The cycle, by its first week and its kind.
    private var key: String { "\(cycle.weeks.first?.week ?? ""):\(cycle.kind.rawValue)" }

    /// A week changed: its volume before and now, and the key sessions it had before.
    private func row(_ change: Notebook.PlanWeekChange) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Space.s) {
            VStack(alignment: .leading, spacing: 2) {
                Text("Semaine du \(PlanWords.day(change.monday))").textRole(.body).foregroundStyle(Palette.ink)
                if change.keysChanged {
                    Text(keys(change)).textRole(.secondary).foregroundStyle(Palette.muted)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: Space.xs)
            HStack(alignment: .firstTextBaseline, spacing: Space.xxs) {
                Text(Numbers.text(change.volumeKmBefore)).textRole(.body).foregroundStyle(Palette.muted)
                Text("→").textRole(.body).foregroundStyle(Palette.muted).accessibilityLabel("devient")
                Text("\(Numbers.text(change.volumeKm))\u{00a0}km").textRole(.body).fontWeight(.semibold)
            }
            .monospacedDigit()
            .fixedSize()
        }
        .padding(.horizontal, Space.m).padding(.vertical, Space.s)
        .accessibilityElement(children: .combine)
    }

    private func keys(_ change: Notebook.PlanWeekChange) -> String {
        let before = change.keysBefore.map { PlanWords.name(of: $0) }
        return before.isEmpty ? "Des séances clés en plus" : "Séances clés revues, avant : \(before.joined(separator: ", "))"
    }
}
