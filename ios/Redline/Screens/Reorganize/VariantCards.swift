import RedlineKit
import SwiftUI

/// One placement the engine found: what it changes first, session by session, then the
/// seven days drawn on the scale all the candidates share, the preferences it bends, and the
/// action that takes it, named by its effect.
struct VariantCard: View {
    let view: Notebook.ReorganizeView
    let variant: Notebook.Variant
    let index: Int
    /// The highest load of any candidate's day: every miniature uses the same scale.
    let top: Double
    /// Whether taking it is the screen's one prominent action.
    let prominent: Bool
    /// Whether the candidate answers the days as shown: false while they are recomputed or
    /// while another write is on its way.
    let enabled: Bool
    /// Takes the candidate; true once the service accepted it.
    let take: () async -> Bool
    @State private var taking = false
    @State private var accepted = false

    var body: some View {
        AskPanel {
            // A lone candidate needs no number: the section already counts it.
            if view.variants.count > 1 || variant.moves.count + variant.dropped.count > 1 {
                ViewThatFits(in: .horizontal) {
                    HStack(alignment: .firstTextBaseline) {
                        title
                        Spacer()
                        summaryText
                    }
                    VStack(alignment: .leading, spacing: Space.xxs) {
                        title
                        summaryText
                    }
                }
            }
            effects
            bars
            if let around = variant.aroundMin {
                Text("Environ \(DayWords.hours(around)) à courir autour du groupe, en allant le rejoindre et en rentrant.")
                    .textRole(.caption).foregroundStyle(Palette.muted)
            }
            ForEach(Array(variant.notes.enumerated()), id: \.offset) { _, note in
                Text(Self.note(note)).textRole(.caption).foregroundStyle(Palette.muted)
            }
            TakeButton(text: action, prominent: prominent, busy: taking) {
                taking = true
                Task {
                    accepted = await take()
                    taking = false
                }
            }
            .disabled(taking || !enabled)
        }
        // Success is felt only when the service accepted the candidate, never after a refusal.
        .sensoryFeedback(.success, trigger: accepted) { _, now in now }
    }

    private var title: some View {
        Text("Variante \(index + 1)").textRole(.body).fontWeight(.semibold)
    }

    /// The count, only when more than one change: a single line says it all.
    @ViewBuilder private var summaryText: some View {
        if variant.moves.count + variant.dropped.count > 1 {
            Text(summary).textRole(.caption).foregroundStyle(Palette.muted)
        }
    }

    private var summary: String {
        var parts: [String] = []
        if !variant.moves.isEmpty { parts.append(variant.moves.count == 1 ? "1 date change" : "\(variant.moves.count) dates changent") }
        if !variant.dropped.isEmpty {
            parts.append(variant.dropped.count == 1 ? "1 séance retirée" : "\(variant.dropped.count) séances retirées")
        }
        return parts.joined(separator: ", ")
    }

    /// Each session moved with its dates, each session removed with what it costs.
    private var effects: some View {
        VStack(alignment: .leading, spacing: Space.xs) {
            ForEach(Array(variant.moves.enumerated()), id: \.offset) { _, move in
                let carried = variant.days.first { $0.date == move.after }?.carried == true
                VStack(alignment: .leading, spacing: 2) {
                    Text(name(move.session, move.title)).textRole(.body).fontWeight(.semibold)
                    Text(DayWords.day(move.before) + " → " + DayWords.day(move.after) + (carried ? ", avec le groupe" : ""))
                        .textRole(.secondary).foregroundStyle(Palette.ink)
                }
                .accessibilityElement(children: .combine)
            }
            ForEach(Array(variant.dropped.enumerated()), id: \.offset) { _, drop in
                VStack(alignment: .leading, spacing: 2) {
                    Text("Séance retirée").textRole(.caption).foregroundStyle(Palette.muted)
                    Text(name(drop.session, drop.title) + (drop.km.map { ", −\(SessionWords.km($0))" } ?? ""))
                        .textRole(.body).fontWeight(.semibold)
                }
                .accessibilityElement(children: .combine)
            }
        }
    }

    /// The action, named by what it does.
    private var action: String {
        if variant.dropped.isEmpty, variant.moves.count == 1, let move = variant.moves.first {
            return "Déplacer au \(DayWords.weekdayName(move.after)) \(Day(move.after)?.day ?? 0)"
        }
        return "Appliquer ces changements"
    }

    /// A session's name as the days above say it, found by its id; its title otherwise.
    private func name(_ id: String, _ title: String) -> String {
        view.days.flatMap(\.sessions).first { $0.id == id }.map(DayWords.name) ?? title.shortTitle
    }

