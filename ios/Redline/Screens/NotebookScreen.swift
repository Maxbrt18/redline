import RedlineKit
import SwiftUI

/// The neutral shapes a screen shows before its first answer, in the places its content
/// takes: a page with a head figure, or a short detail.
enum ScreenPlaceholder {
    case page, today, detail
}

/// A screen of the notebook: its view loaded on paper, refreshed by pulling the page, and
/// what to say while there is nothing yet, nothing at all, or only the kept answer. The
/// first frame already holds the real title and the controls the screen knows without its
/// view; what is not known yet keeps its place. Sibling reads load, pull and retry with the
/// screen's own. Notices and a failed refresh are said in the bar, never above the page.
struct NotebookScreen<Value: Decodable & Sendable, Controls: View, Hero: View, Content: View>: View {
    let title: LocalizedStringKey
    let session: NotebookSession
    /// The model kept across redraws: a screen built in a body gets a new one each time.
    @State private var kept: ScreenModel<Value>
    /// The model the caller passes now: it replaces the kept one once it reads another route.
    private let passed: ScreenModel<Value>
    /// The line beside the title, once the view is loaded; its place is kept until then.
    private let overline: ((Value) -> String?)?
    private let overlinePlacement: OverlinePlacement
    /// Today: its bar carries the settings button.
    private let settings: Bool
    /// The title the view itself gives once loaded, for a screen opened by its id alone.
    private let heading: ((Value) -> String)?
    private let placeholder: ScreenPlaceholder
    /// Reads beside the screen's own: loaded, pulled and retried with it.
    private let companions: [any ScreenRead]
    /// A copy kept for another day, shown read-only when the day's view cannot be read.
    private let fallback: ((Value) -> AnyView)?
    /// What follows the page whatever the screen's own read gave: blocks fed by companions,
    /// which a failure of the screen's read must not hide.
    private let beneath: AnyView?
    private let controls: Controls
    private let hero: (Value) -> Hero
    private let content: (Value) -> Content
    /// What the last answer did, said in the bar for a moment.
    @State private var notice: String?
    /// An answer was taken and the screen has not read its consequence yet.
    @State private var awaitingRefresh = false
    @State private var announced = false

    init(title: LocalizedStringKey, session: NotebookSession, model: ScreenModel<Value>,
         overline: ((Value) -> String?)? = nil, overlinePlacement: OverlinePlacement = .above, settings: Bool = false,
         heading: ((Value) -> String)? = nil, placeholder: ScreenPlaceholder = .page,
         companions: [any ScreenRead] = [], fallback: ((Value) -> AnyView)? = nil, beneath: AnyView? = nil,
         @ViewBuilder controls: () -> Controls,
         @ViewBuilder hero: @escaping (Value) -> Hero, @ViewBuilder content: @escaping (Value) -> Content) {
        self.title = title
        self.session = session
        _kept = State(initialValue: model)
        passed = model
        self.overline = overline
        self.overlinePlacement = overlinePlacement
        self.settings = settings
        self.heading = heading
        self.placeholder = placeholder
        self.companions = companions
        self.fallback = fallback
        self.beneath = beneath
        self.controls = controls()
        self.hero = hero
        self.content = content
    }

    /// The model shown. A caller that steps between routes (Programme's weeks) passes the
    /// next route's model: no model is ever shown for another route than the one asked.
    private var model: ScreenModel<Value> {
        passed.endpoint.cacheKey == kept.endpoint.cacheKey ? kept : passed
    }

    /// What a read depends on: the route, and the reference day.
    private struct Reading: Equatable {
        let route: String
        let day: Day
    }

    var body: some View {
        // The actions wrap the whole screen, head included.
        surface
            .refreshable { await load() }
            // One read on appearing, and again when the route or the reference day moves.
            .task(id: Reading(route: model.endpoint.cacheKey, day: session.referenceDay)) { await load() }
            .onChange(of: passed.endpoint.cacheKey) { kept = passed }
            .task(id: model.phase == .loading) { await announceLongLoad() }
            .task(id: notice) { await fade() }
            .environment(\.reloadScreen, ReloadAction { await load() })
            .environment(\.answered, AnswerAction { alert in await answered(alert: alert) })
            .environment(\.answerAwaitingRefresh, awaitingRefresh)
            .onAppear {
                if let words = session.notice {
                    session.notice = nil
                    say(words)
                }
            }
    }

