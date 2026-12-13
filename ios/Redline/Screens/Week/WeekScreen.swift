import RedlineKit
import SwiftUI

/// A week opened from another screen, by its ISO label.
struct WeekLink: Hashable {
    let label: String
}

/// A week as a printed timetable: its dates, one figure for what is run, one line that
/// counts, then the seven days and the week's review. In Programme it shows the week
/// chosen with the arrows, under the scale; opened from another screen, a week on its own.
/// The dates come from the week's label, so that they change at once when the week does;
/// what the week holds comes from that week's own view, never from another week's. A week
/// to come whose program is not written yet shows the engine's draft, and says how sure it is.
struct WeekScreen: View {
    let session: NotebookSession
    var label: String
    /// A view Programme keeps loaded; a week opened on its own loads its own.
    var model: ScreenModel<Notebook.WeekView>?
    /// Programme's state, when the week is Programme's: the scale and the arrows.
    var programme: ProgrammeModels?

    init(session: NotebookSession, label: String? = nil, model: ScreenModel<Notebook.WeekView>? = nil,
         programme: ProgrammeModels? = nil) {
        self.session = session
        self.label = label ?? session.referenceDay.isoWeek
        self.model = model
        self.programme = programme
    }

    var body: some View {
        let model = model ?? ScreenModel(.week(label))
        let number = Day.weekNumber(of: label) ?? 0
        NotebookScreen(title: programme != nil ? NotebookTab.programme.title : "Semaine \(number)",
                       session: session, model: model) {
            VStack(alignment: .leading, spacing: Space.s) {
                if let programme {
                    ScalePicker(scale: Binding(get: { programme.scale }, set: { programme.scale = $0 }))
                }
                WeekDates(label: label, reference: session.referenceDay, named: programme != nil,
                          step: programme.map { programme in
                              { programme.show($0, reference: session.referenceDay) }
                          },
                          lastWeek: model.value.map(\.pastHorizon) ?? false)
            }
        } hero: { week in
            WeekHero(week: week)
        } content: { week in
            WeekContent(week: week, today: week.strip.first(where: \.today)?.date ?? session.referenceDay.text)
        }
    }
}

extension Notebook.WeekView {
    /// A week to come has nothing done: its figure is the target, not a zero.
    var upcoming: Bool { week > current }
    var open: Bool { week >= current }
    /// Past the horizon a week to come holds nothing: the steps stop there.
    var pastHorizon: Bool { upcoming && outlook == nil && sessions.isEmpty }
}

/// « 5 au 11 octobre », or « 29 sept. au 5 octobre » across two months.
func weekSpan(monday text: String) -> String {
    guard let monday = Day(text) else { return text }
    let sunday = monday.adding(6)
    let french = Date.FormatStyle(timeZone: .gmt).locale(Locale(identifier: "fr_FR"))
    if monday.month == sunday.month {
        return "\(monday.day) au \(sunday.date.formatted(french.day().month(.wide)))"
    }
    return "\(monday.date.formatted(french.day().month(.abbreviated))) au \(sunday.date.formatted(french.day().month(.wide)))"
}

/// The week's dates and its number, with the arrows to its neighbours in Programme. Known
/// from the label alone: it holds still while the week's view loads.
private struct WeekDates: View {
    let label: String
    let reference: Day
    /// Programme's head names the week under its dates; a week opened on its own has it as title.
    let named: Bool
    let step: ((String) -> Void)?
    /// The week shown is past the horizon: no week after it.
    let lastWeek: Bool

    var body: some View {
        HStack(alignment: .center, spacing: Space.s) {
            VStack(alignment: .leading, spacing: 2) {
                Text(Day.monday(of: label).map { weekDates(monday: $0, reference: reference) } ?? label)
                    .textRole(.heading)
                    .fixedSize(horizontal: false, vertical: true)
                if named, let number = Day.weekNumber(of: label) {
                    Text("Semaine \(number)").textRole(.secondary).foregroundStyle(Palette.muted)
                }
            }
            .accessibilityElement(children: .combine)
            .accessibilityAddTraits(.isHeader)
            Spacer(minLength: Space.xs)
            if let step, let monday = Day.monday(of: label) {
                HStack(spacing: 0) {
                    StepButton(symbol: "chevron.left", label: "Semaine précédente") { step(monday.adding(-7).isoWeek) }
                    StepButton(symbol: "chevron.right", label: "Semaine suivante") { step(monday.adding(7).isoWeek) }
                        .disabled(lastWeek)
                }
            }
        }
        .padding(.top, Space.xs)
    }
}

