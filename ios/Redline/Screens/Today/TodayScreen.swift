import RedlineKit
import SwiftUI

/// The week's position and today's session come from the same dated response.
struct TodayScreen: View {
    let session: NotebookSession
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        ScrollViewReader { scroll in
            NotebookScreen(title: NotebookTab.today.title, session: session, model: ScreenModel(.today),
                           overline: { Day($0.date)?.spelled().capitalizedFirst }, overlinePlacement: .below, settings: true,
                           placeholder: .today, fallback: { AnyView(TodaySummary(today: $0)) }) { today in
                VStack(alignment: .leading, spacing: Space.xl) {
                    TodayWeek(today: today)
                    DayHead(today: today, reading: TodayReading(today))
                }
                .padding(.top, Space.s)
            } content: { today in
                TodayContent(today: today, reading: TodayReading(today)) { id in
                    // No anchor: move only enough to reveal the newly opened controls.
                    withAnimation(reduceMotion ? nil : .snappy(duration: 0.24, extraBounce: 0)) {
                        scroll.scrollTo(id)
                    }
                }
            }
        }
    }
}