    private var surface: some View {
        let title = model.value.flatMap { value in heading.map { LocalizedStringKey($0(value)) } } ?? title
        return PaperScreen(title: title, overline: model.value.flatMap { value in overline?(value) },
                           reservesOverline: overline != nil, overlinePlacement: overlinePlacement,
                           settings: settings, status: status, retry: { Task { await load() } }) {
            head
        } content: {
            page
        }
    }

    /// Loads the screen's view and its siblings together; each shows its answer as it comes.
    private func load() async {
        let model = model
        let session = session
        let companions = companions
        await withTaskGroup(of: Void.self) { group in
            group.addTask { await model.follow(session) }
            for read in companions {
                group.addTask { await read.load(with: session) }
            }
        }
        if model.phase == .current { awaitingRefresh = false }
    }

    /// Says the answer is kept, then loads the screen, which moves on to the next question.
    private func answered(alert: Bool) async {
        awaitingRefresh = true
        say(alert ? "Noté. Le coach te répond dans Messenger." : "Noté.")
        await load()
    }

    private func say(_ words: String) {
        notice = words
        AccessibilityNotification.Announcement(words).post()
    }

    private func fade() async {
        guard notice != nil else { return }
        try? await Task.sleep(for: .seconds(4))
        if !Task.isCancelled { notice = nil }
    }

    /// A first read that takes long is said once, for VoiceOver.
    private func announceLongLoad() async {
        guard model.phase == .loading, !announced else { return }
        try? await Task.sleep(for: .seconds(2))
        guard !Task.isCancelled, model.phase == .loading else { return }
        announced = true
        AccessibilityNotification.Announcement("Chargement du carnet").post()
    }

    /// The bar's word: the last answer's notice, else a refresh that failed over a value.
    private var status: BarStatus? {
        if let notice { return BarStatus(text: notice) }
        guard model.stale else { return nil }
        return BarStatus(text: "Actualisation impossible", detail: model.savedAt.map(updatedWords), retries: true)
    }

    @ViewBuilder private var head: some View {
        VStack(alignment: .leading, spacing: Space.s) {
            controls
            if let value = model.value {
                hero(value)
            } else if model.phase == .loading || model.phase == .empty {
                placeholder.head
            }
        }
    }

    @ViewBuilder private var page: some View {
        VStack(alignment: .leading, spacing: 0) {
            if let value = model.value {
                content(value)
            } else if model.phase == .failed || model.phase == .absent {
                if let dated = model.dated, let fallback {
                    VStack(alignment: .leading, spacing: Space.s) {
                        // The retry stays outside the read-only copy, which takes no touch.
                        HStack(alignment: .firstTextBaseline, spacing: Space.s) {
                            Label("Version du \(Self.day(of: dated.value) ?? "jour précédent"), actualisation impossible",
                                  systemImage: "clock.arrow.circlepath")
                                .textRole(.caption).foregroundStyle(Palette.muted)
                            Spacer(minLength: Space.xs)
                            Button("Réessayer") { Task { await load() } }
                                .font(.footnote.weight(.semibold))
                                .tint(Palette.ink)
                                .frame(minHeight: 44)
                        }
                        fallback(dated.value).disabled(true)
                    }
                } else {
                    unavailable
                }
            } else {
                placeholder.page
            }
            if let beneath { beneath }
        }
    }

    private var unavailable: some View {
        ContentUnavailableView {
            Label("Carnet indisponible", systemImage: "exclamationmark.icloud")
        } description: {
            VStack(spacing: Space.xs) {
                if let failure = model.failure { Text(failure) }
                if let dated = model.dated, let day = Self.day(of: dated.value) {
                    Text("Dernière version gardée : \(day).")
                }
            }
            .foregroundStyle(Palette.muted)
        } actions: {
            Button("Réessayer") { Task { await load() } }
                .buttonStyle(.bordered)
                .tint(Palette.ink)
        }
    }

    private static func day(of value: Value) -> String? {
        (value as? any NotebookDated).flatMap { Day($0.notebookDay)?.spelled() }
    }
}

