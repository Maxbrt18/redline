import RedlineKit
import SwiftUI

/// Today's immediate question and sessions precede earlier questions and weekly links.
struct TodayContent: View {
    let today: Notebook.TodayView
    let reading: TodayReading
    let reveal: (String) -> Void
    /// What is being answered, by question: a draft outlives a folded row and a reload.
    @State private var drafts = AskDrafts()

    var body: some View {
        VStack(alignment: .leading, spacing: Space.section) {
            if let ask = reading.current.first {
                CurrentAsk(ask: ask, today: today, reading: reading, sender: drafts.sender(ask.id))
            }
            if !reading.others.isEmpty || !today.extra.isEmpty {
                OtherSessions(today: today, items: reading.others)
            }
            if case .off = reading.lead, !reading.next.isEmpty {
                NextDay(items: reading.next, tomorrow: today.tomorrow.date)
            }
            if let proposal = today.todo.proposal {
                ProposalSection(proposal: proposal)
            }
            ToComplete(today: today, asks: Array(reading.current.dropFirst()) + reading.earlier,
                       drafts: drafts, reveal: reveal)
                .padding(.top, Space.l - Space.section)
            CoachLinks(today: today)
            Landmarks(today: today)
        }
        .padding(.bottom, Space.l)
    }
}

/// A day kept from an earlier read, shown read-only when today's cannot be read: its date
/// and its sessions, with no question and no button.
struct TodaySummary: View {
    let today: Notebook.TodayView

    var body: some View {
        let items = today.sessions.filter { $0.kind != "rest" }
        TitledSection(title: Day(today.date)?.spelled().capitalizedFirst ?? today.date) {
            if items.isEmpty {
                Text("Repos").textRole(.body).foregroundStyle(Palette.muted)
            } else {
                VStack(spacing: 0) {
                    ForEach(Array(items.enumerated()), id: \.element.id) { index, item in
                        if index > 0 { SessionDivider() }
                        SessionLabel(family: item.family, name: item.displayName) {
                            SessionMeasure(text: PlannedLine.measure(item), state: item.isDone ? .actual : .planned)
                        } trailing: {
                            SessionChevron(action: .none)
                        }
                    }
                }
                .surface()
            }
        }
    }
}

// MARK: Questions

/// The senders of Today's questions, by question id, kept by the screen.
@Observable
final class AskDrafts {
    @ObservationIgnored private var senders: [String: AnswerSender] = [:]

    func sender(_ id: String) -> AnswerSender {
        if let sender = senders[id] { return sender }
        let sender = AnswerSender()
        senders[id] = sender
        return sender
    }
}

/// A question's controls, the same wherever Today shows it.
private struct AskBody: View {
    let ask: TodayReading.Ask
    let today: Notebook.TodayView
    let sender: AnswerSender

    var body: some View {
        Group {
            switch ask {
            case .morning(let wakes, let daily): MorningCard(wakes: wakes, daily: daily, kept: sender)
            case .cells(let cells): DebriefCard(ask: cells, targets: targets(of: cells), kept: sender)
            case .heart(let heart): HeartCard(ask: heart, kept: sender)
            case .match(let match): MatchCard(ask: match, kept: sender)
            }
        }
        .foregroundStyle(Palette.ink)
        .environment(\.askInCard, true)
    }

    /// The planned limits of the session this debrief is about, and of no other.
    private func targets(of cells: Notebook.CellsAsk) -> Notebook.Targets? {
        today.sessions.first { $0.runFact.map { "cell:\($0.observationId)" } == cells.id }?.targets
    }
}

/// The question of the moment, open on its card. A debrief of the run that leads the page
/// belongs to it and needs no title; another question says what it is about.
private struct CurrentAsk: View {
    let ask: TodayReading.Ask
    let today: Notebook.TodayView
    let reading: TodayReading
    let sender: AnswerSender

    var body: some View {
        VStack(alignment: .leading, spacing: Space.heading) {
            if let title { SectionTitle(text: title, gap: 0) }
            AskBody(ask: ask, today: today, sender: sender)
                .padding(Space.m)
                .surface()
        }
    }

