import Observation
import RedlineKit
import SwiftUI

/// The scale Programme shows: the week, or the whole cycle.
enum ProgrammeScale: Hashable {
    case week, cycle
}

/// Programme: what comes, at the scale of the week or of the cycle. One menu holds what
/// changes the program: moving sessions, preparing the following week, the declared days.
/// What it opens goes on the tab's stack, so that the root sees an edit in progress.
struct ProgrammeScreen: View {
    let session: NotebookSession
    @Bindable var programme: ProgrammeModels
    @Environment(\.push) private var push

    var body: some View {
        let reference = session.referenceDay
        Group {
            switch programme.scale {
            case .week:
                let label = programme.week(on: reference)
                WeekScreen(session: session, label: label, model: programme.model(label), programme: programme)
            case .cycle:
                PlanScreen(session: session, model: programme.plan, scale: $programme.scale)
            }
        }
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Menu {
                    let current = reference.isoWeek
                    let coming = reference.adding(7).isoWeek
                    // Browsing another week, the move says which week it moves.
                    let browsing = programme.scale == .week && programme.week(on: reference) != current
                    Button(browsing ? "Déplacer des séances de la semaine \(Day.weekNumber(of: current) ?? 0)"
                                    : "Déplacer des séances",
                           systemImage: "arrow.left.arrow.right") {
                        push(ReorganizeLink(week: current))
                    }
                    Button("Préparer la semaine \(Day.weekNumber(of: coming) ?? 0)", systemImage: "calendar.badge.plus") {
                        push(ReorganizeLink(week: coming))
                    }
                    Divider()
                    Button("Mes jours et habitudes", systemImage: "clock") { push(WeekSettingsLink()) }
                } label: {
                    Label("Ajuster", systemImage: "slider.horizontal.3")
                }
                .tint(Palette.ink)
            }
        }
    }
}

/// Programme's state, owned by the root so that it outlives a switch of tab and Today can
/// open a week in it: the scale, the week shown, and the views already loaded. A switch of
/// scale or a step back to a week shows its view at once, and it refreshes behind.
@Observable
final class ProgrammeModels {
    var scale = ProgrammeScale.week
    /// The week the athlete chose; nil follows the reference week, across a change of week.
    private(set) var chosen: String?
    @ObservationIgnored let plan = ScreenModel(.plan)
    /// Not observed: a week's model is added while the screen is drawn, and each model is
    /// observed by the screen that shows it.
    @ObservationIgnored private var weeks: [String: ScreenModel<Notebook.WeekView>] = [:]

    /// The ISO label of the week shown.
    func week(on reference: Day) -> String { chosen ?? reference.isoWeek }

    /// Shows `label`; the reference week is followed rather than pinned.
    func show(_ label: String, reference: Day) {
        chosen = label == reference.isoWeek ? nil : label
    }

    func model(_ label: String) -> ScreenModel<Notebook.WeekView> {
        if let model = weeks[label] { return model }
        let model = ScreenModel(.week(label))
        weeks[label] = model
        return model
    }
}

/// The switch between the week and the cycle, under Programme's title: the same control in
/// the same place at both scales, loaded or not.
struct ScalePicker: View {
    @Binding var scale: ProgrammeScale

    var body: some View {
        Picker("Échelle", selection: $scale) {
            Text("Semaine").tag(ProgrammeScale.week)
            Text("Cycle").tag(ProgrammeScale.cycle)
        }
        .pickerStyle(.segmented)
        .padding(.vertical, Space.xs)
    }
}
