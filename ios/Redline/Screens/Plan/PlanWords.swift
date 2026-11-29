import RedlineKit
import SwiftUI

/// What the Plan screen says of a cycle, its weeks, its key sessions and its risks.
enum PlanWords {
    private static let french = Locale(identifier: "fr_FR")

    static func kind(_ kind: Notebook.PlanChange.Kind) -> String {
        switch kind {
        case .preparation: "Préparation"
        case .general: "Générale"
        case .recovery: "Récupération"
        case .rebuild: "Reprise"
        case .unknown(let value): value
        }
    }

    static func title(of cycle: Notebook.PlanCycle) -> String {
        switch cycle.kind {
        case .preparation: "Préparation"
        case .general: "Préparation générale, \(level(cycle.level))"
        case .recovery: "Récupération"
        case .rebuild: "Reprise"
        case .unknown(let value): value
        }
    }

    static func level(_ level: Notebook.PlanCycle.Level?) -> String {
        switch level {
        case .progress: "progresser"
        case .maintain: "maintenir"
        case .light: "détente"
        case .unknown(let value): value
        case nil: ""
        }
    }

    /// `Semi des Berges, dimanche 6 décembre`.
    static func race(_ race: Notebook.PlanRace) -> String {
        raceDay(race).map { "\(race.name), \($0)" } ?? race.name
    }

    /// `dimanche 6 décembre`.
    static func raceDay(_ race: Notebook.PlanRace) -> String? {
        Day(race.date)?.date.formatted(Date.FormatStyle(timeZone: .gmt).locale(french).weekday(.wide).day().month(.wide))
    }

    static func phase(_ phase: Notebook.PlanWeek.Phase) -> String {
        switch phase {
        case .recovery: "récupération"
        case .development: "développement"
        case .specific: "spécifique"
        case .taper: "affûtage"
        case .general: "générale"
        case .rebuild: "reprise"
        case .unknown(let value): value
        }
    }

    static func candidate(_ slug: String) -> String {
        switch slug {
        case "cautious": "prudent"
        case "balanced": "équilibré"
        case "specific": "spécifique"
        default: slug
        }
    }

    /// `1er décembre`, `6 avril`.
    static func day(_ text: String) -> String {
        guard let day = Day(text) else { return text }
        let formatted = day.date.formatted(Date.FormatStyle(timeZone: .gmt).locale(french).day().month(.wide))
        return day.day == 1 ? formatted.replacingOccurrences(of: "1 ", with: "1er ", options: .anchored) : formatted
    }

    /// A week's Monday, short: `12 oct.`.
    static func monday(_ text: String) -> String {
        guard let day = Day(text) else { return text }
        return day.date.formatted(Date.FormatStyle(timeZone: .gmt).locale(french).day().month(.abbreviated))
    }

    /// From a first Monday to the Sunday of a last week: `5 au 11 octobre`,
    /// `28 septembre au 4 octobre`.
    static func dates(from first: String, through last: String) -> String {
        guard let start = Day(first), let end = Day(last)?.adding(6) else { return "" }
        let head = start.month == end.month ? (start.day == 1 ? "1er" : "\(start.day)") : day(start.text)
        return "\(head) au \(day(end.text))"
    }

    /// A key session's name and dose: `Seuil 3 × 10′`, `Côtes 6 × 45″`; a test or a first
    /// time says what it is.
    static func name(of key: Notebook.PlanKey) -> String {
        if key.role == .test { return "Test 1 200 m puis 3 600 m à fond" }
        if key.role == .first { return "1re fois : \(key.transition ?? "nouveauté")" }
        let name = Notebook.kinds[key.workout]?.name ?? key.workout
        guard let reps = key.reps, let seconds = key.repSeconds else { return name }
        return "\(name) \(reps)\u{00a0}×\u{00a0}\(length(seconds))"
    }

