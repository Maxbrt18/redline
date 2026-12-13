import RedlineKit
import SwiftUI

/// Planned and done, one line per measure. Every limit sits at the same place on its rail,
/// so the limits read as one red stroke down the block; what passes it spills in red dots
/// and its figure turns to the red line. A target that is not a limit is an ink tick. A row
/// with nothing measured keeps its planned figure, lighter and muted, and is read as planned.
/// At the accessibility sizes the label and the figure go above the rail, which takes the
/// full width.
struct LimitRows: View {
    struct Row: Identifiable {
        let label: String
        /// The rail's start; the mark sits at three quarters of it.
        var low: Double = 0
        var cap: Double?
        var target: Double?
        /// Where the dotted band starts, up to the mark.
        var band: Double?
        var fill: Double?
        let value: String
        let sub: String
        var id: String { label }

        var mark: Double { cap ?? target ?? 0 }
        var measured: Bool { fill != nil }
        var crossed: Bool { cap.map { cap in fill.map { $0 > cap } ?? false } ?? false }
    }

    let rows: [Row]
    private static let markAt = 0.75
    @Environment(\.dynamicTypeSize) private var typeSize
    @ScaledMetric(relativeTo: .subheadline) private var labelWidth: CGFloat = 70
    @ScaledMetric(relativeTo: .title3) private var valueWidth: CGFloat = 78
    @State private var limitWidth: CGFloat = 0

    var body: some View {
        let stacked = typeSize.isAccessibilitySize
        VStack(alignment: .leading, spacing: stacked ? Space.s : 0) {
            if rows.contains(where: { $0.cap != nil }), stacked {
                // Stacked rows put words between the rails: the legend goes above them all.
                Text("le trait rouge marque la limite")
                    .font(.caption2.weight(.semibold))
                    .foregroundStyle(Palette.accent)
            } else if rows.contains(where: { $0.cap != nil }) {
                GeometryReader { geometry in
                    // Centred on the stroke, and kept inside the rail at either end.
                    let x = geometry.size.width * Self.markAt - limitWidth / 2
                    Text("limite")
                        .font(.caption2.weight(.semibold))
                        .foregroundStyle(Palette.accent)
                        .fixedSize()
                        .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { limitWidth = $0 }
                        .offset(x: min(max(x, 0), max(geometry.size.width - limitWidth, 0)))
                }
                .frame(height: 14)
                .padding(.leading, labelWidth + Space.s)
                .padding(.trailing, valueWidth + Space.s)
            }
            ForEach(rows) { row in
                Group {
                    if stacked {
                        VStack(alignment: .leading, spacing: Space.xs) {
                            HStack(alignment: .firstTextBaseline) {
                                label(row)
                                Spacer(minLength: Space.xs)
                                figure(row, alignment: .trailing)
                            }
                            rail(row).frame(height: 8).padding(.vertical, Space.s)
                        }
                    } else {
                        HStack(spacing: Space.s) {
                            label(row).frame(width: labelWidth, alignment: .leading)
                            rail(row).frame(height: 8)
                            figure(row, alignment: .trailing).frame(width: valueWidth, alignment: .trailing)
                        }
                        .frame(minHeight: 46)
                    }
                }
                .accessibilityElement(children: .combine)
                .accessibilityValue(row.measured ? "" : "prévu")
            }
        }
    }

    private func label(_ row: Row) -> some View {
        Text(row.label).textRole(.secondary).foregroundStyle(Palette.muted)
    }

    private func figure(_ row: Row, alignment: HorizontalAlignment) -> some View {
        VStack(alignment: alignment, spacing: 2) {
            // A crossed limit shows as a symbol before the figure, not by the red alone.
            HStack(alignment: .firstTextBaseline, spacing: Space.xxs) {
                if row.crossed {
                    Image(systemName: "arrow.up.right").font(.caption.weight(.bold))
                        .accessibilityLabel("au-delà de la limite")
                }
                Text(row.value).figure(.medium, row.measured ? .done : .planned)
            }
            .foregroundStyle(row.crossed ? Palette.over : row.measured ? Palette.ink : Palette.muted)
            Text(row.sub).font(.caption2).foregroundStyle(Palette.muted)
                .multilineTextAlignment(alignment == .trailing ? .trailing : .leading).lineLimit(2)
        }
    }

    private func rail(_ row: Row) -> some View {
        GeometryReader { geometry in
            let width = geometry.size.width
            let span = (row.mark - row.low) / Self.markAt
            // A rail with no span (its start at its mark) puts every value at the mark or before it.
            let x = { (value: Double) -> CGFloat in
                guard span > 0, span.isFinite else { return value >= row.mark ? width * Self.markAt : 0 }
                return width * min(max((value - row.low) / span, 0), 1)
            }
            ZStack(alignment: .leading) {
                Capsule().fill(Palette.ghost).frame(width: width, height: 8)
                if let band = row.band {
                    DotPattern.planned
                        .frame(width: max(width * Self.markAt - x(band), 0), height: 8)
                        .offset(x: x(band))
                }
                if let fill = row.fill {
                    UnevenRoundedRectangle(topLeadingRadius: 4, bottomLeadingRadius: 4)
                        .fill(Palette.data)
                        .frame(width: row.crossed ? width * Self.markAt : x(fill), height: 8)
                    if row.crossed {
                        DotPattern.over
                            .frame(width: max(x(fill) - width * Self.markAt, 0), height: 8)
                            .offset(x: width * Self.markAt)
                    }
                }
                Rectangle()
                    .fill(row.cap != nil ? Palette.accent : Palette.ink)
                    .frame(width: 2, height: row.cap != nil && !typeSize.isAccessibilitySize ? 46 : 20)
                    .offset(x: width * Self.markAt - 1)
            }
            .frame(width: width, height: 8)
        }
    }
}

extension LimitRows {
    /// A session's limits as rows: done when there is a fact, planned otherwise.
    init?(targets: Notebook.Targets, fact: Notebook.Fact?) {
        var rows: [Row] = []
        let cap = targets.distanceCapKm, aim = targets.distanceTargetKm
        if let reference = cap ?? aim {
            // A measured distance names its aim; a planned one already shows it as its figure.
            let aimed = fact?.km == nil ? "visés" : aim.map { "\(Numbers.text($0)) visés" } ?? "visés"
            rows.append(Row(label: "Distance", low: reference / 2, cap: cap, target: cap == nil ? aim : nil,
                            fill: fact?.km,
                            value: fact?.km.map { Numbers.text($0, digits: 2) } ?? Numbers.text(aim ?? reference),
                            sub: cap.map { "\(Numbers.text($0)) max" } ?? aimed))
        }
        if let minutes = targets.durationCapMin {
            rows.append(Row(label: "Durée", low: Double(minutes) / 3, cap: Double(minutes),
                            fill: fact?.durationMin.map(Double.init),
                            value: "\(fact?.durationMin ?? minutes)′", sub: "\(minutes)′ max"))
        }
        if let heart = targets.hrCapBpm {
            rows.append(Row(label: "FC moy.", low: Double(heart - 30), cap: Double(heart), fill: fact?.hrAvg,
                            value: fact?.hrAvg.map { Numbers.text($0, digits: 0) } ?? "\(heart)", sub: "\(heart) max"))
        }
        guard !rows.isEmpty else { return nil }
        self.init(rows: rows)
    }
}
