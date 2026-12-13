import RedlineKit
import SwiftUI

/// Progress: what is behind. The distance a week usually holds, the closed weeks drawn and
/// read one at a time, the way to all of them and to the archives; then the watched zone and
/// the race capabilities. The three reads start, refresh and fail apart: a failure of the
/// weeks hides neither the zone nor the archives.
struct ProgressScreen: View {
    let session: NotebookSession
    @State private var weeks = ScreenModel(.weeks)
    @State private var injury = ScreenModel(.injury(), clearsOnAbsence: true)
    @State private var race = ScreenModel(.race)
    /// The week read under the plot; none, the newest.
    @State private var selected: String?

    var body: some View {
        NotebookScreen(title: NotebookTab.progress.title, session: session, model: weeks,
                       companions: [injury, race], beneath: AnyView(beneath)) { view in
            if let mean = VolumeMean(weeks: view.weeks, reference: session.referenceDay) {
                mean
            }
        } content: { view in
            Volume(weeks: view.weeks, reference: session.referenceDay, selected: $selected)
        }
    }

    /// The archives once the screen's own read has settled, so that its placeholder never
    /// moves them; the zone and the capabilities together once both reads have settled, under
    /// every link of the page, so that nothing arriving late moves a target.
    @ViewBuilder private var beneath: some View {
        if settled(weeks) {
            VStack(alignment: .leading, spacing: Space.section) {
                NavigationLink(value: ArchivesLink()) { ChevronRow(text: "Archives") }
                    .buttonStyle(.plain)
                    .padding(.top, weeks.value?.weeks.isEmpty == false ? 0 : Space.section)
                if settled(injury), settled(race) {
                    // Without the weeks, the page's own retry reads the zone and the capabilities again.
                    let failures = weeks.value != nil
                    ZoneBlock(model: injury, session: session, saysFailure: failures)
                    CapabilitiesBlock(model: race, session: session, saysFailure: failures)
                }
            }
            .padding(.bottom, Space.l)
        }
    }

    /// A read has answered, or failed, at least once.
    private func settled<Value>(_ model: ScreenModel<Value>) -> Bool {
        model.phase != .empty && model.phase != .loading
    }
}

/// The mean of the newest closed weeks, four at most, zeros included: the distance a week
/// usually holds. It names how many weeks it reads, and their dates when the record skips
/// some. Nothing under two weeks: a mean of one is the week itself.
private struct VolumeMean: View {
    let mean: Double
    let count: Int
    /// The dates read, when the weeks are not the last ones in a row.
    let span: String?

    init?(weeks: [Notebook.PastWeek], reference: Day) {
        let recent = Array(weeks.prefix(4))
        guard recent.count > 1 else { return nil }
        mean = recent.map(\.kmDone).reduce(0, +) / Double(recent.count)
        count = recent.count
        let mondays = recent.compactMap { Day($0.monday) }
        let current = Day.monday(of: reference.isoWeek) ?? reference
        let inRow = mondays.count == recent.count
            && mondays.enumerated().allSatisfy { $0.element == current.adding(-7 * ($0.offset + 1)) }
        span = inRow ? nil : mondays.last.flatMap { first in
            mondays.first.map { weeksSpan(from: first, to: $0, reference: reference) }
        }
    }

    var body: some View {
        LeadingMetric(role: .hero, value: Numbers.text(mean), unit: "km") {
            if let span {
                Text("en moyenne sur \(count) semaines renseignées")
                Text("du \(span)")
            } else {
                Text("en moyenne")
                Text("\(count) dernières semaines terminées")
            }
        }
    }
}

/// The closed weeks: their key, the plot, the week read under it, the way to all of them.
/// A single week is its own reading, opening the week; none, a sentence.
private struct Volume: View {
    let weeks: [Notebook.PastWeek]
    let reference: Day
    @Binding var selected: String?

    var body: some View {
        if weeks.isEmpty {
            Text("Aucune semaine terminée pour l’instant.").textRole(.secondary).foregroundStyle(Palette.muted)
        } else {
            let drawn = Array(weeks.prefix(6).reversed())
            let readings = drawn.map { PastWeekReading.content(of: $0, reference: reference) }
            let shown = drawn.firstIndex { $0.week == selected } ?? drawn.count - 1
            VStack(alignment: .leading, spacing: 0) {
                if drawn.count > 1 {
                    PastWeeksKey(weeks: drawn).padding(.bottom, Space.xs)
                    PastWeeksChart(weeks: drawn, reference: reference, selection: $selected) { week in
                        PastWeekReading.spoken(PastWeekReading.content(of: week, reference: reference))
                    }
                }
                NavigationLink(value: WeekLink(label: drawn[shown].week)) {
                    WeekSelectionLabel(content: readings[shown], reserving: readings, opens: true)
                }
                .buttonStyle(.plain)
                .navigationLinkIndicatorVisibility(.hidden)
                .accessibilityHint("Ouvre la semaine")
                .padding(.top, drawn.count > 1 ? Space.s : 0)
                NavigationLink(value: AllWeeks()) { ChevronRow(text: "Toutes les semaines") }
                    .buttonStyle(.plain)
            }
            // A selection the record no longer holds gives way to the newest week.
            .onChange(of: weeks.map(\.week)) { _, held in
                if let selected, !held.contains(selected) { self.selected = nil }
            }
        }
    }
}

