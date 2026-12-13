import RedlineKit
import SwiftUI

/// The head of Today, on the paper under the title and its date: what the day is about, read
/// once from `TodayReading`. A run to do shows its prescription in the red line with what
/// qualifies it; a held run says what holds it first; a run recorded shows what was done in
/// ink; strength leads with its own action; a day without a session says so in a few words.
struct DayHead: View {
    let today: Notebook.TodayView
    let reading: TodayReading

    var body: some View {
        VStack(alignment: .leading, spacing: Space.m) {
            if let message = reading.planMessage {
                Label(message, systemImage: "hourglass")
                    .textRole(.body)
                    .foregroundStyle(Palette.ink)
            }
            switch reading.lead {
            case .run(let item, let held): PlannedRun(item: item, held: held)
            case .recorded(let item, let fact): RecordedRun(item: item, fact: fact)
            case .strength(let item): StrengthCard(item: item, today: today, placement: .lead)
            case .off(let off): DayOff(off: off)
            }
        }
    }
}

/// A session's name as the head reads it: its line name, then the coach's own words when they
/// say more than the name.
private struct SessionTitle: View {
    let item: Notebook.SessionItem
    /// When and where, when the session says.
    var kicker: String?
    var name: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            if let kicker {
                Text(kicker).font(.subheadline.weight(.semibold)).foregroundStyle(Palette.muted)
            }
            Text(name ?? item.displayName).textRole(.title).accessibilityAddTraits(.isHeader)
            if let subtitle {
                Text(subtitle).textRole(.secondary).foregroundStyle(Palette.muted)
            }
        }
    }

    /// The coach's words after the session's short name (« permis accompagné »).
    private var subtitle: String? {
        guard item.displayName != item.title else { return nil }
        let short = item.title.shortTitle
        guard item.title.hasPrefix(short) else { return item.title }
        let rest = item.title.dropFirst(short.count).trimmingCharacters(in: CharacterSet(charactersIn: ", "))
        return rest.isEmpty ? nil : rest.capitalizedFirst
    }
}

/// A planned run leads with one figure and its limits. Programme carries the full notes
/// for easy runs. A held session keeps the blocking instruction ahead of the figure.
private struct PlannedRun: View {
    let item: Notebook.SessionItem
    let held: Bool

