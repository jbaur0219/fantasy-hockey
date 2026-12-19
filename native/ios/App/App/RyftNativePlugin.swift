import UIKit
import WebKit
import Security
import UserNotifications
import AuthenticationServices
import Capacitor
import ActivityKit

/// Ryft's native side, called from native/ryft.js as RyftNative.<method>().
@objc(RyftNativePlugin)
public class RyftNativePlugin: CAPPlugin, CAPBridgedPlugin, ASWebAuthenticationPresentationContextProviding {
    public let identifier = "RyftNativePlugin"
    public let jsName = "RyftNative"
    public let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "info", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "tokenGet", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "tokenSet", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "tokenClear", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "espnSignIn", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "authSession", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "setIcon", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "setBadge", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "liveStatus", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "liveEnd", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "openSettings", returnType: CAPPluginReturnPromise),
    ]

    private var authSessionRef: ASWebAuthenticationSession?

    // MARK: - about this build

    @objc func info(_ call: CAPPluginCall) {
        #if DEBUG
        let env = "sandbox"          // run from Xcode: Apple's test push service
        #else
        let env = "production"       // TestFlight and the App Store
        #endif
        let v = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? ""
        let b = Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? ""
        call.resolve(["apnsEnv": env, "version": v, "build": b])
    }

    // MARK: - the account's sign-in token, kept in the Keychain

    private static let service = "app.ryft.session"

    private func keychainQuery() -> [String: Any] {
        return [kSecClass as String: kSecClassGenericPassword,
                kSecAttrService as String: RyftNativePlugin.service,
                kSecAttrAccount as String: "token"]
    }

    @objc func tokenGet(_ call: CAPPluginCall) {
        var q = keychainQuery()
        q[kSecReturnData as String] = true
        q[kSecMatchLimit as String] = kSecMatchLimitOne
        var out: AnyObject?
        if SecItemCopyMatching(q as CFDictionary, &out) == errSecSuccess,
           let data = out as? Data, let tok = String(data: data, encoding: .utf8) {
            call.resolve(["token": tok])
        } else {
            call.resolve(["token": ""])
        }
    }

    @objc func tokenSet(_ call: CAPPluginCall) {
        guard let tok = call.getString("token"), !tok.isEmpty, let data = tok.data(using: .utf8) else {
            call.reject("no token"); return
        }
        SecItemDelete(keychainQuery() as CFDictionary)
        var q = keychainQuery()
        q[kSecValueData as String] = data
        q[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        let st = SecItemAdd(q as CFDictionary, nil)
        if st == errSecSuccess {
            RyftLiveTokens.shared.resend()          // the Live Activity tokens, now with this account
            call.resolve()
        } else { call.reject("keychain \(st)") }
    }

    @objc func tokenClear(_ call: CAPPluginCall) {
        SecItemDelete(keychainQuery() as CFDictionary)
        call.resolve()
    }

    // MARK: - Sign in with ESPN

    /// Opens ESPN's own sign-in page inside the app. Once the person is signed in, ESPN's site holds two cookies,
    /// espn_s2 and SWID; we read them from the page's cookie store and hand them back. Nothing else is read or kept:
    /// the sign-in page uses a private, throwaway cookie store.
    @objc func espnSignIn(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            guard let host = self.bridge?.viewController else { call.reject("no window"); return }
            let vc = ESPNSignInViewController { result in
                switch result {
                case .success(let c): call.resolve(["s2": c.s2, "swid": c.swid])
                case .failure(let e): call.reject(e.message, e.code)
                }
            }
            let nav = UINavigationController(rootViewController: vc)
            nav.modalPresentationStyle = .pageSheet
            nav.presentationController?.delegate = vc
            host.present(nav, animated: true)
        }
    }

    // MARK: - sign-in browser for Yahoo (and any other OAuth sign-in)

    /// Apple's sign-in browser: opens `url`, closes by itself when the page sends the person to `scheme`://...
    @objc func authSession(_ call: CAPPluginCall) {
        guard let s = call.getString("url"), let url = URL(string: s), url.scheme == "https" else {
            call.reject("bad url"); return
        }
        let scheme = call.getString("scheme") ?? "ryft"
        DispatchQueue.main.async {
            let session = ASWebAuthenticationSession(url: url, callbackURLScheme: scheme) { back, err in
                self.authSessionRef = nil
                if let back = back { call.resolve(["url": back.absoluteString]) }
                else { call.reject((err as NSError?)?.localizedDescription ?? "cancelled", "CANCELLED") }
            }
            session.presentationContextProvider = self
            session.prefersEphemeralWebBrowserSession = true   // its own cookies; no "wants to use ... to sign in" prompt
            self.authSessionRef = session
            if !session.start() { self.authSessionRef = nil; call.reject("couldn't open the sign-in browser") }
        }
    }

    public func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor {
        return bridge?.viewController?.view.window ?? ASPresentationAnchor()
    }

    // MARK: - Home Screen icon and badge

    /// name: "" for the main icon, else one of midnight / light / chrome / gold (Assets: AppIcon-<name>).
    @objc func setIcon(_ call: CAPPluginCall) {
        let name = call.getString("name") ?? ""
        let allowed = ["midnight", "light", "chrome", "gold"]
        DispatchQueue.main.async {
            guard UIApplication.shared.supportsAlternateIcons else { call.reject("not supported"); return }
            let want: String? = allowed.contains(name) ? "AppIcon-\(name)" : nil
            if UIApplication.shared.alternateIconName == want { call.resolve(); return }
            UIApplication.shared.setAlternateIconName(want) { err in
                if let err = err { call.reject(err.localizedDescription) } else { call.resolve() }
            }
        }
    }

    @objc func setBadge(_ call: CAPPluginCall) {
        let n = max(0, call.getInt("count") ?? 0)
        DispatchQueue.main.async {
            if #available(iOS 17.0, *) {
                UNUserNotificationCenter.current().setBadgeCount(n) { _ in call.resolve() }
            } else {
                UIApplication.shared.applicationIconBadgeNumber = n
                call.resolve()
            }
        }
    }

    // MARK: - Live Activity (Settings > Live Activity)

    /// enabled: Live Activities allowed for Ryft in iPhone Settings; frequent: More Frequent Updates on;
    /// running: how many of Ryft's are on the Lock Screen now; supported: iOS 16.2+ (17.2+ for the server to start one).
    @objc func liveStatus(_ call: CAPPluginCall) {
        guard #available(iOS 16.2, *) else { call.resolve(["supported": false, "enabled": false, "frequent": false, "running": 0]); return }
        let info = ActivityAuthorizationInfo()
        var push = false
        if #available(iOS 17.2, *) { push = true }
        let running = Activity<RyftMatchAttributes>.activities.filter { $0.activityState == .active || $0.activityState == .stale }.count
        call.resolve(["supported": push, "enabled": info.areActivitiesEnabled, "frequent": info.frequentPushesEnabled,
                      "running": running])
    }

    /// Switch turned off: take Ryft's activities off the Lock Screen right away.
    @objc func liveEnd(_ call: CAPPluginCall) {
        guard #available(iOS 16.2, *) else { call.resolve(); return }
        Task {
            for a in Activity<RyftMatchAttributes>.activities { await a.end(nil, dismissalPolicy: .immediate) }
            call.resolve()
        }
    }

    /// Ryft's page in iPhone Settings (Live Activities, Notifications).
    @objc func openSettings(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            if let u = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(u) }
            call.resolve()
        }
    }
}
