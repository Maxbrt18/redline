import SwiftUI

/// The week the athlete declares, opened from Programme's menu: the runs a week, the long
/// run's days and the habits, next to the program they shape.
struct WeekSettingsScreen: View {
    let session: NotebookSession

    var body: some View {
        Form {
            WeekSettingsSection(session: session)
        }
        .paperForm()
        .navigationTitle("Mes jours et habitudes")
        .navigationBarTitleDisplayMode(.inline)
    }
}
