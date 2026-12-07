import Charts
import RedlineKit
import SwiftUI

/// A week opened from another screen, by its ISO label.
struct WeekLink: Hashable {
    let label: String
}

/// A week: judged so far, and the rest prescribed. In Programme it shows the week chosen
/// with the arrows, under the scale; opened from another screen, a week on its own. A week
/// to come whose program is not written yet shows the engine's draft, and says how sure it
/// is.
struct WeekScreen: View {
    let session: NotebookSession
    var label: String = Day(.now).isoWeek
    /// A view Programme keeps loaded; a week opened on its own loads its own.
    var model: ScreenModel<Notebook.WeekView>?
    /// Programme's scale and shown week, when the week is Programme's.
    var scale: Binding<ProgrammeScale>?
    var shown: Binding<String>?

    var body: some View {
        NotebookScreen(title: scale != nil ? NotebookTab.programme.title : "Semaine \(Int(label.suffix(2)) ?? 0)",
                       session: session, model: model ?? ScreenModel(.week(label))) { week in
            VStack(alignment: .leading, spacing: Space.s) {
                if let scale { ScalePicker(scale: scale) }
                WeekHero(week: week, shown: shown)
            }
        } content: { week in
            WeekContent(week: week, session: session)
        }
    }
}

extension Notebook.WeekView {
    /// A week to come has nothing done: its figure is the target, not a zero.
    var upcoming: Bool { week > current }
    var open: Bool { week >= current }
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

/// The head: the week and its dates with the arrows to its neighbours, done in full against
/// planned in a lighter weight, a bar of what is run, then what remains. The figures sit on
/// one line while they fit, one under the other otherwise.
private struct WeekHero: View {
    let week: Notebook.WeekView
    let shown: Binding<String>?

    var body: some View {
        VStack(alignment: .leading, spacing: Space.m) {
            HStack(alignment: .center) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Semaine \(Int(week.week.suffix(2)) ?? 0)").textRole(.heading)
                    Text(weekSpan(monday: week.monday).capitalizedFirst).textRole(.body).foregroundStyle(Palette.muted)
                    if let outlook = week.outlook {
                        OutlookChip(outlook: outlook).padding(.top, Space.xxs)
                    }
                }
                Spacer(minLength: Space.s)
                if let shown, let monday = Day(week.monday) {
                    let next = monday.adding(7).isoWeek
                    HStack(spacing: 0) {
                        StepButton(symbol: "chevron.left", label: "Semaine précédente") { shown.wrappedValue = monday.adding(-7).isoWeek }
                        StepButton(symbol: "chevron.right", label: "Semaine suivante") { shown.wrappedValue = next }
                            // Past the horizon a week holds nothing: the steps stop there.
                            .disabled(week.upcoming && week.outlook == nil && week.sessions.isEmpty)
                    }
                }
            }
            VStack(alignment: .leading, spacing: Space.s) {
                ViewThatFits(in: .horizontal) {
                    HStack(alignment: .lastTextBaseline, spacing: 10) { figures }
                    VStack(alignment: .leading, spacing: 0) { figures }
                }
                if let target = week.totals.kmTarget, target > 0, !week.upcoming {
                    ProgressView(value: min(week.totals.kmDone, target), total: target)
                        .tint(Palette.data)
                        .accessibilityHidden(true)
                }
                Text(summary).textRole(.secondary).foregroundStyle(Palette.muted)
            }
        }
        .padding(.top, Space.xs)
    }

    @ViewBuilder private var figures: some View {
        let totals = week.totals
        if week.upcoming {
            HeroFigure(value: totals.kmTarget.map { Numbers.text($0) } ?? "—", unit: "km prévus", state: .planned)
        } else {
            HeroFigure(value: Numbers.text(totals.kmDone), unit: totals.kmTarget == nil ? "km" : nil, state: .done)
            if let target = totals.kmTarget {
                HeroFigure(value: Numbers.text(target), lead: "sur", unit: "km", state: .planned)
            }
        }
    }

    private var summary: AttributedString {
        let totals = week.totals
        var head: AttributedString
        if week.upcoming {
            head = AttributedString("\(totals.runsPlanned) sortie\(totals.runsPlanned > 1 ? "s" : "")")
            head.font = .subheadline.bold()
            if totals.strengthPlanned > 0 {
                head += AttributedString(", \(totals.strengthPlanned) renfo\(totals.strengthPlanned > 1 ? "s" : "")")
            }
            return head
        }
        head = AttributedString("\(totals.runsDone) sortie\(totals.runsDone > 1 ? "s" : "")"
                                + (totals.runsPlanned > 0 ? " sur \(totals.runsPlanned)" : ""))
        head.font = .subheadline.bold()
        var rest: [String] = []
        if week.open, let target = totals.kmTarget, target > totals.kmDone {
            rest.append("reste ~\(Numbers.text(target - totals.kmDone, digits: 0)) km")
        } else if totals.dplus > 0 {
            rest.append("\(Numbers.text(totals.dplus, digits: 0)) m D+")
        }
        for peak in totals.painPeaks {
            guard let value = peak.peak else { continue }
            rest.append("douleur au pic " + (totals.painPeaks.count > 1 ? "\(peak.label.lowercased()) " : "") + Numbers.text(value))
        }
        if !rest.isEmpty { head += AttributedString(", " + rest.joined(separator: ", ")) }
        return head
    }
}

