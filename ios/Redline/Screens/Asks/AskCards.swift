import RedlineKit
import SwiftUI

/// The debrief of a run, asked one value at a time: on Today and in the session detail.
protocol DebriefAsk {
    var id: String { get }
    var fields: [String] { get }
    var labels: [String: String] { get }
    var total: Int { get }
    var durationMin: Int? { get }
    var painValues: [Double] { get }
    /// A pain above it alerts the coach as soon as it is sent.
    var painCap: Double { get }
}

extension Notebook.CellsAsk: DebriefAsk {}
extension Notebook.DetailAsk: DebriefAsk {}

/// How a debrief field is asked: on a scale, by a few options, or by several of them.
struct AskSpec {
    enum Answers {
        case scale([Double], unit: String)
        case options([(JSONValue, String)])
        case several([(String, String)])
    }

    let label: String
    /// The field named in « Puis … ».
    let name: String
    var hint: String?
    let answers: Answers

    /// The field's spec; a zone's pain is named by its label and offered on the instance's
    /// scale, the onset of gut trouble in quarter hours up to the session's duration.
    init(field: String, ask: some DebriefAsk) {
        if field.hasPrefix("pain:") {
            let zone = ask.labels[field] ?? String(field.dropFirst(5))
            self.init(label: "\(zone) : douleur au pic", name: "la douleur (\(zone))", answers: .scale(ask.painValues, unit: ""))
            return
        }
        let tenth = (0...10).map(Double.init)
        switch field {
        case "rpe":
            self.init(label: "RPE, séance entière", name: "le RPE", answers: .scale((1...10).map(Double.init), unit: ""))
        case "reserve":
            self.init(label: "À la fin, il t’en restait une ?", name: "la réserve", hint: "une répétition entière, au même effort",
                      answers: .options([(.number(1), "Oui, une entière"), (.number(0), "Non, j’étais au bout")]))
        case "enjoyment":
            self.init(label: "Plaisir", name: "le plaisir", answers: .scale(tenth, unit: ""))
        case "carbs_g_h":
            self.init(label: "Glucides pris, par heure", name: "les glucides",
                      answers: .scale([0, 20, 30, 40, 50, 60, 70, 80, 90], unit: " g"))
        case "fuel_formats":
            self.init(label: "Sous quelle forme ?", name: "la forme",
                      answers: .several([("drink", "Boisson"), ("gel", "Gel"), ("chew", "Pâte ou gomme"), ("solid", "Solide")]))
        case "fuel_mix":
            self.init(label: "Les sucres", name: "les sucres", answers: .options([
                (.string("glucose"), "Glucose seul"), (.string("glucose_fructose"), "Glucose + fructose"),
                (.string("unknown"), "Je ne sais pas")]))
        case "gut_symptoms":
            self.init(label: "Troubles digestifs, au pic", name: "les troubles", answers: .scale(tenth, unit: ""))
        case "gut_symptom_kinds":
            self.init(label: "Lesquels ?", name: "lesquels", answers: .several([
                ("nausea", "Nausée"), ("reflux", "Reflux"), ("cramps", "Crampes"), ("bloating", "Ballonnement"),
                ("urgency", "Besoin pressant")]))
        case "gut_onset_min":
            let quarters = max(1, Int((Double(ask.durationMin ?? 60) / 15).rounded(.up)))
            self.init(label: "Apparus vers", name: "le moment", answers: .options((1...quarters).map { index in
                (.number(Double(index * 15)), Self.elapsed(index * 15))
            }))
        default:
            self.init(label: field, name: field, answers: .scale(tenth, unit: ""))
        }
    }

    private init(label: String, name: String, hint: String? = nil, answers: Answers) {
        self.label = label
        self.name = name
        self.hint = hint
        self.answers = answers
    }

    /// « 45 min », « 1 h 15 ».
    static func elapsed(_ minutes: Int) -> String {
        minutes < 60 ? "\(minutes) min" : "\(minutes / 60) h" + (minutes % 60 > 0 ? " \(minutes % 60)" : "")
    }
}

extension EnvironmentValues {
    /// The question sits in a surface of its own, the day's card: it draws no box.
    @Entry var askInCard = false
}

