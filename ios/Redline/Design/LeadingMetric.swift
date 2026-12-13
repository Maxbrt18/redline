import RedlineKit
import SwiftUI

/// The leading reading of a page or a section: one Barlow figure, its unit on the same
/// baseline, and one or two lines of words beside it. The first line of words sits on the
/// figure's baseline, so that « 55′ au maximum » reads as one phrase; a second line hangs
/// under it. When the words do not fit beside the figure (a long qualifier, the larger text
/// sizes) they go under it, in the same order. The figure keeps its role's cap; its unit and
/// its words keep growing.
///
/// The value is formatted by its caller with `Numbers`. A missing value is unknown, never a
/// zero: it shows a dash and is read as unknown. By default VoiceOver reads the whole as one
/// element; a reading whose words hold a control passes `readsAsOne: false`, so that the
/// control stays its own element.
struct LeadingMetric<Context: View>: View {
    let role: FigureRole
    /// The figure, formatted; nil when the value is unknown.
    let value: String?
    /// The unit set on the figure's baseline: `km`, `bpm`, `%`. A prime stays in the value.
    var unit: String?
    var state: FigureState = .done
    /// The figure's colour: ink for a fact, the red line for the instruction of the day or a
    /// limit. A planned or unknown value reads in `Palette.muted` whatever this says.
    var color: Color = Palette.ink
    /// What VoiceOver reads for the figure and its unit, when the visible text reads badly.
    var spoken: String?
    var readsAsOne = true
    @ViewBuilder var context: Context

    var body: some View {
        let layout = ViewThatFits(in: .horizontal) {
            HStack(alignment: .lastTextBaseline, spacing: Space.s) {
                figure
                words.alignmentGuide(.lastTextBaseline) { $0[.firstTextBaseline] }
            }
            VStack(alignment: .leading, spacing: Space.xxs) {
                figure
                words
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        if readsAsOne {
            layout.accessibilityElement(children: .combine)
        } else {
            layout.accessibilityElement(children: .contain)
        }
    }

    private var tint: Color {
        value == nil || state == .planned ? Palette.muted : color
    }

    private var figure: some View {
        HStack(alignment: .lastTextBaseline, spacing: unit.map { $0.hasPrefix("%") } == true ? 1 : Space.xxs) {
            Text(value ?? "–").figure(role, value == nil ? .planned : state)
                // Barlow's prime advances 0.45 em for 0.19 em of ink: its blank tail would push
                // the qualifier away from the figure.
                .padding(.trailing, value?.hasSuffix("′") == true ? -role.size * 0.22 : 0)
            if let unit { Text(unit).font(role.unit) }
        }
        .foregroundStyle(tint)
        .fixedSize()
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(spokenFigure)
    }

    private var spokenFigure: String {
        if let spoken { return spoken }
        guard let value else { return "inconnu" }
        return [Numbers.spoken(value), unit].compactMap { $0 }.joined(separator: " ")
    }

    private var words: some View {
        VStack(alignment: .leading, spacing: 2) { context }
            .textRole(.body)
            .foregroundStyle(Palette.muted)
            .fixedSize(horizontal: false, vertical: true)
    }
}

extension LeadingMetric where Context == EmptyView {
    /// A figure and its unit, with no words beside them.
    init(role: FigureRole, value: String?, unit: String? = nil, state: FigureState = .done,
         color: Color = Palette.ink, spoken: String? = nil) {
        self.init(role: role, value: value, unit: unit, state: state, color: color, spoken: spoken) { EmptyView() }
    }
}