    /// Each day's load on the shared scale: a moved session in ink, one left where it was in
    /// the plan's dots, a day without one as a rule. The labels say only what moved: the
    /// rest is in the words above. Seven columns share the width, so the graphic stops
    /// growing with the text size.
    private var bars: some View {
        VStack(alignment: .leading, spacing: Space.xxs) {
            HStack(alignment: .bottom, spacing: Space.xxs) {
                ForEach(variant.days, id: \.date) { day in
                    let past = view.days.first { $0.date == day.date }?.past ?? false
                    VStack(spacing: Space.xxs) {
                        Text(day.moved ? day.labels.joined(separator: "+") : " ")
                            .font(.caption2.weight(.semibold)).lineLimit(1).minimumScaleFactor(0.8)
                            .foregroundStyle(Palette.ink)
                        bar(day, height: 6 + 48 * day.load / max(top, 1))
                        Text("\(Day(day.date)?.day ?? 0)").figure(.inline, past ? .planned : .done)
                            .foregroundStyle(past ? Palette.muted : Palette.ink)
                        Text(DayWords.weekday(day.date)).font(.caption2).foregroundStyle(Palette.muted)
                    }
                    .frame(maxWidth: .infinity)
                }
            }
            // Every candidate of an answer draws on the same scale, so the height compares across them.
            Text("Hauteur : charge du jour").font(.caption2).foregroundStyle(Palette.muted)
        }
        .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(variant.days.map(Self.spoken).joined(separator: ", "))
    }

    /// A day of the miniature in words: what it holds, and whether it moved there, stays,
    /// rests, or goes with the group.
    static func spoken(_ day: Notebook.VariantDay) -> String {
        let holds = day.labels.isEmpty ? "repos" : day.labels.joined(separator: " et ")
            + (day.moved ? ", déplacé ici" : ", inchangé") + (day.carried ? ", avec le groupe" : "")
        return "\(DayWords.day(day.date)) : \(holds)"
    }

    @ViewBuilder private func bar(_ day: Notebook.VariantDay, height: Double) -> some View {
        let shape = RoundedRectangle(cornerRadius: Radius.mark)
        if day.labels.isEmpty {
            shape.fill(Palette.ghost).frame(width: 18, height: 2)
        } else if day.moved {
            shape.fill(Palette.ink).frame(width: 18, height: height)
        } else {
            DotPattern.planned.frame(width: 18, height: height).clipShape(shape)
        }
    }

    static func note(_ note: Notebook.VariantNote) -> String {
        let title = note.title ?? ""
        let when = note.date.map(DayWords.day) ?? ""
        return switch note.remark {
        case .impactNearHard: "\(title) (avec sauts) tombe la veille ou le jour d’une séance exigeante."
        case .loadAbovePlan: "Trois jours plus chargés que prévu (+\(note.value ?? 0) %)."
        case .longOffDays: "\(title) quitte ses jours habituels (\(when))."
        case .groupUncarried: "Aucune séance ne va avec le groupe du \(when)."
        default: "\(title) tombe sur un jour de repos prévu (\(when))."
        }
    }
}

/// What the coach proposed for this revision of the week, each taken with one tap.
struct ProposalsSection: View {
    let view: Notebook.ReorganizeView
    let session: NotebookSession
    let model: ReorganizeModel
    let taken: (String) -> Void
    @State private var taking: String?
    @State private var failure: String?

    var body: some View {
        let busy = model.committing
        VStack(alignment: .leading, spacing: Space.s) {
            SectionTitle(text: "Le coach propose")
            // The coach's first proposal is the screen's one prominent action.
            ForEach(Array(view.proposals.enumerated()), id: \.element.id) { index, proposal in
                AskPanel {
                    Text(proposal.title).textRole(.body).fontWeight(.semibold)
                    Text(proposal.body).textRole(.secondary)
                    if !proposal.lines.isEmpty {
                        VStack(alignment: .leading, spacing: Space.xxs) {
                            ForEach(proposal.lines, id: \.self) { Text($0).textRole(.caption).foregroundStyle(Palette.muted) }
                        }
                    }
                    TakeButton(text: "Prendre cette proposition", prominent: index == 0, busy: taking == proposal.id) {
                        Task { await take(proposal) }
                    }
                    .disabled(busy)
                }
            }
            if let failure { RequestFailure(text: failure) }
            Button { Task { await dismissAll() } } label: { ChevronRow(text: "Aucune, je garde ma semaine") }
                .buttonStyle(.plain)
                .disabled(busy)
        }
    }

    private func take(_ proposal: Notebook.Proposal) async {
        guard case .signedIn(let client) = session.state, !model.committing else { return }
        model.committing = true
        taking = proposal.id
        defer { model.committing = false; taking = nil }
        do {
            _ = try await client.takeProposal(proposal.id)
            taken("Proposition prise : ta semaine est à jour.")
        } catch {
            failure = NotebookSession.words(for: error)
            await model.load(session)
        }
    }

