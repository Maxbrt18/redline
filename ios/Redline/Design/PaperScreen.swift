import SwiftUI

/// A screen on paper: a line above the title when the screen has one, the title drawn on
/// the gutter, then the head and the page. The bar's compact title takes over once the
/// drawn title has scrolled away. Today carries the button to the settings.
struct PaperScreen<Hero: View, Content: View>: View {
    let title: LocalizedStringKey
    var overline: String?
    var settings = false
    @ViewBuilder var hero: Hero
    @ViewBuilder var content: Content
    @State private var titleInView = true
    @Environment(\.openSettings) private var openSettings

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                VStack(alignment: .leading, spacing: Space.xxs) {
                    VStack(alignment: .leading, spacing: 0) {
                        if let overline {
                            Text(overline).font(.footnote.weight(.semibold)).foregroundStyle(Palette.muted)
                        }
                        PageTitle(title: title)
                    }
                    // One title at a time: the drawn one fades as the bar's takes over.
                    .opacity(titleInView ? 1 : 0)
                    hero
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, Space.gutter)
                .padding(.bottom, Space.pageTop)
                content
                    .padding(.horizontal, Space.gutter)
            }
        }
        .background(Palette.bg)
        .compactTitle(title, inView: $titleInView)
        .toolbar {
            if settings, let openSettings {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Réglages", systemImage: "gearshape", action: openSettings).tint(Palette.ink)
                }
            }
        }
    }
}

/// A form on the paper: its rows on the card, like every other surface of the app,
/// rather than on the system's grouped grey. The row background is set on the content,
/// since a Form does not hand it down to its rows.
struct PaperForm<Content: View>: View {
    @ViewBuilder var content: Content

    var body: some View {
        Form { content.listRowBackground(Palette.card) }
            .scrollContentBackground(.hidden)
            .background(Palette.bg)
    }
}
