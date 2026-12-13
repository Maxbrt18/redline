import RedlineKit
import SwiftUI

/// A ready session is one launch target. A completed session keeps its report link,
/// and a closed offer shows the reason where the action would otherwise be.
struct StrengthCard: View {
    enum Placement { case lead, line }

    let item: Notebook.SessionItem
    let today: Notebook.TodayView
    var placement = Placement.line
    @Environment(\.notebook) private var session
    @Environment(\.reloadScreen) private var reload
    @State private var launching = false
    @State private var failure: String?

    var body: some View {
        Group {
            if item.id == today.guidedStrengthID, case .ready(let ready) = today.strength {
                let resume = Self.resume(of: ready, in: session)
                VStack(alignment: .leading, spacing: Space.m) {
                    StrengthLaunchLabel(session: ready.session, placement: placement, resume: resume, launching: launching) {
                        Task { await launch(ready) }
                    }
                    if let failure { FailureLine(text: failure) }
                    if placement == .lead && resume == nil {
                        ExerciseList(session: ready.session)
                    }
                }
            } else if item.isDone, let entry = item.entryId {
                NavigationLink(value: EntryLink(id: entry, title: "Compte rendu du renfo")) {
                    status(action: .opens)
                }
                .buttonStyle(.plain)
                .accessibilityHint("Ouvre le compte rendu")
            } else if placement == .lead {
                VStack(alignment: .leading, spacing: Space.xxs) {
                    Text(item.displayName).textRole(.title)
                    if let reason { Text(reason).textRole(.body).foregroundStyle(Palette.muted) }
                }
            } else {
                status(action: .none)
            }
        }
        .task {
            // A report left waiting for the network goes out when Today shows again.
            if let session, case .signedIn(let client) = session.state {
                await StrengthOutbox.flush(client: client, store: session.strengthStore)
            }
        }
    }

    private func status(action: SessionChevron.Action) -> some View {
        SessionLabel(family: .strength, name: item.displayName) {
            if item.isDone {
                SessionMeasure(text: item.strengthFact?.durationMin.map(SessionWords.minutes) ?? "fait", state: .actual)
            }
        } remarks: {
            if let reason {
                Text(reason).textRole(.caption).foregroundStyle(Palette.muted)
            }
        } trailing: {
            SessionChevron(action: action)
        } below: {
            EmptyView()
        }
    }

    private var reason: String? {
        if item.isDone { return nil }
        if item.status == "cancelled" { return "Séance annulée" }
        if case .closed(let closed) = today.strength, !closed.message.isEmpty { return closed.message }
        if item.status == "held" { return "En attente d’une réponse dans Messenger" }
        return item.displayName == item.title ? item.note : item.title
    }

    /// How far this phone went in today's session, if it started it and has not sent it.
    static func resume(of ready: Notebook.StrengthReady, in session: NotebookSession?) -> StrengthResume? {
        guard let session else { return nil }
        return StrengthResume(session: ready.session, progress: session.strengthStore.load(sid: ready.session.sid))
    }

    /// Asks the server for the link of the session shown; offline, reopens the one kept.
    private func launch(_ ready: Notebook.StrengthReady) async {
        guard !launching, let session, case .signedIn(let client) = session.state else { return }
        launching = true
        failure = nil
        defer { launching = false }
        let sid = ready.session.sid
        let token: StrengthToken
        do {
            token = try await client.launchStrength(signature: ready.signature)
        } catch .unreachable {
            guard let kept = session.strengthStore.loadOpened(sid: sid) else {
                failure = NotebookSession.words(for: .unreachable)
                return
            }
            token = kept.token
        } catch .signedOut(let message) {
            session.forget(saying: message.isEmpty ? nil : message)
            return
        } catch {
            failure = NotebookSession.words(for: error)
            await reload()
            return
        }
        session.strength = StrengthLaunch(token: token, sid: sid, onClose: reload)
    }
}

/// The play mark belongs to the button. Only that mark changes during the request.
private struct StrengthLaunchLabel: View {
    let session: Notebook.StrengthSession
    let placement: StrengthCard.Placement
    let resume: StrengthResume?
    let launching: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: Space.m) {
                VStack(alignment: .leading, spacing: Space.xxs) {
                    Text(SessionWords.strengthTitle(session.title)).textRole(.body).fontWeight(.semibold)
                    if !detail.isEmpty { Text(detail).textRole(.caption) }
                    if let resume {
                        SegmentedProgress(done: resume.done, total: resume.total)
                            .padding(.top, Space.xs)
                    }
                }
                .multilineTextAlignment(.leading)
                .frame(maxWidth: .infinity, alignment: .leading)
                ZStack {
                    Circle().fill(Palette.onDone)
                    if launching {
                        ProgressView().tint(Palette.done)
                    } else {
                        Image(systemName: "play.fill")
                            .font(.subheadline.weight(.semibold))
                            .foregroundStyle(Palette.done)
                            .offset(x: 1)
                    }
                }
                .frame(width: 40, height: 40)
                .accessibilityHidden(true)
            }
            .foregroundStyle(Palette.onDone)
            .padding(.leading, Space.gutter)
            .padding([.vertical, .trailing], Space.m)
            .background(Palette.done, in: .rect(cornerRadius: Radius.card))
            .contentShape(.rect(cornerRadius: Radius.card))
        }
        .buttonStyle(.plain)
        .disabled(launching)
        .accessibilityLabel([resume == nil ? "Commencer" : "Reprendre", SessionWords.strengthTitle(session.title)]
            .joined(separator: " "))
        .accessibilityValue(launching ? "Ouverture en cours" : detail)
    }

    private var detail: String {
        if let resume {
            let exercises = session.exercises
            let next = resume.done < exercises.count ? exercises[resume.done].name : nil
            let rank = "Exercice \(min(resume.done + 1, resume.total)) sur \(resume.total)"
            return [rank, next].compactMap { $0 }.joined(separator: ", ")
        }
        let count = session.exercises.count
        let exercises = count == 1 ? "1 exercice" : "\(count) exercices"
        let time = session.durationMin > 0 ? "environ \(SessionWords.minutes(session.durationMin))" : nil
        // When strength leads, the exercise disclosure below owns the count.
        return [placement == .line && count > 0 ? exercises : nil, time]
            .compactMap { $0 }.joined(separator: ", ").capitalizedFirst
    }
}

/// Why the session could not open, beside its button.
private struct FailureLine: View {
    let text: String

    var body: some View {
        Label(text, systemImage: "exclamationmark.circle").textRole(.caption).foregroundStyle(Palette.ink)
    }
}

/// Each completed exercise fills one segment of the resume button.
private struct SegmentedProgress: View {
    let done: Int
    let total: Int

    var body: some View {
        HStack(spacing: Space.xxs) {
            ForEach(0..<max(total, 1), id: \.self) { index in
                Capsule().fill(index < done ? Palette.onDone : Palette.onDone.opacity(0.25)).frame(height: 4)
            }
        }
        .accessibilityHidden(true)
    }
}
