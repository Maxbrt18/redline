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
    @Environment(\.openSettings) private var openSettings

    var body: some View {
        Group {
            switch scale {
            case .week:
                WeekScreen(session: session, label: week, scale: $scale, shown: $week).id(week)
            case .cycle:
                PlanScreen(session: session, scale: $scale)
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
                    if let openSettings {
                        Divider()
                        Button("Mes jours et habitudes", systemImage: "clock", action: openSettings)
                    }
                } label: {
                    Label("Ajuster", systemImage: "slider.horizontal.3").labelStyle(.titleAndIcon)
                }
                .tint(Palette.ink)
            }
        }
        .navigationDestination(item: $reorganizing) { link in
            ReorganizeScreen(session: session, week: link.week)
        }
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
