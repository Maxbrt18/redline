import RedlineKit
import SwiftUI

/// What the day's card tells, read once from Today's view: the moment of the day, the
/// questions in the order they are asked, and whether the coach's note fits in the card.
struct TodayLayout {
    enum Moment {
        /// A session waits today.
        case planned(Notebook.SessionItem)
        /// Today's run is done: the card becomes its verdict.
        case done(Notebook.SessionItem, Notebook.Fact)
        /// Nothing waits today; `finished` when what was planned is already done.
        case rest(next: Notebook.SessionItem?, finished: Bool)
    }

    /// A question of the day, as the card's panel asks it.
    enum Ask {
        case morning([Notebook.WakeAsk], Notebook.DailyAsk?)
        case cells(Notebook.CellsAsk)
        case heart(Notebook.HrAsk)
        case match(Notebook.MatchAsk)
    }

    let moment: Moment
    /// The morning first, then which session an activity was, the debriefs (today's run
    /// before an older one), then the heart.
    let asks: [Ask]
    /// The run done today, whose debrief closes the card.
    let ownRun: String?

    init(_ today: Notebook.TodayView) {
        let items = today.sessions.filter { $0.kind != "rest" }
        let ran = items.last { !$0.isStrength && $0.isDone && $0.runFact != nil }
        ownRun = ran?.runFact?.observationId
        if let main = items.first(where: { !$0.isStrength && !$0.isDone }) {
            moment = .planned(main)
        } else if let ran, let fact = ran.runFact {
            moment = .done(ran, fact)
        } else if let strength = items.first(where: { $0.isStrength && !$0.isDone }) {
            moment = .planned(strength)
        } else {
            moment = .rest(next: Self.next(today), finished: !items.isEmpty)
        }
        let wakes = today.asks.compactMap { if case .wake(let wake) = $0 { wake } else { nil } }
        let daily = today.asks.lazy.compactMap { if case .daily(let daily) = $0 { daily } else { nil } }.first
        let own = ownRun.map { "cell:\($0)" }
        let cells = today.asks.compactMap { if case .cells(let cells) = $0 { cells } else { nil } }
            .sorted { ($0.id == own ? 0 : 1) < ($1.id == own ? 0 : 1) }
        let hearts = today.asks.compactMap { if case .hr(let hr) = $0 { hr } else { nil } }
        let matches = today.asks.compactMap { if case .match(let match) = $0 { match } else { nil } }
        asks = (wakes.isEmpty && daily == nil ? [] : [.morning(wakes, daily)]) + matches.map(Ask.match)
            + cells.map(Ask.cells) + hearts.map(Ask.heart)
    }

    /// The session the card is about, when there is one today.
    var item: Notebook.SessionItem? {
        switch moment {
        case .planned(let item), .done(let item, _): item
        case .rest: nil
        }
    }

    /// The coach's note for the day's session.
    var note: String? {
        guard case .planned(let item) = moment, item.status != "held" else { return nil }
        return item.note
    }

    /// The next session after today: tomorrow's run first, then the next day that holds one.
    private static func next(_ today: Notebook.TodayView) -> Notebook.SessionItem? {
        let later = (today.tomorrow.sessions + today.tomorrow.next + today.ahead)
            .filter { $0.date > today.date && $0.kind != "rest" && !$0.isDone }
        return later.first { !$0.isStrength } ?? later.first
    }

    /// What heads a question's section: the moment it belongs to.
    func kicker(_ ask: Ask) -> String {
        switch ask {
        case .morning: return "Ce matin"
        case .cells(let cells) where cells.id == ownRun.map({ "cell:\($0)" }): return "Pour finir"
        case .heart where ownRun != nil: return "Pour finir"
        default:
            if case .planned = moment { return "Avant de partir" }
            return "À compléter"
        }
    }

    /// The earlier run a question is about, beside the kicker.
    func aside(_ ask: Ask, today: String) -> String? {
        switch ask {
        case .cells(let cells) where cells.id != ownRun.map({ "cell:\($0)" }):
            let day = Day(cells.date)?.weekdayAndNumber ?? cells.date
            return "\(Notebook.kindName(cells.kind)) de \(day)"
        case .heart(let hr) where hr.date != today:
            return "EF de \(Day(hr.date)?.weekdayAndNumber ?? hr.date)"
        case .match(let match) where match.date != today:
            return "Activité de \(Day(match.date)?.weekdayAndNumber ?? match.date)"
        default:
            return nil
        }
    }
}

