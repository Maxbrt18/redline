import SwiftUI

/// The six roles a piece of text takes. Every one is a system text style, so all follow the
/// reader's text size; figures are the sixth role, in Barlow (`FigureRole`).
enum TextRole {
    /// A screen's title outside the track.
    case title
    /// A section's head.
    case heading
    /// What a line says.
    case body
    /// What a line adds: a session's title in a list, a detail.
    case secondary
    /// The smallest words: a weekday, a unit, a note under a row.
    case caption

    var font: Font {
        switch self {
        case .title: .title2.bold()
        case .heading: .title3.bold()
        case .body: .body
        case .secondary: .subheadline
        case .caption: .footnote
        }
    }
}

/// The six sizes of a figure. Each grows with a text style and stops at a cap, so that a
/// figure never breaks over several lines at the accessibility sizes; its unit and its
/// words keep growing.
enum FigureRole {
    /// The one figure of a screen read at arm's length: the guided strength session.
    case display
    /// The day's one prescription or result, on Today.
    case day
    /// The figure of a screen's head: a week, a progress reading, a session's detail.
    case hero
    /// The figure of a section, a card or a chart's reading.
    case large
    /// A figure leading a row: a day's number.
    case medium
    /// A figure inside a line of text.
    case inline

    var size: CGFloat {
        switch self {
        case .display: 120
        case .day: 96
        case .hero: 72
        case .large: 40
        case .medium: 22
        case .inline: 17
        }
    }

    var style: Font.TextStyle {
        switch self {
        case .display, .day, .hero: .largeTitle
        case .large: .title
        case .medium: .title3
        case .inline: .body
        }
    }

    /// The largest text size the figure follows.
    var cap: DynamicTypeSize {
        switch self {
        case .display, .day, .hero: .xxLarge
        case .large: .xxxLarge
        case .medium: .accessibility1
        case .inline: .accessibility3
        }
    }

    /// The system type of the unit set on the figure's baseline (`km`, `bpm`, `%`): it keeps
    /// growing past the figure's cap.
    var unit: Font {
        switch self {
        case .display, .day: .title.weight(.semibold)
        case .hero: .title2.weight(.semibold)
        case .large: .title3.weight(.semibold)
        case .medium: .body.weight(.semibold)
        case .inline: .subheadline.weight(.semibold)
        }
    }
}

/// Whether a figure is done (solid, full weight) or planned (lighter, in a quieter colour
/// chosen by the caller).
enum FigureState {
    case done, planned

    var weight: Font.Weight { self == .done ? .bold : .semibold }
}

extension View {
    /// Text in one of the six roles.
    func textRole(_ role: TextRole) -> some View {
        font(role.font)
    }

    /// A figure in Barlow at one of its sizes, with tabular digits, capped in size.
    func figure(_ role: FigureRole, _ state: FigureState = .done) -> some View {
        font(.figure(role.size, weight: state.weight, relativeTo: role.style))
            .monospacedDigit()
            .lineLimit(1)
            .dynamicTypeSize(...role.cap)
    }
}

/// The spacing scale: every padding and stack spacing is one of these. Each gap of a page has
/// one owner: a stack's spacing or a padding, never both.
enum Space {
    /// From a label to its value.
    static let xxs: CGFloat = 4
    /// Inside a phrase: a figure and its qualifier, a title and its line.
    static let xs: CGFloat = 8
    /// From a heading to its content (`heading`), and a plain row's vertical inset.
    static let s: CGFloat = 12
    /// Inside a grouped surface.
    static let m: CGFloat = 16
    /// From a page's title to its subject.
    static let l: CGFloat = 24
    /// After the main reading, and between two ordinary sections.
    static let xl: CGFloat = 32
    /// Between two independent stories of a page.
    static let xxl: CGFloat = 40
    /// The page's side margin: a screen's title, hero and content all start on it.
    static let gutter: CGFloat = 20
    /// From a section's heading to its content, owned by `TitledSection`.
    static let heading: CGFloat = s
    /// Between two sections of a page, and from the head of a page to its first section.
    static let section: CGFloat = xl
    /// Before a new subject: a story that shares nothing with the one above it. Applied
    /// where a page changes subject, never as a padding on every section.
    static let subject: CGFloat = xxl
    /// From the track, or a paper screen's head, to the page.
    static let pageTop: CGFloat = l
}

/// The corner radii: a surface a finger presses, a mark in a chart, a grouped section on the
/// paper, and the day's card with the panel it holds, whose corners stay concentric.
enum Radius {
    static let surface: CGFloat = 12
    static let mark: CGFloat = 4
    static let card: CGFloat = 16
    static let dayCard: CGFloat = 32
    /// The panel sits `Space.xs` inside the day's card.
    static let dayPanel: CGFloat = dayCard - Space.xs
}
