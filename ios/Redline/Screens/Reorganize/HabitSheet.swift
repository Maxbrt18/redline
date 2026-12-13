import RedlineKit
import SwiftUI

/// A new weekly habit, made from its weekday: how that day presents itself, every week from
/// today on. A habit already on that weekday ends yesterday.
struct HabitSheet: View {
    let session: NotebookSession
    /// Called once the habit is kept.
    let added: () async -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var weekday = 1
    @State private var stated = StatedDay.fresh(date: Day(.now).text, kind: .off)
    @State private var saving = false
    @State private var failure: String?

    private static let weekdays = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]

    var body: some View {
        NavigationStack {
            PaperForm {
                Section {
                    Picker("Le jour", selection: $weekday) {
                        ForEach(1...7, id: \.self) { Text(Self.weekdays[$0 - 1]).tag($0) }
                    }
                    .pickerStyle(.menu)
                } header: {
                    Text("Chaque semaine")
                } footer: {
                    Text("À partir d’aujourd’hui, chaque \(Self.weekdays[weekday - 1].lowercased()). Une habitude déjà posée ce jour-là s’arrête hier.")
                }
                Section("Ce jour-là") {
                    Picker("Ce jour-là", selection: Binding(get: { stated.kind }, set: {
                        stated = StatedDay.fresh(date: stated.date, kind: $0)
                    })) {
                        ForEach(DayWords.states.filter { $0.0 != .asPlanned }, id: \.0) { Text($0.1).tag($0.0) }
                    }
                    .pickerStyle(.inline)
                    .labelsHidden()
                }
                DayStateDetails(stated: stated, change: { stated = $0 }, keep: { stated = $0 })
                if saving || failure != nil {
                    Section {
                        if saving {
                            HStack(spacing: Space.xs) {
                                ProgressView().controlSize(.small)
                                Text("Enregistrement…").textRole(.caption).foregroundStyle(Palette.muted)
                            }
                        }
                        if let failure { RequestFailure(text: failure) }
                    }
                }
            }
            .navigationTitle("Nouvelle habitude")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Annuler", role: .cancel) { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Ajouter") { Task { await add() } }.disabled(saving)
                }
            }
        }
        .presentationDetents([.medium, .large])
    }

    private func add() async {
        guard case .signedIn(let client) = session.state else { return }
        saving = true
        defer { saving = false }
        do {
            try await client.addHabit(stated, weekday: weekday)
            await added()
            dismiss()
        } catch {
            failure = NotebookSession.words(for: error)
        }
    }
}
