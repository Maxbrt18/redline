import Foundation
import Observation
import RedlineKit
import UIKit

/// Whether this device is connected to the athlete's notebook, and how it connects.
@Observable
final class NotebookSession {
    enum State {
        case signedOut
        case signedIn(NotebookClient)
    }

    let server: Server
    private(set) var state: State
    private(set) var connecting = false
    /// Why the last connection failed, in the athlete's words; nil once it succeeds.
    private(set) var failure: String?
    /// A card the last link pointed at, for Today to open on top of itself; the screen
    /// that opens it clears it.
    var pendingEntry: String?
    /// What a screen that closed itself did, for the screen under it to say once.
    var notice: String?
    /// The strength session open over the notebook.
    var strength: StrengthLaunch?
    /// Where strength sessions keep their progress and their link.
    let strengthStore: any StrengthProgressStore
    /// The day the notebook is read for: the phone's day, followed when it changes and when
    /// the app comes back to the foreground. A demo launch reads the bundled notebook's day.
    /// Times saved, timers and expiries keep the real clock.
    private(set) var referenceDay = NotebookSession.clockDay()
    private let store: any DeviceTokenStore
    private let cache: (any ResponseCache)?
    private let transport: any HTTPTransport
    /// The connected device's lease, revoked when it signs out or is replaced.
    @ObservationIgnored private var lease = DeviceLease()
    @ObservationIgnored private var clockObservers: [any NSObjectProtocol] = []

    init(server: Server, store: any DeviceTokenStore, cache: (any ResponseCache)? = nil,
         transport: any HTTPTransport = URLSessionTransport(), strengthStore: (any StrengthProgressStore)? = nil) {
        self.server = server
        self.store = store
        self.cache = cache
        self.transport = transport
        self.strengthStore = strengthStore ?? FileStrengthProgressStore(server: server)
        state = .signedOut
        if let device = store.read() { state = .signedIn(client(device)) }
        for name in [Notification.Name.NSCalendarDayChanged, UIApplication.willEnterForegroundNotification] {
            clockObservers.append(NotificationCenter.default.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated { self?.followClock() }
            })
        }
    }

    /// Whether `client` is this session's connected device, not one it signed out or replaced.
    func owns(_ client: NotebookClient) -> Bool {
        client.lease === lease
    }

    /// Moves the reference day to the phone's, if it changed.
    func followClock() {
        let day = Self.clockDay()
        if day != referenceDay { referenceDay = day }
    }

    private static func clockDay() -> Day {
        #if DEBUG
        if UserDefaults.standard.bool(forKey: "RedlineDemo") { return DemoNotebook.referenceDay }
        #endif
        return Day(.now)
    }

    private func client(_ device: String) -> NotebookClient {
        lease.revoke()
        lease = DeviceLease()
        return NotebookClient(server: server, device: device, transport: transport, cache: cache, lease: lease)
    }

    /// Connects with a link pasted or opened by the system; a device already connected
    /// keeps its token, so an old notification stays openable. A link to a
    /// card opens that card either way.
    func connect(with text: String) async {
        // A session link opens the session; it needs a connected device, as Today does.
        if let url = URL(string: text.trimmingCharacters(in: .whitespacesAndNewlines)), let token = StrengthToken(link: url) {
            guard case .signedIn = state else {
                failure = "Connecte d’abord l’app : envoie /carnet dans Messenger, puis rouvre la séance."
                return
            }
            strength = StrengthLaunch(token: token, sid: nil)
            return
        }
        if case .signedIn = state {
            pendingEntry = (try? NotebookLink(text, server: server))?.entry ?? pendingEntry
            return
        }
        let link: NotebookLink
        do {
            link = try NotebookLink(text, server: server)
        } catch {
            failure = switch error {
            case .notALink: "Ce n’est pas un lien de carnet. Envoie /carnet dans Messenger et copie le lien reçu."
            case .otherServer: "Ce lien vient d’un autre coach que celui de cette app."
            case .noToken: "Ce lien est incomplet. Copie-le en entier depuis Messenger."
            }
            return
        }
        connecting = true
        defer { connecting = false }
        do {
            let device = try await NotebookClient.connect(link, server: server, transport: transport)
            try store.save(device)
            failure = nil
            pendingEntry = link.entry
            state = .signedIn(client(device))
        } catch let error as NotebookError {
            failure = Self.words(for: error)
        } catch {
            failure = "Impossible de garder la connexion sur cet appareil. Réessaie."
        }
    }

    /// Revokes the token on the server when it can; the device forgets it either way.
    func signOut() async {
        if case .signedIn(let client) = state {
            try? await client.signOut()
        }
        forget()
    }

    /// The server no longer knows this device: back to the connection screen.
    func forget(saying message: String? = nil) {
        lease.revoke()
        store.delete()
        cache?.clear()
        failure = message
        state = .signedOut
    }

    static func words(for error: NotebookError) -> String {
        switch error {
        case .signedOut(let message) where !message.isEmpty:
            message
        case .refused(_, let message) where !message.isEmpty:
            message
        case .signedOut:
            "Ce lien a expiré ou a déjà servi. Envoie /carnet dans Messenger."
        case .unreachable:
            "Pas de réponse du serveur. Vérifie ta connexion, puis réessaie."
        default:
            "Réponse illisible du serveur. Réessaie dans un instant ; si ça dure, écris au coach."
        }
    }
}
