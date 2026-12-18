import SwiftUI
import WidgetKit

/// The RyftLive extension: only the live matchup (Lock Screen + Dynamic Island) for now.
@main
struct RyftLiveBundle: WidgetBundle {
    var body: some Widget {
        RyftLiveActivity()
    }
}
