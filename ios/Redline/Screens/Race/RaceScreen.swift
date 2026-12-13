import RedlineKit
import SwiftUI

/// The race plan, opened from the Race tab.
struct RacePlanLink: Hashable {}

/// The race the training aims at, opened from the cycle's objective or from Today: the days
/// left in the red line, then the finish at the pace chosen with the coach and the milestones.
struct RaceScreen: View {
    let session: NotebookSession

    var body: some View {
        NotebookScreen(title: "Course", session: session, model: ScreenModel(.race)) { view in
            RaceHero(view: view)
        } content: { view in
            RaceContent(view: view)
        }
    }
}

/// The event first: its name, its day and start, the days left in one large reading, the
/// target declared with it, and its size. Without a dated race the page says so once.
private struct RaceHero: View {
    let view: Notebook.RaceView

    var body: some View {
        if let race = view.race {
            VStack(alignment: .leading, spacing: Space.xs) {
                VStack(alignment: .leading, spacing: Space.xxs) {
                    Text(race.name).textRole(.title).fixedSize(horizontal: false, vertical: true)
                        .accessibilityAddTraits(.isHeader)
                    if let when = Self.when(race) {
                        Text(when).textRole(.secondary).foregroundStyle(Palette.muted)
                    }
                }
                if race.days >= 0 {
                    // On the day the word takes the figure's place, at a size a word can hold.
                    LeadingMetric(role: race.days == 0 ? .large : .hero, value: race.days == 0 ? "Aujourd’hui" : "J-\(race.days)",
                                  color: Countdown.colour(days: race.days),
                                  spoken: race.days == 0 ? "Aujourd’hui" : "Dans \(race.days) jour\(race.days > 1 ? "s" : "")") {
                        if let target = race.target { Text("cible \(target)") }
                    }
                    .padding(.top, Space.xs)
                } else if let target = race.target {
                    Text("Cible \(target)").textRole(.secondary).foregroundStyle(Palette.muted)
                }
                if let size = Self.size(race, plan: view.plan) {
                    Text(size).textRole(.secondary).foregroundStyle(Palette.muted)
                }
            }
        } else {
            Text("Aucune course datée.").textRole(.body).foregroundStyle(Palette.muted)
        }
    }

    /// « jeudi 26 novembre, départ 9 h ».
    static func when(_ race: Notebook.Race) -> String? {
        let parts = [Day(race.date)?.spelled(), race.startTime.flatMap(Numbers.clock).map { "départ \($0)" }].compactMap { $0 }
        return parts.isEmpty ? nil : parts.joined(separator: ", ").capitalizedFirst
    }

    /// The route as measured when there is one, and what the race declares when it differs
    /// by half a kilometre or more; the declared size alone otherwise, an approximate climb
    /// marked as such.
    static func size(_ race: Notebook.Race, plan: Notebook.RacePlan?) -> String? {
        if let plan {
            let measured = "\(Numbers.text(plan.lengthKm)) km, D+ \(Int(plan.dplusM.rounded())) m"
            guard let declared = race.distanceKm, abs(declared - plan.lengthKm) >= 0.5 else { return measured }
            return "\(measured) sur le tracé, \(Numbers.text(declared)) km annoncés"
        }
        let approximate = race.elevationApproximate == true ? "≈ " : ""
        let parts = [race.distanceKm.map { "\(Numbers.text($0)) km" },
                     race.elevationGainM.map { "D+ \(approximate)\(Int($0.rounded())) m" }].compactMap { $0 }
        return parts.isEmpty ? nil : parts.joined(separator: ", ")
    }
}

private struct RaceContent: View {
    let view: Notebook.RaceView

    var body: some View {
        VStack(alignment: .leading, spacing: Space.section) {
            if view.race != nil, let plan = view.plan { RaceSummary(plan: plan) }
            if !view.milestones.isEmpty { Milestones(items: view.milestones) }
        }
        .padding(.bottom, Space.l)
    }
}

/// The finish at the pace chosen with the coach, never at one being explored, and the
/// way to the plan. The duration, its band and the time of day are each said once.
private struct RaceSummary: View {
    let plan: Notebook.RacePlan

    var body: some View {
        VStack(alignment: .leading, spacing: Space.s) {
            if let pace = plan.paceSPerKm, let finish = plan.passages(pace: pace).last {
                SectionTitle(text: "Temps estimé", meta: "à \(Numbers.pace(pace))/km à plat équivalent")
                LeadingMetric(role: .large, value: Numbers.hours(finish.hours), spoken: Self.spoken(finish.hours)) {
                    Text(plan.stopMinutes > 0 ? "de course, arrêts compris" : "de course")
                    if let clock = plan.clock(after: finish.hours) {
                        Text("arrivée vers \(clock)")
                    }
                }
                FinishBand(finish: finish)
            } else {
                Text("Allure à choisir avec le coach : le temps estimé et les passages viendront ensuite.")
                    .textRole(.secondary).foregroundStyle(Palette.muted)
            }
            NavigationLink(value: RacePlanLink()) { ChevronRow(text: "Voir le plan de course") }
                .buttonStyle(.plain)
        }
    }

