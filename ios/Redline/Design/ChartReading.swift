import RedlineKit
import SwiftUI

/// The fixed reading under a weekly chart: the week inspected, its scope, its value. It
/// takes the full width under the plot and keeps one height while the finger moves, the
/// height of the tallest of the contents it reserves, at the current width and text size;
/// so the words change in place and nothing under it moves. Placed in a `NavigationLink`,
/// it ends with a chevron (`opens`), the way to open the week.
struct ChartReading: View {
    struct Content: Hashable {
        /// The week or the scope: « 28 sept. au 4 oct. ».
        var scope: String
        /// A second line under the scope: « Cette semaine », « Prévisionnel ».
        var scopeDetail: String?
        /// The measured figure; nil when nothing is measured, which reads as unknown.
        var figure: String?
        /// The words after the figure, on its baseline: « sur 40 km », « km prévus ».
        var qualifier: String = ""
        /// A second line under the value: the phase, the kind of uncertainty.
        var valueDetail: String?
        /// The figure is a plan, not a measure: it reads lighter than a measured result.
        var planned = false
    }

    let content: Content
    /// Contents whose height the reading reserves: the longest ones the chart can show.
    var reserving: [Content] = []
    var opens = false

    var body: some View {
        // The chevron sits on the first line, whatever the reading reserves under it.
        HStack(alignment: .firstTextBaseline, spacing: Space.s) {
            // One arrangement for every reserved content: side by side only when all of them
            // fit, so the words never jump between two layouts as the finger moves.
            ViewThatFits(in: .horizontal) {
                reserved { side($0) }
                reserved { stacked($0) }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if opens {
                Image(systemName: "chevron.right")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(Palette.faint)
                    .accessibilityHidden(true)
            }
        }
        .padding(.vertical, Space.xs)
        .frame(minHeight: 44)
        .contentShape(.rect)
    }

    /// The reading over the reserved contents, hidden, which set its footprint.
    private func reserved<Layout: View>(_ layout: @escaping (Content) -> Layout) -> some View {
        ZStack(alignment: .topLeading) {
            ForEach(reserving, id: \.self) { layout($0).hidden().accessibilityHidden(true) }
            layout(content).accessibilityElement(children: .combine)
        }
    }

    private func side(_ content: Content) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Space.s) {
            scope(content)
            Spacer(minLength: Space.xs)
            value(content, alignment: .trailing)
        }
    }

    private func stacked(_ content: Content) -> some View {
        VStack(alignment: .leading, spacing: Space.xxs) {
            scope(content)
            value(content, alignment: .leading)
        }
    }

    private func scope(_ content: Content) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(content.scope).textRole(.body).fontWeight(.semibold).foregroundStyle(Palette.ink)
            if let detail = content.scopeDetail {
                Text(detail).textRole(.secondary).foregroundStyle(Palette.muted)
            }
        }
    }

    private func value(_ content: Content, alignment: HorizontalAlignment) -> some View {
        VStack(alignment: alignment, spacing: 2) {
            HStack(alignment: .firstTextBaseline, spacing: Space.xxs) {
                let quiet = content.figure == nil || content.planned
                Text(content.figure ?? "–")
                    .figure(.medium, quiet ? .planned : .done)
                    .foregroundStyle(quiet ? Palette.muted : Palette.ink)
                    .accessibilityLabel(content.figure.map(Numbers.spoken) ?? "inconnu")
                if !content.qualifier.isEmpty {
                    Text(content.qualifier).textRole(.body).foregroundStyle(Palette.muted)
                }
            }
            .fixedSize()
            if let detail = content.valueDetail {
                Text(detail).textRole(.secondary).foregroundStyle(Palette.muted)
                    .multilineTextAlignment(alignment == .trailing ? .trailing : .leading)
            }
        }
    }
}

