import RedlineKit
import SwiftUI

/// The preparation proposed, whole: its race and day, its trame, then what changes against
/// the cycle in force, each fact once under « Actuel » and « Proposé »; the candidates the
/// coach set aside, the risks and the expiry, then the take. Only the athlete takes it;
/// reading or leaving the sheet changes nothing.
struct ProposalSheet: View {
    let session: NotebookSession
    /// Loads the Plan screen again once the proposal is taken.
    let taken: @MainActor () async -> Void
    @State private var model = ScreenModel(Endpoint<Notebook.CycleProposalView>.planProposal)
    @State private var taking = false
    /// The take went through: the control stays spent, whatever the reload says.
    @State private var accepted = false
    @State private var failure: String?
    @Environment(\.dismiss) private var dismiss
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.displayScale) private var displayScale

    var body: some View {
        NavigationStack {
            ScrollView {
                if let proposal = model.value {
                    content(proposal).padding(.horizontal, Space.gutter).padding(.bottom, Space.xl)
                } else if let failure = model.failure {
                    ContentUnavailableView("Proposition indisponible", systemImage: "map",
                                           description: Text(failure).foregroundStyle(Palette.muted))
                } else {
                    ProgressView().padding(.top, Space.xl)
                }
            }
            .background(Palette.bg)
            .navigationTitle("Proposition")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) { Button(role: .close) { dismiss() } }
            }
        }
        .task { await model.load(with: session) }
    }

    @ViewBuilder private func content(_ proposal: Notebook.CycleProposalView) -> some View {
        VStack(alignment: .leading, spacing: Space.section) {
            VStack(alignment: .leading, spacing: Space.xxs) {
                Text(proposal.race.map { "Préparation, \($0.name)" } ?? "Préparation").textRole(.title)
                if let race = proposal.race, let day = PlanWords.raceDay(race) {
                    Text(day.prefix(1).uppercased() + day.dropFirst()).textRole(.body)
                }
                Text("Proposée le \(PlanWords.day(proposal.proposedOn)), candidat \(PlanWords.candidate(proposal.candidate))")
                    .textRole(.secondary).foregroundStyle(Palette.muted)
            }
            .padding(.top, Space.m)
            TrameBars(weeks: proposal.weeks, height: 96, hatched: false)
            TitledSection(title: "Ce qui change", spacing: 0) {
                comparison(proposal)
            }
            if !proposal.alternatives.isEmpty {
                TitledSection(title: "Écartés par ton coach", spacing: Space.xs) {
                    ForEach(Array(proposal.alternatives.enumerated()), id: \.offset) { _, alternative in
                        Text("\(PlanWords.candidate(alternative.option).capitalized(with: Locale(identifier: "fr_FR"))) : \(alternative.rejectedBecause)")
                            .textRole(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
            if !proposal.risks.isEmpty {
                TitledSection(title: "À surveiller", spacing: Space.xs) {
                    ForEach(Array(proposal.risks.enumerated()), id: \.offset) { _, risk in
                        Text(PlanWords.risk(risk)).textRole(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
            decision(proposal)
        }
    }

    /// The take, with what leaving it means: the day it expires, and that nothing changes
    /// without an answer. The control keeps its words and its place while the take runs, and
    /// stays spent once it went through.
    private func decision(_ proposal: Notebook.CycleProposalView) -> some View {
        VStack(alignment: .leading, spacing: Space.s) {
            Text("Elle t’attend jusqu’au \(PlanWords.day(proposal.expiresOn)) ; sans réponse, rien ne change.")
                .textRole(.secondary).foregroundStyle(Palette.muted)
                .fixedSize(horizontal: false, vertical: true)
            if let failure {
                Label(failure, systemImage: "exclamationmark.circle")
                    .textRole(.secondary).foregroundStyle(Palette.ink)
            }
            VStack(spacing: Space.xxs) {
                Button {
                    Task { await take(proposal) }
                } label: {
                    HStack(spacing: Space.xs) {
                        Text("Je la prends").textRole(.body).fontWeight(.semibold)
                        if taking { ProgressView().tint(Palette.onDone) }
                    }
                    .foregroundStyle(Palette.onDone)
                    .frame(maxWidth: .infinity, minHeight: 50)
                    .background(Palette.done, in: .rect(cornerRadius: Radius.surface))
                    .contentShape(.rect(cornerRadius: Radius.surface))
                }
                .buttonStyle(.plain)
                .disabled(taking || accepted)
                Button { dismiss() } label: {
                    Text("Pas maintenant").textRole(.body).foregroundStyle(Palette.ink)
                        .frame(maxWidth: .infinity, minHeight: 44)
                        .contentShape(.rect)
                }
                .buttonStyle(.plain)
            }
        }
        .padding(.top, Space.xs)
    }

    /// Each measure once, the cycle in force against the one proposed; at the accessibility
    /// sizes each pair stacks under its measure.
    private func comparison(_ proposal: Notebook.CycleProposalView) -> some View {
        let rows = Self.rows(proposal)
        return Group {
            if typeSize.isAccessibilitySize {
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(Array(rows.enumerated()), id: \.offset) { index, row in
                        if index > 0 { rule }
                        VStack(alignment: .leading, spacing: 2) {
                            Text(row.measure).textRole(.body).foregroundStyle(Palette.muted)
                            Text("Actuel : \(row.current ?? "aucun")").textRole(.body).foregroundStyle(Palette.muted)
                            Text("Proposé : \(row.proposed)").textRole(.body).fontWeight(.semibold)
                        }
                        .padding(.vertical, Space.s)
                        .accessibilityElement(children: .combine)
                    }
                }
            } else {
                Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: Space.s, verticalSpacing: 0) {
                    GridRow {
                        Color.clear.gridCellUnsizedAxes([.horizontal, .vertical])
                        Text("Actuel")
                        Text("Proposé")
                    }
                    .textRole(.caption).foregroundStyle(Palette.muted)
                    .padding(.bottom, Space.xs)
                    .accessibilityHidden(true)
                    ForEach(Array(rows.enumerated()), id: \.offset) { _, row in
                        rule.gridCellColumns(3)
                        GridRow {
                            Text(row.measure).foregroundStyle(Palette.muted)
                                .frame(maxWidth: .infinity, alignment: .leading)
                            Text(row.current ?? "–").foregroundStyle(Palette.muted)
                            Text(row.proposed).fontWeight(.semibold)
                        }
                        .textRole(.body)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(.vertical, Space.s)
                        .accessibilityElement(children: .ignore)
                        .accessibilityLabel("\(row.measure) : actuel \(row.current ?? "aucun"), proposé \(row.proposed)")
                    }
                }
            }
        }
    }

    /// The measures compared, each with the cycle in force's value when it has one.
    private static func rows(_ proposal: Notebook.CycleProposalView)
        -> [(measure: String, current: String?, proposed: String)] {
        let current = proposal.current
        let qualities = proposal.weeks.map(\.qualities).max() ?? 0
        var rows: [(measure: String, current: String?, proposed: String)] = [
            ("Cycle", current.kind.map(PlanWords.kind), "Préparation"),
            ("Durée", nil, "\(proposal.weeks.count) semaines"),
            ("Volume au plus", current.volumeKm.map { "\(Numbers.text($0))\u{00a0}km" },
             "\(Numbers.text(proposal.peakKm))\u{00a0}km"),
            ("Séances clés par semaine", current.qualities.map(String.init), "\(qualities) au plus"),
            ("Sortie longue au plus", nil, "\(Numbers.text(proposal.longRunKm))\u{00a0}km"),
        ]
        if proposal.flagships > 0 { rows.append(("Séances phares", nil, "\(proposal.flagships)")) }
        return rows
    }

    private var rule: some View {
        Rectangle().fill(Palette.grid).frame(height: 1 / displayScale).accessibilityHidden(true)
    }

    private func take(_ proposal: Notebook.CycleProposalView) async {
        guard case .signedIn(let client) = session.state, !taking, !accepted else { return }
        taking = true
        defer { taking = false }
        do {
            try await client.takeCycleProposal(proposal.id)
            accepted = true
            await taken()
            dismiss()
        } catch .signedOut(let message) {
            session.forget(saying: message.isEmpty ? nil : message)
        } catch {
            failure = NotebookSession.words(for: error)
        }
    }
}
