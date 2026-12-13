import RedlineKit
import SwiftUI

/// A week to reorganise, opened from Week.
struct ReorganizeLink: Hashable {
    let week: String
}

/// The habits, opened from the reorganisation.
struct HabitsLink: Hashable {}

/// The athlete says how each day presents itself, in words of what they can do; the
/// variants follow at once, computed by the engine without the coach, and a tap takes one.
/// Changing a session is the coach's: the request goes to them from here.
struct ReorganizeScreen: View {
    let session: NotebookSession
    let week: String
    @State private var model: ReorganizeModel
    @State private var opened: DayLink?
    @State private var notice: Notice?
    @State private var saving = false
    @Environment(\.dismiss) private var dismiss

    init(session: NotebookSession, week: String) {
        self.session = session
        self.week = week
        _model = State(initialValue: ReorganizeModel(week: week))
    }

    private struct DayLink: Identifiable {
        let date: String
        var id: String { date }
    }

    /// What a request answered, shown where it was made, so that it lands in view.
    private struct Notice {
        enum Place { case save, variants, ask }
        let words: String
        let done: Bool
        let place: Place
    }

    var body: some View {
        PaperScreen(title: "Réorganiser") {
            Kicker(text: Day.monday(of: week).map { weekDates(monday: $0, reference: session.referenceDay) } ?? week)
                .foregroundStyle(Palette.muted)
        } content: {
            VStack(alignment: .leading, spacing: 0) {
                if let view = model.view {
                    content(view)
                } else if let failure = model.failure {
                    ContentUnavailableView {
                        Label("Réorganisation indisponible", systemImage: "exclamationmark.icloud")
                    } description: {
                        Text(failure).foregroundStyle(Palette.muted)
                    } actions: {
                        Button("Réessayer") { Task { await model.load(session) } }.buttonStyle(.bordered).tint(Palette.ink)
                    }
                } else {
                    HStack(spacing: Space.xs) {
                        ProgressView()
                        Text("Calcul des variantes…").textRole(.secondary).foregroundStyle(Palette.muted)
                    }
                    .padding(.top, Space.l)
                }
            }
            .padding(.bottom, Space.l)
        }
        .task { await model.load(session) }
        .sheet(item: $opened) { link in
            if let day = model.view?.days.first(where: { $0.date == link.date }) {
                DaySheet(model: model, day: day, session: session)
            }
        }
        .navigationDestination(for: HabitsLink.self) { _ in HabitsScreen(session: session) }
    }

    @ViewBuilder private func content(_ view: Notebook.ReorganizeView) -> some View {
        if !view.written, view.blocked == nil {
            Intro(text: "Le coach n’a pas encore écrit cette semaine. Touche un jour qui change : il le recevra pour placer les séances.")
            days(view)
            let sent = Self.sent(view, model)
            Text(sent.isEmpty ? "Aucun jour à envoyer pour l’instant."
                 : "Envoyé pour le bilan : " + sent.map { DayWords.day($0.date) + ", " + DayWords.label($0.kind).lowercased() }
                    .joined(separator: " ; ") + ".")
                .textRole(.secondary).foregroundStyle(sent.isEmpty ? Palette.muted : Palette.ink)
                .padding(.top, Space.m)
            TakeButton(text: "Enregistrer pour le bilan", prominent: true, busy: saving) { Task { await saveDays(view) } }
                .disabled(saving || sent.isEmpty)
                .padding(.top, Space.m)
            noticeLine(.save)
            habitsRow.padding(.top, Space.l)
        } else if let blocked = view.blocked {
            Banner(text: Self.blocked(blocked))
            // A variant refused because the week moved on says why here.
            noticeLine(.variants)
        } else {
            Intro(text: "Touche un jour qui change. Seules les dates bougent ici.")
            days(view)
            if !view.proposals.isEmpty {
                ProposalsSection(view: view, session: session, model: model) { words in leave(saying: words) }
                    .padding(.top, Space.section)
            }
            if !view.heldBack.isEmpty {
                Banner(text: view.heldBack.joined(separator: ", ") + " ne peut pas être avancé : un signal de douleur est actif. Le reculer reste possible ; l’avancer demande l’avis du coach.")
            }
            noticeLine(.variants)
            variants(view)
            noticeLine(.ask)
            ask(view)
            habitsRow
        }
    }

    /// What the save button of a week not written yet sends.
    static func sent(_ view: Notebook.ReorganizeView, _ model: ReorganizeModel) -> [StatedDay] {
        view.daysForReview(touched: model.touched)
    }

    private func days(_ view: Notebook.ReorganizeView) -> some View {
        VStack(spacing: 0) {
            ForEach(view.days, id: \.date) { day in
                let row = DayRow(day: day, stated: model.known(day), habit: model.touched[day.date] == nil && day.stated?.habit == true,
                                 today: session.referenceDay.text)
                if day.past {
                    row
                } else {
                    Button { opened = DayLink(date: day.date) } label: { row }.buttonStyle(.plain)
                }
            }
        }
        .padding(.top, Space.xs)
    }

