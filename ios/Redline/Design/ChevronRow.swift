import SwiftUI

/// A row that opens another screen: its words in ink, a line under them when it needs one, a
/// short value, then a chevron. Placed in a `NavigationLink` or a plain button, on the paper:
/// rows of a group are told apart by space, never by a rule or a white box. The row is never
/// shorter than the 44 pt a finger needs.
struct ChevronRow: View {
    let text: String
    /// A line under the words: a date, a scope.
    var detail: String?
    /// A short reading before the chevron: `8,4 km`, `2,5`.
    var value: String?

    var body: some View {
        HStack(spacing: Space.s) {
            VStack(alignment: .leading, spacing: 2) {
                Text(text).textRole(.body).foregroundStyle(Palette.ink)
                if let detail { Text(detail).textRole(.secondary).foregroundStyle(Palette.muted) }
            }
            Spacer(minLength: Space.xs)
            if let value {
                Text(value).textRole(.body).monospacedDigit().foregroundStyle(Palette.muted)
                    .multilineTextAlignment(.trailing)
            }
            Image(systemName: "chevron.right")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(Palette.faint)
                .accessibilityHidden(true)
        }
        .padding(.vertical, Space.s)
        .frame(minHeight: 44)
        .contentShape(.rect)
        .accessibilityElement(children: .combine)
    }
}