/// Sends answers for one card, keeps its buttons still while one is on its way, and says
/// why the server refused one. An answer that alerts the coach waits for a second gesture:
/// the ledger keeps a known answer as it is, so a slip on a scale could not be taken back.
@Observable
final class AnswerSender {
    /// An answer held until it is confirmed: what it sends and what the card says of it.
    struct Held {
        let key: String
        let value: JSONValue
        let tag: String
        let prompt: String
    }

    private(set) var busy = false
    private(set) var picked: String?
    private(set) var failure: String?
    private(set) var held: Held?
    /// The answers chosen for a field that takes several, by the field's key, until sent.
    var several: [String: Set<String>] = [:]
    /// The keys the server took: inert until the screen reads what follows them, so that a
    /// failed refresh never invites a second send.
    private(set) var accepted: [String: String] = [:]

    /// Whether the answers of `key` are closed: one is on its way, or one was taken and the
    /// screen has not read its consequence yet.
    func closed(_ key: String, awaitingRefresh: Bool) -> Bool {
        busy || (awaitingRefresh && accepted[key] != nil)
    }

    /// The answer of `key` shown as chosen: the one on its way or held, else the one taken
    /// while the screen has not read what follows it.
    func shown(_ key: String, awaitingRefresh: Bool) -> String? {
        if let picked { return picked }
        if let held, held.key == key { return held.tag }
        return awaitingRefresh ? accepted[key] : nil
    }

    func hold(_ held: Held) {
        self.held = held
        failure = nil
    }

    func release() { held = nil }

    func sendHeld(session: NotebookSession?, then answered: AnswerAction) async {
        guard let held else { return }
        await send(held.key, value: held.value, tag: held.tag, session: session, then: answered)
        if failure == nil { self.held = nil }
    }

    func send(_ ask: String, value: JSONValue, tag: String, session: NotebookSession?,
              then answered: AnswerAction) async {
        guard !busy, case .signedIn(let client)? = session?.state else { return }
        busy = true
        picked = tag
        failure = nil
        defer { busy = false; picked = nil }
        do {
            let alert = try await client.answer(ask, value: value)
            accepted[ask] = tag
            several[ask] = nil
            await answered(alert: alert)
        } catch {
            failure = NotebookSession.words(for: error)
        }
    }
}

/// A question's box: a panel, its rows, then a note.
struct AskPanel<Content: View>: View {
    @ViewBuilder var content: Content
    @Environment(\.askInCard) private var inCard

    var body: some View {
        let rows = VStack(alignment: .leading, spacing: Space.s) { content }
            .frame(maxWidth: .infinity, alignment: .leading)
        if inCard {
            rows
        } else {
            rows
                .padding(Space.m)
                .background(Palette.panel, in: .rect(cornerRadius: Radius.surface))
        }
    }
}

/// Why the server refused an answer, under the card's answers.
private struct AnswerFailure: View {
    let text: String

    var body: some View {
        Label(text, systemImage: "exclamationmark.circle")
            .textRole(.caption)
            .foregroundStyle(Palette.accent)
    }
}

/// The second gesture an alerting answer waits for: what it will do, then send it or
/// choose again.
private struct HeldAnswer: View {
    let held: AnswerSender.Held
    let sender: AnswerSender
    @Environment(\.notebook) private var session
    @Environment(\.answered) private var answered

    var body: some View {
        VStack(alignment: .leading, spacing: Space.xs) {
            Label(held.prompt, systemImage: "bell")
                .textRole(.caption)
                .foregroundStyle(Palette.ink)
            HStack(spacing: Space.xs) {
                Button { sender.release() } label: { Text("Changer").frame(maxWidth: .infinity) }
                    .buttonStyle(.bordered)
                    .tint(Palette.ink)
                Button {
                    Task { await sender.sendHeld(session: session, then: answered) }
                } label: { Text("Envoyer").fontWeight(.semibold).foregroundStyle(Palette.bg).frame(maxWidth: .infinity) }
                    .buttonStyle(.borderedProminent)
                    .tint(Palette.ink)
            }
            .controlSize(.large)
        }
        .transition(.opacity)
    }
}