/// What is run against what is planned, in one figure, then the count; a week to come leads
/// with its plan.
private struct WeekHero: View {
    let week: Notebook.WeekView

    var body: some View {
        let reading = WeekReading(week: week)
        VStack(alignment: .leading, spacing: Space.xs) {
            if let figure = reading.figure {
                LeadingMetric(role: .hero, value: figure, unit: "km", state: reading.planned ? .planned : .done) {
                    if let support = reading.support { Text(support) }
                }
            } else if let phrase = reading.phrase {
                Text(phrase).textRole(.title).foregroundStyle(Palette.muted)
            }
            if let count = reading.count {
                Text(count).textRole(.secondary).foregroundStyle(Palette.muted)
            }
        }
        .padding(.top, Space.xs)
    }
}

/// What precedes the days, the seven days, then the week's review.
private struct WeekContent: View {
    let week: Notebook.WeekView
    /// The day marked today: the server's mark, else the reference day.
    let today: String

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            if let outlook = week.outlook {
                OutlookDisclosure(outlook: outlook).padding(.bottom, Space.m)
            } else if !week.plan.message.isEmpty {
                Label(week.plan.message, systemImage: "hourglass")
                    .textRole(.secondary)
                    .padding(Space.m)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(Palette.panel, in: .rect(cornerRadius: Radius.surface))
                    .padding(.bottom, Space.m)
            }
            if !programmed {
                Text("Aucun programme enregistré pour cette semaine.")
                    .textRole(.secondary).foregroundStyle(Palette.muted).padding(.bottom, Space.xs)
            }
            if let monday = Day(week.monday) {
                ForEach((0..<7).map { monday.adding($0).text }, id: \.self) { date in
                    WeekDayRow(date: date, items: week.sessions.filter { $0.date == date },
                               extra: week.extra.filter { $0.date == date },
                               pending: week.pending.filter { $0.date == date },
                               today: today, programmed: programmed, week: movable(date) ? week.week : nil,
                               next: next)
                }
            }
            if !week.open { WeekMeasures(week: week).padding(.top, Space.l) }
            if let review = week.review {
                let title = "Bilan de la semaine \(Day.weekNumber(of: review.period) ?? Day.weekNumber(of: week.week) ?? 0)"
                NavigationLink(value: EntryLink(id: review.id, title: title)) {
                    ChevronRow(text: "Bilan de la semaine")
                }
                .buttonStyle(.plain)
                .padding(.top, Space.l)
            }
        }
        .padding(.bottom, Space.l)
    }

    /// A week whose program is written: an empty day is a rest. A week without one says so,
    /// and its empty days say nothing.
    private var programmed: Bool {
        !week.sessions.isEmpty || (week.plan.status == "valid" && week.outlook == nil)
    }

    /// The first session left to do from today on, runs before strength within a day, in a
    /// week that holds today and whose program is written.
    private var next: String? {
        guard week.outlook == nil, let monday = Day(week.monday), (0..<7).contains(where: { monday.adding($0).text == today })
        else { return nil }
        let left = week.sessions.filter { $0.date >= today && $0.kind != "rest" && ["planned", "held"].contains($0.status) }
        return left.sorted { ($0.date, $0.isStrength ? 1 : 0) < ($1.date, $1.isStrength ? 1 : 0) }.first?.id
    }

    /// The day's sessions can still be moved: a written week still open, a session left to do.
    private func movable(_ date: String) -> Bool {
        week.open && week.plan.status == "valid" && week.outlook == nil && date >= today
            && week.sessions.contains { $0.date == date && !["done", "cancelled"].contains($0.status) && $0.kind != "rest" }
    }
}

/// What a closed week measured beyond its days: its climb and the peak of each watched zone.
/// The current week says them on Today and in Progress; a closed one keeps them here, folded
/// into one dated line, whether or not it has a review. Nothing shows when it measured none.
private struct WeekMeasures: View {
    let week: Notebook.WeekView
    @State private var open = false

    private var rows: [FactRow] {
        let totals = week.totals
        let climb = totals.dplus > 0 ? [FactRow(label: "Dénivelé positif", value: Numbers.text(totals.dplus, digits: 0), unit: "m")] : []
        return climb + totals.painPeaks.compactMap { peak in
            peak.peak.map { FactRow(label: "\(peak.label), douleur au pic", value: Numbers.text($0)) }
        }
    }