    private var title: String? {
        switch ask {
        case .morning: return "Ce matin"
        case .match: return "À rattacher"
        case .cells(let cells):
            if cells.id == reading.lead.fact.map({ "cell:\($0.observationId)" }) { return nil }
            return AskWords.title(of: ask, today: today.date)
        case .heart:
            if reading.lead.fact != nil { return nil }
            return AskWords.title(of: ask, today: today.date)
        }
    }
}

/// How a folded question names what it is about: the session and its day, then what is
/// left to say.
private enum AskWords {
    static func title(of ask: TodayReading.Ask, today: String) -> String {
        switch ask {
        case .morning: return "Ce matin"
        case .cells(let cells): return "\(SessionWords.name(kind: cells.kind)) \(of(cells.date, today: today))"
        case .heart(let heart): return "Cœur, sortie \(of(heart.date, today: today))"
        case .match(let match): return "Activité \(of(match.date, today: today))"
        }
    }

    static func day(_ date: String, today: String) -> String {
        if date == today { return "Aujourd’hui" }
        return Day(date)?.spelled().capitalizedFirst ?? date
    }

    /// « du mercredi 7 », « d’aujourd’hui ».
    private static func of(_ date: String, today: String) -> String {
        date == today ? "d’aujourd’hui" : "du \(Day(date)?.weekdayAndNumber ?? date)"
    }
}

/// A question left for later: its session and day on one line, folded; unfolded, its own
/// controls under it, in the same group.
private struct AskRow: View {
    let ask: TodayReading.Ask
    let today: Notebook.TodayView
    let sender: AnswerSender
    @Binding var open: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Button {
                withAnimation(reduceMotion ? nil : .snappy(duration: 0.24, extraBounce: 0)) { open.toggle() }
            } label: {
                header
            }
            .buttonStyle(.plain)
            .accessibilityValue(open ? "Déplié" : "Replié")
            .accessibilityHint(open ? "Replie la question" : "Déplie la question")
            if open {
                AskBody(ask: ask, today: today, sender: sender)
                    .padding([.horizontal, .bottom], Space.m)
                    .transition(.opacity)
            }
        }
    }

    @ViewBuilder private var header: some View {
        let action = SessionChevron.Action.unfolds(open: open)
        switch ask {
        case .cells(let cells):
            let count = cells.fields.count
            let date = AskWords.day(cells.date, today: today.date)
            // Once open, the question shows its own rank in the original set.
            let detail = !open && count > 0 ? "\(date), \(count) question\(count > 1 ? "s" : "")" : date
            TodoLine(symbol: Family(kind: cells.kind).symbol, title: SessionWords.name(kind: cells.kind),
                     detail: detail, measure: cells.km.map(SessionWords.km) ?? cells.durationMin.map(SessionWords.minutes),
                     chevron: action)
        case .heart(let heart):
            TodoLine(symbol: "heart", title: "Fréquence cardiaque", detail: AskWords.day(heart.date, today: today.date),
                     measure: "\(heart.hr) bpm", chevron: action)
        case .match(let match):
            TodoLine(symbol: "link", title: "Rattacher une activité",
                     detail: "\(AskWords.day(match.date, today: today.date)), \(match.summary)", chevron: action)
        case .morning(let wakes, let daily):
            let parts = [wakes.isEmpty ? nil : "Traces au réveil", daily == nil ? nil : "sommeil et charge de vie"]
            TodoLine(symbol: "sunrise", title: "Ce matin",
                     detail: parts.compactMap { $0 }.joined(separator: ", ").capitalizedFirst, chevron: action)
        }
    }
}

// MARK: The day's other sessions

/// A guided session has its own action. Other sessions and extra activities share a surface.
private struct OtherSessions: View {
    let today: Notebook.TodayView
    let items: [Notebook.SessionItem]

    var body: some View {
        let guidedID = today.guidedStrengthID
        let guided = items.first { $0.id == guidedID }
        let rows = items.filter { $0.id != guided?.id }
        VStack(spacing: Space.s) {
            if !rows.isEmpty || !today.extra.isEmpty { group(rows) }
            if let guided { StrengthCard(item: guided, today: today) }
        }
    }