/// One answer button: a cell on the recessed panel, in ink once chosen. A choice among
/// several also carries a check, so the selection never rests on colour alone. Its words
/// wrap rather than shrink, so every answer of a card reads at the same size; the cell
/// keeps its place and its words while its answer is on its way.
private struct AnswerButton: View {
    let text: String
    var picked = false
    var on = false
    let action: () -> Void

    var body: some View {
        let chosen = picked || on
        Button(action: action) {
            HStack(spacing: Space.xxs) {
                if on { Image(systemName: "checkmark").font(.caption.weight(.bold)).accessibilityHidden(true) }
                Text(text)
                    .textRole(.secondary)
                    .fontWeight(.semibold)
                    .monospacedDigit()
                    .multilineTextAlignment(.center)
            }
            .padding(.horizontal, Space.xxs)
            .padding(.vertical, Space.xs)
            .frame(maxWidth: .infinity, minHeight: 44)
            .foregroundStyle(chosen ? Palette.bg : Palette.ink)
            .background(chosen ? Palette.ink : Palette.panel, in: .rect(cornerRadius: Radius.surface))
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(chosen ? .isSelected : [])
    }
}

/// Answers laid out at a glance, with no hidden scrolling, in balanced rows: as many columns
/// as the width holds at `minimum` each, at most `columns`, then the rows evened out (seven
/// answers on six columns read 4 + 3). Every cell of the grid has the same width and the
/// reading order runs row by row.
private struct AnswerGrid: View {
    let answers: [(tag: String, text: String)]
    var columns: Int?
    /// The answers are words, not figures.
    var words = false
    var picked: String?
    var on: Set<String> = []
    let choose: (String) -> Void
    @ScaledMetric(relativeTo: .subheadline) private var figureWidth: CGFloat = 44
    @ScaledMetric(relativeTo: .subheadline) private var wordWidth: CGFloat = 120

    var body: some View {
        BalancedGrid(minimum: words ? wordWidth : figureWidth, columns: columns ?? answers.count, spacing: Space.xs) {
            ForEach(answers, id: \.tag) { answer in
                AnswerButton(text: answer.text, picked: picked == answer.tag, on: on.contains(answer.tag)) { choose(answer.tag) }
            }
        }
    }
}

/// Cells of one width in balanced rows, sized by the width offered.
private struct BalancedGrid: Layout {
    let minimum: CGFloat
    let columns: Int
    let spacing: CGFloat

    private func shape(width: CGFloat, count: Int) -> (columns: Int, cell: CGFloat) {
        guard count > 0 else { return (1, width) }
        let fit = max(1, Int((width + spacing) / (minimum + spacing)))
        let most = max(1, min(columns, fit, count))
        let rows = (count + most - 1) / most
        let even = (count + rows - 1) / rows
        return (even, max(0, (width - spacing * CGFloat(even - 1)) / CGFloat(even)))
    }

    private func rows(_ subviews: Subviews, width: CGFloat) -> (cell: CGFloat, heights: [CGFloat], columns: Int) {
        let (columns, cell) = shape(width: width, count: subviews.count)
        var heights: [CGFloat] = []
        for start in stride(from: 0, to: subviews.count, by: columns) {
            let row = subviews[start..<min(start + columns, subviews.count)]
            heights.append(row.map { $0.sizeThatFits(ProposedViewSize(width: cell, height: nil)).height }.max() ?? 0)
        }
        return (cell, heights, columns)
    }

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let width = proposal.width ?? (minimum + spacing) * CGFloat(min(columns, subviews.count)) - spacing
        let heights = rows(subviews, width: width).heights
        return CGSize(width: width, height: heights.reduce(0, +) + spacing * CGFloat(max(heights.count - 1, 0)))
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        let (cell, heights, columns) = rows(subviews, width: bounds.width)
        var y = bounds.minY
        for (row, height) in heights.enumerated() {
            for column in 0..<columns {
                let index = row * columns + column
                guard index < subviews.count else { break }
                subviews[index].place(at: CGPoint(x: bounds.minX + CGFloat(column) * (cell + spacing), y: y),
                                      proposal: ProposedViewSize(width: cell, height: height))
            }
            y += height + spacing
        }
    }
}

