import Charts
import RedlineKit
import SwiftUI

/// The race plan, on paper: a pace to explore, the passages timed at it with the forecast
/// at each, then the course: its profile with the main climbs numbered, and the climbs.
struct RacePlanScreen: View {
    let session: NotebookSession

    var body: some View {
        NotebookScreen(title: "Plan de course", session: session, model: ScreenModel(.racePlan)) { view in
            Kicker(text: Self.context(view.plan))
        } content: { view in
            RacePlanContent(view: view)
        }
    }

    /// The measured length and climb, and the start: « 42,2 km, D+ 905 m, départ 9 h ».
    static func context(_ plan: Notebook.RacePlan) -> String {
        ["\(Numbers.text(plan.lengthKm)) km", "D+ \(Int(plan.dplusM.rounded())) m",
         plan.start.flatMap(Numbers.clock).map { "départ \($0)" }].compactMap { $0 }.joined(separator: ", ")
    }
}

private struct RacePlanContent: View {
    let view: Notebook.RacePlanView
    /// A pace being explored: it retimes everything here and records nothing.
    @State private var explored: Double?

    private var plan: Notebook.RacePlan { view.plan }
    private var pace: Double? { explored ?? plan.paceSPerKm }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.section) {
            if let pace, let agreed = plan.paceSPerKm {
                PaceStepper(pace: pace, agreed: agreed) { explored = $0 }
                passages(pace)
            } else {
                Text("Allure à choisir avec le coach : les temps de passage viendront ensuite.")
                    .textRole(.secondary).foregroundStyle(Palette.muted)
            }
            course
        }
        .padding(.bottom, Space.l)
    }

    /// In large, the time on the watch since the start; the time of day comes after
    /// « vers », so a passage never reads as two clocks.
    private func passages(_ pace: Double) -> some View {
        let timed = plan.passages(pace: pace)
        return VStack(alignment: .leading, spacing: 0) {
            SectionTitle(text: "Passages", meta: "temps de course")
            ForEach(Array(timed.enumerated()), id: \.offset) { index, passage in
                PassageRow(plan: plan, passage: passage, hour: hour(of: passage, at: index))
            }
            VStack(alignment: .leading, spacing: Space.xs) {
                if let finish = timed.last {
                    Text("Arrivée 9 fois sur 10 entre \(Numbers.hours(finish.nineInTen.lowerBound)) et \(Numbers.hours(finish.nineInTen.upperBound)) de course. Nuit, fatigue et terrain technique ne sont pas modélisés.")
                }
                if let basis { Text(basis) }
                if let opens = forecastOpens {
                    Text("La météo de chaque passage arrive vers le \(opens.spelled(weekday: false)).")
                }
            }
            .textRole(.caption).foregroundStyle(Palette.muted).padding(.top, Space.xs)
        }
    }

    /// What the times and the carbohydrates rest on, when the plan states it.
    private var basis: String? {
        let parts = [plan.stopMinutes > 0 ? "\(Numbers.text(plan.stopMinutes))\u{00a0}min d’arrêt par ravito" : nil,
                     plan.carbsGH.map { "glucides comptés à \($0)\u{00a0}g/h" }].compactMap { $0 }
        return parts.isEmpty ? nil : parts.joined(separator: ", ").capitalizedFirst + "."
    }

    /// Before the forecast reaches the race day, when it will; nothing once it is there.
    private var forecastOpens: Day? {
        guard view.weather == nil, let start = plan.start else { return nil }
        return Day(String(start.prefix(10)))?.adding(-15)
    }

    /// The forecast at the passage's own hour; none when the explored pace moves it past the
    /// hours the forecast covers.
    private func hour(of passage: Notebook.RacePlan.TimedPassage, at index: Int) -> Notebook.PassageHour? {
        guard let weather = view.weather, index < weather.count, let key = plan.forecastHour(after: passage.hours) else { return nil }
        return weather[index].first { $0.time == key }
    }

    private var course: some View {
        VStack(alignment: .leading, spacing: Space.s) {
            SectionTitle(text: "Parcours", meta: Self.source(plan.source))
            CourseProfile(plan: plan)
            if !plan.climbs.isEmpty { ClimbList(plan: plan, pace: pace) }
            Text(courseFacts).textRole(.caption).foregroundStyle(Palette.muted)
        }
    }

    private static func source(_ source: Notebook.RacePlan.Source) -> String? {
        switch source {
        case .ign: "relief IGN"
        case .gpx: "trace GPX"
        case .unknown: nil
        }
    }

    /// What the context line does not say: the uncertainty of the climb and the descent.
    private var courseFacts: String {
        let climb = plan.dplusBandM.flatMap { $0.count == 2 && $0[0] < $0[1] ? $0 : nil }
            .map { "D+ entre \(Int($0[0].rounded())) et \(Int($0[1].rounded())) m selon le lissage" }
        return [climb, "D− \(Int(plan.dminusM.rounded())) m"].compactMap { $0 }.joined(separator: ", ") + "."
    }
}

