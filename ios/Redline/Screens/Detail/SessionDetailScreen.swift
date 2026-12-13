import RedlineKit
import SwiftUI

/// A session to open, from Today or Week, by its observation.
struct SessionLink: Hashable {
    let id: String
    let title: String
}

/// A run read in full, on paper, one question at a time: its name and date, the result
/// tapped, the debrief when one is due, planned against done, the feelings declared and the
/// other measures, then the trace, the previous one of its kind, its conditions and its week.
/// Everything is computed by the service; here it is only laid out.
struct SessionDetailScreen: View {
    let session: NotebookSession
    let link: SessionLink

    var body: some View {
        NotebookScreen(title: LocalizedStringKey(link.title.shortTitle), session: session,
                       model: ScreenModel(.session(link.id)),
                       overline: { Day($0.date)?.spelled().capitalizedFirst }, overlinePlacement: .below,
                       heading: { $0.name }) { detail in
            DetailHero(detail: detail)
        } content: { detail in
            VStack(alignment: .leading, spacing: Space.section) {
                if let ask = detail.ask {
                    DebriefCard(ask: ask, targets: detail.plan?.targets)
                }
                DetailPlanSection(detail: detail)
                DetailFeelings(detail: detail)
                DetailFacts(detail: detail)
                DetailWork(detail: detail)
                DetailZones(detail: detail)
                DetailPrevious(detail: detail)
                DetailConditions(detail: detail)
                DetailWeek(detail: detail)
                if let id = detail.stravaId, let url = URL(string: "https://www.strava.com/activities/\(id)") {
                    Link(destination: url) {
                        Label("Ouvrir dans Strava", systemImage: "arrow.up.right.square")
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
            }
            .padding(.bottom, Space.l)
        }
    }
}

extension Notebook.SessionView {
    /// The session's name as its lines say it: a key session by its name and dose, the
    /// kind's name for a generic title, the coach's own title up to its first comma otherwise.
    var name: String {
        if let key = plan?.key { return PlanWords.name(of: key.key) }
        let kindName = SessionWords.name(kind: workout ?? kind)
        return SessionWords.name(title: title ?? kindName, kind: kind, workout: workout ?? kind)
    }

    /// The coach's words after the short name (« permis accompagné »), when they say more.
    var subtitle: String? {
        guard let title, !title.isEmpty else { return nil }
        let short = title.shortTitle
        let rest = title.dropFirst(short.count).trimmingCharacters(in: CharacterSet(charactersIn: ", "))
        return rest.isEmpty ? nil : rest.capitalizedFirst
    }

    /// The heart-rate bounds of the instance's five zones, when they are four rising values.
    var zoneBounds: [Int]? {
        guard let bounds = hrBounds, bounds.count == 4, bounds.allSatisfy({ $0 > 0 }),
              zip(bounds, bounds.dropFirst()).allSatisfy({ $0 < $1 }) else { return nil }
        return bounds
    }
}

/// The zone of a heart rate on the instance's bounds (1 to 5).
func heartZone(_ heart: Double, bounds: [Int]) -> Int {
    1 + bounds.filter { heart >= Double($0) }.count
}

/// `Z3` on its zone's colour.
struct ZoneChip: View {
    let zone: Int

    var body: some View {
        Text("Z\(zone)")
            .font(.caption2.weight(.bold))
            .foregroundStyle(ZoneShade.isDark(zone) ? Palette.bg : Palette.ink)
            .padding(.horizontal, Space.xxs)
            .padding(.vertical, 1)
            .background(ZoneShade.color(zone), in: .rect(cornerRadius: Radius.mark))
    }
}

/// A section's head: its title, a few words at its right while they fit, under it otherwise.
/// As for `SectionTitle`, the space above it is the page's.
struct DetailHead: View {
    let title: String
    var aside: String?

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .firstTextBaseline, spacing: Space.xs) {
                heading
                Spacer(minLength: Space.xs)
                words
            }
            VStack(alignment: .leading, spacing: Space.xxs) {
                heading
                words
            }
        }
        .padding(.bottom, Space.xs)
    }

    private var heading: some View {
        Text(title).textRole(.heading).accessibilityAddTraits(.isHeader)
    }

    @ViewBuilder private var words: some View {
        if let aside { Text(aside).textRole(.caption).foregroundStyle(Palette.muted) }
    }
}