    @ViewBuilder private func variants(_ view: Notebook.ReorganizeView) -> some View {
        let differing = model.differing
        if let best = view.variants.first, !differing.isEmpty {
            if best.moves.isEmpty && best.dropped.isEmpty {
                Banner(text: "Ta semaine tient déjà avec ces jours : rien à déplacer.")
            } else {
                // One scale for every candidate of the answer, so that their days compare.
                let top = view.loadScale
                VStack(alignment: .leading, spacing: Space.s) {
                    SectionTitle(text: view.variants.count == 1 ? "1 variante" : "\(view.variants.count) variantes",
                                 meta: model.recalculating ? "recalcul avec tes jours…" : nil)
                    // The engine's first placement is the screen's one prominent action, unless the
                    // coach's proposals come first.
                    ForEach(Array(view.variants.enumerated()), id: \.offset) { index, variant in
                        VariantCard(view: view, variant: variant, index: index, top: top,
                                    prominent: index == 0 && view.proposals.isEmpty,
                                    enabled: !model.recalculating && !model.committing) {
                            await take(view, index)
                        }
                    }
                    .opacity(model.recalculating ? 0.45 : 1)
                    if view.others > 0 {
                        Text("\(view.others) " + (view.others == 1 ? "autre placement respecte" : "autres placements respectent")
                             + " les règles ; ils changent plus de dates ou plient plus de préférences.")
                            .textRole(.caption).foregroundStyle(Palette.muted)
                    }
                }
                .padding(.top, Space.section)
                .animation(.easeOut(duration: 0.2), value: model.recalculating)
            }
        } else if !differing.isEmpty {
            Banner(text: "Aucune variante ne respecte les règles avec ces jours : seul le coach peut changer une séance.")
        }
    }

    /// Changing a session is the coach's: the request is open at once when the days ask
    /// for more, or when no variant holds; otherwise it waits behind a line.
    @ViewBuilder private func ask(_ view: Notebook.ReorganizeView) -> some View {
        let differing = model.differing
        let wanted = differing.contains { $0.kind == .more } || (!differing.isEmpty && view.variants.isEmpty)
        if wanted || model.asking {
            // Sending is the prominent action only when nothing else on the screen is one.
            AskCoachSection(model: model, session: session, prominent: view.variants.isEmpty && view.proposals.isEmpty) { words in
                tell(words, done: true, at: .ask)
                Task { await model.load(session) }
            }
            .padding(.top, Space.section)
        } else {
            Button { withAnimation { model.asking = true } } label: {
                ChevronRow(text: "Demander au coach", detail: "changer une séance, en ajouter une")
            }
            .buttonStyle(.plain)
            .padding(.top, Space.l)
        }
    }

    private var habitsRow: some View {
        NavigationLink(value: HabitsLink()) {
            ChevronRow(text: "Mes habitudes", detail: "ce qui revient chaque semaine")
        }
        .buttonStyle(.plain)
    }

    /// Takes a candidate of the answer shown, with the days and the revision that answer
    /// was computed for; true once the service accepted it. A refusal reloads the allowed
    /// placements and says why beside them, choosing nothing in their place.
    private func take(_ view: Notebook.ReorganizeView, _ index: Int) async -> Bool {
        guard case .signedIn(let client) = session.state, !model.committing, !model.recalculating else { return false }
        model.committing = true
        defer { model.committing = false }
        do {
            _ = try await client.takeVariant(view.week, days: model.stated, revision: view.revision, choice: index)
            leave(saying: "Semaine réorganisée. Le coach la voit à ton prochain message.")
            return true
        } catch .signedOut(let message) {
            session.forget(saying: message.isEmpty ? nil : message)
            return false
        } catch {
            notice = nil
            model.asking = false
            await model.load(session)
            tell(NotebookSession.words(for: error), done: false, at: .variants)
            return false
        }
    }

    /// The days of a week not written yet, kept for the review.
    private func saveDays(_ view: Notebook.ReorganizeView) async {
        guard case .signedIn(let client) = session.state else { return }
        saving = true
        defer { saving = false }
        do {
            try await client.stateDays(view.week, days: Self.sent(view, model))
            tell("Enregistré : le coach en tiendra compte en écrivant ta semaine.", done: true, at: .save)
            await model.load(session)
        } catch {
            tell(NotebookSession.words(for: error), done: false, at: .save)
        }
    }

    private func tell(_ words: String, done: Bool, at place: Notice.Place) {
        notice = Notice(words: words, done: done, place: place)
        AccessibilityNotification.Announcement(words).post()
    }

    @ViewBuilder private func noticeLine(_ place: Notice.Place) -> some View {
        if let notice, notice.place == place {
            Group {
                if notice.done {
                    Label(notice.words, systemImage: "checkmark.circle.fill")
                        .textRole(.secondary).fontWeight(.semibold)
                } else {
                    RequestFailure(text: notice.words)
                }
            }
            .padding(.top, Space.m)
        }
    }

    private func leave(saying words: String) {
        session.notice = words
        dismiss()
    }

