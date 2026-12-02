import SwiftUI

/// The notebook's settings, in a sheet from Today: the declared week, the theme, the
/// archives tucked away, what the phone runs, and signing out last.
struct SettingsView: View {
    let session: NotebookSession
    @Environment(\.dismiss) private var dismiss
    @State private var confirmingSignOut = false
    @AppStorage(Theme.storageKey) private var theme = Theme.auto

    var body: some View {
        NavigationStack {
            Form {
                WeekSettingsSection(session: session)

                Section("Apparence") {
                    // A menu keeps the choice's words whole at every text size.
                    Picker("Thème", selection: $theme) {
                        ForEach(Theme.allCases, id: \.self) { Text($0.label).tag($0) }
                    }
                    .pickerStyle(.menu)
                }

                Section("Historique") {
                    NavigationLink(value: ArchivesLink()) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Archives")
                            Text("Bilans et cartes mensuelles").font(.footnote).foregroundStyle(Palette.muted)
                        }
                    }
                }

                Section("À propos") {
                    LabeledContent("Version", value: Self.version)
                    LabeledContent("Serveur", value: session.server.baseURL.host() ?? "")
                }

                #if DEBUG
                Section {
                    NavigationLink("Catalogue des composants") { DesignCatalogue() }
                }
                #endif

                Section {
                    // The question opens on the button that asked it.
                    Button("Déconnecter cet appareil", role: .destructive) {
                        confirmingSignOut = true
                    }
                    .frame(maxWidth: .infinity)
                    .confirmationDialog("Déconnecter cet appareil ?", isPresented: $confirmingSignOut,
                                        titleVisibility: .visible) {
                        Button("Déconnecter", role: .destructive) {
                            Task {
                                await session.signOut()
                                dismiss()
                            }
                        }
                    }
                } footer: {
                    Text("Pour revenir, envoie /carnet dans Messenger et colle le nouveau lien.")
                }
            }
            .navigationDestination(for: ArchivesLink.self) { _ in
                ArchivesScreen(session: session)
            }
            .navigationDestination(for: EntryLink.self) { link in
                EntryScreen(session: session, link: link)
            }
            .navigationTitle("Réglages")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Fermer", systemImage: "xmark") { dismiss() }
                }
            }
        }
    }

    /// The version, the build (the commit count on an installed build) and the commit.
    private static var version: String {
        let info = Bundle.main.infoDictionary ?? [:]
        let marketing = info["CFBundleShortVersionString"] as? String ?? "?"
        let build = info["CFBundleVersion"] as? String ?? "?"
        let commit = info["RedlineCommit"] as? String ?? "local"
        return "\(marketing) (\(build)), \(commit)"
    }
}