/// A run's debrief, one value per gesture: the field asked now, its rank, its answers,
/// then what comes after. Each answer reloads the screen, which moves on to the next.
struct DebriefCard<Ask: DebriefAsk>: View {
    let ask: Ask
    /// The planned limits of this very session, never another's.
    var targets: Notebook.Targets?
    /// The sender kept by the screen, so that a draft outlives a folded row.
    var kept: AnswerSender?
    @Environment(\.notebook) private var session
    @Environment(\.answered) private var answered
    @Environment(\.answerAwaitingRefresh) private var awaitingRefresh
    @State private var own = AnswerSender()
    @AccessibilityFocusState private var questionFocused: Bool

    private var sender: AnswerSender { kept ?? own }

    var body: some View {
        if let field = ask.fields.first {
            let spec = AskSpec(field: field, ask: ask)
            let key = "\(ask.id):\(field)"
            let several = sender.several[key] ?? []
            AskPanel {
                let rank = Text("\(ask.total - ask.fields.count + 1) sur \(ask.total)").textRole(.caption).foregroundStyle(Palette.muted)
                ViewThatFits(in: .horizontal) {
                    HStack(alignment: .firstTextBaseline) {
                        question(field, spec)
                        Spacer(minLength: Space.xs)
                        rank
                    }
                    VStack(alignment: .leading, spacing: Space.xxs) {
                        rank
                        question(field, spec)
                    }
                }
                answers(field, spec, key: key, several: several)
                if let held = sender.held, held.key == key { HeldAnswer(held: held, sender: sender) }
                if let failure = sender.failure { AnswerFailure(text: failure) }
                if let note = note(field, spec) {
                    Text(note).textRole(.caption).foregroundStyle(Palette.muted)
                }
            }
            .disabled(sender.closed(key, awaitingRefresh: awaitingRefresh))
            .sensoryFeedback(.success, trigger: ask.fields.count)
            .animation(.snappy, value: sender.held?.tag)
            .onChange(of: field) {
                sender.release()
                // The next question takes the reader's focus once, after an answer was taken.
                questionFocused = true
            }
        }
    }

    private func question(_ field: String, _ spec: AskSpec) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(spec.label).textRole(.secondary).fontWeight(.semibold)
            if let aside = aside(field, spec) { Text(aside).textRole(.caption).foregroundStyle(Palette.muted) }
        }
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(.isHeader)
        .accessibilityFocused($questionFocused)
    }

    @ViewBuilder private func answers(_ field: String, _ spec: AskSpec, key: String, several: Set<String>) -> some View {
        switch spec.answers {
        case .scale(let values, let unit):
            AnswerGrid(answers: values.map { (Numbers.text($0), Numbers.text($0) + unit) },
                       picked: sender.shown(key, awaitingRefresh: awaitingRefresh)) { tag in
                guard let value = values.first(where: { Numbers.text($0) == tag }) else { return }
                if field.hasPrefix("pain:"), value > ask.painCap {
                    sender.hold(.init(key: key, value: .number(value), tag: tag,
                                      prompt: "Douleur \(tag), au-dessus de ton plafond de \(Numbers.text(ask.painCap)) : le coach est prévenu dès l’envoi."))
                } else {
                    sender.release()
                    send(key, .number(value), tag: tag)
                }
            }
        case .options(let options):
            AnswerGrid(answers: options.map { (Self.tag($0.0), $0.1) }, columns: options.count == 3 ? 1 : 2,
                       words: true, picked: sender.shown(key, awaitingRefresh: awaitingRefresh)) { tag in
                if let option = options.first(where: { Self.tag($0.0) == tag }) { send(key, option.0, tag: tag) }
            }
        case .several(let options):
            AnswerGrid(answers: options.map { ($0.0, $0.1) }, columns: 2, words: true, on: several) { tag in
                sender.several[key, default: []].formSymmetricDifference([tag])
            }
            Button {
                send(key, .array(options.map(\.0).filter(several.contains).map(JSONValue.string)), tag: "confirm")
            } label: {
                Text("Valider").fontWeight(.semibold).foregroundStyle(Palette.bg).frame(maxWidth: .infinity)
            }
            .buttonStyle(.borderedProminent)
            .tint(Palette.ink)
            .controlSize(.large)
            .disabled(several.isEmpty)
        }
    }

    private func send(_ key: String, _ value: JSONValue, tag: String) {
        Task { await sender.send(key, value: value, tag: tag, session: session, then: answered) }
    }

    private static func tag(_ value: JSONValue) -> String {
        switch value {
        case .number(let number): Numbers.text(number)
        case .string(let text): text
        default: "\(value)"
        }
    }

    /// What was aimed at, beside the question it bears on.
    private func aside(_ field: String, _ spec: AskSpec) -> String? {
        if field == "carbs_g_h", let target = targets?.carbsTargetGH { return "visé \(target) g/h" }
        return spec.hint
    }

    private func note(_ field: String, _ spec: AskSpec) -> String? {
        let next = ask.fields.dropFirst().map { AskSpec(field: $0, ask: ask).name }
        var notes: [String] = []
        if let last = next.last {
            let listed = next.count > 1 ? next.dropLast().joined(separator: ", ") + " et " + last : last
            notes.append("Puis \(listed)" + (next.count > 1 ? ", un geste chacun." : "."))
        }
        if field.hasPrefix("pain:"), let top = ask.painValues.last {
            notes.append("Plus de \(Numbers.text(top)) ? Dis-le au coach dans Messenger.")
        }
        return notes.isEmpty ? nil : notes.joined(separator: " ")
    }
}

