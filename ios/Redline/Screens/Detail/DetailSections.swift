import RedlineKit
import SwiftUI

/// The measures the comparison above does not hold, one per row on the paper: climb, average
/// heart rate when no limit compares it, peak heart rate, cadence. A heart rate carries its
/// zone only where the instance's bounds are known.
struct DetailFacts: View {
    let detail: Notebook.SessionView

    var body: some View {
        let fact = detail.fact
        let bounds = detail.zoneBounds
        let compared = detail.plan?.targets.hrCapBpm != nil
        let rows: [FactRow] = [
            fact.dplus.map { FactRow(label: "Dénivelé positif", value: "\(Int($0.rounded()))", unit: "m") },
            compared ? nil : fact.hrAvg.map { heart in
                FactRow(label: "FC moyenne", value: Numbers.text(heart, digits: 0), unit: "bpm",
                        zone: bounds.map { heartZone(heart, bounds: $0) })
            },
            fact.hrMax.map { FactRow(label: "FC maximale", value: Numbers.text($0, digits: 0), unit: "bpm") },
            fact.cadence.map { FactRow(label: "Cadence", value: Numbers.text($0, digits: 0), unit: "pas/min") },
        ].compactMap { $0 }
        if !rows.isEmpty {
            VStack(alignment: .leading, spacing: 0) {
                DetailHead(title: "Mesures")
                FactRows(rows: rows)
            }
        }
    }
}

/// What the athlete declared after the session, as recorded: effort and pleasure on their ten
/// points, each watched zone's pain on its own scale, the wake-up readings around the run. A
/// question still open is asked above, never shown here as a blank.
struct DetailFeelings: View {
    let detail: Notebook.SessionView

    var body: some View {
        let rows = self.rows
        if !rows.isEmpty {
            VStack(alignment: .leading, spacing: 0) {
                DetailHead(title: "Ressenti")
                FactRows(rows: rows)
            }
        }
    }

    private var rows: [FactRow] {
        let fact = detail.fact
        let several = detail.wake.zones.count > 1
        var rows: [FactRow] = []
        if let rpe = fact.rpe { rows.append(FactRow(label: "Effort (RPE)", value: Numbers.text(rpe), unit: "sur 10")) }
        for pain in fact.pains { rows.append(FactRow(label: "Douleur, \(pain.label)", value: Numbers.text(pain.value))) }
        if let enjoyment = fact.enjoyment {
            rows.append(FactRow(label: "Plaisir", value: Numbers.text(enjoyment), unit: "sur 10"))
        }
        for wake in detail.wake.zones {
            let who = several ? ", \(wake.label)" : ""
            if let before = wake.before {
                rows.append(FactRow(label: "Réveil du jour\(who)", value: Numbers.text(before)))
            }
            if let after = wake.after {
                rows.append(FactRow(label: "Réveil du lendemain\(who)", value: Numbers.text(after)))
            } else if detail.wake.afterDue {
                rows.append(FactRow(label: "Réveil du lendemain\(who)", value: nil, unit: "à noter au réveil"))
            }
        }
        return rows
    }
}

/// One measure on a row: its name, then its figure and unit on the trailing edge; a missing
/// figure says what stands in its place.
struct FactRow: Identifiable {
    let label: String
    let value: String?
    var unit: String?
    var zone: Int?
    /// What qualifies the measure, under its name.
    var note: String?
    var id: String { label }
}

/// Measures aligned on the paper: names on the leading edge, figures on the trailing one.
struct FactRows: View {
    let rows: [FactRow]

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(rows) { row in
                HStack(alignment: .firstTextBaseline, spacing: Space.s) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(row.label).textRole(.secondary).foregroundStyle(Palette.muted)
                        if let note = row.note, !note.isEmpty {
                            Text(note).textRole(.caption).foregroundStyle(Palette.muted)
                        }
                    }
                    Spacer(minLength: Space.xs)
                    if let zone = row.zone { ZoneChip(zone: zone) }
                    if let value = row.value {
                        Text(value).figure(.inline).foregroundStyle(Palette.ink)
                    }
                    if let unit = row.unit { Text(unit).textRole(.secondary).foregroundStyle(Palette.muted) }
                }
                .padding(.vertical, Space.xs)
                .frame(minHeight: 36)
                .accessibilityElement(children: .combine)
            }
        }
    }
}

