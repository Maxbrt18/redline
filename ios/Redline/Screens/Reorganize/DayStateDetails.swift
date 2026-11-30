import RedlineKit
import SwiftUI

/// The details of how a day presents itself, by its kind: the time a short day holds, the
/// group's run, the other sport. A day of the reorganisation and a habit both state them.
struct DayStateDetails: View {
    let stated: StatedDay
    /// A change the variants are recomputed on.
    let change: (StatedDay) -> Void
    /// A detail the engine never reads (a sport's name): kept, nothing recomputed.
    let keep: (StatedDay) -> Void

    var body: some View {
        switch stated.kind {
        case .short:
            Section {
                segments("Au plus", [(30, "30 min"), (45, "45 min"), (60, "1 h")], value: stated.minutes ?? 45) { minutes in
                    var next = stated
                    next.minutes = minutes
                    change(next)
                }
            } header: {
                Text("Le temps")
            } footer: {
                Text("Seule une séance qui tient dans ce temps s’y place.")
            }
        case .withOthers:
            Section {
                segments("Durée", [(45, "45 min"), (60, "1 h"), (90, "1 h 30"), (120, "2 h +")], value: stated.minutes ?? 60) { minutes in
                    var next = stated
                    next.minutes = minutes
                    change(next)
                }
                segments("Allure", DayWords.paces, value: stated.pace ?? .easy) { pace in
                    var next = stated
                    next.pace = pace
                    change(next)
                }
                segments("Rendez-vous", [(false, "Si ça rentre"), (true, "Obligatoire")], value: stated.required ?? false) { required in
                    var next = stated
                    next.required = required
                    change(next)
                }
            } header: {
                Text("Le groupe")
            } footer: {
                Text("Une séance qui va avec le groupe s’y place : une EF ou une SL pour une allure tranquille, une séance de qualité seulement pour une séance de club.")
            }
        case .otherSport:
            Section {
                // The engine never reads the name: it is kept at each keystroke, nothing is
                // recomputed.
                TextField("Nom du sport", text: Binding(
                    get: { stated.sport == StatedDay.unnamedSport ? "" : stated.sport ?? "" },
                    set: { name in
                        var next = stated
                        let trimmed = String(name.prefix(40)).trimmingCharacters(in: .whitespaces)
                        next.sport = trimmed.isEmpty ? StatedDay.unnamedSport : trimmed
                        keep(next)
                    }), prompt: Text("Volley, vélo…"))
                    .submitLabel(.done)
                segments("Effort", [(false, "Léger"), (true, "Exigeant")], value: stated.demanding ?? false) { demanding in
                    var next = stated
                    next.demanding = demanding
                    change(next)
                }
                Toggle("Courir aussi ce jour-là", isOn: Binding(get: { stated.runToo ?? false }, set: { runToo in
                    var next = stated
                    next.runToo = runToo
                    change(next)
                }))
            } header: {
                Text("Le sport")
            } footer: {
                Text("Exigeant : il compte comme un jour dur, donc pas de séance exigeante la veille ni le lendemain. Léger : le jour est seulement pris.")
            }
        default:
            EmptyView()
        }
    }

    private func segments<Value: Hashable>(_ label: String, _ options: [(Value, String)], value: Value,
                                           set: @escaping (Value) -> Void) -> some View {
        VStack(alignment: .leading, spacing: Space.xs) {
            Text(label).textRole(.secondary)
            // The setter is wrapped in a closure: handing the function itself to `Binding` makes
            // Swift 6.3's IR generation crash on its isolation thunk.
            Picker(label, selection: Binding(get: { value }, set: { set($0) })) {
                ForEach(options, id: \.0) { Text($0.1).tag($0.0) }
            }
            .segmentsOrMenu()
            .labelsHidden()
        }
        .padding(.vertical, Space.xxs)
    }
}