/// The pace explored, five seconds at a time, between two buttons of the same width; at
/// the accessibility sizes the figure stands above them. Under it, at rest, that the pace is
/// the one agreed and that trying another records nothing; once changed, that this is a
/// simulation, and the way back. Both lines take the room of the longer, so nothing moves.
private struct PaceStepper: View {
    let pace: Double
    let agreed: Double
    /// The pace to explore; nil returns to the agreed one.
    let change: (Double?) -> Void
    private let step = 5.0
    @Environment(\.dynamicTypeSize) private var typeSize
    @ScaledMetric(relativeTo: .subheadline) private var buttonWidth: CGFloat = 92

    private var exploring: Bool { pace != agreed }

    var body: some View {
        VStack(spacing: Space.s) {
            Group {
                if typeSize.isAccessibilitySize {
                    VStack(spacing: Space.s) {
                        figure
                        HStack { slower; Spacer(minLength: Space.m); faster }
                    }
                } else {
                    HStack(spacing: Space.s) {
                        slower
                        figure.frame(maxWidth: .infinity)
                        faster
                    }
                }
            }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(exploring ? "Allure simulée" : "Allure retenue")
            .accessibilityValue("\(Numbers.pace(pace)) par kilomètre")
            .accessibilityAdjustableAction { direction in
                switch direction {
                case .increment: change(max(150, pace - step))
                case .decrement: change(pace + step)
                @unknown default: break
                }
            }
            Text("par km, à plat équivalent").textRole(.caption).foregroundStyle(Palette.muted)
                .padding(.top, -Space.xs)
                .accessibilityHidden(true)
            status
        }
        .padding(Space.m)
        .background(Palette.panel, in: .rect(cornerRadius: Radius.surface))
        .sensoryFeedback(.selection, trigger: pace)
    }

    private var figure: some View {
        Text(Numbers.pace(pace)).figure(.large).monospacedDigit()
            .contentTransition(.numericText(value: pace))
            .animation(.snappy, value: pace)
    }

    /// The two states in one place, the hidden one keeping its room.
    private var status: some View {
        ZStack {
            Text("Allure retenue avec le coach. Essaie une autre allure : rien ne sera enregistré.")
                .opacity(exploring ? 0 : 1)
                .accessibilityHidden(exploring)
            VStack(spacing: Space.xxs) {
                Text("Simulation, rien n’est enregistré.")
                Button("Revenir à \(Numbers.pace(agreed))") { change(nil) }
                    .font(TextRole.caption.font.weight(.semibold))
                    .foregroundStyle(Palette.ink)
                    .frame(minHeight: 44)
                    .disabled(!exploring)
            }
            .opacity(exploring ? 1 : 0)
            .accessibilityHidden(!exploring)
        }
        .textRole(.caption)
        .foregroundStyle(Palette.muted)
        .multilineTextAlignment(.center)
        .frame(maxWidth: .infinity)
    }

    private var slower: some View { button("Plus lent") { change(pace + step) } }
    private var faster: some View { button("Plus vite") { change(max(150, pace - step)) } }

    /// A capsule of a fixed width, so that both sides match whatever their words.
    private func button(_ label: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Text(label).font(TextRole.secondary.font.weight(.semibold)).lineLimit(1).minimumScaleFactor(0.8)
                .foregroundStyle(Palette.ink)
                .frame(width: buttonWidth, height: 44)
                .background(Palette.ghost, in: .capsule)
                .contentShape(.capsule)
        }
        .buttonStyle(.plain)
    }
}

/// Two columns while the text is small: what a row names on the left, its figure on the
/// right, flush with the edge. At the accessibility sizes the figure goes under the words,
/// aligned with them.
private struct PlanColumns<Leading: View, Trailing: View>: View {
    @ViewBuilder let leading: Leading
    @ViewBuilder let trailing: Trailing
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        if typeSize.isAccessibilitySize {
            VStack(alignment: .leading, spacing: Space.xxs) {
                leading
                trailing
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        } else {
            HStack(alignment: .firstTextBaseline) {
                leading
                Spacer(minLength: Space.xs)
                trailing.multilineTextAlignment(.trailing)
            }
        }
    }
}

/// An aid station or the finish as a split: its name and kilometre, the time since the start
/// in large; under them the time of day, the carbohydrates of the stretch and the likely
/// band; then the forecast at that hour.
private struct PassageRow: View {
    let plan: Notebook.RacePlan
    let passage: Notebook.RacePlan.TimedPassage
    let hour: Notebook.PassageHour?

