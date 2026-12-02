import SwiftUI

extension EnvironmentValues {
    /// Opens the settings sheet; Today's bar carries its button.
    @Entry var openSettings: (() -> Void)?
    /// The connected notebook, for what a screen loads on its own (the weather).
    @Entry var notebook: NotebookSession?
}
