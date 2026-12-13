import SwiftUI

/// Opens a week from outside Programme by its ISO label: Today's week strip. The root
/// decides where it opens: Programme's week, or a week pushed on the caller's stack when
/// Programme holds an edit in progress.
struct OpenWeekAction {
    let action: (String) -> Void

    func callAsFunction(_ label: String) { action(label) }

    /// Outside a stack wired by the root: nothing opens.
    static let unwired = OpenWeekAction { _ in }
}

/// Pushes a screen on the stack the caller sits in, by the value its destination reads.
/// A menu or a long press uses it where a `NavigationLink` cannot sit.
struct PushAction {
    let action: (any Hashable) -> Void

    func callAsFunction(_ value: some Hashable) { action(value) }

    static let unwired = PushAction { _ in }
}

/// The week the athlete declares, opened from Programme's menu.
struct WeekSettingsLink: Hashable {}

extension EnvironmentValues {
    @Entry var openWeek = OpenWeekAction.unwired
    @Entry var push = PushAction.unwired
    /// Each change brings the page back to its top: a week opened from Today.
    @Entry var pageTop = 0
}