    /// « Aucune » is a write: the proposals are dismissed for this revision of the week.
    private func dismissAll() async {
        guard case .signedIn(let client) = session.state, !model.committing else { return }
        model.committing = true
        defer { model.committing = false }
        do {
            try await client.dismissProposals(view.week)
            failure = nil
            await model.load(session)
        } catch {
            failure = NotebookSession.words(for: error)
        }
    }
}

/// The request to the coach: the days stated go with it, with what the athlete would like
/// and, if they wish, why.
struct AskCoachSection: View {
    let model: ReorganizeModel
    let session: NotebookSession
    /// Whether sending is the screen's one prominent action.
    let prominent: Bool
    let sent: (String) -> Void
    @State private var sending = false
    @State private var failure: String?
    @FocusState private var writing: Bool

    private static let wishes = [("intensity", "Plus d’intensité"), ("volume", "Plus de volume"), ("other", "Autre")]

    var body: some View {
        @Bindable var model = model
        let said = model.differing.map { DayWords.day($0.date) + " : " + DayWords.label($0.kind).lowercased() }
            .joined(separator: ", ")
        let days = Text(said.isEmpty ? "aucun jour déclaré" : said).bold()
        VStack(alignment: .leading, spacing: Space.s) {
            SectionTitle(text: "Demander au coach")
            AskPanel {
                Text("Envoyé avec ta demande : \(days), la semaine telle qu’elle est, et ce que le carnet a pu calculer.")
                    .textRole(.caption).foregroundStyle(Palette.muted)
                VStack(alignment: .leading, spacing: Space.xs) {
                    Text("Ce que tu aimerais").textRole(.secondary).fontWeight(.semibold)
                    Picker("Ce que tu aimerais", selection: $model.wish) {
                        ForEach(Self.wishes, id: \.0) { Text($0.1).tag($0.0) }
                    }
                    .segmentsOrMenu()
                    .labelsHidden()
                }
                VStack(alignment: .leading, spacing: Space.xs) {
                    HStack(alignment: .firstTextBaseline, spacing: Space.xs) {
                        Text("Contexte").textRole(.secondary).fontWeight(.semibold)
                        Text("facultatif").textRole(.caption).foregroundStyle(Palette.muted)
                    }
                    TextField("Par exemple : fin des partiels jeudi, je serai plus reposé.", text: Binding(
                        get: { model.context }, set: { model.context = String($0.prefix(500)) }), axis: .vertical)
                        .lineLimit(3...6)
                        .padding(Space.s)
                        .background(Palette.bg, in: .rect(cornerRadius: Radius.surface))
                        .focused($writing)
                    if model.context.count > 400 {
                        Text("\(model.context.count) sur 500 caractères").textRole(.caption).foregroundStyle(Palette.muted)
                    }
                }
                if let failure { RequestFailure(text: failure) }
                TakeButton(text: "Envoyer au coach", prominent: prominent, busy: sending) { Task { await send() } }
                    .disabled(model.committing)
            }
        }
    }

    private func send() async {
        guard case .signedIn(let client) = session.state, !model.committing else { return }
        writing = false
        model.committing = true
        sending = true
        defer { model.committing = false; sending = false }
        do {
            try await client.askCoach(model.week, days: model.stated, wish: model.wish, context: model.context)
            model.asking = false
            model.context = ""
            failure = nil
            sent("Envoyé : le coach répond dans Messenger, et ses propositions arrivent ici.")
        } catch {
            failure = NotebookSession.words(for: error)
        }
    }
}

/// A full-width action in a card, named by its effect: filled in ink when it is the screen's
/// one prominent action, bordered otherwise. While its request runs a spinner takes the place
/// of nothing: the button keeps its size and its words.
struct TakeButton: View {
    let text: String
    let prominent: Bool
    var busy = false
    let action: () -> Void

    var body: some View {
        let label = HStack(spacing: Space.xs) {
            Text(text)
            if busy { ProgressView().controlSize(.small).tint(prominent ? Palette.bg : Palette.ink) }
        }
        .frame(maxWidth: .infinity)
        if prominent {
            Button(action: action) { label.foregroundStyle(Palette.bg) }
                .buttonStyle(.borderedProminent)
                .tint(Palette.ink)
                .controlSize(.large)
        } else {
            Button(action: action) { label }
                .buttonStyle(.bordered)
                .tint(Palette.ink)
                .controlSize(.large)
        }
    }
}

/// A request that failed: a symbol says so, the words say why.
struct RequestFailure: View {
    let text: String

    var body: some View {
        Label(text, systemImage: "exclamationmark.triangle.fill")
            .textRole(.caption)
            .foregroundStyle(Palette.accent)
    }
}
