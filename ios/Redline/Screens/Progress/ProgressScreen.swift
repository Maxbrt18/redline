import Charts
import RedlineKit
import SwiftUI

/// Progress: what is behind. The volume of the last closed weeks, the pain of the watched
/// zones week by week, the race capabilities scored at the review, then the archives.
struct ProgressScreen: View {
    let session: NotebookSession

    var body: some View {
        NotebookScreen(title: NotebookTab.progress.title, session: session, model: ScreenModel(.weeks)) { _ in
            EmptyView()
        } content: { weeks in
            VStack(alignment: .leading, spacing: Space.section) {
                Volume(weeks: weeks.weeks)
                PainSummary(session: session)
                RaceCapabilities(session: session)
                VStack(alignment: .leading, spacing: 0) {
                    SectionTitle(text: "Archives")
                    NavigationLink(value: ArchivesLink()) { ChevronRow(text: "Bilans et cartes mensuelles") }
                        .buttonStyle(.plain)
                }
            }
            .padding(.bottom, Space.l)
        }
    }
}

/// The kilometres of the last six closed weeks in front of their target, the average of
/// the last four, then the latest weeks as lines.
private struct Volume: View {
    let weeks: [Notebook.PastWeek]

    var body: some View {
        VStack(alignment: .leading, spacing: Space.s) {
            SectionTitle(text: "Volume", meta: "semaines closes")
            if weeks.isEmpty {
                Text("Aucune semaine close au registre.").textRole(.secondary).foregroundStyle(Palette.muted)
            } else {
                PastWeeksChart(weeks: Array(weeks.prefix(6).reversed()))
                let recent = weeks.prefix(4)
                Text("Moyenne des \(recent.count) dernières semaines : \(Text("\(Numbers.text(recent.map(\.kmDone).reduce(0, +) / Double(recent.count), digits: 0)) km").fontWeight(.semibold).foregroundStyle(Palette.ink))")
                    .textRole(.secondary).foregroundStyle(Palette.muted)
                VStack(spacing: 0) {
                    ForEach(weeks.prefix(3), id: \.week) { week in
                        NavigationLink(value: WeekLink(label: week.week)) { PastWeekLine(week: week) }
                            .buttonStyle(.plain)
                    }
                    if weeks.count > 3 {
                        NavigationLink(value: AllWeeks()) {
                            WeekLine(title: "Toutes les semaines", detail: "\(weeks.count) semaines au registre", figure: "")
                        }
                        .buttonStyle(.plain)
                    }
                }
            }
        }
    }
}

/// The first watched zone: its peak this week against the ceiling, its peaks week by week,
/// the way to its screen; the other zones as lines.
private struct PainSummary: View {
    let session: NotebookSession
    @State private var model = ScreenModel(.injury())

    var body: some View {
        // A stack that always exists: a `.task` on an empty group would never start.
        VStack(alignment: .leading, spacing: Space.s) {
            if let view = model.value {
                SectionTitle(text: view.label, meta: "douleur au pic, par semaine")
                NavigationLink(value: PainLink(zone: view.zone, label: view.label)) { card(view) }
                    .buttonStyle(.plain)
                ForEach(view.zones.filter { $0.zone != view.zone }, id: \.zone) { zone in
                    NavigationLink(value: PainLink(zone: zone.zone, label: zone.label)) { ChevronRow(text: zone.label) }
                        .buttonStyle(.plain)
                }
            }
        }
        .task { await model.load(with: session) }
    }

    private func card(_ view: Notebook.InjuryView) -> some View {
        let peak = view.weeks.last?.peak
        return VStack(alignment: .leading, spacing: Space.s) {
            let over = (peak ?? 0) > view.cap
            HStack(alignment: .lastTextBaseline, spacing: Space.xs) {
                if over {
                    Image(systemName: "arrow.up.right").font(.title3.weight(.bold)).foregroundStyle(Palette.over)
                        .accessibilityLabel("au-dessus du plafond")
                }
                Text(peak.map { Numbers.text($0) } ?? "–").figure(.large)
                    .foregroundStyle(over ? Palette.over : Palette.ink)
                Text(peak == nil ? "rien noté cette semaine" : "/10 cette semaine, plafond \(Numbers.text(view.cap))")
                    .textRole(.secondary).foregroundStyle(Palette.muted)
                Spacer(minLength: Space.xs)
                Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(Palette.faint)
            }
            Chart {
                RuleMark(y: .value("Plafond", view.cap))
                    .foregroundStyle(Palette.accent)
                    .lineStyle(StrokeStyle(lineWidth: 1.5, dash: [4, 4]))
                ForEach(view.weeks.filter { $0.peak != nil }, id: \.week) { week in
                    LineMark(x: .value("Semaine", "S\(week.week.suffix(2))"), y: .value("Pic", week.peak ?? 0))
                        .foregroundStyle(Palette.data)
                    PointMark(x: .value("Semaine", "S\(week.week.suffix(2))"), y: .value("Pic", week.peak ?? 0))
                        .foregroundStyle((week.peak ?? 0) > view.cap ? Palette.over : Palette.data)
                }
            }
            .chartYScale(domain: 0...max(view.cap * 2, view.weeks.compactMap(\.peak).max() ?? 0))
            .chartYAxis(.hidden)
            .frame(height: 90)
            .accessibilityLabel("Pics de douleur par semaine, devant le plafond")
        }
        .padding(Space.m)
        .surface()
        .contentShape(.rect)
    }
}

/// The race capabilities, from the race's view.
private struct RaceCapabilities: View {
    let session: NotebookSession
    @State private var model = ScreenModel(.race)

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            if let items = model.value?.capabilities, !items.isEmpty {
                Capabilities(items: items)
            }
        }
        .task { await model.load(with: session) }
    }
}