    var body: some View {
        let rows = rows
        if !rows.isEmpty, let monday = Day(week.monday) {
            VStack(alignment: .leading, spacing: Space.xs) {
                Button {
                    withAnimation(.easeOut(duration: 0.2)) { open.toggle() }
                } label: {
                    HStack(spacing: Space.xs) {
                        Text("Mesures de la semaine du \(monday.spelled(weekday: false))")
                            .frame(maxWidth: .infinity, alignment: .leading)
                        Image(systemName: "chevron.down").font(.caption.weight(.semibold))
                            .rotationEffect(.degrees(open ? 180 : 0))
                            .foregroundStyle(Palette.faint)
                    }
                    .textRole(.secondary).foregroundStyle(Palette.muted)
                    .frame(minHeight: 44)
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
                .accessibilityValue(open ? "déplié" : "replié")
                if open { FactRows(rows: rows) }
            }
        }
    }
}

/// What a week to come is, in one quiet line that unfolds into why: the version and the
/// cycle it belongs to. A deload stays said, folded or not.
private struct OutlookDisclosure: View {
    let outlook: Notebook.WeekOutlook
    @State private var open = false

    var body: some View {
        VStack(alignment: .leading, spacing: Space.xs) {
            Button {
                withAnimation(.easeOut(duration: 0.2)) { open.toggle() }
            } label: {
                HStack(spacing: Space.xs) {
                    Image(systemName: "pencil.and.outline")
                    Text(OutlookWords.line(outlook))
                        .frame(maxWidth: .infinity, alignment: .leading)
                    Image(systemName: "chevron.down").font(.caption.weight(.semibold))
                        .rotationEffect(.degrees(open ? 180 : 0))
                        .foregroundStyle(Palette.faint)
                }
                .textRole(.secondary).foregroundStyle(Palette.muted)
                .frame(minHeight: 44)
                .contentShape(.rect)
            }
            .buttonStyle(.plain)
            .accessibilityHint(open ? "Replie l’explication" : "Déplie l’explication")
            if outlook.deload {
                Text("Semaine de décharge").textRole(.secondary).fontWeight(.semibold).foregroundStyle(Palette.ink)
            }
            if open {
                Text(OutlookWords.text(outlook))
                    .textRole(.caption).foregroundStyle(Palette.muted)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}

/// What the week screen says of a week to come.
private enum OutlookWords {
    /// The folded line: what the week is, and for a forecast when its cycle starts.
    static func line(_ outlook: Notebook.WeekOutlook) -> String {
        switch outlook.certainty {
        case .draft: "Brouillon, écrit le dimanche d’avant"
        case .forecast: outlook.opensOn.map { "Prévision, début du cycle le \(PlanWords.day($0))" } ?? "Prévision du cycle suivant"
        case .proposed: "Proposition à valider"
        case .unknown(let value): value
        }
    }

    static func text(_ outlook: Notebook.WeekOutlook) -> String {
        switch outlook.certainty {
        case .draft:
            return "Brouillon du moteur : le programme s’écrit le dimanche d’avant, sur ce que tu auras couru."
        case .forecast:
            let opens = outlook.opensOn.map { "le \(PlanWords.day($0))" } ?? "plus tard"
            return "Cette semaine appartient au cycle suivant, \(cycle(outlook)). "
                + "Ce cycle s’ouvrira \(opens) ; il sera alors réécrit sur ce que tu auras couru. Version prévisionnelle v1."
        case .proposed:
            return "Proposition à valider : cette semaine appartient à la préparation proposée. "
                + "Elle ne s’écrira que si tu la prends."
        case .unknown(let value):
            return value
        }
    }

    /// `la préparation générale, maintenir`; `la préparation`.
    private static func cycle(_ outlook: Notebook.WeekOutlook) -> String {
        switch outlook.kind {
        case .preparation: "la préparation"
        case .general: "la préparation générale" + (outlook.level.map { ", \(level($0))" } ?? "")
        case .recovery: "la récupération"
        case .rebuild: "la reprise"
        case .unknown(let value): value
        }
    }

    private static func level(_ level: Notebook.WeekOutlook.Level) -> String {
        switch level {
        case .progress: "progresser"
        case .maintain: "maintenir"
        case .light: "détente"
        case .unknown(let value): value
        }
    }
}

/// A round button that steps to a neighbouring week.
private struct StepButton: View {
    let symbol: String
    let label: String
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Image(systemName: symbol).font(.footnote.weight(.bold))
                .frame(width: 36, height: 36)
                .background(Palette.panel, in: .circle)
                // The disc stays 36 pt; the finger gets the platform's 44.
                .frame(width: 44, height: 44)
                .contentShape(.circle)
        }
        .buttonStyle(.plain)
        .foregroundStyle(Palette.ink)
        .accessibilityLabel(label)
    }
}

/// A day of the week: its date in a narrow column, then what the day holds. A rest is read
/// on the paper; a training day groups its sessions on one quiet surface, one line each,
/// each its own control. Today alone gets the red disc, whatever the day holds.
private struct WeekDayRow: View {
    let date: String
    let items: [Notebook.SessionItem]
    let extra: [Notebook.UnplannedFact]
    /// What was done that day and waits to be told which session it was.
    let pending: [Notebook.PendingActivity]
    let today: String
    /// The week's program is written: an empty day is a rest.
    let programmed: Bool
    /// The week whose sessions this day can move, when it can.
    let week: String?
    /// The session of the week to do next, when this day holds it.
    let next: String?
    @State private var unfolded: Set<String> = []
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.push) private var push

