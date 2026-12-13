import RedlineKit
import SwiftUI

/// The sky as a symbol in one ink, its layers told apart by the system's hierarchical
/// rendering: the weather keeps to the page's palette, and its words say what it is.
struct SkySymbol: View {
    let name: String

    init(sky: Sky) {
        name = Self.name(sky)
    }

    var body: some View {
        Image(systemName: name)
            .symbolRenderingMode(.hierarchical)
            .foregroundStyle(Palette.muted)
            .accessibilityHidden(true)
    }

    static func name(_ sky: Sky) -> String {
        switch sky.look {
        case .sun: "sun.max.fill"
        case .moon: "moon.stars.fill"
        case .partly: sky.day ? "cloud.sun.fill" : "cloud.moon.fill"
        case .cloud: "cloud.fill"
        case .fog: "cloud.fog.fill"
        case .rain: "cloud.rain.fill"
        case .snow: "cloud.snow.fill"
        case .storm: "cloud.bolt.rain.fill"
        }
    }
}
