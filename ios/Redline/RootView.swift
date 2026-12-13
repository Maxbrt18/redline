import RedlineKit
import SwiftUI

/// The notebook's three sections, one question each: Today is what to do now, Programme
/// what comes (the week, then the cycle), Progress what is behind.
enum NotebookTab: Hashable, CaseIterable {
    case today, programme, progress

    var title: LocalizedStringKey {
        switch self {
        case .today: "Aujourd’hui"
        case .programme: "Programme"
        case .progress: "Progrès"
        }
    }
}

/// The race, opened from the cycle's objective or from Today.
struct RaceLink: Hashable {}

struct RootView: View {
    let session: NotebookSession?
    @State private var selection: NotebookTab = .today
    @State private var showingSettings = false
    /// Programme's scale, week and loaded views, across switches of tab.
    @State private var programme = ProgrammeModels()
    /// Each tab's stack, so that a card received in Messenger can open on top of Today.
    @State private var paths: [NotebookTab: NavigationPath] = [:]
    /// Per tab, the depth of the lowest edit open on its stack (moving sessions, declaring
    /// the week): a route from elsewhere never pops it.
    @State private var editors: [NotebookTab: Int] = [:]
    /// Brings Programme's page back to its top.
    @State private var programmeTop = 0

    var body: some View {
        #if DEBUG
        // `-RedlineCatalogue all` at launch opens the components, connected or not.
        switch UserDefaults.standard.string(forKey: "RedlineCatalogue") {
        case "all": NavigationStack { DesignCatalogue() }
        default: notebook
        }
        #else
        notebook
        #endif
    }

    @ViewBuilder private var notebook: some View {
        if let session {
            Group {
                switch session.state {
                case .signedOut:
                    ConnectView(session: session)
                case .signedIn:
                    tabs(session)
                        .sheet(isPresented: $showingSettings) { SettingsView(session: session) }
                        .fullScreenCover(item: Binding(get: { session.strength }, set: { session.strength = $0 })) { launch in
                            StrengthScreen(session: session, launch: launch)
                        }
                        #if DEBUG
                        // `-RedlineStrength YES` with the demo opens its strength session at launch;
                        // `-RedlineTab programme|cycle|progress` opens that tab.
                        .task {
                            switch UserDefaults.standard.string(forKey: "RedlineTab") {
                            case "programme": selection = .programme
                            case "cycle":
                                selection = .programme
                                programme.scale = .cycle
                            case "progress": selection = .progress
                            default: break
                            }
                            if UserDefaults.standard.bool(forKey: "RedlineStrength"), let token = StrengthToken(String(repeating: "A", count: 32)) {
                                session.strength = StrengthLaunch(token: token, sid: nil)
                            }
                        }
                        #endif
                }
            }
            .onOpenURL { url in
                Task { await session.connect(with: url.absoluteString) }
            }
        } else {
            ContentUnavailableView {
                Label("Serveur non configuré", systemImage: "network.slash")
            } description: {
                Text("Renseigne `REDLINE_SERVER_HOST` dans `Config/Local.xcconfig`, puis reconstruis l’app.")
            }
        }
    }

    private func tabs(_ session: NotebookSession) -> some View {
        TabView(selection: reselecting) {
            tabContent(session)
        }
        // A card received in Messenger opens on top of Today: back leads there.
        .onChange(of: session.pendingEntry, initial: true) { _, entry in
            guard let entry else { return }
            session.pendingEntry = nil
            selection = .today
            var today = NavigationPath()
            today.append(EntryLink(id: entry))
            paths[.today] = today
        }
    }

    /// The selection. `TabView` calls the setter on a tap of the tab already selected, which
    /// pops that tab's stack to its root; the scroll back to the top is the system's own. An
    /// ordinary switch of tab finds each stack, scale and week as it was left.
    private var reselecting: Binding<NotebookTab> {
        Binding(
            get: { selection },
            set: { tab in
                if tab == selection { setPath(NavigationPath(), of: tab) }
                selection = tab
            }
        )
    }