/// The morning: one trace per watched zone, then sleep and the load of life, a gesture
/// per line.
struct MorningCard: View {
    let wakes: [Notebook.WakeAsk]
    let daily: Notebook.DailyAsk?
    /// The sender kept by the screen, so that a held answer outlives a folded row.
    var kept: AnswerSender?
    @Environment(\.notebook) private var session
    @Environment(\.answered) private var answered
    @Environment(\.answerAwaitingRefresh) private var awaitingRefresh
    @State private var own = AnswerSender()

    private var sender: AnswerSender { kept ?? own }

    var body: some View {
        AskPanel {
            ForEach(wakes, id: \.id) { wake in
                row("Trace, \(wake.label)", hint: wake.afterEffort ? "après la séance d’hier" : "sans séance hier",
                    options: wake.levels.map { ($0.slug, $0.label.capitalizedFirst) }, key: wake.id) { slug in
                    wake.levels.first { $0.slug == slug && $0.alerts }.map { level in
                        "Trace \(level.label), \(wake.label.lowercased()) : le coach est prévenu dès l’envoi."
                    }
                }
            }
            if let daily {
                ForEach(daily.fields, id: \.self) { field in
                    if let (label, options) = Self.dailyChoices[field] {
                        row(label, hint: nil, options: options, key: "\(daily.id):\(field)")
                    }
                }
            }
            if let failure = sender.failure { AnswerFailure(text: failure) }
            Text("Un geste par ligne. Le coach ne t’écrit que si ça sort de l’ordinaire.")
                .textRole(.caption).foregroundStyle(Palette.muted)
        }
        .animation(.snappy, value: sender.held?.tag)
        .sensoryFeedback(.success, trigger: wakes.count + (daily?.fields.count ?? 0))
    }

    /// One line of answers; `alert` says what an answer that alerts the coach will do, and
    /// holds it for a second gesture under its line.
    private func row(_ label: String, hint: String?, options: [(String, String)], key: String,
                     alert: @escaping (String) -> String? = { _ in nil }) -> some View {
        // The hint follows the label in the same paragraph, so both wrap rather than truncate.
        let head = hint.map { hint in
            Text("\(Text(label).fontWeight(.semibold))  \(Text(hint).font(TextRole.caption.font).foregroundStyle(Palette.muted))")
        } ?? Text(label).fontWeight(.semibold)
        return VStack(alignment: .leading, spacing: Space.xs) {
            head.textRole(.secondary).fixedSize(horizontal: false, vertical: true)
            AnswerGrid(answers: options.map { (key + "=" + $0.0, $0.1) }, columns: options.count == 4 ? 2 : options.count,
                       words: true, picked: sender.shown(key, awaitingRefresh: awaitingRefresh)) { tag in
                let slug = String(tag.dropFirst(key.count + 1))
                if let prompt = alert(slug) {
                    sender.hold(.init(key: key, value: .string(slug), tag: tag, prompt: prompt))
                } else {
                    sender.release()
                    Task { await sender.send(key, value: .string(slug), tag: tag, session: session, then: answered) }
                }
            }
            if let held = sender.held, held.key == key { HeldAnswer(held: held, sender: sender) }
        }
        .disabled(sender.closed(key, awaitingRefresh: awaitingRefresh))
    }

