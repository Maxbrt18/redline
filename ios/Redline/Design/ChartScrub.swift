import SwiftUI
import UIKit

extension View {
    /// VoiceOver steps through the weeks only where a reading follows them.
    @ViewBuilder func adjustable(_ enabled: Bool,
                                 action: @escaping (AccessibilityAdjustmentDirection) -> Void) -> some View {
        if enabled { accessibilityAdjustableAction(action) } else { self }
    }
}

/// A sideways scrub over a plot: a pan that begins only when the finger moves more across than
/// up or down, so that a vertical drag stays the page's scroll. It reports the finger's
/// position in the plot, then its end.
struct ChartScrub: UIGestureRecognizerRepresentable {
    let changed: (CGFloat) -> Void
    let ended: () -> Void

    func makeUIGestureRecognizer(context: Context) -> UIPanGestureRecognizer {
        let pan = UIPanGestureRecognizer()
        pan.delegate = context.coordinator
        return pan
    }

    func makeCoordinator(converter: CoordinateSpaceConverter) -> Coordinator {
        Coordinator()
    }

    func handleUIGestureRecognizerAction(_ recognizer: UIPanGestureRecognizer, context: Context) {
        switch recognizer.state {
        case .began, .changed: changed(context.converter.localLocation.x)
        case .ended: ended()
        default: break
        }
    }

    final class Coordinator: NSObject, UIGestureRecognizerDelegate {
        func gestureRecognizerShouldBegin(_ recognizer: UIGestureRecognizer) -> Bool {
            guard let pan = recognizer as? UIPanGestureRecognizer else { return false }
            let velocity = pan.velocity(in: pan.view)
            return abs(velocity.x) > abs(velocity.y)
        }
    }
}