/// Planned against done, high on the page: each limit or target on its rail with the
/// measure, a crossing said once beside its figure with the signed difference and its unit;
/// then the coach's instruction in its own words, a long one behind a single disclosure. An
/// instruction alone is shown alone, under its name. The course itself is the head's strip.
struct DetailPlanSection: View {
    let detail: Notebook.SessionView
    @State private var open = false

    var body: some View {
        if let plan = detail.plan {
            let rows = LimitRows(targets: plan.targets, fact: detail.runFact).map(Self.measured)
            if let rows {
                VStack(alignment: .leading, spacing: Space.s) {
                    DetailHead(title: "Prévu et réalisé")
                    rows
                    if let note = plan.note { instruction(note, titled: false) }
                }
            } else if let note = plan.note {
                VStack(alignment: .leading, spacing: 0) {
                    DetailHead(title: "La consigne")
                    instruction(note, titled: true)
                }
            }
        }
    }

    /// The coach's instruction, whole: on the page when short, behind one disclosure when long.
    @ViewBuilder private func instruction(_ note: String, titled: Bool) -> some View {
        let text = Text(note).textRole(.body).foregroundStyle(Palette.ink).lineSpacing(4)
            .textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
        if note.count <= 240 {
            if titled {
                text
            } else {
                VStack(alignment: .leading, spacing: Space.xxs) {
                    Text("La consigne").textRole(.caption).foregroundStyle(Palette.muted)
                    text
                }
                .padding(.top, Space.xs)
            }
        } else {
            DisclosureGroup(isExpanded: $open) {
                text.padding(.top, Space.xs)
            } label: {
                Text(open ? "La consigne" : "Lire la consigne").textRole(.body)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .tint(Palette.ink)
        }
    }

    /// The rows with what a measure says: a crossing adds its signed difference and unit, a
    /// limit without a measure says it has none.
    private static func measured(_ limits: LimitRows) -> LimitRows {
        LimitRows(rows: limits.rows.map { row in
            guard let mark = row.cap ?? row.target else { return row }
            guard let fill = row.fill else {
                return LimitRows.Row(label: row.label, low: row.low, cap: row.cap, target: row.target, band: row.band,
                                     fill: nil, value: "–", sub: "\(row.sub), pas de mesure")
            }
            guard row.crossed else { return row }
            let gap = fill - mark
            let difference = switch row.label {
            case "Durée": "+\(Int(gap.rounded()))′"
            case "FC moy.": "+\(Int(gap.rounded()))\u{00a0}bpm"
            default: "+\(Numbers.text(gap, digits: 2))\u{00a0}km"
            }
            return LimitRows.Row(label: row.label, low: row.low, cap: row.cap, target: row.target, band: row.band,
                                 fill: fill, value: row.value, sub: "\(row.sub), \(difference)")
        })
    }
}

extension Notebook.SessionView {
    /// The detail's fact read as a run's fact, for the planned-and-done rows.
    var runFact: Notebook.Fact {
        Notebook.Fact(observationId: fact.observationId, kind: fact.kind, date: fact.date, km: fact.km,
                      durationMin: fact.durationMin, hrAvg: fact.hrAvg, rpe: fact.rpe, pains: fact.pains,
                      enjoyment: fact.enjoyment, dplus: fact.dplus, startedAt: fact.startedAt, over: fact.over)
    }
}

/// Time in each zone, as bars in the zone's shade under its `Z1`–`Z5` label, with its share.
/// The label and figure columns follow the text size.
struct DetailZones: View {
    let detail: Notebook.SessionView
    @ScaledMetric(relativeTo: .footnote) private var labelWidth: CGFloat = 56
    @ScaledMetric(relativeTo: .body) private var valueWidth: CGFloat = 56