    /// Today's week strip: its week, in Programme at the scale of the week, at the top of the
    /// page. Programme's stack holds only reading then, and goes back to its root; an edit
    /// open there stays as it is, and the week opens over Today instead.
    private func openWeek(_ label: String, session: NotebookSession) {
        guard editors[.programme] == nil else {
            var today = paths[.today] ?? NavigationPath()
            today.append(WeekLink(label: label))
            paths[.today] = today
            return
        }
        setPath(NavigationPath(), of: .programme)
        programme.scale = .week
        programme.show(label, reference: session.referenceDay)
        programmeTop += 1
        selection = .programme
    }

    private func setPath(_ path: NavigationPath, of tab: NotebookTab) {
        paths[tab] = path
        // An edit popped off the stack is over.
        if let depth = editors[tab], path.count < depth { editors[tab] = nil }
    }

    /// An edit appeared on `tab`'s stack, at the stack's current depth.
    private func editing(on tab: NotebookTab) {
        let depth = paths[tab]?.count ?? 0
        editors[tab] = min(editors[tab] ?? depth, depth)
    }

    @TabContentBuilder<NotebookTab> private func tabContent(_ session: NotebookSession) -> some TabContent<NotebookTab> {
        Tab(NotebookTab.today.title, image: selection == .today ? "Tabs/today.fill" : "Tabs/today", value: NotebookTab.today) {
            stack(.today, session) { TodayScreen(session: session) }
        }
        Tab(NotebookTab.programme.title, image: selection == .programme ? "Tabs/programme.fill" : "Tabs/programme",
            value: NotebookTab.programme) {
            stack(.programme, session) { ProgrammeScreen(session: session, programme: programme) }
                .environment(\.pageTop, programmeTop)
        }
        Tab(NotebookTab.progress.title, image: "Tabs/week", value: NotebookTab.progress) {
            stack(.progress, session) { ProgressScreen(session: session) }
        }
    }

    /// A tab's stack, and every screen a tab may open on it.
    private func stack(_ tab: NotebookTab, _ session: NotebookSession,
                       @ViewBuilder root: () -> some View) -> some View {
        NavigationStack(path: Binding(get: { paths[tab] ?? NavigationPath() }, set: { setPath($0, of: tab) })) {
            root()
                .navigationDestination(for: SessionLink.self) { link in
                    SessionDetailScreen(session: session, link: link)
                }
                .navigationDestination(for: PainLink.self) { link in
                    PainScreen(session: session, link: link)
                }
                .navigationDestination(for: EntryLink.self) { link in
                    EntryScreen(session: session, link: link)
                }
                .navigationDestination(for: ArchivesLink.self) { _ in
                    ArchivesScreen(session: session)
                }
                .navigationDestination(for: ReorganizeLink.self) { link in
                    ReorganizeScreen(session: session, week: link.week)
                        .onAppear { editing(on: tab) }
                }
                .navigationDestination(for: WeekSettingsLink.self) { _ in
                    WeekSettingsScreen(session: session)
                        .onAppear { editing(on: tab) }
                }
                .navigationDestination(for: WeekLink.self) { link in
                    WeekScreen(session: session, label: link.label)
                }
                .navigationDestination(for: AllWeeks.self) { _ in
                    AllWeeksScreen(session: session)
                }
                .navigationDestination(for: RaceLink.self) { _ in
                    RaceScreen(session: session)
                }
                .navigationDestination(for: RacePlanLink.self) { _ in
                    RacePlanScreen(session: session)
                }
        }
        // On the stack, not its root: the screens pushed on it read them too.
        .environment(\.openSettings) { showingSettings = true }
        .environment(\.notebook, session)
        .environment(\.openWeek, OpenWeekAction { openWeek($0, session: session) })
        .environment(\.push, PushAction { value in
            var path = paths[tab] ?? NavigationPath()
            path.append(value)
            setPath(path, of: tab)
        })
    }
}

#Preview("Connecté") {
    let server = try! Server(host: "coach.example.org")
    RootView(session: NotebookSession(server: server, store: PreviewTokenStore(token: "preview")))
}

#Preview("À connecter") {
    let server = try! Server(host: "coach.example.org")
    RootView(session: NotebookSession(server: server, store: PreviewTokenStore(token: nil)))
}

/// A store that never touches the keychain, for previews.
private struct PreviewTokenStore: DeviceTokenStore {
    let token: String?
    func read() -> String? { token }
    func save(_ token: String) throws {}
    func delete() {}
}
