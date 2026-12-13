import SwiftUI

/// Where a screen's line about its title sits: above it, or beneath it.
enum OverlinePlacement {
    case above, below
}

/// A screen on paper: a line beside the title when the screen has one, the title drawn on
/// the gutter, then the head and the page. A line not known yet keeps its place, so that the
/// title never moves. The bar's compact title takes over once the drawn title has scrolled
/// under it; a status takes its place there. Today carries the button to the settings.
struct PaperScreen<Hero: View, Content: View>: View {
    let title: LocalizedStringKey
    var overline: String?
    /// Keeps the line's place while it is not known yet.
    var reservesOverline = false
    var overlinePlacement = OverlinePlacement.above
    var settings = false
    /// What the bar says instead of the compact title.
    var status: BarStatus?
    var retry: (() -> Void)?
    @ViewBuilder var hero: Hero
    @ViewBuilder var content: Content
    @State private var titleInView = true
    /// The drawn title's bottom in the page: the bar takes over once it has scrolled past.
    @State private var titleBottom: CGFloat = 44
    @Environment(\.openSettings) private var openSettings
    @Environment(\.pageTop) private var pageTop
    @State private var position = ScrollPosition(edge: .top)

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                VStack(alignment: .leading, spacing: Space.xxs) {
                    VStack(alignment: .leading, spacing: 0) {
                        if overlinePlacement == .above { line }
                        PageTitle(title: title)
                            .onGeometryChange(for: CGFloat.self) { $0.frame(in: .named(Self.page)).maxY } action: { titleBottom = $0 }
                        if overlinePlacement == .below { line }
                    }
                    // One title at a time: the drawn one fades as the bar's takes over.
                    .opacity(titleInView ? 1 : 0)
                    .accessibilityHidden(!titleInView)
                    hero
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, Space.gutter)
                .padding(.bottom, Space.pageTop)
                content
                    .padding(.horizontal, Space.gutter)
            }
            .coordinateSpace(.named(Self.page))
        }
        .scrollPosition($position)
        .onChange(of: pageTop) { position.scrollTo(edge: .top) }
        .background(Palette.bg)
        .compactTitle(title, inView: $titleInView, after: titleBottom, status: status, retry: retry)
        .toolbar {
            if settings, let openSettings {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Réglages", systemImage: "gearshape", action: openSettings).tint(Palette.ink)
                }
            }
        }
    }

    private static var page: String { "paper" }

    /// The line beside the title, or its empty place while it is not known.
    @ViewBuilder private var line: some View {
        if let overline {
            Text(overline).font(.footnote.weight(.semibold)).foregroundStyle(Palette.muted)
        } else if reservesOverline {
            Text(verbatim: " ").font(.footnote.weight(.semibold)).accessibilityHidden(true)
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