    var body: some View {
        if let zones = detail.zones {
            let seconds = zones.seconds, total = max(seconds.reduce(0, +), 1), top = max(seconds.max() ?? 1, 1)
            let bounds = detail.zoneBounds ?? []
            VStack(alignment: .leading, spacing: Space.xs) {
                DetailHead(title: "Temps par zone", aside: zones.max.map { "FC max estimée \($0)" })
                ForEach(Array(seconds.enumerated()), id: \.offset) { index, value in
                    let zone = index + 1, share = Int((100 * Double(value) / Double(total)).rounded())
                    HStack(spacing: Space.xs) {
                        VStack(alignment: .leading, spacing: 1) {
                            ZoneChip(zone: zone)
                            Text(span(zone, bounds)).font(.caption2).foregroundStyle(Palette.muted)
                        }
                        .frame(width: labelWidth, alignment: .leading)
                        GeometryReader { geometry in
                            RoundedRectangle(cornerRadius: Radius.mark).fill(ZoneShade.color(zone))
                                .frame(width: max(geometry.size.width * Double(value) / Double(top), value > 0 ? 2 : 0))
                        }
                        .frame(height: 12)
                        VStack(alignment: .trailing, spacing: 1) {
                            Text(Numbers.minutes(Double(value))).figure(.inline).foregroundStyle(Palette.ink)
                            Text(value > 0 && share == 0 ? "< 1 %" : "\(share) %").font(.caption2).foregroundStyle(Palette.muted)
                        }
                        .frame(width: valueWidth, alignment: .trailing)
                    }
                    .accessibilityElement(children: .combine)
                }
            }
            .dynamicTypeSize(...DynamicTypeSize.accessibility2)
        }
    }

    private func span(_ zone: Int, _ bounds: [Int]) -> String {
        guard bounds.count >= 4 else { return "" }
        switch zone {
        case 1: return "< \(bounds[0])"
        case 5: return "> \(bounds[3])"
        default: return "\(bounds[zone - 2])–\(bounds[zone - 1])"
        }
    }
}

/// The previous session of the same kind, side by side with this one.
struct DetailPrevious: View {
    let detail: Notebook.SessionView

    var body: some View {
        if let before = detail.previous {
            let fact = detail.fact, reps = detail.reps ?? []
            let number = { (value: Double?, digits: Int) in value.map { Numbers.text($0, digits: digits) } ?? "—" }
            let repDplus = reps.isEmpty ? nil : Int((Double(reps.reduce(0) { $0 + $1.dplus }) / Double(reps.count)).rounded())
            let beats = reps.compactMap(\.hr)
            let repBeat = beats.isEmpty ? nil : Int((Double(beats.reduce(0, +)) / Double(beats.count)).rounded())
            let then = Dictionary(before.pains.map { ($0.zone, $0.value) }, uniquingKeysWith: { first, _ in first })
            var rows: [(String, String, String)] = []
            if detail.quality, let now = repDplus, let old = before.repDplus { rows.append(("Montée par rép.", "+\(now) m", "+\(old) m")) }
            if detail.quality, let now = repBeat, let old = before.repHr { rows.append(("FC moy des rép.", "\(now)", "\(old)")) }
            if !detail.quality {
                rows.append(("Distance", number(fact.km, 1), number(before.km, 1)))
                rows.append(("FC moyenne", number(fact.hrAvg, 0), number(before.hrAvg, 0)))
            }
            // A feeling not declared yet is asked above, not compared here.
            if fact.rpe != nil { rows.append(("Effort (RPE)", number(fact.rpe, 1), number(before.rpe, 1))) }
            for pain in fact.pains { rows.append(("Douleur \(pain.label)", number(pain.value, 1), number(then[pain.zone], 1))) }
            if fact.enjoyment != nil { rows.append(("Plaisir", number(fact.enjoyment, 1), number(before.enjoyment, 1))) }
            let title = detail.quality ? "Le seuil précédent"
                : detail.kind == "long" ? "La sortie longue précédente" : "La séance précédente du même type"
            return AnyView(VStack(alignment: .leading, spacing: 0) {
                DetailHead(title: title)
                Grid(alignment: .leading, horizontalSpacing: Space.s, verticalSpacing: Space.xs) {
                    GridRow {
                        Text("")
                        Text(shortDate(detail.date)).font(TextRole.caption.font.weight(.semibold)).foregroundStyle(Palette.ink)
                        Text(shortDate(before.date)).font(TextRole.caption.font.weight(.semibold)).foregroundStyle(Palette.muted)
                    }
                    ForEach(rows, id: \.0) { label, now, old in
                        GridRow {
                            Text(label).textRole(.secondary).foregroundStyle(Palette.muted)
                            Text(now).figure(.inline).foregroundStyle(Palette.ink)
                            Text(old).figure(.inline, .planned).foregroundStyle(Palette.muted)
                        }
                    }
                }
                if detail.quality, let now = repDplus, let old = before.repDplus,
                   abs(Double(now - old)) > 0.2 * Double(max(now, old)) {
                    Text("Côte \(now > old ? "plus raide" : "moins raide") que la dernière fois : les allures ne se comparent pas d’une côte à l’autre.")
                        .textRole(.caption).foregroundStyle(Palette.muted).padding(.top, Space.xs)
                }
            })
        }
        return AnyView(EmptyView())
    }
}

/// `06/10` from an API day.
func shortDate(_ text: String) -> String {
    Day(text).map { String(format: "%02d/%02d", $0.day, $0.month) } ?? text
}

/// `S01` from an ISO week (`2030-W01`): a week on a chart's axis, the French « semaine ».
func weekLabel(_ week: String) -> String {
    "S\(week.suffix(2))"
}

/// The weather at the start and the shoes worn, each on its row when it is known.
struct DetailConditions: View {
    let detail: Notebook.SessionView