/// The watched zones, from their own read: the first one's peak at effort this week against
/// its ceiling, opening its timeline; the others by name, grouped. A failure says so with its
/// own retry, unless the page already says it cannot read; no watched zone, nothing.
private struct ZoneBlock: View {
    let model: ScreenModel<Notebook.InjuryView>
    let session: NotebookSession
    let saysFailure: Bool

    var body: some View {
        if let view = model.value {
            VStack(alignment: .leading, spacing: Space.s) {
                NavigationLink(value: PainLink(zone: view.zone, label: view.label)) { ZoneSummary(view: view) }
                    .buttonStyle(.plain)
                let others = view.zones.filter { $0.zone != view.zone }
                if !others.isEmpty {
                    VStack(spacing: 0) {
                        ForEach(Array(others.enumerated()), id: \.element.zone) { index, zone in
                            if index > 0 { InsetRule() }
                            NavigationLink(value: PainLink(zone: zone.zone, label: zone.label)) {
                                ChevronRow(text: zone.label).padding(.horizontal, Space.m)
                            }
                        }
                    }
                    .buttonStyle(.plain)
                    .surface()
                }
            }
        } else if model.phase == .failed, saysFailure {
            Unread(subject: "Zone suivie", failure: model.failure) { Task { await model.load(with: session) } }
        }
    }
}

/// The first watched zone on the paper, one link: its name, this week's peak at effort, the
/// ceiling, and a crossing said once in words beside its arrow. The figure is the athlete's
/// own scale, raw; a zero stays a zero and a week without a reading says so.
private struct ZoneSummary: View {
    let view: Notebook.InjuryView

    var body: some View {
        let peak = view.weeks.first { $0.week == view.week }?.peak
        let over = (peak ?? 0) > view.cap
        let cap = Numbers.text(view.cap)
        VStack(alignment: .leading, spacing: Space.xs) {
            HStack(alignment: .firstTextBaseline, spacing: Space.s) {
                Text(view.label).textRole(.heading).foregroundStyle(Palette.ink)
                Spacer(minLength: Space.xs)
                Image(systemName: "chevron.right")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(Palette.faint)
            }
            LeadingMetric(role: .large, value: peak.map { Numbers.text($0) }) {
                if over {
                    Label("au-dessus du plafond de \(cap)", systemImage: "arrow.up.right")
                        .fontWeight(.semibold)
                        .foregroundStyle(Palette.over)
                } else {
                    Text("plafond \(cap)")
                }
                Text(peak == nil ? "Pas de mesure cette semaine" : "Pic à l’effort cette semaine")
                    .textRole(.secondary)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .contentShape(.rect)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(view.label + ", " + (peak.map {
            "pic à l’effort cette semaine \(Numbers.spoken(Numbers.text($0))), plafond \(cap)"
                + (over ? ", au-dessus du plafond" : "")
        } ?? "pas de mesure cette semaine, plafond \(cap)"))
    }
}

/// The race capabilities, from the race's read, when it scores some.
private struct CapabilitiesBlock: View {
    let model: ScreenModel<Notebook.RaceView>
    let session: NotebookSession
    let saysFailure: Bool

    var body: some View {
        if let items = model.value?.capabilities, !items.isEmpty {
            Capabilities(items: items)
        } else if model.phase == .failed, saysFailure {
            Unread(subject: "Capacités course", failure: model.failure) { Task { await model.load(with: session) } }
        }
    }
}

/// A block whose read failed: what it is, why, and its own retry.
private struct Unread: View {
    let subject: String
    let failure: String?
    let retry: () -> Void

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: Space.s) {
            VStack(alignment: .leading, spacing: 2) {
                Text(subject).textRole(.body).foregroundStyle(Palette.ink)
                Text(failure ?? "Indisponible pour l’instant.").textRole(.secondary).foregroundStyle(Palette.muted)
            }
            Spacer(minLength: Space.xs)
            Button("Réessayer", action: retry)
                .font(.footnote.weight(.semibold))
                .tint(Palette.ink)
                .frame(minHeight: 44)
        }
    }
}
