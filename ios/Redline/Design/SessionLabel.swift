import SwiftUI

/// The geometry a session line shares with what lines up on it: a rest's words, a note, the
/// line between two sessions.
enum SessionMetrics {
    /// From a group's edge to a session's symbol, and to the words of a rest beside it.
    static let inset: CGFloat = Space.s
    /// The small family badge's side before Dynamic Type, as `FamilyBadge(small: true)` draws it.
    static let badge: CGFloat = 24
}

/// One session as a line reads it: its sport, its name, the measure attached to it, the
/// remarks under the name, and a trailing slot the caller fills (a `SessionChevron`, a
/// button). The measure goes under the name before the name wraps in a narrow strip. What
/// opens under the head (`below`) aligns with the name, and the head holds still: the
/// symbol, the trailing slot and a date centred on it with `first` stay put. It draws, it
/// does not act: the caller wraps it in its own link or button, or places a real action in
/// `trailing` or `below`.
struct SessionLabel<Measure: View, Remarks: View, Trailing: View, Below: View>: View {
    let family: Family
    let name: String
    /// A name said but not done: a skipped session.
    var nameMuted = false
    /// The first session of a dated group: a `DayIndex` beside it centres on this head.
    var first = false
    private let measure: Measure
    private let remarks: Remarks
    private let trailing: Trailing
    private let below: Below
    @ScaledMetric(relativeTo: .footnote) private var badge: CGFloat = SessionMetrics.badge

    init(family: Family, name: String, nameMuted: Bool = false, first: Bool = false,
         @ViewBuilder measure: () -> Measure, @ViewBuilder remarks: () -> Remarks,
         @ViewBuilder trailing: () -> Trailing, @ViewBuilder below: () -> Below) {
        self.family = family
        self.name = name
        self.nameMuted = nameMuted
        self.first = first
        self.measure = measure()
        self.remarks = remarks()
        self.trailing = trailing()
        self.below = below()
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Space.xxs) {
            HStack(alignment: .center, spacing: Space.xs) {
                FamilyBadge(family: family, small: true)
                VStack(alignment: .leading, spacing: 2) {
                    ViewThatFits(in: .horizontal) {
                        HStack(alignment: .firstTextBaseline, spacing: Space.xs) {
                            title.fixedSize(horizontal: true, vertical: false)
                            Spacer(minLength: Space.xs)
                            measure
                        }
                        VStack(alignment: .leading, spacing: Space.xxs) {
                            title
                            measure
                        }
                    }
                    remarks
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                trailing
            }
            .frame(minHeight: 40)
            .firstSession(first)
            below
                .padding(.leading, badge + Space.xs)
        }
        .padding(.horizontal, SessionMetrics.inset)
        .padding(.vertical, Space.xs)
        .frame(maxWidth: .infinity, minHeight: 56, alignment: .leading)
        .contentShape(.rect)
    }

    private var title: some View {
        Text(name)
            .textRole(.body).fontWeight(.semibold)
            .foregroundStyle(nameMuted ? Palette.muted : Palette.ink)
    }
}

extension SessionLabel where Remarks == EmptyView, Below == EmptyView {
    init(family: Family, name: String, nameMuted: Bool = false, first: Bool = false,
         @ViewBuilder measure: () -> Measure, @ViewBuilder trailing: () -> Trailing) {
        self.init(family: family, name: name, nameMuted: nameMuted, first: first, measure: measure,
                  remarks: { EmptyView() }, trailing: trailing, below: { EmptyView() })
    }
}

/// A session's measure on its line: a fact in Barlow ink, a plan in the second rank with its
/// sign and unit, in ink when it is the next thing to do.
struct SessionMeasure: View {
    enum State { case actual, planned, next, skipped }

    let text: String
    let state: State

    var body: some View {
        switch state {
        case .actual:
            Text(text).figure(.inline, .done).foregroundStyle(Palette.ink)
        case .planned, .next, .skipped:
            Text(text).textRole(.secondary).foregroundStyle(state == .next ? Palette.ink : Palette.muted)
                .strikethrough(state == .skipped)
                .lineLimit(1)
                .fixedSize()
        }
    }
}

/// The trailing slot of a session line: right opens a screen, down unfolds in place and turns
/// up once open, nothing for a line with no such action. The slot keeps its width on every
/// line of a group, so that the measures line up.
struct SessionChevron: View {
    enum Action: Equatable {
        case opens
        case unfolds(open: Bool)
        case none
    }

    let action: Action

    var body: some View {
        Group {
            switch action {
            case .opens:
                Image(systemName: "chevron.right")
            case .unfolds(let open):
                Image(systemName: "chevron.down").rotationEffect(.degrees(open ? 180 : 0))
            case .none:
                Color.clear
            }
        }
        .font(.caption.weight(.semibold))
        .foregroundStyle(Palette.faint)
        .frame(width: 14)
        .accessibilityHidden(true)
    }
}

/// The line between two sessions of one group, one physical pixel in `grid`, starting at
/// their names: only where the target changes.
struct SessionDivider: View {
    @Environment(\.displayScale) private var scale
    @ScaledMetric(relativeTo: .footnote) private var badge: CGFloat = SessionMetrics.badge

    var body: some View {
        Rectangle().fill(Palette.grid).frame(height: 1 / scale)
            .padding(.leading, SessionMetrics.inset + badge + Space.xs)
            .accessibilityHidden(true)
    }
}
