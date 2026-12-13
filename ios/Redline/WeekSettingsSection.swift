import RedlineKit
import SwiftUI

/// The week the athlete declares, in Programme: the runs a week and the long run's days,
/// and the habits that close or shape a day. The next cycle starts from them; changed while
/// a cycle runs, they call for a new version.
struct WeekSettingsSection: View {
    let session: NotebookSession
    @State private var settings: Notebook.WeekSettingsView?
    /// The setting being saved, and the one whose save failed: the feedback goes beside it.
    @State private var saving: Setting?
    @State private var saved: Setting?
    @State private var failure: (setting: Setting?, words: String)?

    enum Setting { case runs, longRun }

    private static let weekdays = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
    /// The long run's choices: the engine's, the weekend, then each day.
    private static let longRunChoices: [([Int]?, String)] =
        [(nil, "Par défaut"), ([6, 7], "Samedi ou dimanche")] + (1...7).map { ([$0], weekdays[$0 - 1]) }

    var body: some View {
        Section {
            if let settings {
                VStack(alignment: .leading, spacing: Space.xxs) {
                    Picker("Sorties par semaine", selection: Binding(get: { settings.runsDeclared }, set: {
                        save(.runs, runs: $0, longRun: settings.longRunDeclared)
                    })) {
                        Text("Selon mes jours").tag(Int?.none)
                        ForEach(1...7, id: \.self) { Text("\($0)").tag(Int?.some($0)) }
                    }
                    .pickerStyle(.menu)
                    .disabled(saving != nil)
                    feedback(.runs, settings.runsDeclared == nil
                             ? "Par défaut : \(settings.runsPerWeek) sorties, selon tes \(settings.daysOpen) jours ouverts."
                             : "Choisi par toi. Tes habitudes laissent \(settings.daysOpen) jours ouverts.")
                }
                VStack(alignment: .leading, spacing: Space.xxs) {
                    Picker("Sortie longue", selection: Binding(get: { settings.longRunDeclared }, set: {
                        save(.longRun, runs: settings.runsDeclared, longRun: $0)
                    })) {
                        ForEach(Self.longRunChoices, id: \.1) { Text($0.1).tag($0.0) }
                    }
                    .pickerStyle(.menu)
                    .disabled(saving != nil)
                    feedback(.longRun, settings.longRunDeclared == nil
                             ? "Par défaut : " + Self.days(settings.longRunWeekdays) + "." : "Choisi par toi.")
                }
            } else if let failure {
                RequestFailure(text: failure.words)
                Button("Réessayer") { Task { await load() } }.tint(Palette.ink)
            } else {
                ProgressView()
            }
            NavigationLink("Mes habitudes") { HabitsScreen(session: session) }
        } header: {
            Text("Mon entraînement")
        } footer: {
            VStack(alignment: .leading, spacing: Space.xxs) {
                if let settings, let declared = settings.runsDeclared, declared > settings.daysOpen {
                    Text("Tes habitudes ne laissent que \(settings.daysOpen) jours pour courir : le plan s’en tient à \(settings.daysOpen) sorties.")
                }
                Text("Chaque choix est enregistré aussitôt. Le prochain cycle part de ces réglages ; changés en cours de cycle, ils demandent au coach de replanifier.")
            }
        }
        .task { await load() }
    }

    /// What the setting is now, or its save on its way, or why it failed, under its control.
    @ViewBuilder private func feedback(_ setting: Setting, _ words: String) -> some View {
        if saving == setting {
            HStack(spacing: Space.xs) {
                ProgressView().controlSize(.small)
                Text("Enregistrement…")
            }
            .textRole(.caption).foregroundStyle(Palette.muted)
        } else if let failure, failure.setting == setting {
            RequestFailure(text: failure.words)
        } else {
            Text(saved == setting ? "Enregistré. " + words : words).textRole(.caption).foregroundStyle(Palette.muted)
        }
    }

    /// « samedi ou dimanche », « dimanche ».
    private static func days(_ weekdays: [Int]) -> String {
        let names = weekdays.filter { (1...7).contains($0) }.map { Self.weekdays[$0 - 1].lowercased() }
        return names.isEmpty ? "selon la semaine" : names.joined(separator: " ou ")
    }

    private func load() async {
        guard case .signedIn(let client) = session.state else { return }
        do {
            settings = try await client.get(.weekSettings)
            if failure?.setting == nil { failure = nil }
        } catch {
            failure = (nil, NotebookSession.words(for: error))
        }
    }

    private func save(_ setting: Setting, runs: Int?, longRun: [Int]?) {
        guard case .signedIn(let client) = session.state else { return }
        saving = setting
        saved = nil
        failure = nil
        Task {
            defer { saving = nil }
            do {
                try await client.setWeekSettings(runsPerWeek: runs, longRunWeekdays: longRun)
                await load()
                saved = setting
            } catch {
                failure = (setting, NotebookSession.words(for: error as? NotebookError ?? .unreachable))
            }
        }
    }
}
