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

    /// A phase as a heading: `Développement`, `Préparation générale`.
    static func phaseTitle(_ phase: Notebook.PlanWeek.Phase) -> String {
        switch phase {
        case .general: "Préparation générale"
        case .unknown(let value): value
        default: self.phase(phase).capitalized(with: french)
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

    /// A key session's name and dose: `Seuil 3 × 10′`, `Côtes 6 × 45″`, or its blocks in
    /// short: `Séance mixte 8′ + 3 × 3′ + 5 × 1′`; a test or a first time says what it is.
    static func name(of key: Notebook.PlanKey) -> String {
        if key.role == .test { return "Test 1 200 m puis 3 600 m à fond" }
        if key.role == .first { return "1re fois : \(key.transition ?? "nouveauté")" }
        let name = Notebook.kinds[key.workout]?.name ?? key.workout
        if let blocks = key.blocks, !blocks.isEmpty {
            return "\(name) " + blocks.map(short).joined(separator: " + ")
        }
        guard let reps = key.reps, let seconds = key.repSeconds else { return name }
        return "\(name) \(reps)\u{00a0}×\u{00a0}\(length(seconds))"
    }

    /// The portion a week's long run ends on: its last kilometres at their pace band, or
    /// rising to it; at its effort in words before a calibration renders the band.
    static func portion(of week: Notebook.PlanWeek) -> String? {
        guard let km = week.segmentKm, let domain = week.segmentDomain else { return nil }
        let effort: String
        if let pace = week.segmentPaceS, pace.count == 2 {
            effort = week.segmentRising
                ? "jusqu’à \(Numbers.pace(pace[1]))–\(Numbers.pace(pace[0]))\u{00a0}/km"
                : "de \(Numbers.pace(pace[1])) à \(Numbers.pace(pace[0]))\u{00a0}/km"
        } else {
            switch domain {
            case .steady: effort = "en allure soutenue"
            case .firstThreshold: effort = week.segmentRising ? "jusqu’au premier seuil" : "au premier seuil"
            case .effortMarathon: effort = week.segmentRising ? "jusqu’à l’allure marathon" : "à l’allure marathon"
            case .effortHalf: effort = week.segmentRising ? "jusqu’à l’allure semi" : "à l’allure semi"
            case .goalPace: effort = week.segmentRising ? "jusqu’à l’allure objectif" : "à l’allure objectif"
            case .unknown(let value): effort = value
            }
        }
        let distance = Numbers.text(km)
        return week.segmentRising
            ? "Finir en progressif sur les \(distance) derniers km, \(effort)"
            : "Dont les \(distance) derniers km \(effort)"
    }

    /// A block in short: `3 × 3′`, `12 × 1′`, `2 × (9′ + 5′)`.
    static func short(_ block: Notebook.PlanBlock) -> String {
        let segments = block.segments.map { stretch($0.seconds, $0.metres) }
        let inner = segments.joined(separator: " + ")
        if block.repeat <= 1 { return inner }
        let shown = segments.count > 1 ? "(\(inner))" : inner
        return "\(block.repeat)\u{00a0}×\u{00a0}\(shown)"
    }

    /// Each block of a session served in blocks, one line each: what it runs, how fast,
    /// how it recovers: `3 × 3′ de 4:18 à 4:29 /km, récupération 1′30″ trottinée`.
    static func blockLines(of key: Notebook.PlanKey) -> [String] {
        (key.blocks ?? []).map { block in
            let segments = block.segments.map { segment -> String in
                var line = stretch(segment.seconds, segment.metres) + " " + effort(segment.domain, segment.paceS)
                if let recovery = segment.recovery {
                    line += ", récupération \(stretch(recovery.seconds, recovery.metres)) \(recovered(recovery))"
                }
                return line
            }
            let inner = segments.joined(separator: " puis ")
            return block.repeat <= 1 ? inner : "\(block.repeat)\u{00a0}×\u{00a0}\(segments.count > 1 ? "(\(inner))" : inner)"
        }
    }

    /// A stretch's length, in time or distance: `10′`, `400 m`, `3 km`.
    static func stretch(_ seconds: Int?, _ metres: Int?) -> String {
        if let seconds { return length(seconds) }
        guard let metres else { return "" }
        return metres >= 1000 && metres % 1000 == 0 ? "\(metres / 1000)\u{00a0}km" : "\(metres)\u{00a0}m"
    }

    /// How fast a segment goes: its pace band once calibrated, else its effort in words.
    static func effort(_ domain: Notebook.PlanSegment.Domain, _ pace: [Double]?) -> String {
        if let pace, pace.count == 2 {
            return "de \(Numbers.pace(pace[1])) à \(Numbers.pace(pace[0]))\u{00a0}/km"
        }
        switch domain {
        case .steady: return "en allure soutenue"
        case .firstThreshold: return "au premier seuil"
        case .effortMarathon: return "à l’allure marathon"
        case .effortHalf: return "à l’allure semi"
        case .effort10k: return "à l’allure 10 km"
        case .effort5k: return "à l’allure 5 km"
        case .effort3k: return "à l’allure 3 km"
        case .goalPace: return "à l’allure objectif"
        case .byDuration: return "à l’effort de sa durée"
        case .sprint: return "en sprint relâché"
        case .unknown(let value): return value
        }
    }

    /// How a recovery is run: jogged, walked, or floated at its pace.
    static func recovered(_ recovery: Notebook.PlanRecovery) -> String {
        switch recovery.kind {
        case .jog: return "trottinée"
        case .walk: return "en marchant"
        case .float:
            if let pace = recovery.paceS, pace.count == 2 {
                return "sans arrêt, de \(Numbers.pace(pace[1])) à \(Numbers.pace(pace[0]))\u{00a0}/km"
            }
            return "sans arrêt"
        case .unknown(let value): return value
        }
    }

    /// How hard a key session goes and, unless left out, how it recovers:
    /// `De 4:12 à 4:24 /km, récupération 1′`.
    static func detail(of key: Notebook.PlanKey, recovery shown: Bool = true) -> String? {
        if key.role == .test { return nil }
        if key.role == .first { return "Sur la sortie longue" }
        if key.blocks != nil {
            // Each block carries its own paces: the session says only the effort it aims at.
            guard let rpe = key.rpe, rpe.count == 2 else { return nil }
            return "Effort \(Numbers.text(rpe[0])) à \(Numbers.text(rpe[1])) sur 10"
        }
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
        case .firstUnplaced: return "Une première fois exigée par la course ne trouve aucune semaine de construction avant l’affûtage."
        case .belowDomain: return "Plus haut volume tenu \(value) km, sous le domaine du gabarit (\(reference) km)."
        case .rampBound: return "La montée progressive plafonne le pic à \(value) km : le gabarit aurait permis \(reference)."
        case .noSessionType: return "Une qualité ne trouve aucun type de séance au catalogue."
        case .fewRuns: return "\(value) sorties par semaine, sous les \(reference) que la méthode demande au moins."
        case .runsAboveDays: return "\(value) sorties déclarées pour \(reference) jours ouverts : la semaine suit les jours."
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
