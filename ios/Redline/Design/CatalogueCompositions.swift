#if DEBUG
import RedlineKit
import SwiftUI

/// The shared readings composed as the screens will use them, on fictional data: the day's
/// head with one question, a week's reading under its date row, the days of a week and a
/// session away from its calendar, a weekly chart with its fixed reading, the figures a
/// leading reading must hold, and a group of navigation rows.
/// Debug builds only, in the design catalogue.
enum CatalogueCompositions {
    /// Today's head: the session, its red prescription with the qualifier on its baseline,
    /// the weather, then the morning question on its card.
    struct DayHead: View {
        var body: some View {
            VStack(alignment: .leading, spacing: Space.l) {
                VStack(alignment: .leading, spacing: Space.xs) {
                    Text("EF, permis accompagné").textRole(.title)
                    LeadingMetric(role: .day, value: "55′", color: Palette.accent) {
                        Text("au maximum")
                        Text("FC ≤ 157 bpm").foregroundStyle(Palette.ink)
                    }
                    Text("4°, ressenti 2°, nuit à 19\u{00a0}h\u{00a0}05").textRole(.secondary).foregroundStyle(Palette.muted)
                }
                TitledSection(title: "Avant de partir", meta: "réveil de ce matin") {
                    MorningCard(wakes: [CatalogueCompositions.wake], daily: nil)
                        .environment(\.askInCard, true)
                        .padding(Space.m)
                        .surface()
                }
            }
        }
    }

    /// A week's head: the date row with its steps, the volume done against the plan, then
    /// what is left, in words.
    struct WeekHead: View {
        @State private var week = 41

