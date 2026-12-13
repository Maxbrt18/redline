import Foundation

/// How a session reads on a line, wherever it returns: its name, and its amounts with their
/// units held to the figures. A generic easy run and strength session read by their names in
/// full; a title of the coach's own stays as it is, up to its first comma. The kind and the
/// workout decide, never the words of the title: a title only matches a known label.
public enum SessionWords {
    /// The visible name of a session from its title and its typed kind and workout.
    public static func name(title: String, kind: String, workout: String) -> String {
        let short = title.shortTitle
        let key = kind == "strength" ? "strength" : workout
        guard let known = Notebook.kinds[key], [known.short, known.name].contains(short) else { return short }
        return name(kind: key)
    }

    /// The name of a kind of session as a line says it.
    public static func name(kind: String) -> String {
        switch kind {
        case "easy": "Endurance"
        case "strength": "Renforcement"
        default: Notebook.kinds[kind]?.name ?? kind
        }
    }

    /// Expand the short family name only when it is the first word of the routine title.
    public static func strengthTitle(_ title: String) -> String {
        let full = name(kind: "strength")
        guard !title.isEmpty else { return full }
        guard let label = Notebook.kinds["strength"]?.name, title == label || title.hasPrefix(label + " ") else {
            return title
        }
        return full + title.dropFirst(label.count)
    }

    /// `8,4 km`, its unit held to its figure. A zero is a measure: `0 km`.
    public static func km(_ value: Double) -> String { "\(Numbers.text(value))\u{00A0}km" }

    /// `48 min`, its unit held to its figure.
    public static func minutes(_ value: Int) -> String { "\(value)\u{00A0}min" }

    /// A planned figure as a line shows it, from its raw form (`≤55 min`): the sign apart
    /// from the figure, nothing breaking inside it (`≤ 55 min`). The raw form stays the one
    /// compared with the session's planned lines.
    public static func plan(_ raw: String) -> String {
        raw.replacingOccurrences(of: "≤", with: "≤\u{00A0}").replacingOccurrences(of: " ", with: "\u{00A0}")
    }
}
