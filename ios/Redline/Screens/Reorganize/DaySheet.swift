import RedlineKit
import SwiftUI

/// One day, in a sheet: the work planned, then how the day presents itself this week and its
/// details, then, apart, whether it comes back every week. Each change recomputes the
/// variants underneath; the day stays as it was told until the athlete says otherwise.
struct DaySheet: View {
    let model: ReorganizeModel
    let day: Notebook.ReorganizeDay
    let session: NotebookSession
    @Environment(\.dismiss) private var dismiss
    @State private var savingHabit = false
    @State private var failure: String?

    private var stated: StatedDay { model.known(day) ?? StatedDay(date: day.date) }
    private var weekday: String { DayWords.weekdayName(day.date) }

    var body: some View {
        NavigationStack {
            PaperForm {
                Section("Prévu") {
                    if day.sessions.isEmpty {
                        Text(day.rest ? "Repos" : "Rien de prévu").textRole(.body).foregroundStyle(Palette.muted)
                    }
                    ForEach(day.sessions, id: \.id) { planned in
                        SessionLabel(family: Family(kind: planned.kind, workout: planned.workout), name: DayWords.name(planned)) {
                            if !planned.figure.isEmpty { SessionMeasure(text: SessionWords.plan(planned.figure), state: .planned) }
                        } trailing: {
                            EmptyView()
                        }
                        .padding(.horizontal, -SessionMetrics.inset)
                        .accessibilityElement(children: .combine)
                    }
                }
                Section {
                    Picker("Cette semaine", selection: Binding(get: { stated.kind }, set: { change(StatedDay.fresh(date: day.date, kind: $0)) })) {
                        ForEach(DayWords.states, id: \.0) { Text($0.1).tag($0.0) }
                    }
                    .pickerStyle(.inline)
                    .labelsHidden()
                } header: {
                    Text("Cette semaine")
                } footer: {
                    // A day set back to as planned overrides its habit for this week only.
                    Text(day.habitId != nil
                         ? "Ce choix vaut pour ce \(weekday) seulement : l’habitude reprend la semaine prochaine."
                         : "Ce choix vaut pour ce \(weekday) seulement.")
                }
                DayStateDetails(stated: stated, change: change, keep: model.keep)
                Section {
                    Toggle(day.habitId != nil ? "Habitude du \(weekday)" : "Tous les \(weekday)s", isOn: Binding(
                        get: { day.habitId != nil }, set: { habit($0) }))
                        .disabled(savingHabit || (day.habitId == nil && stated.kind == .asPlanned))
                    if savingHabit {
                        HStack(spacing: Space.xs) {
                            ProgressView().controlSize(.small)
                            Text("Enregistrement…").textRole(.caption).foregroundStyle(Palette.muted)
                        }
                    }
                    if let failure { RequestFailure(text: failure) }
                } header: {
                    Text("Chaque semaine")
                } footer: {
                    Text(day.habitId != nil
                         ? "Couper l’habitude l’arrête à partir d’aujourd’hui. Tu la retrouves dans Mes habitudes."
                         : stated.kind == .asPlanned
                            ? "Choisis d’abord comment se présente ce jour pour en faire une habitude."
                            : "À partir d’aujourd’hui, chaque \(weekday) se présentera ainsi, et le coach en tiendra compte en écrivant tes semaines.")
                }
            }
            .navigationTitle(Day(day.date)?.weekdayAndNumber.capitalizedFirst ?? day.date)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) { Button(role: .close) { dismiss() } }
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
