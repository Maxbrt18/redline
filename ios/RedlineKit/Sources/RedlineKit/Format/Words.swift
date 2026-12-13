import Foundation

public extension String {
    /// The first letter in capital, as a sentence starts.
    var capitalizedFirst: String { prefix(1).uppercased() + dropFirst() }

    /// A session's title up to its first comma: « EF » for « EF, permis accompagné ».
    var shortTitle: String { split(separator: ",").first.map { $0.trimmingCharacters(in: .whitespaces) } ?? self }
}
