import RedlineKit
import SwiftUI

/// A section title on a rule, never a box; a few words may follow it on the right. The
/// space above it is the page's: sections are stacked `Space.section` apart, so a section
/// that opens a page sits right under its head.
///
/// The gap under the title has one owner. `TitledSection` owns it, at `Space.heading`, and
/// sets `gap` to zero. A title placed on its own keeps `Space.xs` under it, and whatever
/// spacing its caller's stack adds: such a caller owns that gap, not the title.
struct SectionTitle: View {
    let text: String
    var meta: String?
    /// The space under the title, for a title placed outside `TitledSection`.
    var gap: CGFloat = Space.xs

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .firstTextBaseline) {
                title
                Spacer(minLength: Space.xs)
                if let meta { Text(meta).textRole(.caption).foregroundStyle(Palette.muted).multilineTextAlignment(.trailing) }
            }
            VStack(alignment: .leading, spacing: Space.xxs) {
                title
                if let meta { Text(meta).textRole(.caption).foregroundStyle(Palette.muted) }
            }
        }
        .padding(.bottom, gap)
    }

    private var title: some View {
        Text(text).textRole(.heading).accessibilityAddTraits(.isHeader)
    }
}

/// A section of a page: its title, then its content `Space.heading` below, the one gap
/// between them. The content keeps its own rhythm (`spacing`), and the space above the
/// section stays the page's.
struct TitledSection<Content: View>: View {
    let title: String
    var meta: String?
    /// The spacing between the content's own pieces.
    var spacing: CGFloat = Space.s
    @ViewBuilder var content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: Space.heading) {
            SectionTitle(text: title, meta: meta, gap: 0)
            VStack(alignment: .leading, spacing: spacing) { content }
                .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}