extension NotebookScreen where Controls == EmptyView {
    init(title: LocalizedStringKey, session: NotebookSession, model: ScreenModel<Value>,
         overline: ((Value) -> String?)? = nil, overlinePlacement: OverlinePlacement = .above, settings: Bool = false,
         heading: ((Value) -> String)? = nil, placeholder: ScreenPlaceholder = .page,
         companions: [any ScreenRead] = [], fallback: ((Value) -> AnyView)? = nil, beneath: AnyView? = nil,
         @ViewBuilder hero: @escaping (Value) -> Hero, @ViewBuilder content: @escaping (Value) -> Content) {
        self.init(title: title, session: session, model: model, overline: overline, overlinePlacement: overlinePlacement,
                  settings: settings, heading: heading, placeholder: placeholder, companions: companions,
                  fallback: fallback, beneath: beneath, controls: { EmptyView() }, hero: hero, content: content)
    }
}

/// A block of a screen fed by a read of its own, beside the screen's: nothing while its
/// first read is on its way (its height kept if given) or when the server has none, its
/// content once read, and its own failure with its own retry.
struct ReadBlock<Value: Decodable & Sendable, Content: View>: View {
    let model: ScreenModel<Value>
    let session: NotebookSession
    /// The height kept while the first read is on its way.
    var reserve: CGFloat = 0
    @ViewBuilder var content: (Value) -> Content

    var body: some View {
        switch model.phase {
        case .empty, .loading:
            Color.clear.frame(height: reserve).accessibilityHidden(true)
        case .absent:
            EmptyView()
        case .failed:
            HStack(alignment: .firstTextBaseline, spacing: Space.s) {
                Label(model.failure ?? "Indisponible pour l’instant.", systemImage: "exclamationmark.icloud")
                    .textRole(.caption).foregroundStyle(Palette.muted)
                Spacer(minLength: Space.xs)
                Button("Réessayer") { Task { await model.load(with: session) } }
                    .font(.footnote.weight(.semibold))
                    .tint(Palette.ink)
            }
            .frame(minHeight: 44)
        case .kept, .refreshing, .current, .retained:
            if let value = model.value {
                VStack(alignment: .leading, spacing: Space.xxs) {
                    content(value)
                    if model.stale, let savedAt = model.savedAt {
                        Text("Actualisation impossible, \(updatedWords(savedAt))")
                            .textRole(.caption).foregroundStyle(Palette.muted)
                    }
                }
            }
        }
    }
}

/// When a value was last brought up to date: « à jour à 9:41 » today, « à jour le
/// 8 octobre » before.
func updatedWords(_ date: Date) -> String {
    Calendar.current.isDateInToday(date)
        ? "à jour à \(date.formatted(date: .omitted, time: .shortened))"
        : "à jour le \(date.formatted(.dateTime.day().month(.wide)))"
}

extension ScreenPlaceholder {
    /// The head's place: a figure and its line.
    @ViewBuilder var head: some View {
        switch self {
        case .page, .today:
            VStack(alignment: .leading, spacing: Space.xs) {
                if self == .today {
                    HStack(spacing: 0) {
                        ForEach(0..<7, id: \.self) { _ in
                            Block(width: 20, height: 28).frame(maxWidth: .infinity)
                        }
                    }
                    .frame(height: 49)
                    .padding(.bottom, Space.l)
                }
                Block(width: 132, height: 56)
                Block(width: 196, height: 12)
            }
            .padding(.top, Space.s)
            .modifier(Neutral())
        case .detail:
            Block(width: 160, height: 12).modifier(Neutral())
        }
    }

    /// The page's place: a few rows.
    @ViewBuilder var page: some View {
        VStack(alignment: .leading, spacing: Space.l) {
            ForEach(0..<(self == .detail ? 2 : 3), id: \.self) { row in
                VStack(alignment: .leading, spacing: Space.xs) {
                    Block(width: row == 0 ? 220 : 180, height: 14)
                    Block(width: nil, height: 44)
                }
            }
        }
        .modifier(Neutral())
    }

    private struct Block: View {
        let width: CGFloat?
        let height: CGFloat

        var body: some View {
            RoundedRectangle(cornerRadius: 6)
                .fill(Palette.panel)
                .frame(maxWidth: width ?? .infinity, alignment: .leading)
                .frame(width: width, height: height)
        }
    }

    /// Shapes that say nothing and take no touch.
    private struct Neutral: ViewModifier {
        func body(content: Content) -> some View {
            content.accessibilityHidden(true).allowsHitTesting(false)
        }
    }
}

extension EnvironmentValues {
    /// An answer was taken by the server and the screen has not read its consequence yet:
    /// true until a refresh succeeds, so that a failed refresh is not mistaken for a
    /// refused answer.
    @Entry var answerAwaitingRefresh = false
}
