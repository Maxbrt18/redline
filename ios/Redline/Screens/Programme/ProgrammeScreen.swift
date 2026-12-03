import RedlineKit
import SwiftUI

/// The scale Programme shows: the week, or the whole cycle.
enum ProgrammeScale: Hashable {
    case week, cycle
}

/// Programme: what comes, at the scale of the week or of the cycle. One menu holds what
/// changes the program: moving sessions, preparing the following week, the declared days.
struct ProgrammeScreen: View {
    let session: NotebookSession
    @Binding var scale: ProgrammeScale
    @State private var week = Day(.now).isoWeek
    @State private var reorganizing: ReorganizeLink?
    /// The views already loaded: a switch of scale or a step back to a week shows them at
    /// once, and they refresh behind.
    @State private var models = ProgrammeModels()
    @State private var declaring = false

    var body: some View {
        Group {
            switch scale {
            case .week:
                WeekScreen(session: session, label: week, model: models.week(week), scale: $scale, shown: $week).id(week)
            case .cycle:
                PlanScreen(session: session, model: models.plan, scale: $scale)
            }
        }
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Menu {
                    let current = Day(.now)
                    Button("Déplacer des séances", systemImage: "arrow.left.arrow.right") {
                        reorganizing = ReorganizeLink(week: current.isoWeek)
                    }
                    let coming = current.adding(7).isoWeek
                    Button("Préparer la semaine \(Int(coming.suffix(2)) ?? 0)", systemImage: "calendar.badge.plus") {
                        reorganizing = ReorganizeLink(week: coming)
                    }
                    Divider()
                    Button("Mes jours et habitudes", systemImage: "clock") { declaring = true }
                } label: {
                    Label("Ajuster", systemImage: "slider.horizontal.3").labelStyle(.titleAndIcon)
                }
                .tint(Palette.ink)
            }
        }
        .navigationDestination(item: $reorganizing) { link in
            ReorganizeScreen(session: session, week: link.week)
        }
        .navigationDestination(isPresented: $declaring) {
            WeekSettingsScreen(session: session)
        }
    }
}

/// Programme's loaded views, kept across the switches: the cycle, and each week shown. Not
/// observed: a week is added while the screen is drawn, and each model is observed by the
/// screen that shows it.
final class ProgrammeModels {
    let plan = ScreenModel(.plan)
    private var weeks: [String: ScreenModel<Notebook.WeekView>] = [:]

    func week(_ label: String) -> ScreenModel<Notebook.WeekView> {
        if let model = weeks[label] { return model }
        let model = ScreenModel(.week(label))
        weeks[label] = model
        return model
    }
}

/// The switch between the week and the cycle, under Programme's title.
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
