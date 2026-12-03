import SwiftUI

/// The notebook's settings, in a sheet from Today: what the phone runs, and signing out.
/// What shapes the program lives in Programme, the archives in Progress, and the
/// appearance follows the phone.
struct SettingsView: View {
    let session: NotebookSession
    @Environment(\.dismiss) private var dismiss
    @State private var confirmingSignOut = false

    var body: some View {
        NavigationStack {
            Form {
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
            .paperForm()
            .navigationTitle("Réglages")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) { Button(role: .close) { dismiss() } }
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