/// The seven days. A long press on a day of a week still open moves its sessions.
private struct WeekContent: View {
    let week: Notebook.WeekView
    let session: NotebookSession
    @State private var reorganizing: ReorganizeLink?

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            if let outlook = week.outlook {
                OutlookPanel(outlook: outlook).padding(.bottom, Space.m)
            } else if !week.plan.message.isEmpty {
                Label(week.plan.message, systemImage: "hourglass")
                    .textRole(.secondary)
                    .padding(Space.m)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(Palette.panel, in: .rect(cornerRadius: Radius.surface))
                    .padding(.bottom, Space.m)
            }
            if week.sessions.isEmpty && week.plan.status == "invalid" {
                Text("Aucun programme enregistré pour cette semaine.")
                    .textRole(.secondary).foregroundStyle(Palette.muted).padding(.bottom, Space.s)
            }
            if let monday = Day(week.monday) {
                ForEach(0..<7, id: \.self) { offset in
                    let date = monday.adding(offset).text
                    WeekDayRow(date: date, items: week.sessions.filter { $0.date == date },
                               extra: week.extra.filter { $0.date == date },
                               pending: week.pending.filter { $0.date == date }, today: Day(.now).text)
                        .contextMenu {
                            if movable {
                                Button("Déplacer des séances", systemImage: "arrow.left.arrow.right") {
                                    reorganizing = ReorganizeLink(week: week.week)
                                }
                            }
                        }
                }
            }
        }
        .padding(.bottom, Space.l)
        .navigationDestination(item: $reorganizing) { link in
            ReorganizeScreen(session: session, week: link.week)
        }
    }

    /// The week is open and something is left to do in it.
    private var movable: Bool {
        let today = Day(.now).text
        return week.open && week.plan.status == "valid"
            && week.sessions.contains { !["done", "cancelled"].contains($0.status) && $0.kind != "rest" && $0.date >= today }
    }
}

/// How sure a week to come is, in a word.
private struct OutlookChip: View {
    let outlook: Notebook.WeekOutlook

    var body: some View {
        Text(OutlookWords.chip(outlook))
            .font(.caption2.weight(.semibold)).textCase(.uppercase)
            .padding(.horizontal, Space.xs).padding(.vertical, 3)
            .overlay(Capsule().strokeBorder(Palette.muted, style: StrokeStyle(lineWidth: 1, dash: [3, 2])))
            .foregroundStyle(Palette.muted)
    }
}

/// Why the week shows a draft, and when its program is written.
private struct OutlookPanel: View {
    let outlook: Notebook.WeekOutlook

    var body: some View {
        Label(OutlookWords.text(outlook), systemImage: "pencil.and.outline")
            .textRole(.secondary)
            .padding(Space.m)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Palette.panel, in: .rect(cornerRadius: Radius.surface))
    }
}