/// The head of Today, on paper under the title: the moment in a few words, the session and
/// the figure that matters. A session waiting shows its figure in the red line; a run done
/// shows what was done in ink and its limits; a day off names the next session.
struct DayHead: View {
    let today: Notebook.TodayView
    let layout: TodayLayout

    var body: some View {
        VStack(alignment: .leading, spacing: Space.xxs) {
            switch layout.moment {
            case .planned(let item): planned(item)
            case .done(let item, let fact): done(item, fact)
            case .rest(let next, let finished): rest(next: next, finished: finished)
            }
        }
        .padding(.top, Space.m)
    }

    private func planned(_ item: Notebook.SessionItem) -> some View {
        let time = item.startTime.flatMap(Numbers.figureClock).map { "À \($0)" }
        let kicker = [time, item.location].compactMap { $0 }.joined(separator: ", ")
        return VStack(alignment: .leading, spacing: Space.xxs) {
            Text(kicker.isEmpty ? item.key.map(PlanWords.place) ?? "Au programme" : kicker)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(Palette.muted)
            Text(item.title).textRole(.title)
            HeroFigure(figure: plannedFigure(item), lines: plannedLines(item), color: Palette.accent)
            if let key = item.key?.key, !key.bars.isEmpty {
                VStack(alignment: .leading, spacing: Space.xxs) {
                    KeyProfile(bars: key.bars)
                    Text([PlanWords.name(of: key), PlanWords.detail(of: key).map { $0.prefix(1).lowercased() + $0.dropFirst() }]
                        .compactMap { $0 }.joined(separator: ", "))
                        .textRole(.secondary)
                        .foregroundStyle(Palette.muted)
                    // A session in blocks reads each block at its pace, as on the Plan tab.
                    ForEach(PlanWords.blockLines(of: key), id: \.self) { line in
                        Text(line).textRole(.secondary).foregroundStyle(Palette.muted)
                    }
                }
                .padding(.top, Space.xs)
                .accessibilityElement(children: .combine)
            }
            if item.status == "held" {
                Label("Une question t’attend dans Messenger avant cette séance.", systemImage: "bubble.left")
                    .textRole(.secondary)
                    .padding(.top, Space.xs)
            } else if !item.isStrength {
                CardWeather(item: item).foregroundStyle(Palette.muted).padding(.top, Space.s)
            }
        }
    }

    private func done(_ item: Notebook.SessionItem, _ fact: Notebook.Fact) -> some View {
        VStack(alignment: .leading, spacing: Space.xxs) {
            Text(fact.startedAt.flatMap(Numbers.figureClock).map { "Fait à \($0)" } ?? "Fait")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(Palette.muted)
            Text(item.title).textRole(.title)
            HeroFigure(figure: fact.km.map { Numbers.text($0, digits: 2) } ?? "–",
                       lines: ["km", fact.durationMin.map { "\($0)′" }, fact.pace.map { "\($0) /km" }].compactMap { $0 },
                       color: Palette.ink)
            VStack(alignment: .leading, spacing: 0) {
                if let rows = LimitRows(targets: item.targets, fact: fact) {
                    rows.padding([.horizontal, .top], Space.m)
                }
                NavigationLink(value: SessionLink(id: fact.observationId, title: item.title.shortTitle)) {
                    HStack {
                        Text("Voir le bilan de la sortie").font(.body.weight(.semibold))
                        Spacer(minLength: Space.xs)
                        Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(Palette.faint)
                    }
                    .padding(.horizontal, Space.m)
                    .frame(minHeight: 52)
                    .contentShape(.rect)
                }
                .buttonStyle(.plain)
            }
            .surface()
            .padding(.top, Space.m)
        }
    }

    private func rest(next: Notebook.SessionItem?, finished: Bool) -> some View {
        let invalid = today.plan.status == "invalid"
        return VStack(alignment: .leading, spacing: Space.xxs) {
            Text(finished ? "Fait" : "Repos")
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(Palette.muted)
            Text(invalid ? "Programme en préparation" : finished ? "Tout est fait pour aujourd’hui" : "Rien à faire aujourd’hui")
                .textRole(.title)
            if invalid {
                Text(today.plan.message).textRole(.secondary).foregroundStyle(Palette.muted)
            }
            if let next {
                NextSession(item: next, tomorrow: today.tomorrow.date).padding(.top, Space.m)
            }
        }
    }

