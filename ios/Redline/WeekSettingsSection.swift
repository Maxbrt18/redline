import RedlineKit
import SwiftUI

/// The week the athlete declares, in the settings: the runs a week and the long run's days,
/// and the habits that close or shape a day. The next cycle starts from them; changed while
/// a cycle runs, they call for a new version.
struct WeekSettingsSection: View {
    let session: NotebookSession
    @State private var settings: Notebook.WeekSettingsView?
    @State private var saving = false
    @State private var failure: String?

    private static let weekdays = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
    /// The long run's choices: the engine's, the weekend, then each day.
    private static let longRunChoices: [([Int]?, String)] =
        [(nil, "Par défaut"), ([6, 7], "Samedi ou dimanche")] + (1...7).map { ([$0], weekdays[$0 - 1]) }

    var body: some View {
        Section {
            if let settings {
                Picker("Sorties par semaine", selection: Binding(get: { settings.runsDeclared }, set: {
                    save(runs: $0, longRun: settings.longRunDeclared)
                })) {
                    Text("Selon mes jours (\(settings.daysOpen))").tag(Int?.none)
                    ForEach(1...7, id: \.self) { Text("\($0)").tag(Int?.some($0)) }
                }
                .pickerStyle(.menu)
                .disabled(saving)
                Picker("Sortie longue", selection: Binding(get: { settings.longRunDeclared }, set: {
                    save(runs: settings.runsDeclared, longRun: $0)
                })) {
                    ForEach(Self.longRunChoices, id: \.1) { Text($0.1).tag($0.0) }
                }
                .pickerStyle(.menu)
                .disabled(saving)
            } else if failure == nil {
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
                Text("Le prochain cycle part de ces réglages. Changés en cours de cycle, ils demandent au coach de replanifier.")
                if let failure { RequestFailure(text: failure) }
            }
        }
        .task { await load() }
    }

    private func load() async {
        guard case .signedIn(let client) = session.state else { return }
        do {
            settings = try await client.get(.weekSettings)
            failure = nil
        } catch {
            failure = NotebookSession.words(for: error)
        }
    }

    private func save(runs: Int?, longRun: [Int]?) {
        guard case .signedIn(let client) = session.state else { return }
        saving = true
        Task {
            defer { saving = false }
            do {
                try await client.setWeekSettings(runsPerWeek: runs, longRunWeekdays: longRun)
                await load()
            } catch {
                failure = NotebookSession.words(for: error as? NotebookError ?? .unreachable)
            }
        }
    }
}