    var body: some View {
        let day = WeekDayLines(date: date, items: items, extra: extra, pending: pending, today: today, programmed: programmed)
        Group {
            if typeSize.isAccessibilitySize {
                VStack(alignment: .leading, spacing: Space.xs) {
                    DayIndex(date: date, today: date == today, training: day.training, inline: true)
                    holdings(day)
                }
                .padding(.vertical, Space.xs)
            } else {
                HStack(alignment: .firstSession, spacing: Space.s) {
                    DayIndex(date: date, today: date == today, training: day.training)
                        .firstSession(true)
                    holdings(day)
                }
                // A rest is read on the paper and stays short; a training day gets air around its surface.
                .padding(.vertical, day.training ? 6 : 4)
            }
        }
        .contextMenu {
            if let week {
                Button("Déplacer des séances", systemImage: "arrow.left.arrow.right") { push(ReorganizeLink(week: week)) }
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityActions {
            if let week {
                Button("Déplacer des séances") { push(ReorganizeLink(week: week)) }
            }
        }
    }

    /// The day's sessions on their surface, or its rest on the paper; then what waits.
    private func holdings(_ day: WeekDayLines) -> some View {
        VStack(alignment: .leading, spacing: Space.xxs) {
            if day.training {
                VStack(alignment: .leading, spacing: 0) {
                    // Today's disc already points at the next session of the day.
                    if let next, date != today, day.lines.contains(where: { $0.id == next }) {
                        Text("Prochaine séance")
                            .textRole(.caption).fontWeight(.semibold)
                            .foregroundStyle(Palette.ink)
                            .padding(.leading, SessionMetrics.inset)
                            .padding(.top, Space.xs)
                    }
                    ForEach(Array(day.lines.enumerated()), id: \.element.id) { index, line in
                        if index > 0 { SessionDivider() }
                        SessionLine(line: line, next: line.id == next, first: index == 0, open: Binding(
                            get: { unfolded.contains(line.id) },
                            set: { open in
                                if open { unfolded.insert(line.id) } else { unfolded.remove(line.id) }
                            }
                        ))
                    }
                }
                .surface()
            } else if let line = day.lines.first {
                Text(line.title)
                    .textRole(line.style == .blank ? .caption : .secondary)
                    .foregroundStyle(Palette.muted)
                    .padding(.leading, SessionMetrics.inset)
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    .firstSession(true)
            }
            ForEach(day.notes, id: \.self) { note in
                Label(note, systemImage: "questionmark.circle")
                    .textRole(.caption).foregroundStyle(Palette.muted)
                    .padding(.leading, SessionMetrics.inset)
                    .padding(.bottom, Space.xxs)
            }
        }
    }
}

/// One session of a training day: its sport, its title, the measure attached to it, and a
/// slot for the chevron that is the same on every line. A run done opens its detail, a
/// strength report its entry, a planned session unfolds in place; each line is its own
/// control, the full width of the surface and at least 44 pt high.
private struct SessionLine: View {
    let line: WeekDayLines.Line
    /// The week's next session: its plan reads in ink.
    var next = false
    /// The day's first line: the date centres on its head.
    var first = false
    @Binding var open: Bool

    var body: some View {
        switch line.action {
        case .session(let link):
            opening(link)
        case .entry(let link):
            opening(link)
        case .unfold where !line.detail.isEmpty:
            Button {
                withAnimation(.easeOut(duration: 0.2)) { open.toggle() }
            } label: {
                label
            }
            .buttonStyle(.plain)
            .accessibilityHint(open ? "Replie le détail" : "Déplie le détail")
        default:
            label
        }
    }

    private func opening(_ link: some Hashable) -> some View {
        NavigationLink(value: link) { label }
            .buttonStyle(.plain)
            .accessibilityHint("Ouvre le détail")
    }

    /// The line is read once, whole: its words, then what it shows unfolded.
    private var label: some View {
        SessionLabel(family: line.family, name: line.title, nameMuted: line.style == .skipped, first: first) {
            if !line.value.isEmpty { SessionMeasure(text: line.value, state: measureState) }
        } remarks: {
            remarks
        } trailing: {
            SessionChevron(action: chevron)
        } below: {
            if open {
                VStack(alignment: .leading, spacing: 2) {
                    ForEach(line.detail, id: \.self) { text in
                        Text(text).textRole(.caption).foregroundStyle(Palette.muted)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
                .padding(.trailing, Space.l)
                .padding(.bottom, Space.xxs)
                .transition(.opacity)
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(line.spoken)
        .accessibilityValue(open ? line.detail.joined(separator: ", ") : "")
    }

    private var measureState: SessionMeasure.State {
        switch line.style {
        case .done: .actual
        case .skipped: .skipped
        default: next ? .next : .planned
        }
    }

    private var chevron: SessionChevron.Action {
        switch line.action {
        case .session, .entry: .opens
        case .unfold where !line.detail.isEmpty: .unfolds(open: open)
        default: .none
        }
    }

    /// What concerns the session, under its title: a crossing, a hold, a change.
    @ViewBuilder private var remarks: some View {
        if !line.crossings.isEmpty || line.alert != nil || !line.beside.isEmpty {
            VStack(alignment: .leading, spacing: 2) {
                if !line.crossings.isEmpty {
                    Label(line.crossings.joined(separator: ", "), systemImage: "arrow.up.right")
                        .font(TextRole.caption.font.weight(.semibold))
                        .foregroundStyle(Palette.over)
                }
                if let alert = line.alert { Text(alert).textRole(.caption).foregroundStyle(Palette.muted) }
                ForEach(line.beside, id: \.self) { text in
                    Text(text).textRole(.caption).foregroundStyle(Palette.muted)
                }
            }
        }
    }
}

/// What a day of the week says, line by line, from the week's view: each session, each
/// activity off the program, and what waits to be matched. A pending match never becomes a
/// missed run.
struct WeekDayLines {
    enum Style { case done, plan, rest, skipped, blank }

    /// What a line does. Its destination keeps its own type: the stack finds a screen by the
    /// type of the value it is given.
    enum Action {
        case session(SessionLink)
        case entry(EntryLink)
        case unfold
        case none
    }

    struct Line: Identifiable {
        let id: String
        var title: String
        /// The session's own wording, whole.
        var full: String
        var family: Family = .rest
        var value = ""
        var style = Style.plan
        var crossings: [String] = []
        var alert: String?
        /// Said under the title, folded or not.
        var beside: [String] = []
        /// Said once unfolded.
        var detail: [String] = []
        var action = Action.none

        var spoken: String {
            ([full, value] + crossings.map { "au-dessus, \($0)" } + [alert].compactMap { $0 } + beside)
                .filter { !$0.isEmpty }.joined(separator: ", ")
        }
    }

    private(set) var lines: [Line] = []
    /// Activities of the day waiting to be told which session they were.
    private(set) var notes: [String] = []

    /// The day holds a session or an activity: it sits on a surface.
    var training: Bool { lines.contains { $0.style != .rest && $0.style != .blank } }

    init(date: String, items: [Notebook.SessionItem], extra: [Notebook.UnplannedFact],
         pending: [Notebook.PendingActivity], today: String, programmed: Bool) {
        let live = items.filter { $0.kind != "rest" }
        let ordered = live.filter { !$0.isStrength } + live.filter(\.isStrength)
        let past = date < today
        for item in ordered {
            lines.append(Self.line(item, past: past, pending: !pending.isEmpty, extra: !extra.isEmpty))
        }
        for fact in extra {
            let name = SessionWords.name(kind: fact.kind)
            lines.append(Line(id: fact.observationId, title: "\(name), hors programme", full: "\(name), hors programme",
                              family: Family(kind: fact.kind),
                              value: fact.km.map(SessionWords.km) ?? fact.durationMin.map(SessionWords.minutes) ?? "",
                              style: .done, action: .session(SessionLink(id: fact.observationId, title: name))))
        }
        if lines.isEmpty {
            lines.append(programmed
                ? Line(id: "rest", title: "Repos", full: "Repos", style: .rest)
                : Line(id: "blank", title: "Pas de programme", full: "Pas de programme", style: .blank))
        }
        notes = pending.map { activity in
            "À rattacher, \(activity.name)"
                + (activity.km.map { ", \(SessionWords.km($0))" } ?? activity.durationMin.map { ", \(SessionWords.minutes($0))" } ?? "")
        }
    }

    private static func line(_ item: Notebook.SessionItem, past: Bool, pending: Bool, extra: Bool) -> Line {
        var line = Line(id: item.id, title: item.displayName, full: item.title, family: item.family)
        if item.isDone {
            line.style = .done
            if let fact = item.runFact {
                line.value = fact.km.map(SessionWords.km) ?? fact.durationMin.map(SessionWords.minutes) ?? "fait"
                line.crossings = crossing(fact, item.targets)
                line.action = .session(SessionLink(id: fact.observationId, title: item.title.shortTitle))
            } else {
                line.value = item.strengthFact?.durationMin.map(SessionWords.minutes) ?? "fait"
                if let entry = item.entryId {
                    line.action = .entry(EntryLink(id: entry, title: "Compte rendu du renfo"))
                }
            }
            line.beside = [item.change].compactMap { $0 }
            return line
        }
        if item.status == "cancelled" {
            line.value = "sauté"
            line.style = .skipped
        } else if pending && !item.isStrength {
            // An activity of the day may be this session: nothing is said until it is told.
            line.value = "à rattacher"
        } else if past {
            // Something else was done that day: the plan was not followed, but there is a trace.
            line.value = extra ? "pas fait" : "pas de trace"
        } else {
            line.value = SessionWords.plan(item.plannedValue)
            if item.status == "held" { line.alert = "en attente d’une réponse dans Messenger" }
        }
        // The coach's own wording first, whole, when the line says it otherwise.
        line.detail = (line.title == item.title ? [] : [item.title])
            + (past || item.status == "cancelled" ? [] : item.planned.filter { $0 != item.plannedValue })
            + [item.change, item.note].compactMap { $0 }
        line.action = .unfold
        return line
    }

    /// What overshot, as the gap to the limit, with its unit.
    static func crossing(_ fact: Notebook.Fact, _ targets: Notebook.Targets) -> [String] {
        let over = Set(fact.over)
        var tags: [String] = []
        if over.contains("hr_avg"), let heart = fact.hrAvg, let cap = targets.hrCapBpm {
            tags.append("FC +\(Numbers.text(heart - Double(cap), digits: 0))\u{00A0}bpm")
        }
        if over.contains("km"), let value = fact.km, let cap = targets.distanceCapKm { tags.append("+\(SessionWords.km(value - cap))") }
        if over.contains("duration_min"), let value = fact.durationMin, let cap = targets.durationCapMin {
            tags.append("+\(SessionWords.minutes(value - cap))")
        }
        return tags
    }
}

/// A week on one line: its name and dates, its figure, a chevron.
struct WeekLine: View {
    let title: String
    let detail: String
    let figure: String
    var progress: Double?

    var body: some View {
        HStack(spacing: Space.s) {
            ViewThatFits(in: .horizontal) {
                HStack(spacing: Space.s) {
                    words
                    Spacer(minLength: Space.xs)
                    measure(alignment: .trailing)
                }
                VStack(alignment: .leading, spacing: Space.xxs) {
                    words
                    measure(alignment: .leading)
                }
            }
            Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(Palette.faint)
        }
        .padding(.vertical, Space.s)
        .contentShape(.rect)
    }

    private var words: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(title).textRole(.secondary).fontWeight(.semibold)
            Text(detail).textRole(.caption).foregroundStyle(Palette.muted)
        }
    }

    private func measure(alignment: HorizontalAlignment) -> some View {
        VStack(alignment: alignment, spacing: Space.xxs) {
            if let progress {
                Capsule().fill(Palette.ghost).frame(width: 64, height: 5)
                    .overlay(alignment: .leading) {
                        Capsule().fill(Palette.data).frame(width: 64 * min(progress, 1), height: 5)
                    }
            }
            Text(figure).textRole(.caption).monospacedDigit().foregroundStyle(Palette.muted)
        }
    }
}