    var body: some View {
        let carbs = passage.carbs.map { "≈ \(Int(($0 / 5).rounded()) * 5) g de glucides \(passage.finish ? "au dernier tronçon" : "au tronçon")" }
        let name = Text(passage.name).font(TextRole.body.font.weight(.semibold))
        let km = Text("km \(Numbers.text(passage.km, digits: 1))").font(TextRole.caption.font).foregroundStyle(Palette.muted)
        VStack(alignment: .leading, spacing: Space.xxs) {
            PlanColumns {
                Text("\(name)  \(km)")
            } trailing: {
                Text(Numbers.hours(passage.hours)).figure(.medium)
            }
            PlanColumns {
                Text(clock.map { "vers \($0)" } ?? "").textRole(.caption).foregroundStyle(Palette.muted)
            } trailing: {
                Text("\(Numbers.hours(passage.likely.lowerBound)) – \(Numbers.hours(passage.likely.upperBound))")
                    .textRole(.caption).monospacedDigit().foregroundStyle(Palette.muted)
            }
            if let carbs { Text(carbs).textRole(.caption).foregroundStyle(Palette.muted) }
            if let hour {
                let sky = Sky(hour)
                HStack(alignment: .firstTextBaseline, spacing: Space.xs) {
                    SkySymbol(sky: sky).font(.footnote)
                    Text("\(hour.temp)°, ressenti \(hour.feels)°, \(sky.word), vent \(hour.wind) km/h")
                        .textRole(.caption).foregroundStyle(Palette.ink)
                }
                .padding(.top, 2)
            }
        }
        .padding(.vertical, Space.s)
        .accessibilityElement(children: .combine)
    }

    /// The time of day of the passage, said as the next day when it falls after midnight.
    private var clock: String? { plan.clock(after: passage.hours) }
}

/// The altitude along the course from the plan's own samples, at their real distances: a
/// thin ink trace, the main climbs drawn heavier and numbered as in the list beneath. Too
/// few valid samples, or a flat course, draw nothing.
private struct CourseProfile: View {
    let plan: Notebook.RacePlan

    private struct Sample: Identifiable {
        let km: Double
        let m: Double
        var id: Double { km }
    }

    /// The samples kept: two finite values each, the kilometres rising strictly.
    private var samples: [Sample] {
        var kept: [Sample] = []
        for point in plan.profile where point.count >= 2 && point[0].isFinite && point[1].isFinite && point[0] >= 0 {
            if let last = kept.last, point[0] <= last.km { continue }
            kept.append(Sample(km: point[0], m: point[1]))
        }
        return kept
    }

    var body: some View {
        let samples = samples
        let heights = samples.map(\.m)
        // A course within ten metres of flat has no shape to draw: the figures say it.
        if samples.count >= 3, let first = samples.first, let last = samples.last, last.km > first.km,
           let low = heights.min(), let high = heights.max(), high - low >= 10 {
            chart(samples, kms: first.km...last.km)
        }
    }

