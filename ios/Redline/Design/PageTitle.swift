import SwiftUI

/// A screen's large title, drawn in the page on the gutter. The bar's own large title sits
/// on the bar's margin, which is narrower than the gutter on most iPhones.
struct PageTitle: View {
    let title: LocalizedStringKey

    var body: some View {
        Text(title)
            .font(.largeTitle.bold())
            .accessibilityAddTraits(.isHeader)
    }
}

/// What a screen's bar says in place of its compact title, for a while or until it is
/// resolved: a notice, or a refresh that failed. It never moves the page.
struct BarStatus: Equatable {
    let text: String
    var detail: String?
    /// A refresh that failed is retried from here.
    var retries = false
}

extension View {
    /// The bar of a screen that draws its own `PageTitle`: empty while that title is in
    /// view, the compact title once the page has scrolled `after` points, past the drawn
    /// title's bottom. A status takes the compact title's place. `inView` follows the title.
    func compactTitle(_ title: LocalizedStringKey, inView: Binding<Bool>, after threshold: CGFloat = 44,
                      status: BarStatus? = nil, retry: (() -> Void)? = nil) -> some View {
        onScrollGeometryChange(for: Bool.self) { geometry in
            geometry.contentOffset.y + geometry.contentInsets.top < threshold
        } action: { _, shown in
            withAnimation(.easeOut(duration: 0.15)) { inView.wrappedValue = shown }
        }
        .navigationTitle(title)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .principal) {
                ZStack {
                    let compact = status == nil && !inView.wrappedValue
                    Text(title).font(.headline)
                        .opacity(compact ? 1 : 0)
                        // One title for VoiceOver: the drawn one while it is in view.
                        .accessibilityHidden(!compact)
                    if let status {
                        StatusLabel(status: status, retry: retry).transition(.opacity)
                    }
                }
                .animation(.easeOut(duration: 0.2), value: status)
            }
        }
    }
}

/// A status in the bar, on at most two short lines; one that retries is a button.
private struct StatusLabel: View {
    let status: BarStatus
    let retry: (() -> Void)?

    var body: some View {
        // A status alone may take both lines, so an acknowledgement is read whole.
        let label = VStack(spacing: 0) {
            Text(status.text).font(.footnote.weight(.semibold)).foregroundStyle(Palette.ink)
                .lineLimit(status.detail == nil ? 2 : 1)
            if let detail = status.detail {
                Text(detail).font(.caption).foregroundStyle(Palette.muted).lineLimit(1)
            }
        }
        .multilineTextAlignment(.center)
        .minimumScaleFactor(0.8)
        .frame(minHeight: 44)
        if status.retries, let retry {
            Button(action: retry) { label.contentShape(.rect) }
                .buttonStyle(.plain)
                .accessibilityElement(children: .combine)
                .accessibilityHint("Réessaie l’actualisation")
        } else {
            label.accessibilityElement(children: .combine)
        }
    }
}