    /// The planned session's one figure: its duration, else its distance; the exercises of
    /// a strength session.
    private func plannedFigure(_ item: Notebook.SessionItem) -> String {
        if item.isStrength {
            if case .ready(let ready) = today.strength { return "\(ready.session.exercises.count)" }
            return "–"
        }
        if let minutes = item.targets.durationCapMin { return "\(minutes)′" }
        if let km = item.targets.distanceTargetKm ?? item.targets.distanceCapKm { return Numbers.text(km) }
        return "–"
    }

    /// What reads beside the figure: its unit, then the other limits.
    private func plannedLines(_ item: Notebook.SessionItem) -> [String] {
        if item.isStrength { return ["exercices", "séance guidée"] }
        let targets = item.targets
        let unit: String? = if targets.durationCapMin != nil { "au plus" }
            else if targets.distanceTargetKm != nil { "km" }
            else if targets.distanceCapKm != nil { "km au plus" }
            else { nil }
        return [unit, targets.hrCapBpm.map { "FC ≤ \($0)" }].compactMap { $0 }
    }
}

/// The day's one figure, as large as the screen allows, with its words in a column beside it.
private struct HeroFigure: View {
    let figure: String
    let lines: [String]
    let color: Color

    var body: some View {
        HStack(alignment: .lastTextBaseline, spacing: Space.m) {
            Text(figure).figure(.display).foregroundStyle(color)
            VStack(alignment: .leading, spacing: 2) {
                ForEach(Array(lines.enumerated()), id: \.offset) { index, line in
                    Text(line)
                        .font(index == 0 ? .subheadline : .subheadline.weight(.semibold))
                        .foregroundStyle(index == 0 ? Palette.muted : Palette.ink)
                }
            }
            .padding(.bottom, Space.s)
            .fixedSize(horizontal: false, vertical: true)
        }
        .accessibilityElement(children: .combine)
    }
}

/// The next session on a day off, on its own surface: the red line moves to it.
private struct NextSession: View {
    let item: Notebook.SessionItem
    let tomorrow: String

    var body: some View {
        let day = item.date == tomorrow ? "Demain" : Day(item.date)?.weekdayAndNumber.capitalizedFirst ?? item.date
        let kicker = [day, item.startTime.flatMap(Numbers.figureClock).map { "départ \($0)" }].compactMap { $0 }.joined(separator: ", ")
        HStack(alignment: .lastTextBaseline, spacing: Space.s) {
            VStack(alignment: .leading, spacing: Space.xxs) {
                Text(kicker).font(.footnote.weight(.semibold)).foregroundStyle(Palette.muted)
                Text(item.title).font(.title3.bold())
                if let cap = item.targets.hrCapBpm { Text("FC ≤ \(cap)").textRole(.secondary).foregroundStyle(Palette.muted) }
            }
            Spacer(minLength: Space.xs)
            Text(item.plannedValue).figure(.large)
        }
        .padding(Space.m)
        .surface()
        .accessibilityElement(children: .combine)
    }
}

/// The question of the moment, under its kicker and on its own surface.
struct AskSection: View {
    let ask: TodayLayout.Ask
    let kicker: String
    let aside: String?
    let targets: Notebook.Targets?

    var body: some View {
        VStack(alignment: .leading, spacing: Space.xs) {
            HStack(alignment: .firstTextBaseline) {
                Text(kicker).font(.subheadline.weight(.semibold)).foregroundStyle(Palette.ink)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: Space.xs)
                if let aside { Text(aside).font(.footnote).foregroundStyle(Palette.muted) }
            }
            .padding(.horizontal, Space.xxs)
            Group {
                switch ask {
                case .morning(let wakes, let daily): MorningCard(wakes: wakes, daily: daily)
                case .cells(let cells): DebriefCard(ask: cells, targets: targets)
                case .heart(let hr): HeartCard(ask: hr)
                case .match(let match): MatchCard(ask: match)
                }
            }
            .foregroundStyle(Palette.ink)
            .tint(Palette.accent)
            .environment(\.askInCard, true)
            .padding(Space.m)
            .surface()
        }
    }
}