    static func spoken(_ hours: Double) -> String {
        let minutes = Int((hours * 60).rounded())
        return "\(minutes / 60) heures \(minutes % 60)"
    }
}

/// The likely band of the finish on a rail, the estimate an ink mark on it: a target, not a
/// limit. A band with no width is said in words only.
private struct FinishBand: View {
    let finish: Notebook.RacePlan.TimedPassage

    var body: some View {
        let band = finish.likely
        let spread = band.upperBound - band.lowerBound
        if spread > 0, spread.isFinite {
            let scale = (band.lowerBound - spread * 0.5)...(band.upperBound + spread * 0.5)
            VStack(alignment: .leading, spacing: Space.xs) {
                GeometryReader { geometry in
                    let width = geometry.size.width
                    let x = { (value: Double) in width * (value - scale.lowerBound) / (scale.upperBound - scale.lowerBound) }
                    ZStack(alignment: .leading) {
                        Capsule().fill(Palette.ghost).frame(width: width, height: 8)
                        DotPattern.planned.frame(width: x(band.upperBound) - x(band.lowerBound), height: 8)
                            .offset(x: x(band.lowerBound))
                        Rectangle().fill(Palette.ink).frame(width: 2, height: 20).offset(x: x(finish.hours) - 1)
                    }
                    .frame(width: width, height: 20)
                }
                .frame(height: 20)
                Text("Le plus souvent entre \(Numbers.hours(band.lowerBound)) et \(Numbers.hours(band.upperBound)).")
                    .textRole(.caption).foregroundStyle(Palette.muted)
            }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel("Le plus souvent entre \(RaceSummary.spoken(band.lowerBound)) et \(RaceSummary.spoken(band.upperBound))")
        } else {
            Text("Sans marge connue autour de cette estimation.").textRole(.caption).foregroundStyle(Palette.muted)
        }
    }
}

/// The milestones in date order, on paper: the day in a column, what happens beside it, and
/// in words what kind of milestone it is. A deadline says so, an overdue one in the over
/// colour; the next session and the race are set in ink.
private struct Milestones: View {
    let items: [Notebook.Milestone]
    @ScaledMetric(relativeTo: .title3) private var column: CGFloat = 48

    var body: some View {
        let lines = items.compactMap(Self.line).sorted { $0.date < $1.date }
        let next = lines.firstIndex { $0.kind == .session }
        VStack(alignment: .leading, spacing: Space.s) {
            SectionTitle(text: "Prochains jalons")
            VStack(alignment: .leading, spacing: Space.m) {
                ForEach(Array(lines.enumerated()), id: \.offset) { index, line in
                    row(line, next: index == next)
                }
            }
        }
    }

    private enum Kind { case deadline, overdue, session, race }

    private struct Line {
        let date: String
        let what: String
        let kind: Kind
        var start: String?
    }

    private static func line(_ item: Notebook.Milestone) -> Line? {
        switch item {
        case .deadline(let deadline):
            Line(date: deadline.date, what: deadline.label, kind: deadline.overdue ? .overdue : .deadline)
        case .session(let session):
            Line(date: session.date, what: "\(session.label), \(SessionWords.km(session.km))", kind: .session)
        case .race(let race):
            Line(date: race.date, what: race.label, kind: .race, start: race.startTime.flatMap(Numbers.clock))
        case .unknown:
            nil
        }
    }

    private func words(_ line: Line, next: Bool) -> String {
        switch line.kind {
        case .deadline: "À faire avant cette date"
        case .overdue: "En retard"
        case .session: next ? "Prochaine séance" : "Séance"
        case .race: line.start.map { "Jour de course, \($0)" } ?? "Jour de course"
        }
    }