    var body: some View {
        let time = item.startTime.flatMap(Numbers.clock).map { "À \($0)" }
        let kicker = [time, item.location].compactMap { $0 }.joined(separator: ", ")
        let key = item.key?.key
        let dose = key.flatMap { key in
            !key.bars.isEmpty && item.displayName == Notebook.kinds[key.workout]?.name ? PlanWords.name(of: key) : nil
        }
        VStack(alignment: .leading, spacing: Space.s) {
            SessionTitle(item: item, kicker: kicker.isEmpty ? nil : kicker, name: dose)
            if held {
                Label("Une question t’attend dans Messenger avant cette séance.", systemImage: "bubble.left")
                    .textRole(.body).fontWeight(.semibold)
                    .foregroundStyle(Palette.ink)
            }
            VStack(alignment: .leading, spacing: Space.xs) {
                if let prescription = TodayPrescription(targets: item.targets, planned: item.planned) {
                    LeadingMetric(role: .day, value: prescription.value, unit: prescription.unit,
                                  color: held ? Palette.muted : Palette.accent, spoken: "prévu, \(prescription.spoken)") {
                        VStack(alignment: .leading, spacing: Space.xxs) {
                            Text(prescription.qualifier)
                            ForEach(prescription.others, id: \.self) { Text($0).foregroundStyle(Palette.ink) }
                        }
                        // Keep both lines beside the digits when the heart line fits.
                        .alignmentGuide(.firstTextBaseline) { size in
                            prescription.others.count == 1 ? size[.lastTextBaseline] : size[.firstTextBaseline]
                        }
                    }
                    .padding(.top, Self.figureLead)
                } else if let heart = TodayPrescription.heart(targets: item.targets, planned: item.planned) {
                    Text(heart).textRole(.body).foregroundStyle(Palette.ink)
                }
                if !extras.isEmpty {
                    Text(extras.joined(separator: ", ")).textRole(.secondary).foregroundStyle(Palette.muted)
                }
            }
            if let key, !key.bars.isEmpty {
                VStack(alignment: .leading, spacing: Space.xxs) {
                    KeyProfile(bars: key.bars)
                    let caption = [dose == nil ? PlanWords.name(of: key) : nil, PlanWords.detail(of: key)]
                        .compactMap { $0 }.joined(separator: ". ")
                    if !caption.isEmpty {
                        Text(caption).textRole(.secondary).foregroundStyle(Palette.muted)
                    }
                    // A session in blocks reads each block at its pace, as on the Plan tab.
                    ForEach(PlanWords.blockLines(of: key), id: \.self) { line in
                        Text(line).textRole(.secondary).foregroundStyle(Palette.muted)
                    }
                }
                .accessibilityElement(children: .combine)
            }
            if !held, item.workout != "easy", let note = item.note, !note.isEmpty {
                Text(note)
                    .textRole(.body)
                    .lineSpacing(4)
                    .foregroundStyle(Palette.ink)
                    .textSelection(.enabled)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    /// Compensate for the space above Barlow's digits so the figure belongs to the title.
    static let figureLead = -Space.l

    /// Special sessions can carry additional instructions, such as a fueling target.
    private var extras: [String] {
        guard item.workout != "easy" else { return [] }
        return item.planned.filter { $0 != item.plannedValue && TodayPrescription.zoneCode($0) == nil }
    }
}

/// Today's run, recorded: its distance in ink with its duration and pace, then whether it
/// crossed a limit, and the way to its detail.
private struct RecordedRun: View {
    let item: Notebook.SessionItem
    let fact: Notebook.Fact

    var body: some View {
        VStack(alignment: .leading, spacing: Space.s) {
            SessionTitle(item: item, kicker: fact.startClock.map { "À \($0)" })
            metric.padding(.top, PlannedRun.figureLead)
            reading
        }
    }

    @ViewBuilder private var metric: some View {
        let pace = fact.pace.map { "\($0) /km" }
        if let km = fact.km {
            LeadingMetric(role: .day, value: Numbers.text(km), unit: "km") {
                if let minutes = fact.durationMin { Text(SessionWords.minutes(minutes)).foregroundStyle(Palette.ink) }
                if let pace { Text(pace) }
            }
        } else if let minutes = fact.durationMin {
            LeadingMetric(role: .day, value: "\(minutes)′", spoken: "\(minutes) minutes") {
                Text("de course")
            }
        }
    }

    /// One line on the limits, then the detail.
    private var reading: some View {
        let link = NavigationLink(value: SessionLink(id: fact.observationId, title: item.title.shortTitle)) {
            HStack(spacing: Space.xs) {
                Text("Voir la sortie").font(.body.weight(.semibold)).foregroundStyle(Palette.ink)
                Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(Palette.faint)
                    .accessibilityHidden(true)
            }
            .frame(minHeight: 44)
            .contentShape(.rect)
        }
        .buttonStyle(.plain)
        .accessibilityHint("Ouvre le détail de la sortie")
        return ViewThatFits(in: .horizontal) {
            HStack(spacing: Space.s) {
                limits
                Spacer(minLength: Space.xs)
                link
            }
            VStack(alignment: .leading, spacing: Space.xxs) {
                limits
                link
            }
        }
    }

    @ViewBuilder private var limits: some View {
        let crossings = WeekDayLines.crossing(fact, item.targets)
        if !crossings.isEmpty {
            Label(crossings.joined(separator: ", "), systemImage: "arrow.up.right")
                .font(TextRole.secondary.font.weight(.semibold))
                .foregroundStyle(Palette.over)
                .accessibilityLabel("Au-dessus de la limite, \(crossings.joined(separator: ", "))")
        } else if withinLimits {
            Text("Dans les limites").textRole(.secondary).foregroundStyle(Palette.muted)
        }
    }

    /// Every limit of the session was measured and none was crossed.
    private var withinLimits: Bool {
        let targets = item.targets
        let pairs: [(Bool, Bool)] = [(targets.hrCapBpm != nil, fact.hrAvg != nil),
                                     (targets.durationCapMin != nil, fact.durationMin != nil),
                                     (targets.distanceCapKm != nil, fact.km != nil)]
        let capped = pairs.filter(\.0)
        return !capped.isEmpty && capped.allSatisfy(\.1) && fact.over.isEmpty
    }
}

/// A day without a session to do, in a few words on the paper: a rest, a day done, or a
/// programme that cannot be read as written.
private struct DayOff: View {
    let off: TodayReading.Off

    var body: some View {
        VStack(alignment: .leading, spacing: Space.xs) {
            Text(title).font(.title.bold()).foregroundStyle(Palette.ink).accessibilityAddTraits(.isHeader)
            if let words {
                Text(words).textRole(.body).foregroundStyle(Palette.muted).fixedSize(horizontal: false, vertical: true)
            }
        }
        // A day off reads alone: the page after it starts a new subject.
        .padding(.bottom, Space.subject - Space.pageTop)
    }

    private var title: String {
        switch off {
        case .rest: "Repos"
        case .finished: "Journée faite"
        case .unwritten: "Programme en préparation"
        }
    }

    private var words: String? {
        switch off {
        case .rest: nil
        case .finished: "Tout ce qui était prévu aujourd’hui est fait."
        case .unwritten(let message): message.isEmpty ? nil : message
        }
    }
}