    private func chart(_ samples: [Sample], kms: ClosedRange<Double>) -> some View {
        let low = samples.map(\.m).min() ?? 0, high = samples.map(\.m).max() ?? 0
        let pad = max((high - low) * 0.15, 20)
        let climbs = plan.mainClimbs.enumerated().compactMap { index, climb -> (Int, [Sample])? in
            let start = max(climb.startKm, kms.lowerBound), end = min(climb.endKm, kms.upperBound)
            guard end > start else { return nil }
            let inner = samples.filter { $0.km > start && $0.km < end }
            return (index + 1, [Sample(km: start, m: Self.height(samples, at: start))] + inner
                    + [Sample(km: end, m: Self.height(samples, at: end))])
        }
        let peak = samples.max { $0.m < $1.m }
        return Chart {
            ForEach(samples) { sample in
                LineMark(x: .value("km", sample.km), y: .value("m", sample.m), series: .value("trace", "course"))
                    .foregroundStyle(Palette.ink.opacity(0.55))
                    .lineStyle(StrokeStyle(lineWidth: 1.25, lineJoin: .round))
            }
            ForEach(climbs, id: \.0) { number, points in
                ForEach(points) { point in
                    LineMark(x: .value("km", point.km), y: .value("m", point.m), series: .value("trace", "climb \(number)"))
                        .foregroundStyle(Palette.ink)
                        .lineStyle(StrokeStyle(lineWidth: 2.5, lineCap: .round, lineJoin: .round))
                }
                if let top = points.max(by: { $0.m < $1.m }) {
                    PointMark(x: .value("km", top.km), y: .value("m", top.m))
                        .symbolSize(0)
                        .annotation(position: .top, spacing: 4,
                                    overflowResolution: .init(x: .fit(to: .chart), y: .fit(to: .chart))) {
                            Text("\(number)").font(TextRole.caption.font.weight(.bold)).monospacedDigit()
                                .foregroundStyle(Palette.ink)
                        }
                }
            }
        }
        .chartXScale(domain: kms)
        .chartYScale(domain: (low - pad)...(high + pad))
        .chartXAxis {
            AxisMarks(values: .automatic(desiredCount: 4)) { value in
                AxisTick(length: 4).foregroundStyle(Palette.faint)
                AxisValueLabel {
                    if let km = value.as(Double.self) { Text("km \(Numbers.text(km, digits: 0))") }
                }
                .font(.caption2).foregroundStyle(Palette.muted)
            }
        }
        .chartYAxis {
            AxisMarks(position: .trailing, values: low == high ? [low] : [low, high]) { value in
                AxisGridLine().foregroundStyle(Palette.grid)
                AxisValueLabel {
                    if let m = value.as(Double.self) { Text("\(Int(m.rounded())) m") }
                }
                .font(.caption2).foregroundStyle(Palette.muted)
            }
        }
        .chartPlotStyle { $0.clipped() }
        .frame(height: 132)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Self.spoken(low: low, high: high, peak: peak, climbs: climbs.count))
    }

    /// The altitude between two kept samples.
    private static func height(_ samples: [Sample], at km: Double) -> Double {
        guard let after = samples.firstIndex(where: { $0.km >= km }) else { return samples.last?.m ?? 0 }
        guard after > 0 else { return samples[0].m }
        let (a, b) = (samples[after - 1], samples[after])
        return a.m + (b.m - a.m) * (km - a.km) / (b.km - a.km)
    }

    private static func spoken(low: Double, high: Double, peak: Sample?, climbs: Int) -> String {
        var words = "Profil du parcours, de \(Int(low.rounded())) à \(Int(high.rounded())) mètres d’altitude"
        if let peak, high > low { words += ", point haut au kilomètre \(Numbers.text(peak.km, digits: 0))" }
        if climbs > 0 { words += ", \(climbs) côte\(climbs > 1 ? "s" : "") principale\(climbs > 1 ? "s" : "") numérotée\(climbs > 1 ? "s" : "")" }
        return words
    }
}

/// The main climbs, numbered as on the profile: where, how much, how steep at worst, and
/// when the foot comes at the explored pace. The bumps are only counted.
private struct ClimbList: View {
    let plan: Notebook.RacePlan
    let pace: Double?

    var body: some View {
        let main = plan.mainClimbs, bumps = plan.climbs.filter { !$0.main }
        VStack(alignment: .leading, spacing: 0) {
            ForEach(Array(main.enumerated()), id: \.offset) { index, climb in
                row(climb, number: index + 1)
            }
            if !bumps.isEmpty {
                let gain = bumps.reduce(0) { $0 + $1.gainM }
                Text("\(main.isEmpty ? "" : "Et ")\(bumps.count) bosse\(bumps.count > 1 ? "s" : "") plus courte\(bumps.count > 1 ? "s" : "") : +\(Int(gain.rounded())) m en tout.".capitalizedFirst)
                    .textRole(.caption).foregroundStyle(Palette.muted).padding(.top, Space.xs)
            }
        }
    }

    /// The climb's number is bare, as on the profile, set apart from where it starts.
    private func row(_ climb: Notebook.RouteClimb, number: Int) -> some View {
        let length = climb.endKm - climb.startKm
        let steep = climb.steepestPct >= climb.gradePct + 2
            ? ", jusqu’à \(Int(climb.steepestPct.rounded())) % sur \(Int((climb.steepestM / 50).rounded()) * 50) m" : ""
        let foot = pace.map { plan.foot(of: climb, pace: $0) }
        let footText = foot.map { hours in
            "pied à \(Numbers.hours(hours))" + (plan.clock(after: hours).map { ", vers \($0)" } ?? "")
        }
        let start = Text("km \(Numbers.text(climb.startKm))").font(TextRole.body.font.weight(.semibold))
        let end = Text("  → \(Numbers.text(climb.endKm))").font(TextRole.caption.font).foregroundStyle(Palette.muted)
        return VStack(alignment: .leading, spacing: Space.xxs) {
            PlanColumns {
                HStack(alignment: .firstTextBaseline, spacing: Space.xs) {
                    Text("\(number)").figure(.inline).foregroundStyle(Palette.ink)
                    Text("\(start)\(end)")
                }
            } trailing: {
                Text("+\(Int(climb.gainM.rounded())) m").figure(.medium)
            }
            Text("\(Numbers.text(length)) km à \(Int(climb.gradePct.rounded())) %\(steep)").textRole(.caption).foregroundStyle(Palette.muted)
            if let footText { Text(footText.capitalizedFirst).textRole(.caption).foregroundStyle(Palette.muted) }
        }
        .padding(.vertical, Space.s)
        .accessibilityElement(children: .combine)
    }
}