    private func row(_ line: Line, next: Bool) -> some View {
        let strong = line.kind == .race || next
        let day = Day(line.date)
        return HStack(alignment: .firstTextBaseline, spacing: Space.s) {
            VStack(alignment: .leading, spacing: 0) {
                Text(day.map { "\($0.day)" } ?? line.date)
                    .figure(.medium, strong ? .done : .planned)
                Text(day.map { $0.date.formatted(Date.FormatStyle(timeZone: .gmt).locale(Locale(identifier: "fr_FR")).month(.abbreviated)) } ?? "")
                    .textRole(.caption).foregroundStyle(Palette.muted)
            }
            .frame(width: column, alignment: .leading)
            VStack(alignment: .leading, spacing: 2) {
                Text(line.what).textRole(.body).fontWeight(strong ? .semibold : .regular)
                Text(words(line, next: next)).textRole(.caption)
                    .foregroundStyle(line.kind == .overdue ? Palette.over : Palette.muted)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(day?.spelled() ?? line.date), \(line.what), \(words(line, next: next))")
    }
}

extension Notebook.RacePlan {
    /// The time of day `hours` after the start, « 1 h 43 le lendemain » past midnight; nil
    /// without a start time.
    func clock(after hours: Double) -> String? {
        guard let wall = wallClock(after: hours), let clock = Numbers.clock(wall) else { return nil }
        guard let start, wall.prefix(10) != start.prefix(10) else { return clock }
        return "\(clock) le lendemain"
    }
}

/// « jeu. 26 nov. », or « 4 oct. » without the weekday: a day in a thread of milestones,
/// in words rather than digits.
func shortDay(_ text: String, weekday: Bool = true) -> String {
    guard let day = Day(text) else { return text }
    var style = Date.FormatStyle(timeZone: .gmt).locale(Locale(identifier: "fr_FR")).day().month(.abbreviated)
    if weekday { style = style.weekday(.abbreviated) }
    return day.date.formatted(style)
}

/// The race capabilities, scored at the review: one row each, its marks in ink against its
/// real scale. A scale or a date that every row shares is said once; otherwise each row
/// says its own. The labels share a column whose width follows the text size and wrap in
/// it; at the accessibility sizes the label goes above its marks.
struct Capabilities: View {
    let items: [Notebook.Capability]
    @Environment(\.dynamicTypeSize) private var typeSize
    @ScaledMetric(relativeTo: .subheadline) private var labelWidth: CGFloat = 128
    @ScaledMetric(relativeTo: .body) private var scoreWidth: CGFloat = 24

    var body: some View {
        let scales = Set(items.map(\.scale)), dates = Set(items.map(\.evaluatedOn))
        let sharedScale = scales.count == 1 ? scales.first : nil
        let sharedDate = dates.count == 1 ? dates.first : nil
        VStack(alignment: .leading, spacing: 0) {
            SectionTitle(text: "Capacités course", meta: sharedScale.map { "notes sur \($0)" })
            ForEach(Array(items.enumerated()), id: \.offset) { _, item in
                Group {
                    if typeSize.isAccessibilitySize {
                        VStack(alignment: .leading, spacing: Space.xs) {
                            label(item, dated: sharedDate == nil)
                            HStack(spacing: Space.s) { pips(item); score(item, shared: sharedScale != nil) }
                        }
                    } else {
                        HStack(alignment: .center, spacing: Space.s) {
                            label(item, dated: sharedDate == nil).frame(width: labelWidth, alignment: .leading)
                            pips(item)
                            score(item, shared: sharedScale != nil)
                        }
                    }
                }
                .padding(.vertical, Space.xs)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel("\(item.label) : \(item.score) sur \(item.scale)"
                                    + (sharedDate == nil ? ", évaluée le \(shortDay(item.evaluatedOn, weekday: false))" : ""))
            }
            if let sharedDate {
                Text("Évaluées le \(shortDay(sharedDate, weekday: false)), au bilan.").textRole(.caption).foregroundStyle(Palette.muted)
                    .padding(.top, Space.xs)
            }
        }
    }

    /// The label, and under it the day it was scored when the rows were not scored together.
    private func label(_ item: Notebook.Capability, dated: Bool) -> some View {
        HStack(alignment: .top, spacing: Space.xs) {
            FamilyBadge(family: Family(capability: item.icon), small: true, symbol: Family.symbol(capability: item.icon))
            VStack(alignment: .leading, spacing: 2) {
                Text(item.label).textRole(.secondary).fixedSize(horizontal: false, vertical: true)
                if dated {
                    Text("le \(shortDay(item.evaluatedOn, weekday: false))").textRole(.caption).foregroundStyle(Palette.muted)
                }
            }
            .padding(.top, 2)
        }
    }

    private func pips(_ item: Notebook.Capability) -> some View {
        HStack(spacing: 3) {
            ForEach(0..<max(item.scale, 1), id: \.self) { index in
                RoundedRectangle(cornerRadius: Radius.mark).fill(index < item.score ? Palette.ink : Palette.ghost).frame(height: 7)
            }
        }
    }

    /// The score, and its scale when the rows do not share one.
    private func score(_ item: Notebook.Capability, shared: Bool) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 0) {
            Text("\(item.score)").figure(.inline)
            if !shared { Text("/\(item.scale)").textRole(.caption).foregroundStyle(Palette.muted) }
        }
        .frame(minWidth: scoreWidth, alignment: .trailing)
    }
}

extension Family {
    /// The family whose symbol a capability’s icon takes.
    init(capability icon: String) {
        self = switch icon {
        case "str": .strength
        case "rest": .rest
        case "pain": .pain
        case "race", "food", "night": .race
        case "other": .otherSport
        default: .run
        }
    }

    /// The glyph of a capability's icon.
    static func symbol(capability icon: String) -> String? {
        switch icon {
        case "week": "chart.bar"
        case "descent": "arrow.down.right"
        case "food": "fork.knife"
        case "night": "moon"
        case "mind": "brain.head.profile"
        case "long": Family.longRun.symbol
        default: nil
        }
    }
}