    private func group(_ rows: [Notebook.SessionItem]) -> some View {
        VStack(spacing: 0) {
            ForEach(Array(rows.enumerated()), id: \.element.id) { index, item in
                if index > 0 { SessionDivider() }
                if item.isStrength {
                    StrengthCard(item: item, today: today)
                } else {
                    PlannedLine(item: item)
                }
            }
            ForEach(Array(today.extra.enumerated()), id: \.element.observationId) { index, fact in
                if index > 0 || !rows.isEmpty { SessionDivider() }
                ExtraLine(fact: fact)
            }
        }
        .surface()
    }
}

/// A run of the day other than the one that leads: done, it opens its detail; planned, it
/// reads its plan; called off, it says so.
private struct PlannedLine: View {
    let item: Notebook.SessionItem

    var body: some View {
        if let fact = item.runFact {
            NavigationLink(value: SessionLink(id: fact.observationId, title: item.title.shortTitle)) { label(opens: true) }
                .buttonStyle(.plain)
                .accessibilityHint("Ouvre le détail")
        } else {
            label(opens: false)
        }
    }

    private func label(opens: Bool) -> some View {
        let crossings = item.runFact.map { WeekDayLines.crossing($0, item.targets) } ?? []
        return SessionLabel(family: item.family, name: item.displayName, nameMuted: item.status == "cancelled") {
            SessionMeasure(text: Self.measure(item),
                           state: item.isDone ? .actual : item.status == "cancelled" ? .skipped : .planned)
        } remarks: {
            VStack(alignment: .leading, spacing: 2) {
                if !crossings.isEmpty {
                    Label(crossings.joined(separator: ", "), systemImage: "arrow.up.right")
                        .font(TextRole.caption.font.weight(.semibold))
                        .foregroundStyle(Palette.over)
                }
                if item.status == "held" {
                    Text("en attente d’une réponse dans Messenger").textRole(.caption).foregroundStyle(Palette.muted)
                }
            }
        } trailing: {
            SessionChevron(action: opens ? .opens : .none)
        } below: {
            EmptyView()
        }
    }

    /// The session's measure on its line: what was done, else what is planned.
    static func measure(_ item: Notebook.SessionItem) -> String {
        if let fact = item.runFact {
            return fact.km.map(SessionWords.km) ?? fact.durationMin.map(SessionWords.minutes) ?? "fait"
        }
        if item.isDone { return item.strengthFact?.durationMin.map(SessionWords.minutes) ?? "fait" }
        if item.status == "cancelled" { return "sauté" }
        return SessionWords.plan(item.plannedValue)
    }
}

/// What was done off the programme today, which opens its detail.
private struct ExtraLine: View {
    let fact: Notebook.UnplannedFact

    var body: some View {
        let name = SessionWords.name(kind: fact.kind)
        NavigationLink(value: SessionLink(id: fact.observationId, title: name)) {
            SessionLabel(family: Family(kind: fact.kind), name: "\(name), hors programme") {
                SessionMeasure(text: fact.km.map(SessionWords.km) ?? fact.durationMin.map(SessionWords.minutes) ?? "fait",
                               state: .actual)
            } trailing: {
                SessionChevron(action: .opens)
            }
        }
        .buttonStyle(.plain)
        .accessibilityHint("Ouvre le détail")
    }
}

/// After a day off, the earliest day that holds training, and everything planned that day
/// in one group. Nothing launches early and nothing opens: the lines have no chevron.
private struct NextDay: View {
    let items: [Notebook.SessionItem]
    let tomorrow: String

    var body: some View {
        let date = items.first?.date ?? tomorrow
        let day = Day(date)
        let when = date == tomorrow
            ? "Demain, \(day?.weekdayAndNumber ?? date)"
            : (day?.spelled().capitalizedFirst ?? date)
        TitledSection(title: items.count > 1 ? "Prochaines séances" : "Prochaine séance", meta: when) {
            VStack(spacing: 0) {
                ForEach(Array(items.enumerated()), id: \.element.id) { index, item in
                    if index > 0 { SessionDivider() }
                    SessionLabel(family: item.family, name: item.displayName) {
                        if !item.plannedValue.isEmpty { SessionMeasure(text: SessionWords.plan(item.plannedValue), state: .next) }
                    } remarks: {
                        if let words = remark(item) { Text(words).textRole(.caption).foregroundStyle(Palette.muted) }
                    } trailing: {
                        SessionChevron(action: .none)
                    } below: {
                        EmptyView()
                    }
                    .accessibilityElement(children: .combine)
                }
            }
            .surface()
        }
    }