/// The selected week under a weekly chart, as Cycle and Progrès show it: the fixed
/// `ChartReading` on the paper, its date flush with the page's gutter and its value on the
/// trailing edge, in one full-width rectangle at least 56 pt high, pressed as a whole. It
/// sits 12 pt under the plot's last labels or key, a spacing its caller owns. The parent owns
/// the link, hides the system's own indicator and gives the contents the reading reserves; a
/// read-only chart may leave the reading out.
///
///     NavigationLink(value: WeekLink(label: week)) {
///         WeekSelectionLabel(content: reading, reserving: readings, opens: true)
///     }
///     .buttonStyle(.plain)
///     .navigationLinkIndicatorVisibility(.hidden)
struct WeekSelectionLabel: View {
    let content: ChartReading.Content
    var reserving: [ChartReading.Content] = []
    var opens = false

    var body: some View {
        ChartReading(content: content, reserving: reserving, opens: opens)
            .frame(maxWidth: .infinity, minHeight: 56, alignment: .leading)
            .contentShape(.rect)
    }
}

/// The marks under a weekly plot, outside it: a short red tick under the present week and an
/// ink underline under the inspected one. They differ by shape as well as by colour, so they
/// survive greyscale; when both fall on one week, the tick sits above the underline.
struct WeekIndexMarks: View {
    let geometry: WeekBarGeometry
    /// The present week, when the plot holds it.
    var present: Int?
    /// The week the reading shows.
    var selected: Int?

    static let height: CGFloat = 12

    var body: some View {
        ZStack(alignment: .topLeading) {
            if let present, (0..<geometry.count).contains(present) {
                Rectangle().fill(Palette.accent)
                    .frame(width: 2, height: 6)
                    .offset(x: geometry.center(of: present) - 1)
            }
            if let selected, (0..<geometry.count).contains(selected) {
                let width = max(geometry.planned, 8)
                Capsule().fill(Palette.ink)
                    .frame(width: width, height: 3)
                    // It follows the finger without interpolation.
                    .offset(x: geometry.center(of: selected) - width / 2, y: 9)
            }
        }
        .frame(width: geometry.width, height: Self.height, alignment: .topLeading)
        .accessibilityHidden(true)
    }
}

/// One week of a volume chart drawn with plain shapes, for a plot without Swift Charts: the
/// planned casing with a visible top tick (hatched when provisional), the narrower actual
/// bar in ink, a gap for an unknown value and a baseline mark for a measured zero. An actual
/// bar above its plan stays visible past the casing's tick.
struct WeekVolumeBar: View {
    let geometry: WeekBarGeometry
    let scale: WeekBarScale
    /// The plot's height.
    let plot: CGFloat
    var planned: Double?
    var actual: Double?
    /// The planned volume is a projection, not the week's prescription.
    var provisional = false

    var body: some View {
        ZStack(alignment: .bottom) {
            if let height = scale.height(planned, plot: plot), height > 0 {
                casing(height: height)
            }
            if let height = scale.height(actual, plot: plot) {
                if height > 0 {
                    UnevenRoundedRectangle(topLeadingRadius: 2, topTrailingRadius: 2)
                        .fill(Palette.data)
                        .frame(width: geometry.actual, height: max(height, 2))
                } else {
                    // A measured zero is a fact: a short ink mark on the baseline.
                    Rectangle().fill(Palette.ink).frame(width: geometry.actual, height: 2)
                }
            }
        }
        .frame(width: geometry.slot, height: plot, alignment: .bottom)
        .accessibilityHidden(true)
    }

    private func casing(height: CGFloat) -> some View {
        let shape = UnevenRoundedRectangle(topLeadingRadius: Radius.mark, topTrailingRadius: Radius.mark)
        return ZStack(alignment: .top) {
            if provisional {
                Hatching().clipShape(shape)
                    .overlay(shape.stroke(Palette.faint, style: StrokeStyle(lineWidth: 1, dash: [3, 2])))
            } else {
                shape.fill(Palette.ghost)
            }
            Rectangle().fill(Palette.data).frame(height: 2)
        }
        .frame(width: geometry.planned, height: height)
    }
}

/// Diagonal hatching: a planned volume that is still a projection.
private struct Hatching: View {
    var body: some View {
        Canvas { context, size in
            var lines = Path()
            var x = -size.height
            while x < size.width {
                lines.move(to: CGPoint(x: x, y: size.height))
                lines.addLine(to: CGPoint(x: x + size.height, y: 0))
                x += 5
            }
            context.stroke(lines, with: .color(Palette.faint), lineWidth: 1)
        }
    }
}
