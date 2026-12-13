#if DEBUG
import RedlineKit
import SwiftUI

/// Every Redline component on one screen, light and dark, to judge them side by side
/// before they reach a real screen. Debug builds only, from the settings.
struct DesignCatalogue: View {
    @State private var pain = 1.0
    /// The demo notebook the screens opened from here read.
    @State private var demo = DemoNotebook.session()
    @ScaledMetric(relativeTo: .footnote) private var swatchWidth: CGFloat = 48
    @ScaledMetric(relativeTo: .body) private var badgeWidth: CGFloat = 32

    var body: some View {
        List {
            // Rows are told apart by space, never by a hairline.
            // The compositions in use first, on the paper, as the screens will show them.
            Group {
                Section("En-tête du jour") { CatalogueCompositions.DayHead() }
                Section("Semaine et sa date") { CatalogueCompositions.WeekHead() }
                Section("Jours et séances") { CatalogueCompositions.SessionDays() }
                Section("Graphique et lecture") { CatalogueCompositions.WeekChart() }
                Section("Lignes de navigation") { CatalogueCompositions.NavigationGroup() }
                Section("Chiffres en tête") { CatalogueCompositions.Figures() }
                Section("Alerte, papier et carte") { CatalogueCompositions.Alert() }
                Section("Limites aux bords") { CatalogueCompositions.Limits() }
            }
            .listRowInsets(EdgeInsets(top: Space.m, leading: 0, bottom: Space.m, trailing: 0))
            .listRowBackground(Color.clear)
            .listRowSeparator(.hidden)

            Group {
                Section("Couleurs") {
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: swatchWidth), spacing: Space.s)], spacing: Space.s) {
                        ForEach(Self.swatches, id: \.0) { name, color in
                            VStack(spacing: Space.xxs) {
                                RoundedRectangle(cornerRadius: Radius.mark).fill(color).frame(height: 36)
                                    .overlay(RoundedRectangle(cornerRadius: Radius.mark).strokeBorder(Palette.grid))
                                Text(name).textRole(.caption).foregroundStyle(Palette.muted)
                            }
                        }
                    }
                    .padding(.vertical, Space.xs)
                }

                Section("Texte") {
                    VStack(alignment: .leading, spacing: Space.xs) {
                        Text("Titre").textRole(.title)
                        Text("Rubrique").textRole(.heading)
                        Text("Corps du texte").textRole(.body)
                        Text("Secondaire").textRole(.secondary).foregroundStyle(Palette.muted)
                        Text("Légende").textRole(.caption).foregroundStyle(Palette.muted)
                    }
                    .padding(.vertical, Space.xxs)
                }

                Section("Chiffres") {
                    ForEach(Self.figureRoles, id: \.0) { name, role in
                        ViewThatFits(in: .horizontal) {
                            HStack(alignment: .lastTextBaseline, spacing: Space.m) { figurePair(name, role) }
                            VStack(alignment: .leading, spacing: Space.xxs) { figurePair(name, role) }
                        }
                    }
                    Text("Fait en plein, à l’encre ; prévu en plein plus léger, atténué.")
                        .textRole(.caption).foregroundStyle(Palette.muted)
                }

                Section("Symboles de famille") {
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: badgeWidth), spacing: Space.s)], alignment: .leading,
                              spacing: Space.s) {
                        ForEach(Family.allCases, id: \.self) { FamilyBadge(family: $0) }
                    }
                    HStack(spacing: Space.s) {
                        FamilyBadges(families: [.run, .strength])
                        FamilyBadges(families: [.longRun, .pain], small: true)
                    }
                }

                Section("Curseur à ligne rouge") {
                    RedLineCursor(label: "Volume de la semaine", value: 38, unit: "km", scale: 0...60,
                                  band: 35...45, target: 42, targetLabel: "cible 42")
                    RedLineCursor(label: "Sortie longue", value: 24, unit: "km", scale: 0...30,
                                  limit: 21, limitLabel: "plafond 21")
                    RedLineCursor(label: "Douleur au genou", value: 1.5, scale: 0...3,
                                  limit: 2, limitLabel: "plafond 2", target: 1.5, targetLabel: "porte 1,5")
                }

                Section("Trame de points") {
                    HStack(spacing: Space.s) {
                        DotPattern().frame(height: 40)
                        DotPattern.planned.frame(height: 40)
                        DotPattern.over.frame(height: 40)
                    }
                }

                Section("Contrôles natifs") {
                    Picker("Douleur", selection: $pain) {
                        ForEach([0, 0.5, 1, 1.5, 2, 2.5, 3], id: \.self) { value in
                            Text(value.formatted(.number.precision(.fractionLength(0...1)))).tag(value)
                        }
                    }
                    .pickerStyle(.segmented)
                    Button {} label: { Text("Commencer la séance").foregroundStyle(Palette.bg) }
                        .buttonStyle(.glassProminent)
                        .controlSize(.large)
                        .frame(maxWidth: .infinity)
                    NavigationLink("Réorganiser (démo)", value: ReorganizeLink(week: DemoNotebook.reorganizedWeek))
                    DisclosureGroup("Préparer la séance") {
                        Text("Échauffement, 10 min").foregroundStyle(Palette.muted)
                    }
                    .tint(Palette.ink)
                }

                Section("Live Activity") {
                    Button("Lancer la démo", systemImage: "play.fill") { StrengthLiveDemo.play() }
                    Menu {
                        ForEach(Array(StrengthLiveDemo.steps.enumerated()), id: \.offset) { _, step in
                            Button(step.name) { StrengthLiveDemo.hold(step) }
                        }
                    } label: {
                        Label("Montrer une phase", systemImage: "rectangle.stack")
                    }
                    Button("Arrêter", systemImage: "stop.fill", role: .destructive) { StrengthLiveDemo.stop() }
                    Text(StrengthLiveDemo.enabled
                         ? "Verrouille l’écran ou regarde l’île dynamique. La démo passe par chaque phase en 45 secondes, puis reste sur la fin de séance."
                         : "Les activités en direct sont coupées pour Redline dans les réglages de l’iPhone.")
                        .textRole(.caption).foregroundStyle(Palette.muted)
                }
                .tint(Palette.ink)

                Section("Questions") {
                    MorningCard(wakes: [Notebook.WakeAsk(id: "wake:sample:knee", type: .wake, zone: "knee", label: "Genou",
                                                         date: "2030-01-01", afterEffort: true, levels: [
                                                             .init(slug: "none", label: "rien", alerts: false), .init(slug: "trace", label: "trace", alerts: false),
                                                             .init(slug: "stiff", label: "raide", alerts: true),
                                                             .init(slug: "pain", label: "douleur", alerts: true)])],
                                daily: Notebook.DailyAsk(id: "daily:sample", type: .daily, date: "2030-01-01", fields: ["sleep", "life_load"]))
                    HeartCard(ask: Notebook.HrAsk(id: "hr:sample", type: .hr, date: "2030-01-01", hr: 152, reference: 144, n: 6, paceS: 342))
                    MatchCard(ask: Notebook.MatchAsk(activityId: 1, date: "2030-01-01", family: "run", name: "Course du midi", km: 7,
                                                     durationMin: 40, startedAt: nil, choices: [
                                                         .init(key: "2030-W01:matin", title: "EF, matin"),
                                                         .init(key: "2030-W01:soir", title: "Footing du soir")],
                                                     id: "match:1", type: .match))
                    DebriefCard(ask: Notebook.DetailAsk(id: "cell:sample", fields: ["fuel_formats", "fuel_mix"], labels: [:], total: 4,
                                                        durationMin: 95, painValues: [0, 0.5, 1, 1.5, 2, 2.5, 3], painCap: 2))
                    DebriefCard(ask: Notebook.DetailAsk(id: "cell:sample", fields: ["gut_onset_min"], labels: [:], total: 6,
                                                        durationMin: 95, painValues: [], painCap: 2))
                }
                // The cards are the only surface: no list row behind them.
                .listRowInsets(EdgeInsets(top: Space.xs, leading: 0, bottom: Space.xs, trailing: 0))
                .listRowBackground(Color.clear)

                Section("Courbe de fréquence cardiaque") {
                    HeartChart(series: Self.sampleSeries, bounds: [128, 142, 156, 170], dplus: 64)
                }

                Section("États") {
                    ContentUnavailableView("Rien de prévu", systemImage: "calendar",
                                           description: Text("Le coach n’a pas encore écrit cette semaine."))
                }
            }
            .listRowSeparator(.hidden)
        }
        // The page's paper, as the screens show it.
        .scrollContentBackground(.hidden)
        .background(Palette.bg)
        .navigationTitle("Catalogue")
        .navigationDestination(for: ReorganizeLink.self) { link in
            ReorganizeScreen(session: demo, week: link.week).environment(\.notebook, demo)
        }
    }

    /// Forty minutes of a session with three repetitions, a stop and a small hill.
    private static let sampleSeries: Notebook.Series = {
        let times = Array(stride(from: 0, through: 2400, by: 30))
        let hearts: [Int?] = times.map { time in
            if (1290...1320).contains(time) { return nil }
            let rep = [(600, 900), (1080, 1380), (1560, 1860)].contains { $0.0...$0.1 ~= time }
            return rep ? 162 + time % 7 : 132 + time % 9
        }
        let altitudes: [Double?] = times.map { 210 + 30 * sin(Double($0) / 2400 * .pi) }
        return Notebook.Series(t: times, duration: 2400, hr: hearts, alt: altitudes,
                               bands: [[600, 900], [1080, 1380], [1560, 1860]], stops: [[1290, 1320]])
    }()

    /// A figure's size, done beside planned.
    @ViewBuilder private func figurePair(_ name: String, _ role: FigureRole) -> some View {
        Text("12,4").figure(role, .done).foregroundStyle(Palette.ink)
        Text("14").figure(role, .planned).foregroundStyle(Palette.muted)
        Text(name).textRole(.caption).foregroundStyle(Palette.muted)
    }

    private static let figureRoles: [(String, FigureRole)] = [
        ("jour", .day), ("héros", .hero), ("grand", .large), ("moyen", .medium), ("en ligne", .inline),
    ]

    private static let swatches: [(String, Color)] = [
        ("bg", Palette.bg), ("panel", Palette.panel), ("grid", Palette.grid), ("ink", Palette.ink),
        ("muted", Palette.muted), ("faint", Palette.faint), ("data", Palette.data), ("ghost", Palette.ghost),
        ("accent", Palette.accent), ("track", Palette.track), ("on-track", Palette.onTrack),
    ] + (1...5).map { ("Z\($0)", ZoneShade.color($0)) }
}

#Preview {
    NavigationStack { DesignCatalogue() }
}
#endif