    private func remark(_ item: Notebook.SessionItem) -> String? {
        if item.status == "held" { return "en attente d’une réponse dans Messenger" }
        let time = item.startTime.flatMap(Numbers.clock).map { "à \($0)" }
        let words = [time, item.location].compactMap { $0 }.joined(separator: ", ")
        return words.isEmpty ? nil : words.capitalizedFirst
    }
}

// MARK: What is left to do

/// Questions and links use the same symbol column and action slot as the day's sessions.
private struct TodoLine: View {
    let symbol: String
    let title: String
    let detail: String
    var measure: String?
    var chevron = SessionChevron.Action.opens
    @ScaledMetric(relativeTo: .footnote) private var side = SessionMetrics.badge

    var body: some View {
        HStack(spacing: Space.xs) {
            Image(systemName: symbol)
                .font(.subheadline.weight(.medium))
                .foregroundStyle(Palette.muted)
                .frame(width: side)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: Space.xxs) {
                HStack(alignment: .firstTextBaseline, spacing: Space.xs) {
                    Text(title).textRole(.body).fontWeight(.semibold).foregroundStyle(Palette.ink)
                    if let measure {
                        Spacer(minLength: 0)
                        SessionMeasure(text: measure, state: .actual).fixedSize()
                    }
                }
                Text(detail).textRole(.caption).foregroundStyle(Palette.muted)
            }
            .multilineTextAlignment(.leading)
            .frame(maxWidth: .infinity, alignment: .leading)
            SessionChevron(action: chevron)
        }
        .padding(.horizontal, SessionMetrics.inset)
        .padding(.vertical, Space.s)
        .frame(minHeight: 56)
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }
}

/// The line between two things to do, from their words.
private struct TodoDivider: View {
    @Environment(\.displayScale) private var scale

    var body: some View {
        Rectangle().fill(Palette.grid).frame(height: 1 / scale)
            .padding(.leading, Space.m)
            .accessibilityHidden(true)
    }
}

/// A cycle the coach proposes, apart from the reminders: a decision, opened in a sheet.
private struct ProposalSection: View {
    let proposal: Notebook.PlanProposalSummary
    @State private var showing = false
    @Environment(\.notebook) private var session
    @Environment(\.reloadScreen) private var reload

    var body: some View {
        TitledSection(title: "Proposition du coach") {
            Button { showing = true } label: {
                TodoLine(symbol: "calendar", title: proposal.race.map { "Préparation, \($0.name)" } ?? "Préparation",
                         detail: "\(proposal.weeks) semaines à partir du \(PlanWords.day(proposal.startsOn))")
            }
            .buttonStyle(.plain)
            .surface()
        }
        .sheet(isPresented: $showing) {
            if let session { ProposalSheet(session: session) { await reload() } }
        }
    }
}

/// Only questions go here. Each disclosure keeps its own draft across a refresh.
private struct ToComplete: View {
    let today: Notebook.TodayView
    let asks: [TodayReading.Ask]
    let drafts: AskDrafts
    let reveal: (String) -> Void
    @State private var open: Set<String> = []

    var body: some View {
        if !asks.isEmpty {
            TitledSection(title: "À compléter") {
                VStack(spacing: 0) {
                    ForEach(Array(asks.enumerated()), id: \.element.id) { index, ask in
                        if index > 0 { SessionDivider() }
                        AskRow(ask: ask, today: today, sender: drafts.sender(ask.id), open: Binding(
                            get: { open.contains(ask.id) },
                            set: { if $0 { open.insert(ask.id) } else { open.remove(ask.id) } }
                        ))
                        .id(ask.id)
                    }
                }
                .surface()
                .onChange(of: open) { previous, current in
                    if let id = current.subtracting(previous).first { reveal(id) }
                }
            }
        }
    }
}

/// Both weekly actions navigate. Neither belongs to the queue of unanswered questions.
private struct CoachLinks: View {
    let today: Notebook.TodayView
    @AppStorage("todo.readReview") private var readReview = ""

