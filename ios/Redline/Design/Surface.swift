import SwiftUI

extension View {
    /// A white surface on the paper.
    func surface() -> some View {
        frame(maxWidth: .infinity, alignment: .leading)
            .background(Palette.card, in: .rect(cornerRadius: Radius.card))
    }
}