    var body: some View {
        var rows: [FactRow] = []
        if let weather = detail.weather, let temp = weather.temp {
            rows.append(FactRow(label: "Météo au départ", value: Numbers.text(temp, digits: 0), unit: "°C",
                                note: [weather.conditions, weather.feelsLike.map { "ressenti \(Numbers.text($0, digits: 0)) °C" },
                                       weather.wbgt.map { "WBGT \(Numbers.text($0, digits: 0))" }]
                                    .compactMap { $0 }.joined(separator: ", ")))
        } else if let wbgt = detail.weather?.wbgt {
            rows.append(FactRow(label: "Météo au départ", value: Numbers.text(wbgt, digits: 0), unit: "°C WBGT"))
        }
        if let gear = detail.gear {
            let wear = gear.status == "retired" ? "retirée" : gear.retireAtKm.map { "contrôle à \(Numbers.text($0, digits: 0)) km" }
            rows.append(FactRow(label: "Chaussures", value: "\(gear.km)", unit: "km",
                                note: [gear.name, wear].compactMap { $0 }.joined(separator: ", ")))
        }
        return Group {
            if !rows.isEmpty {
                VStack(alignment: .leading, spacing: 0) {
                    DetailHead(title: "Conditions")
                    FactRows(rows: rows)
                }
            }
        }
    }
}

/// The session's week: its kilometres against the target, and what comes next.
struct DetailWeek: View {
    let detail: Notebook.SessionView

    var body: some View {
        let week = detail.week
        VStack(alignment: .leading, spacing: Space.xs) {
            DetailHead(title: "Dans la semaine", aside: "semaine \(Int(week.week.suffix(2)) ?? 0)" + (week.current ? "" : ", close"))
            HStack(alignment: .firstTextBaseline, spacing: Space.xs) {
                Text(Numbers.text(week.kmDone)).figure(.large).foregroundStyle(Palette.ink)
                Text(week.kmTarget.map { "sur ~\(Numbers.text($0, digits: 0)) km" } ?? "km").textRole(.secondary).foregroundStyle(Palette.muted)
            }
            if let target = week.kmTarget, target > 0 {
                Capsule().fill(Palette.ghost).frame(height: 6)
                    .overlay(alignment: .leading) {
                        GeometryReader { Capsule().fill(Palette.data).frame(width: $0.size.width * min(week.kmDone / target, 1)) }
                    }
            }
            Text("\(week.runsDone) sortie\(week.runsDone > 1 ? "s" : "")" + (week.runsPlanned > 0 ? " sur \(week.runsPlanned)" : ""))
                .textRole(.caption).foregroundStyle(Palette.muted)
            if let next = week.next {
                HStack(spacing: Space.xs) {
                    FamilyBadges(families: next.families.map { Family(kind: $0.first ?? "", workout: $0.dropFirst().first) }, small: true)
                    Text("Ensuite : \(next.titles.joined(separator: " + "))").textRole(.secondary)
                    Spacer(minLength: Space.xs)
                    Text(shortDate(next.date)).textRole(.caption).foregroundStyle(Palette.muted)
                }
                .padding(.top, Space.xs)
            }
        }
    }
}