    static func blocked(_ reason: Notebook.ReorganizeView.Blocked) -> String {
        switch reason {
        case .awaiting: "Une question du coach attend ta réponse dans Messenger : réponds-lui avant de réorganiser."
        case .missing: "Aucun programme enregistré pour cette semaine : rien à réorganiser."
        case .closed: "Cette semaine est terminée."
        case .unknown: "Cette semaine ne peut pas être réorganisée."
        }
    }
}

/// A day of the week drawn as in Week: its date in the column, its sessions in one group,
/// one line each, then how the day presents itself, once, in ink. An editable day is one
/// target with one chevron; a past day reads with its sessions and does nothing. At the
/// accessibility sizes the date heads its day on a line of its own, as in Week.
private struct DayRow: View {
    let day: Notebook.ReorganizeDay
    let stated: StatedDay?
    let habit: Bool
    /// The notebook's day: the disc stays on it whatever day changes.
    let today: String
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        let training = !day.sessions.isEmpty
        Group {
            if typeSize.isAccessibilitySize {
                VStack(alignment: .leading, spacing: Space.xs) {
                    DayIndex(date: day.date, today: day.date == today, training: training, inline: true)
                    holdings
                }
                .padding(.vertical, Space.xs)
            } else {
                HStack(alignment: .firstSession, spacing: Space.s) {
                    DayIndex(date: day.date, today: day.date == today, training: training)
                        .firstSession(true)
                    holdings
                }
                .padding(.vertical, training ? 6 : 4)
            }
        }
        .contentShape(.rect)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(spoken)
        .accessibilityHint(day.past ? "" : "Dire comment se présente ce jour")
    }

    /// The sessions on their surface, or the day's words on the paper; then the state.
    private var holdings: some View {
        VStack(alignment: .leading, spacing: Space.xxs) {
            if day.sessions.isEmpty {
                // A day without a session holds its state on the paper, right under its words.
                HStack(spacing: Space.xs) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(day.rest ? "Repos" : "Rien de prévu")
                            .textRole(day.rest ? .secondary : .caption)
                            .foregroundStyle(Palette.muted)
                            .firstSession(true)
                        if let words = stateWords {
                            Text(words).textRole(.secondary).foregroundStyle(Palette.ink)
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    if !day.past { SessionChevron(action: .opens) }
                }
                .padding(.horizontal, SessionMetrics.inset)
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
            } else {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(Array(day.sessions.enumerated()), id: \.element.id) { index, session in
                        if index > 0 { SessionDivider() }
                        SessionLabel(family: Family(kind: session.kind, workout: session.workout), name: DayWords.name(session),
                                     first: index == 0) {
                            if !session.figure.isEmpty {
                                SessionMeasure(text: SessionWords.plan(session.figure), state: .planned)
                            }
                        } trailing: {
                            // One chevron for the whole day, on its first line; the others keep the slot.
                            SessionChevron(action: index == 0 && !day.past ? .opens : .none)
                        }
                    }
                }
                .surface()
            }
            if !day.sessions.isEmpty, let words = stateWords {
                Text(words).textRole(.secondary).foregroundStyle(Palette.ink)
                    .padding(.leading, SessionMetrics.inset)
                    .padding(.bottom, Space.xxs)
            }
        }
    }

    /// How the day presents itself when it is not as planned, with its scope: « Court
    /// seulement, ≤ 45 min, cette semaine », « Autre sport, Volley, léger, chaque mercredi ».
    private var stateWords: String? {
        guard let stated, stated.kind != .asPlanned else { return nil }
        let scope = habit ? "chaque \(DayWords.weekdayName(day.date))" : "cette semaine"
        return [DayWords.label(stated.kind), DayWords.line(stated), scope].filter { !$0.isEmpty }.joined(separator: ", ")
    }

    /// The date once, then each session with its measure, then the state and its scope.
    private var spoken: String {
        let date = (Day(day.date)?.spelled() ?? day.date) + (day.date == today ? ", aujourd’hui" : "")
        let sessions = day.sessions.isEmpty ? [day.rest ? "Repos" : "Rien de prévu"]
            : day.sessions.map { [DayWords.name($0), SessionWords.plan($0.figure)].filter { !$0.isEmpty }.joined(separator: ", ") }
        return ([date] + sessions + [stateWords].compactMap { $0 }).joined(separator: ". ")
    }
}

struct Intro: View {
    let text: String

    var body: some View {
        Text(text).textRole(.secondary).foregroundStyle(Palette.muted)
    }
}

/// What stops or bounds the reorganisation, in a panel.
struct Banner: View {
    let text: String

    var body: some View {
        Text(text)
            .textRole(.secondary)
            .padding(Space.m)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Palette.panel, in: .rect(cornerRadius: Radius.surface))
            .padding(.top, Space.m)
    }
}

extension View {
    /// A short choice: segments side by side, or a menu at the accessibility sizes, where
    /// segments would cut their words.
    func segmentsOrMenu() -> some View {
        modifier(SegmentsOrMenu())
    }
}

private struct SegmentsOrMenu: ViewModifier {
    @Environment(\.dynamicTypeSize) private var typeSize

    func body(content: Content) -> some View {
        if typeSize.isAccessibilitySize {
            content.pickerStyle(.menu)
        } else {
            content.pickerStyle(.segmented)
        }
    }
}
