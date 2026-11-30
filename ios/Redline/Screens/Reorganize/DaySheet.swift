import RedlineKit
import SwiftUI

/// One day, in a sheet: what is planned, how the day presents itself and its details,
/// and whether it comes back every week. Each change recomputes the variants underneath.
struct DaySheet: View {
    let model: ReorganizeModel
    let day: Notebook.ReorganizeDay
    let session: NotebookSession
    @Environment(\.dismiss) private var dismiss
    @State private var savingHabit = false
    @State private var failure: String?

    private var stated: StatedDay { model.known(day) ?? StatedDay(date: day.date) }

    var body: some View {
        NavigationStack {
            Form {
                if !day.sessions.isEmpty {
                    Section("Prévu") {
                        ForEach(day.sessions, id: \.id) { planned in
                            ViewThatFits(in: .horizontal) {
                                HStack(spacing: Space.s) {
                                    FamilyBadge(family: Family(kind: planned.kind, workout: planned.workout), small: true)
                                    Text(planned.title).textRole(.body)
                                    Spacer()
                                    Text(planned.figure).textRole(.secondary).foregroundStyle(Palette.muted)
                                }
                                VStack(alignment: .leading, spacing: Space.xxs) {
                                    Text(planned.title).textRole(.body)
                                    Text(planned.figure).textRole(.secondary).foregroundStyle(Palette.muted)
                                }
                            }
                        }
                    }
                }
                Section("Ce jour-là") {
                    Picker("Ce jour-là", selection: Binding(get: { stated.kind }, set: { change(StatedDay.fresh(date: day.date, kind: $0)) })) {
                        ForEach(DayWords.states, id: \.0) { Text($0.1).tag($0.0) }
                    }
                    .pickerStyle(.inline)
                    .labelsHidden()
                }
                DayStateDetails(stated: stated, change: change, keep: model.keep)
                Section {
                    Toggle("Tous les \(DayWords.weekdayName(day.date))s", isOn: Binding(get: { day.habitId != nil }, set: { habit($0) }))
                        .disabled(savingHabit || (day.habitId == nil && stated.kind == .asPlanned))
                } footer: {
                    Text(day.habitId != nil
                         ? "Une habitude : elle revient chaque semaine. Tu la retrouves dans Mes habitudes."
                         : "En faire une habitude : elle reviendra chaque semaine, et le coach en tiendra compte en écrivant ta semaine.")
                    if let failure { RequestFailure(text: failure) }
                }
            }
            .navigationTitle(Day(day.date)?.weekdayAndNumber.capitalizedFirst ?? day.date)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Fermer", systemImage: "checkmark") { dismiss() }
                }
            }
        }
        .presentationDetents([.medium, .large])
        .sensoryFeedback(.selection, trigger: stated)
    }

    private func change(_ next: StatedDay) {
        Task { await model.set(next, session) }
    }

    /// Making a day a habit sends its state as it is now; ending one stops it from today.
    private func habit(_ on: Bool) {
        guard case .signedIn(let client) = session.state else { return }
        savingHabit = true
        Task {
            defer { savingHabit = false }
            do {
                if on {
                    try await client.addHabit(stated, weekday: DayWords.isoWeekday(day.date))
                } else if let id = day.habitId {
                    try await client.endHabit(id)
                }
                failure = nil
                model.forget(day.date)
                await model.load(session)
            } catch {
                failure = NotebookSession.words(for: error as? NotebookError ?? .unreachable)
            }
        }
    }
}