        var body: some View {
            VStack(alignment: .leading, spacing: Space.s) {
                HStack(alignment: .center, spacing: Space.s) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(week == 41 ? "5 au 11 octobre" : "12 au 18 octobre").textRole(.heading)
                        Text("Semaine \(week)").textRole(.secondary).foregroundStyle(Palette.muted)
                    }
                    Spacer(minLength: Space.xs)
                    step("chevron.left", "Semaine précédente") { week = 41 }.disabled(week == 41)
                    step("chevron.right", "Semaine suivante") { week = 42 }.disabled(week == 42)
                }
                if week == 41 {
                    LeadingMetric(role: .hero, value: "14,1", unit: "km") { Text("sur 41 km prévus") }
                    Text("2 sorties sur 5, environ 27 km restants").textRole(.secondary).foregroundStyle(Palette.muted)
                } else {
                    LeadingMetric(role: .hero, value: "44", unit: "km", state: .planned) { Text("prévus") }
                    Text("5 sorties, 1 renfo").textRole(.secondary).foregroundStyle(Palette.muted)
                }
            }
        }

        private func step(_ symbol: String, _ label: String, action: @escaping () -> Void) -> some View {
            Button(action: action) {
                Image(systemName: symbol).font(.footnote.weight(.bold))
                    .frame(width: 36, height: 36)
                    .background(Palette.panel, in: .circle)
                    .frame(width: 44, height: 44)
                    .contentShape(.circle)
            }
            .buttonStyle(.plain)
            .foregroundStyle(Palette.ink)
            .accessibilityLabel(label)
        }
    }

    /// The figures a leading reading must hold, each with its words.
    struct Figures: View {
        var body: some View {
            VStack(alignment: .leading, spacing: Space.l) {
                LeadingMetric(role: .hero, value: "142,8", unit: "km") { Text("en 6 semaines") }
                LeadingMetric(role: .large, value: "98", unit: "%") {
                    Text("du volume prévu")
                    Text("semaines terminées")
                }
                LeadingMetric(role: .large, value: nil, unit: "bpm") { Text("pas de mesure cette semaine") }
                LeadingMetric(role: .large, value: "0", unit: "km") { Text("mesurés, semaine de repos") }
                LeadingMetric(role: .large, value: "157", unit: "bpm", color: Palette.accent) { Text("au maximum, la limite du jour") }
                LeadingMetric(role: .hero, value: "33,4", unit: "km") {
                    Text("en moyenne sur les quatre dernières semaines terminées, hors semaine de récupération")
                }
            }
        }
    }

    /// A limit crossed, said by an arrow and in words, on the paper and on a card.
    struct Alert: View {
        var body: some View {
            VStack(alignment: .leading, spacing: Space.m) {
                reading
                reading.padding(Space.m).surface()
            }
        }

        private var reading: some View {
            LeadingMetric(role: .large, value: "2,5", color: Palette.over) {
                Text("\(Image(systemName: "arrow.up.right")) au-dessus du plafond de 2").foregroundStyle(Palette.over)
                Text("Pic à l’effort cette semaine")
            }
        }
    }

    /// Six weeks with what a volume chart meets: actual above plan, a provisional plan, no
    /// target, a measured zero, a week not yet run. A touch or a drag picks a week; the
    /// reading under the plot, on the paper 12 pt below its labels, changes in place.
    struct WeekChart: View {
        @State private var selected = 3
        private let present = 4
        private static let plot: CGFloat = 120

        var body: some View {
            let weeks = Self.weeks
            VStack(alignment: .leading, spacing: Space.s) {
                GeometryReader { proxy in
                    let geometry = WeekBarGeometry(width: proxy.size.width, count: weeks.count)
                    let scale = WeekBarScale(values: weeks.flatMap { [$0.planned, $0.actual] })
                    VStack(spacing: 0) {
                        HStack(spacing: 0) {
                            ForEach(Array(weeks.enumerated()), id: \.offset) { _, week in
                                WeekVolumeBar(geometry: geometry, scale: scale, plot: Self.plot, planned: week.planned,
                                              actual: week.actual, provisional: week.provisional)
                            }
                        }
                        .overlay(alignment: .bottom) { Rectangle().fill(Palette.grid).frame(height: 1) }
                        WeekIndexMarks(geometry: geometry, present: present, selected: selected).padding(.top, 2)
                        HStack(spacing: 0) {
                            ForEach(Array(weeks.enumerated()), id: \.offset) { index, week in
                                Text(week.short).font(.caption2.weight(index == selected ? .bold : .regular))
                                    .foregroundStyle(index == present ? Palette.accent : Palette.muted)
                                    .frame(width: geometry.slot)
                            }
                        }
                    }
                    .contentShape(.rect)
                    .gesture(DragGesture(minimumDistance: 0).onChanged { drag in
                        if let index = geometry.index(at: drag.location.x), index != selected { selected = index }
                    })
                }
                .frame(height: Self.plot + WeekIndexMarks.height + 18)
                .dynamicTypeSize(...DynamicTypeSize.xxLarge)
                .accessibilityElement()
                .accessibilityLabel("Volume par semaine")
                .accessibilityValue(weeks[selected].reading.scope)
                .accessibilityAdjustableAction { direction in
                    switch direction {
                    case .increment: selected = min(selected + 1, weeks.count - 1)
                    case .decrement: selected = max(selected - 1, 0)
                    @unknown default: break
                    }
                }
                NavigationLink {
                    Text(weeks[selected].reading.scope).navigationTitle("Semaine")
                } label: {
                    WeekSelectionLabel(content: weeks[selected].reading, reserving: weeks.map(\.reading), opens: true)
                }
                .buttonStyle(.plain)
                // The reading draws its own chevron, as on a page: the list adds none.
                .navigationLinkIndicatorVisibility(.hidden)
            }
        }

        private struct Week {
            let short: String
            let planned: Double?
            let actual: Double?
            var provisional = false
            let reading: ChartReading.Content
        }

        private static let weeks: [Week] = [
            Week(short: "S36", planned: 40, actual: 38.2,
                 reading: .init(scope: "31 août au 6 sept.", figure: "38,2", qualifier: "sur 40 km")),
            Week(short: "S37", planned: 35, actual: 41,
                 reading: .init(scope: "7 au 13 septembre", figure: "41", qualifier: "sur 35 km",
                                valueDetail: "au-dessus du plan")),
            Week(short: "S38", planned: nil, actual: 29,
                 reading: .init(scope: "14 au 20 septembre", scopeDetail: "Sans objectif", figure: "29", qualifier: "km")),
            Week(short: "S39", planned: 30, actual: 0,
                 reading: .init(scope: "21 au 27 septembre", figure: "0", qualifier: "sur 30 km",
                                valueDetail: "aucune sortie mesurée")),
            Week(short: "S40", planned: 33, actual: 14.1,
                 reading: .init(scope: "28 sept. au 4 oct.", scopeDetail: "Cette semaine", figure: "14,1",
                                qualifier: "sur 33 km", valueDetail: "Développement")),
            Week(short: "S41", planned: 36, actual: nil, provisional: true,
                 reading: .init(scope: "5 au 11 octobre", figure: "36", qualifier: "km prévus",
                                valueDetail: "prévisionnel", planned: true)),
        ]
    }

    /// Days as the week draws them, from the shared pieces: a quiet rest, a run done with its
    /// crossing, today's two sessions on one surface with two separate controls, then the
    /// same session line away from any calendar, with a long title and a limit.
    struct SessionDays: View {
        @State private var unfolded: Set<String> = []

        var body: some View {
            VStack(alignment: .leading, spacing: Space.l) {
                VStack(alignment: .leading, spacing: 0) {
                    HStack(alignment: .firstSession, spacing: Space.s) {
                        DayIndex(date: "2030-10-07", today: false, training: false).firstSession(true)
                        Text("Repos").textRole(.secondary).foregroundStyle(Palette.muted)
                            .padding(.leading, SessionMetrics.inset)
                            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                            .firstSession(true)
                    }
                    .padding(.vertical, 4)
                    HStack(alignment: .firstSession, spacing: Space.s) {
                        DayIndex(date: "2030-10-08", today: false, training: true).firstSession(true)
                        NavigationLink {
                            Text("Endurance du mardi 6").navigationTitle("Séance")
                        } label: {
                            SessionLabel(family: .run, name: SessionWords.name(title: "EF, permis accompagné", kind: "run",
                                                                               workout: "easy"), first: true) {
                                SessionMeasure(text: SessionWords.km(8.35), state: .actual)
                            } remarks: {
                                // A list would set a label's icon in its own column.
                                Text("\(Image(systemName: "arrow.up.right"))  FC +5\u{00A0}bpm")
                                    .font(TextRole.caption.font.weight(.semibold))
                                    .foregroundStyle(Palette.over)
                            } trailing: {
                                SessionChevron(action: .opens)
                            } below: {
                                EmptyView()
                            }
                        }
                        .navigationLinkIndicatorVisibility(.hidden)
                        .surface()
                    }
                    .padding(.vertical, 6)
                    HStack(alignment: .firstSession, spacing: Space.s) {
                        DayIndex(date: "2030-10-11", today: true, training: true).firstSession(true)
                        VStack(alignment: .leading, spacing: 0) {
                            unfolding("ef", family: .run, title: "EF, permis accompagné", kind: "run", workout: "easy",
                                      plan: "≤55 min", detail: ["EF, permis accompagné", "RPE 2-3", "Tu choisis la durée."],
                                      first: true)
                            SessionDivider()
                            unfolding("renfo", family: .strength, title: "Renfo, séance unique", kind: "strength",
                                      workout: "strength", plan: "", detail: ["Renfo, séance unique"])
                        }
                        .surface()
                    }
                    .padding(.vertical, 6)
                }
                TitledSection(title: "Prochaine séance", meta: "dimanche 11") {
                    SessionLabel(family: .longRun, name: SessionWords.name(
                        title: "Sortie longue vallonnée avec relances au train de course", kind: "run", workout: "long")) {
                        SessionMeasure(text: SessionWords.plan("≤165 min"), state: .planned)
                    } trailing: {
                        SessionChevron(action: .none)
                    }
                    .surface()
                }
            }
            .buttonStyle(.plain)
            // A list row proposes its previous height: each day keeps its own.
            .fixedSize(horizontal: false, vertical: true)
        }

        /// A planned session that unfolds in place; each line keeps its own state.
        private func unfolding(_ id: String, family: Family, title: String, kind: String, workout: String, plan: String,
                               detail: [String], first: Bool = false) -> some View {
            let open = unfolded.contains(id)
            return Button {
                withAnimation(.easeOut(duration: 0.2)) {
                    if open { unfolded.remove(id) } else { unfolded.insert(id) }
                }
            } label: {
                SessionLabel(family: family, name: SessionWords.name(title: title, kind: kind, workout: workout), first: first) {
                    if !plan.isEmpty { SessionMeasure(text: SessionWords.plan(plan), state: .next) }
                } remarks: {
                    EmptyView()
                } trailing: {
                    SessionChevron(action: .unfolds(open: open))
                } below: {
                    if open {
                        VStack(alignment: .leading, spacing: 2) {
                            ForEach(detail, id: \.self) { Text($0).textRole(.caption).foregroundStyle(Palette.muted) }
                        }
                        .padding(.bottom, Space.xxs)
                    }
                }
            }
            .accessibilityHint(open ? "Replie le détail" : "Déplie le détail")
        }
    }

    /// A group of navigation rows on the paper, under a heading.
    struct NavigationGroup: View {
        var body: some View {
            TitledSection(title: "À compléter", spacing: 0) {
                NavigationLink { Text("Sortie du mercredi 7") } label: {
                    ChevronRow(text: "Sortie du mercredi 7", detail: "Bilan à donner")
                }
                NavigationLink { Text("Préparer la semaine suivante") } label: {
                    ChevronRow(text: "Préparer la semaine suivante")
                }
                NavigationLink { Text("Genou") } label: { ChevronRow(text: "Genou", value: "2,5") }
            }
            .buttonStyle(.plain)
            .navigationLinkIndicatorVisibility(.hidden)
        }
    }

    /// Limits at the edges of their rails: a rail with no span, a limit at either end, and a
    /// row with nothing measured.
    struct Limits: View {
        var body: some View {
            VStack(alignment: .leading, spacing: Space.l) {
                LimitRows(rows: [
                    .init(label: "Distance", low: 6, cap: 12, fill: 13.4, value: "13,42", sub: "12 max"),
                    .init(label: "Durée", low: 0, cap: 0, value: "0′", sub: "0′ max"),
                    .init(label: "FC moy.", low: 127, cap: 157, value: "157", sub: "157 max"),
                ])
                RedLineCursor(label: "Plafond au départ", value: 0.4, scale: 0...10, limit: 0, limitLabel: "plafond 0")
                RedLineCursor(label: "Plafond au bout", value: 9, scale: 0...10, limit: 10, limitLabel: "plafond 10",
                              target: 0, targetLabel: "cible 0")
                RedLineCursor(label: "Échelle sans étendue", value: 3, scale: 3...3)
            }
        }
    }

    static let wake = Notebook.WakeAsk(id: "wake:sample:knee", type: .wake, zone: "knee", label: "Genou", date: "2030-01-01",
                                       afterEffort: true, levels: [
                                           .init(slug: "none", label: "rien", alerts: false),
                                           .init(slug: "trace", label: "trace", alerts: false),
                                           .init(slug: "stiff", label: "raide", alerts: true),
                                           .init(slug: "pain", label: "douleur", alerts: true)])
}
#endif
