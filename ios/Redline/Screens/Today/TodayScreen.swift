import RedlineKit
import SwiftUI

/// Today: the day's session on paper, then what is to be done now and the rest of the day.
struct TodayScreen: View {
    let session: NotebookSession
    /// Leads to another tab: the week's strip to Programme.
    let openTab: (NotebookTab) -> Void

    var body: some View {
        NotebookScreen(title: NotebookTab.today.title, session: session, model: ScreenModel(.today),
                       overline: { Day($0.date)?.spelled().capitalizedFirst }, settings: true) { today in
            DayHead(today: today, layout: TodayLayout(today))
        } content: { today in
            TodayContent(today: today, layout: TodayLayout(today), openTab: openTab)
        }
    }
}