    /// How hard a key session goes and, unless left out, how it recovers:
    /// `De 4:12 à 4:24 /km, récupération 1′`.
    static func detail(of key: Notebook.PlanKey, recovery shown: Bool = true) -> String? {
        if key.role == .test { return nil }
        if key.role == .first { return "Sur la sortie longue" }
        var parts: [String] = []
        if let pace = key.paceS, pace.count == 2 {
            parts.append("De \(Numbers.pace(pace[1])) à \(Numbers.pace(pace[0]))\u{00a0}/km")
        } else if let rpe = key.rpe, rpe.count == 2 {
            parts.append("Effort \(Numbers.text(rpe[0], digits: 0)) à \(Numbers.text(rpe[1], digits: 0)) sur 10")
        } else {
            parts.append("Allure à calibrer")
        }
        if shown, let recovery = key.recoverySeconds, (key.reps ?? 0) > 1 {
            parts.append("récupération \(length(recovery))")
        }
        return parts.joined(separator: ", ")
    }

    /// Where a planned session stands in its cycle: its workout, its rank and the count of
    /// its kind in its phase, or the phase alone when it is the only one; a flagship is
    /// named as such.
    static func place(of session: Notebook.SessionKey) -> String {
        let phase = ofPhase(session.phase)
        if session.key.role == .flagship { return "Séance phare \(phase)" }
        let name = Notebook.kinds[session.key.workout]?.name ?? session.key.workout
        return session.count > 1 ? "\(name) \(session.rank) sur \(session.count) \(phase)" : "\(name) \(phase)"
    }

    /// A phase as the complement of a noun, with its article.
    static func ofPhase(_ phase: Notebook.SessionKey.Phase) -> String {
        switch phase {
        case .recovery: "de la récupération"
        case .development: "du développement"
        case .specific: "du spécifique"
        case .taper: "de l’affûtage"
        case .general: "de la préparation générale"
        case .rebuild: "de la reprise"
        case .unknown(let value): value
        }
    }

    /// A repetition's or a recovery's length: `10′`, `45″`, `1′30″`.
    static func length(_ seconds: Int) -> String {
        let minutes = seconds / 60, rest = seconds % 60
        if minutes == 0 { return "\(rest)″" }
        return rest == 0 ? "\(minutes)′" : "\(minutes)′\(String(format: "%02d", rest))″"
    }

    static func risk(_ risk: Notebook.PlanRisk) -> String {
        let value = Numbers.text(risk.value), reference = Numbers.text(risk.reference)
        switch risk.kind {
        case .windowShort: return "Fenêtre de \(value) semaines pour \(reference) au minimum."
        case .specificShort: return "Spécifique de \(value) semaines pour \(reference) demandées."
        case .timeBound: return "Le temps disponible plafonne le pic à \(value) km : la rampe aurait permis \(reference)."
        case .arrivalUnreached:
            let name = Notebook.kinds[risk.workout]?.name ?? risk.workout
            return "\(name) finit à \(value) cran\(risk.value > 1 ? "s" : "") de son arrivée."
        case .firstUnplaced: return "Une première fois exigée par la course ne trouve aucune semaine de construction avant l’affûtage."
        case .belowDomain: return "Plus haut volume tenu \(value) km, sous le domaine du gabarit (\(reference) km)."
        case .unknown(let value): return value
        }
    }

    static func next(of cycle: Notebook.PlanCycle) -> String {
        switch cycle.next {
        case .block: "Ensuite : le bloc suivant, écrit le dernier dimanche de celui-ci."
        case .recovery: "Ensuite : récupération après la course, puis préparation générale."
        case .general: "Ensuite : préparation générale."
        case .unknown(let value): value
        }
    }

    /// The phases of a run of weeks, in order, with their length.
    static func runs(of weeks: [Notebook.PlanWeek]) -> [(phase: Notebook.PlanWeek.Phase, count: Int)] {
        var found: [(phase: Notebook.PlanWeek.Phase, count: Int)] = []
        for week in weeks {
            if let last = found.last, last.phase == week.phase {
                found[found.count - 1].count += 1
            } else {
                found.append((week.phase, 1))
            }
        }
        return found
    }
}