/// The head: the coach's words when they say more than the name, then the result tapped,
/// its distance as precise as it was recorded, its moving time and its pace beside it; then,
/// for a structured session, its course as a strip.
private struct DetailHero: View {
    let detail: Notebook.SessionView

    var body: some View {
        let fact = detail.fact
        VStack(alignment: .leading, spacing: Space.s) {
            if let subtitle = detail.subtitle {
                Text(subtitle).textRole(.secondary).foregroundStyle(Palette.muted)
            }
            if let km = fact.km {
                LeadingMetric(role: .hero, value: Numbers.text(km, digits: 2), unit: "km") { words }
            } else if let moving = fact.movingS, moving > 0 {
                LeadingMetric(role: .hero, value: Numbers.duration(moving),
                              spoken: "\(Numbers.minutes(moving)) en mouvement") {
                    Text("en mouvement")
                }
            } else if let minutes = fact.durationMin {
                LeadingMetric(role: .hero, value: "\(minutes)′") { Text("de séance") }
            } else {
                Text("Ni distance ni durée relevées.").textRole(.body).foregroundStyle(Palette.muted)
            }
            CourseStrip(detail: detail)
        }
        .padding(.top, Space.xs)
    }

    /// Moving time and pace, beside the distance. A pace needs a distance and a moving time.
    @ViewBuilder private var words: some View {
        let fact = detail.fact
        if let moving = fact.movingS, moving > 0 {
            Text("\(Numbers.duration(moving)) en mouvement")
            if let km = fact.km, km > 0 {
                Text("\(Numbers.pace(moving / km)) /km")
            }
        } else if let minutes = fact.durationMin {
            Text("\(minutes)′ de séance")
        }
    }
}

/// The course of a structured session in one strip: warm-up, repetitions in the red line,
/// recoveries, cool-down. A steady run has no strip: its structure is its trace. The words
/// under the strip sit on one line while they fit, one under the other otherwise.
private struct CourseStrip: View {
    let detail: Notebook.SessionView

    var body: some View {
        if let phases = detail.phases, !phases.isEmpty {
            let total = max(phases.reduce(0) { $0 + $1.timeS }, 1)
            let reps = detail.reps ?? []
            VStack(alignment: .leading, spacing: Space.xs) {
                GeometryReader { geometry in
                    HStack(spacing: 1) {
                        ForEach(Array(phases.enumerated()), id: \.offset) { _, phase in
                            Rectangle()
                                .fill(phase.kind == .rep ? Palette.accent : phase.kind == .recovery ? Palette.ghost : Palette.data.opacity(0.35))
                                .frame(width: max(geometry.size.width * phase.timeS / total - 1, 1))
                        }
                    }
                }
                .frame(height: 14)
                .clipShape(.rect(cornerRadius: Radius.mark))
                ViewThatFits(in: .horizontal) {
                    HStack(spacing: Space.xs) {
                        warm(phases)
                        Spacer(minLength: Space.xs)
                        repsLine(reps)
                        Spacer(minLength: Space.xs)
                        cool(phases)
                    }
                    VStack(alignment: .leading, spacing: Space.xxs) {
                        warm(phases)
                        repsLine(reps)
                        cool(phases)
                    }
                }
                .textRole(.caption)
                .foregroundStyle(Palette.muted)
            }
            .padding(.top, Space.xs)
            .accessibilityElement(children: .combine)
        }
    }

    @ViewBuilder private func warm(_ phases: [Notebook.Phase]) -> some View {
        if let warm = phases.first(where: { $0.kind == .warmup }) {
            Text("échauffement \(Numbers.minutes(warm.timeS))")
        }
    }

    @ViewBuilder private func repsLine(_ reps: [Notebook.Rep]) -> some View {
        if !reps.isEmpty {
            Text("\(reps.count) × \(Numbers.minutes(reps.reduce(0) { $0 + $1.timeS } / Double(reps.count)))")
                .fontWeight(.semibold)
                .foregroundStyle(Palette.ink)
        }
    }

    @ViewBuilder private func cool(_ phases: [Notebook.Phase]) -> some View {
        if let cool = phases.first(where: { $0.kind == .cooldown }) {
            Text("calme \(Numbers.minutes(cool.timeS))")
        }
    }
}