    var body: some View {
        let prepare = Self.weekEnd(today.date) ? today.todo.nextWeek : nil
        let review = today.todo.review.flatMap { $0.id == readReview ? nil : $0 }
        if prepare != nil || review != nil {
            TitledSection(title: "Avec le coach") {
                VStack(spacing: 0) {
                    if let prepare {
                        NavigationLink(value: ReorganizeLink(week: prepare)) {
                            TodoLine(symbol: "calendar", title: "Préparer la semaine", detail: period(prepare))
                        }
                    }
                    if let review {
                        if prepare != nil { SessionDivider() }
                        let title = Day.weekNumber(of: review.period).map { "Bilan de la semaine \($0)" } ?? "Bilan du coach"
                        NavigationLink(value: EntryLink(id: review.id, title: title)) {
                            TodoLine(symbol: "doc.text", title: "Lire le bilan", detail: period(review.period))
                        }
                        .simultaneousGesture(TapGesture().onEnded { readReview = review.id })
                    }
                }
                .buttonStyle(.plain)
                .surface()
            }
        }
    }

    private func period(_ week: String) -> String {
        guard let monday = Day.monday(of: week), let reference = Day(today.date) else { return week }
        return "Du \(weekDates(monday: monday, reference: reference))"
    }

    /// Friday to Sunday: the days the following week is prepared.
    private static func weekEnd(_ date: String) -> Bool {
        guard let day = Day(date) else { return false }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = .gmt
        return [6, 7, 1].contains(calendar.component(.weekday, from: day.date))
    }
}

// MARK: The landmarks

/// The watched zones against their ceiling, then the race: one group, one line each, each
/// opening its screen.
private struct Landmarks: View {
    let today: Notebook.TodayView

    var body: some View {
        if !today.pain.zones.isEmpty || today.race != nil {
            TitledSection(title: "Repères") {
                VStack(spacing: 0) {
                    ForEach(Array(today.pain.zones.enumerated()), id: \.element.zone) { index, zone in
                        if index > 0 { TodoDivider() }
                        NavigationLink(value: PainLink(zone: zone.zone, label: zone.label)) { pain(zone) }
                            .buttonStyle(.plain)
                    }
                    if let race = today.race {
                        if !today.pain.zones.isEmpty { TodoDivider() }
                        NavigationLink(value: RaceLink()) { self.race(race) }
                            .buttonStyle(.plain)
                    }
                }
                .surface()
            }
        }
    }

    private func pain(_ zone: Notebook.PainTrendZone) -> some View {
        let peak = zone.weeks.last?.peak
        let crossed = peak.map { $0 > today.pain.cap } ?? false
        return LandmarkLine(title: zone.label,
                            detail: peak == nil ? "Rien noté cette semaine" : "Pic de la semaine, plafond \(Numbers.text(today.pain.cap))",
                            value: peak.map { Numbers.text($0) }, crossed: crossed)
    }

    private func race(_ race: Notebook.Race) -> some View {
        let date = Day(race.date)?.spelled(weekday: false)
        let words = [race.distanceKm.map(SessionWords.km), date.map { "le \($0)" }].compactMap { $0 }.joined(separator: ", ")
        return LandmarkLine(title: race.name, detail: words.capitalizedFirst, value: "J-\(race.days)",
                            colour: Countdown.colour(days: race.days))
    }
}

/// A landmark's line: its name and what its figure is, the figure, a chevron. A figure past
/// its ceiling follows the symbol that says so, in the colour of a crossing.
private struct LandmarkLine: View {
    let title: String
    let detail: String
    let value: String?
    var crossed = false
    var colour = Palette.ink

    var body: some View {
        HStack(spacing: Space.s) {
            VStack(alignment: .leading, spacing: 2) {
                Text(title).textRole(.body).fontWeight(.semibold).foregroundStyle(Palette.ink)
                Text(detail).textRole(.secondary).foregroundStyle(Palette.muted)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if let value {
                HStack(alignment: .firstTextBaseline, spacing: Space.xxs) {
                    if crossed {
                        Image(systemName: "arrow.up.right").font(.footnote.weight(.bold))
                            .accessibilityLabel("au-dessus du plafond")
                    }
                    Text(value).figure(.medium)
                }
                .foregroundStyle(crossed ? Palette.over : colour)
            }
            SessionChevron(action: .opens)
        }
        .padding(.horizontal, Space.m)
        .padding(.vertical, Space.s)
        .frame(minHeight: 56)
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }
}
