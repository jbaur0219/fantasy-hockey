import UIKit
import WebKit
import Capacitor

/// The app's web view. Same as Capacitor's, plus:
///  - Ryft's own native plugin (ESPN sign-in, Keychain token, icon, badge, Yahoo sign-in browser),
///  - a router that serves the bundled page for the server-style addresses the app's code uses
///    (/login, /connect/espn, /connect/yahoo), so the shared web code needs no special cases.
class RyftBridgeViewController: CAPBridgeViewController {
    override open func router() -> Router {
        return RyftRouter()
    }

    override open func capacitorDidLoad() {
        bridge?.registerPluginInstance(RyftNativePlugin())
        webView?.scrollView.contentInsetAdjustmentBehavior = .never
        webView?.allowsLinkPreview = false
        // match the app's page background while the first page draws (no white flash in dark mode)
        webView?.isOpaque = false
        webView?.backgroundColor = .systemGroupedBackground
        view.backgroundColor = .systemGroupedBackground
    }
}

struct RyftRouter: Router {
    var basePath: String = ""

    private static let pages: [String: String] = [
        "/login": "/login.html",
        "/join": "/login.html",
        "/connect/espn": "/connect-espn.html",
        "/connect/yahoo": "/yahoo.html",
    ]

    func route(for path: String) -> String {
        let clean = path.count > 1 && path.hasSuffix("/") ? String(path.dropLast()) : path
        if let page = RyftRouter.pages[clean] {
            return basePath + page
        }
        if URL(fileURLWithPath: path).pathExtension.isEmpty {
            return basePath + "/index.html"
        }
        return basePath + path
    }
}
