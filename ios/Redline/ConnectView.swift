import SwiftUI
import UIKit
import UniformTypeIdentifiers

/// The notebook before this device is connected, on the paper of Today: how to get a link,
/// and where to paste it.
struct ConnectView: View {
    let session: NotebookSession
    /// Whether the pasteboard holds text or a link: Messenger copies a button's link as a URL,
    /// not as text. Reading this does not ask the reader's permission; reading the content
    /// itself does, so only the system paste button reads it.
    @State private var canPaste = Self.pasteboardHasLink
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        NavigationStack {
            PaperScreen(title: "Ton carnet privé") {
                // A word joiner keeps « /carnet » whole: the slash is a line-break opportunity.
                Text("Envoie **/\u{2060}carnet** dans Messenger, copie le lien reçu, puis colle-le ici.")
                    .textRole(.body).foregroundStyle(Palette.muted)
                    .fixedSize(horizontal: false, vertical: true)
            } content: {
                VStack(alignment: .leading, spacing: Space.m) {
                    paste
                    if session.connecting {
                        HStack(spacing: Space.xs) {
                            ProgressView()
                            Text("Connexion…").textRole(.secondary).foregroundStyle(Palette.muted)
                        }
                        .accessibilityElement(children: .combine)
                    } else if let failure = session.failure {
                        // In ink after a symbol in the red line: a refusal must not read as a hint.
                        Label {
                            Text(failure.replacingOccurrences(of: "/carnet", with: "/\u{2060}carnet"))
                                .foregroundStyle(Palette.ink)
                                .fixedSize(horizontal: false, vertical: true)
                        } icon: {
                            Image(systemName: "exclamationmark.circle").foregroundStyle(Palette.accent)
                        }
                        .textRole(.secondary)
                    }
                }
                .padding(.bottom, Space.l)
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: UIPasteboard.changedNotification)) { _ in
            canPaste = Self.pasteboardHasLink
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { canPaste = Self.pasteboardHasLink }
        }
    }

    private static var pasteboardHasLink: Bool {
        UIPasteboard.general.hasStrings || UIPasteboard.general.hasURLs
    }

    /// The pasted link, whether it came as a URL or as text.
    private static func link(in providers: [NSItemProvider]) async -> String? {
        for provider in providers {
            if provider.canLoadObject(ofClass: URL.self) {
                let url: String? = await withCheckedContinuation { continuation in
                    _ = provider.loadObject(ofClass: URL.self) { url, _ in continuation.resume(returning: url?.absoluteString) }
                }
                if let url { return url }
            }
            if provider.canLoadObject(ofClass: String.self) {
                let text: String? = await withCheckedContinuation { continuation in
                    _ = provider.loadObject(ofClass: String.self) { text, _ in continuation.resume(returning: text) }
                }
                if let text { return text }
            }
        }
        return nil
    }

    /// The system paste button while there is text to paste; otherwise a button in the
    /// system's disabled state. Both take the same place, and the line under them keeps its
    /// room, so that the control never moves when the pasteboard changes.
    private var paste: some View {
        VStack(alignment: .leading, spacing: Space.xs) {
            ZStack(alignment: .leading) {
                if canPaste {
                    PasteButton(supportedContentTypes: [.url, .plainText]) { providers in
                        Task {
                            // Nothing readable is still an answer: an empty text is refused as no link.
                            await session.connect(with: await Self.link(in: providers) ?? "")
                        }
                    }
                    .buttonBorderShape(.capsule)
                    .controlSize(.large)
                    .disabled(session.connecting)
                } else {
                    Button("Coller", systemImage: "doc.on.clipboard") {}
                        .buttonStyle(.bordered)
                        .buttonBorderShape(.capsule)
                        .controlSize(.large)
                        .disabled(true)
                }
            }
            Text("Copie d’abord le lien reçu dans Messenger.")
                .textRole(.caption)
                .foregroundStyle(Palette.muted)
                .opacity(canPaste ? 0 : 1)
                .accessibilityHidden(canPaste)
        }
    }
}