/// What the week screen says of a week to come.
private enum OutlookWords {
    static func chip(_ outlook: Notebook.WeekOutlook) -> String {
        switch outlook.certainty {
        case .draft: "Brouillon"
        case .forecast: "Prévisionnel v1"
        case .proposed: "À valider"
        case .unknown(let value): value
        }
    }

    static func text(_ outlook: Notebook.WeekOutlook) -> String {
        let deload = outlook.deload ? " Semaine de décharge." : ""
        switch outlook.certainty {
        case .draft:
            return "Brouillon du moteur : le programme s’écrit le dimanche d’avant, sur ce que tu auras couru."
                + deload
        case .forecast:
            let opens = outlook.opensOn.map { "le \(PlanWords.day($0))" } ?? "plus tard"
            return "Prévision : cette semaine appartient au cycle suivant, \(cycle(outlook)). "
                + "Ce cycle s’ouvrira \(opens) ; il sera alors réécrit sur ce que tu auras couru." + deload
        case .proposed:
            return "Proposition à valider : cette semaine appartient à la préparation proposée. "
                + "Elle ne s’écrira que si tu la prends." + deload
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

/// A hero figure on the track, with the words around it.
private struct HeroFigure: View {
    let value: String
    var lead: String?
    var unit: String?
    let state: FigureState

    var body: some View {
        HStack(alignment: .lastTextBaseline, spacing: 10) {
            if let lead { Text(lead).textRole(.secondary).opacity(0.82) }
            Text(value).figure(.hero, state).opacity(state == .planned ? 0.72 : 1)
            if let unit { Text(unit).textRole(.secondary).opacity(0.82) }
        }
    }
}

/// A day of the week on one line: its session and one figure, the fact in ink, the plan
/// in grey, an overshoot as red labels. What else happened that day sits under it; the
/// rest unfolds on touch.
private struct WeekDayRow: View {
    let date: String
    let items: [Notebook.SessionItem]
    let extra: [Notebook.UnplannedFact]
    /// What was done that day and waits to be told which session it was.
    let pending: [Notebook.PendingActivity]
    let today: String
    @State private var open = false
    @Environment(\.dynamicTypeSize) private var typeSize
    /// Under the line, what is said lines up with the session's title, past the day's column.
    @ScaledMetric(relativeTo: .title3) private var indent: CGFloat = 52

    var body: some View {
        let row = describe()
        let inset = typeSize.isAccessibilitySize ? 0 : indent
        VStack(alignment: .leading, spacing: Space.xs) {
            // A done run opens its detail; a row with nothing to unfold is no button (a
            // disabled one would grey it).
            if let link = row.link {
                NavigationLink(value: link) { line(row) }.buttonStyle(.plain)
            } else if row.detail.isEmpty {
                line(row)
            } else {
                Button { withAnimation(.snappy) { open.toggle() } } label: { line(row) }
                    .buttonStyle(.plain)
                    .accessibilityHint(open ? "Replier" : "Déplier")
            }
            ForEach(row.beside + (open ? row.detail : []), id: \.self) { line in
                Text(line).textRole(.caption).foregroundStyle(Palette.muted).padding(.leading, inset)
            }
            // What was done off the program always shows, folded or not, and opens its detail.
            ForEach(row.off, id: \.observationId) { fact in
                NavigationLink(value: SessionLink(id: fact.observationId, title: Notebook.kindName(fact.kind))) {
                    HStack(spacing: 4) {
                        Text(Self.unplannedLine(fact))
                        Image(systemName: "chevron.right").font(.caption2.weight(.semibold))
                    }
                    .font(TextRole.caption.font.weight(.semibold))
                    .foregroundStyle(Palette.ink)
                }
                .buttonStyle(.plain)
                .padding(.leading, inset)
            }
            ForEach(pending, id: \.activityId) { activity in
                Label(Self.pendingLine(activity), systemImage: "questionmark.circle")
                    .textRole(.caption).foregroundStyle(Palette.muted).padding(.leading, inset)
            }
            ForEach(reports, id: \.id) { report in
                NavigationLink(value: report) {
                    HStack(spacing: 4) {
                        Text("Compte rendu du renfo")
                        Image(systemName: "chevron.right").font(.caption2.weight(.semibold))
                    }
                    .font(TextRole.caption.font.weight(.semibold))
                    .foregroundStyle(Palette.ink)
                }
                .buttonStyle(.plain)
                .padding(.leading, inset)
            }
        }
        .padding(.vertical, Space.s)
    }

    /// The strength sessions of the day with a report card.
    private var reports: [EntryLink] {
        items.filter { $0.isStrength && $0.isDone }.compactMap { item in
            item.entryId.map { EntryLink(id: $0, title: "Compte rendu du renfo") }
        }
    }

    /// The day, the session and its figure on one line; at the accessibility sizes the day
    /// goes above, on a line of its own, and the figure under the title.
    @ViewBuilder private func line(_ row: Row) -> some View {
        Group {
            if typeSize.isAccessibilitySize {
                VStack(alignment: .leading, spacing: Space.xxs) {
                    DayNumber(date: date, today: date == today, inline: true)
                    HStack(alignment: .firstTextBaseline, spacing: Space.xs) {
                        VStack(alignment: .leading, spacing: Space.xxs) {
                            heading(row)
                            value(row)
                        }
                        Spacer(minLength: 0)
                        chevron(row)
                    }
                }
            } else {
                HStack(alignment: .center, spacing: Space.s) {
                    DayNumber(date: date, today: date == today)
                    FamilyBadges(families: row.families, small: true)
                    heading(row)
                    Spacer(minLength: Space.xs)
                    value(row)
                    chevron(row)
                }
            }
        }
        .contentShape(.rect)
    }

    private func heading(_ row: Row) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(row.title).textRole(.secondary).fontWeight(.semibold)
                .foregroundStyle(row.style == .rest ? Palette.muted : Palette.ink)
            if !row.tags.isEmpty {
                // A limit crossed: the gap to it, in the colour of a crossing, after a symbol
                // that says so.
                Label(row.tags.joined(separator: ", "), systemImage: "arrow.up.right")
                    .font(TextRole.caption.font.weight(.semibold))
                    .foregroundStyle(Palette.over)
            }
            if let alert = row.alert { Text(alert).textRole(.caption).foregroundStyle(Palette.muted) }
        }
    }

    @ViewBuilder private func value(_ row: Row) -> some View {
        if row.style == .done {
            Text(row.value).figure(.inline, .done).foregroundStyle(Palette.ink)
        } else {
            Text(row.value).textRole(.secondary).foregroundStyle(Palette.muted)
                .strikethrough(row.style == .skipped)
        }
    }

    /// A row that opens a screen points right; a row that unfolds in place points down,
    /// and up once open.
    @ViewBuilder private func chevron(_ row: Row) -> some View {
        if row.link != nil {
            Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(Palette.faint)
        } else if !row.detail.isEmpty {
            Image(systemName: "chevron.down").font(.caption.weight(.semibold)).foregroundStyle(Palette.faint)
                .rotationEffect(.degrees(open ? 180 : 0))
        }
    }

    private enum Style { case done, plan, rest, skipped }

    private typealias Row = (title: String, value: String, style: Style, families: [Family], tags: [String],
                             alert: String?, beside: [String], detail: [String], link: SessionLink?,
                             off: [Notebook.UnplannedFact])

    private func describe() -> Row {
        let live = items.filter { $0.kind != "rest" }
        let runs = live.filter { !$0.isStrength }, strengths = live.filter(\.isStrength)
        let past = date < today
        var beside: [String] = [], detail: [String] = []
        guard let main = runs.first ?? strengths.first else {
            guard let first = extra.first else {
                return ("Repos", "", .rest, [.rest], [], nil, [], [], nil, [])
            }
            let value = first.km.map { "\(Numbers.text($0)) km" } ?? first.durationMin.map { "\($0) min" } ?? ""
            return ("\(Notebook.kindName(first.kind)), hors programme", value, .done, [Family(kind: first.kind)], [], nil,
                    [], [], SessionLink(id: first.observationId, title: Notebook.kindName(first.kind)),
                    Array(extra.dropFirst()))
        }
        let title = ([main.title.split(separator: ",").first.map(String.init) ?? main.title]
                     + (!main.isStrength && !strengths.isEmpty ? ["renfo"] : [])).joined(separator: " + ")
        let families = [main.family] + (!main.isStrength && !strengths.isEmpty ? [Family.strength] : [])
        var value = "", style = Style.plan, tags: [String] = [], alert: String?
        var observed = false
        var link: SessionLink?
        if main.isDone {
            style = .done
            if let fact = main.runFact {
                value = fact.km.map { "\(Numbers.text($0)) km" } ?? fact.durationMin.map { "\($0) min" } ?? "fait"
                tags = Self.crossing(fact, main.targets)
                observed = true
                link = SessionLink(id: fact.observationId, title: main.title.shortTitle)
            } else {
                value = main.strengthFact?.durationMin.map { "\($0) min" } ?? "fait"
            }
        } else if main.status == "cancelled" {
            value = "sauté"
            style = .skipped
            if let note = main.note { detail.append(note) }
        } else if !pending.isEmpty {
            // An activity of the day may be this session: nothing is said until it is told.
            value = "à rattacher"
        } else if past {
            // Something else was done that day: the plan was not followed, but there is a trace.
            value = extra.isEmpty ? "pas de trace" : "pas fait"
        } else {
            value = main.plannedValue
            if main.status == "held" { alert = "en attente d’une réponse dans Messenger" }
        }
        if let change = main.change { observed ? beside.append(change) : detail.append(change) }
        for strength in strengths where strength.isDone && strength.id != main.id {
            let line = "Renfo, " + (strength.strengthFact?.durationMin.map { "\($0) min" } ?? "fait")
            observed ? beside.append(line) : detail.append(line)
        }
        if style == .plan, !past, let note = main.note { detail.append(note) }
        return (title, value, style, families, tags, alert, beside, detail, link, extra)
    }

    private static func pendingLine(_ activity: Notebook.PendingActivity) -> String {
        "À rattacher, \(activity.name)"
            + (activity.km.map { ", \(Numbers.text($0)) km" } ?? activity.durationMin.map { ", \($0) min" } ?? "")
    }

    private static func unplannedLine(_ fact: Notebook.UnplannedFact) -> String {
        "Hors programme, \(Notebook.kindName(fact.kind))"
            + (fact.km.map { ", \(Numbers.text($0)) km" } ?? fact.durationMin.map { ", \($0) min" } ?? "")
    }

    /// What overshot, as the gap to the limit: labels, not a sentence.
    private static func crossing(_ fact: Notebook.Fact, _ targets: Notebook.Targets) -> [String] {
        let over = Set(fact.over)
        var tags: [String] = []
        if over.contains("hr_avg"), let heart = fact.hrAvg, let cap = targets.hrCapBpm {
            tags.append("FC +\(Numbers.text(heart - Double(cap), digits: 0))")
        }
        if over.contains("km"), let km = fact.km, let cap = targets.distanceCapKm { tags.append("+\(Numbers.text(km - cap)) km") }
        if over.contains("duration_min"), let minutes = fact.durationMin, let cap = targets.durationCapMin {
            tags.append("+\(minutes - cap) min")
        }
        return tags
    }
}

/// A day's number and its weekday: a column whose width follows the text size, or one
/// line (« lun. 5 ») where the day heads its row.
struct DayNumber: View {
    let date: String
    var today = false
    var inline = false
    @ScaledMetric(relativeTo: .title3) private var width: CGFloat = 36

    var body: some View {
        let day = Day(date)
        let number = Text(day.map { "\($0.day)" } ?? "").figure(.medium).foregroundStyle(today ? Palette.accent : Palette.ink)
        let weekday = Text(day?.date.formatted(Date.FormatStyle(timeZone: .gmt).locale(Locale(identifier: "fr_FR"))
            .weekday(.abbreviated)) ?? "")
            .font(.caption2).foregroundStyle(today ? Palette.accent : Palette.muted)
        if inline {
            HStack(alignment: .firstTextBaseline, spacing: Space.xxs) { weekday; number }
                .accessibilityElement(children: .combine)
        } else {
            VStack(spacing: 0) { number; weekday.lineLimit(1).minimumScaleFactor(0.8) }
                .frame(width: width)
                .accessibilityElement(children: .combine)
        }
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