    static let dailyChoices: [String: (String, [(String, String)])] = [
        "sleep": ("Sommeil", [("good", "Bon"), ("fair", "Moyen"), ("poor", "Mauvais")]),
        "life_load": ("Charge de vie", [("light", "Légère"), ("normal", "Normale"), ("high", "Élevée")]),
    ]
}

/// An activity two planned sessions of its day could carry: which one it was. Nothing is
/// recorded until the answer, which links it and opens its debrief.
struct MatchCard: View {
    let ask: Notebook.MatchAsk
    var kept: AnswerSender?
    @Environment(\.notebook) private var session
    @Environment(\.answered) private var answered
    @Environment(\.answerAwaitingRefresh) private var awaitingRefresh
    @State private var own = AnswerSender()
    private var sender: AnswerSender { kept ?? own }

    var body: some View {
        AskPanel {
            VStack(alignment: .leading, spacing: Space.xxs) {
                Text("Quelle séance était-ce ?").textRole(.secondary).fontWeight(.semibold)
                Text(ask.summary).textRole(.caption).foregroundStyle(Palette.muted)
            }
            AnswerGrid(answers: ask.choices.map { ($0.key, ask.choiceTitle($0)) }, columns: min(ask.choices.count, 2),
                       words: true, picked: sender.shown(ask.id, awaitingRefresh: awaitingRefresh)) { key in
                Task { await sender.send(ask.id, value: .string(key), tag: key, session: session, then: answered) }
            }
            if let failure = sender.failure { AnswerFailure(text: failure) }
        }
        .disabled(sender.closed(ask.id, awaitingRefresh: awaitingRefresh))
    }
}

extension Notebook.MatchAsk {
    /// A choice's short title, or its whole title when another choice shares the short one.
    func choiceTitle(_ choice: Notebook.MatchChoice) -> String {
        let short = choice.title.shortTitle
        return choices.filter { $0.title.shortTitle == short }.count > 1 ? choice.title : short
    }

    /// « Course du midi, 7 km », what Strava says of the activity.
    var summary: String {
        ([name] + [km.map { "\(Numbers.text($0)) km" } ?? durationMin.map { "\($0) min" }].compactMap { $0 })
            .joined(separator: ", ")
    }
}

/// A heart rate higher than usual at the same pace: what might explain it.
struct HeartCard: View {
    let ask: Notebook.HrAsk
    var kept: AnswerSender?
    @Environment(\.notebook) private var session
    @Environment(\.answered) private var answered
    @Environment(\.answerAwaitingRefresh) private var awaitingRefresh
    @State private var own = AnswerSender()
    private var sender: AnswerSender { kept ?? own }

    var body: some View {
        AskPanel {
            VStack(alignment: .leading, spacing: Space.xxs) {
                Text("Ton cœur était plus haut que d’habitude").textRole(.secondary).fontWeight(.semibold)
                Text("\(ask.hr) bpm à \(Numbers.pace(Double(ask.paceS)))/km, contre \(ask.reference) sur tes \(ask.n) EF à allure voisine (+\(ask.hr - ask.reference)).")
                    .textRole(.caption).foregroundStyle(Palette.muted)
            }
            Text("Une explication ?").textRole(.secondary).fontWeight(.semibold)
            AnswerGrid(answers: Self.reasons, columns: 2, words: true,
                       picked: sender.shown(ask.id, awaitingRefresh: awaitingRefresh)) { slug in
                Task { await sender.send(ask.id, value: .string(slug), tag: slug, session: session, then: answered) }
            }
            if let failure = sender.failure { AnswerFailure(text: failure) }
        }
        .disabled(sender.closed(ask.id, awaitingRefresh: awaitingRefresh))
    }

    static let reasons = [("sleep", "Nuit courte"), ("cold", "Début de rhume"), ("heat", "Chaleur ou terrain"),
                          ("none", "Rien de spécial")]
}
