import Foundation
import ActivityKit
import Security
import os

/// Hands the Live Activity push tokens to the Ryft server (liveact.py), which starts, updates and ends the live matchup.
///
/// - push-to-start token (iOS 17.2+): lets the server start the activity when your first game of the night begins,
///   with the app closed.
/// - each activity's update token: lets the server move the scores and end it after your last game.
///
/// Runs from AppDelegate on every launch, including the short background launch iOS gives the app right after the
/// server starts an activity, so the update token reaches the server even if the app is never opened. Posts straight
/// to the server with the account's Keychain token (the web view may not exist in a background launch).
final class RyftLiveTokens {
    static let shared = RyftLiveTokens()
    private let log = Logger(subsystem: "app.ryft.ios", category: "live")
    private var started = false
    private var watching = Set<String>()
    private var sent = [String: String]()          // kind/id -> last token sent
    private var last = [String: (kind: String, token: String, id: String?)]()   // kind/id -> newest token iOS gave us

    func start() {
        guard !started else { return }
        started = true
        guard #available(iOS 16.2, *) else { return }
        if #available(iOS 17.2, *) {
            Task { [weak self] in
                for await data in Activity<RyftMatchAttributes>.pushToStartTokenUpdates {
                    self?.post(kind: "start", token: data.hex, id: nil)
                }
            }
        }
        Task { [weak self] in
            for await act in Activity<RyftMatchAttributes>.activityUpdates { self?.watch(act) }
        }
        for act in Activity<RyftMatchAttributes>.activities { watch(act) }
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("-RyftLiveDemo") { demo() }
        #endif
    }

    @available(iOS 16.2, *)
    private func watch(_ act: Activity<RyftMatchAttributes>) {
        guard !watching.contains(act.id) else { return }
        watching.insert(act.id)
        Task { [weak self] in
            for await data in act.pushTokenUpdates { self?.post(kind: "update", token: data.hex, id: act.id) }
        }
    }

    // MARK: - to the server

    /// Right after sign-in or sign-up (RyftNativePlugin.tokenSet): send the tokens again with the new account. iOS
    /// hands over the push-to-start token once per launch, and before sign-in the server can't take it, so without
    /// this a brand-new account's first night never got its Live Activity (2026-12-19, first outside tester).
    func resend() {
        DispatchQueue.main.async {
            self.sent.removeAll()
            for (_, t) in self.last { self.post(kind: t.kind, token: t.token, id: t.id) }
        }
    }

    private func post(kind: String, token: String, id: String?) {
        let key = kind + "/" + (id ?? "")
        last[key] = (kind, token, id)
        guard sent[key] != token, let api = Self.api, let url = URL(string: api + "/api/live/token") else { return }
        sent[key] = token
        #if DEBUG
        let env = "sandbox"
        #else
        let env = "production"
        #endif
        var body: [String: Any] = ["kind": kind, "token": token, "env": env]
        if let id { body["id"] = id }
        var req = URLRequest(url: url, timeoutInterval: 20)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        if let t = Self.sessionToken() { req.setValue("Bearer " + t, forHTTPHeaderField: "Authorization") }
        req.httpBody = try? JSONSerialization.data(withJSONObject: body)
        URLSession.shared.dataTask(with: req) { [weak self] _, resp, err in
            let code = (resp as? HTTPURLResponse)?.statusCode ?? 0
            if err != nil || code != 200 {
                self?.log.error("live token \(kind, privacy: .public) not taken: \(code) \(err?.localizedDescription ?? "", privacy: .public)")
                DispatchQueue.main.async { self?.sent[key] = nil }      // try again on the next token or launch
            }
        }.resume()
    }

    /// The server's address: the same <meta name="ryft-api"> the bundled app pages carry (native/build_bundle.py).
    static let api: String? = {
        guard let u = Bundle.main.url(forResource: "index", withExtension: "html", subdirectory: "public"),
              let html = try? String(contentsOf: u, encoding: .utf8),
              let re = try? NSRegularExpression(pattern: #"name="ryft-api" content="(https://[^"]+)""#),
              let m = re.firstMatch(in: html, range: NSRange(html.startIndex..., in: html)),
              let r = Range(m.range(at: 1), in: html) else { return nil }
        var s = String(html[r])
        while s.hasSuffix("/") { s.removeLast() }
        return s
    }()

    /// The account's sign-in token, from the Keychain item RyftNativePlugin keeps.
    static func sessionToken() -> String? {
        let q: [String: Any] = [kSecClass as String: kSecClassGenericPassword,
                                kSecAttrService as String: "app.ryft.session",
                                kSecAttrAccount as String: "token",
                                kSecReturnData as String: true,
                                kSecMatchLimit as String: kSecMatchLimitOne]
        var out: AnyObject?
        guard SecItemCopyMatching(q as CFDictionary, &out) == errSecSuccess, let d = out as? Data,
              let t = String(data: d, encoding: .utf8), !t.isEmpty else { return nil }
        return t
    }

    #if DEBUG
    /// Simulator only (launch argument -RyftLiveDemo): a sample night that scores a goal, for screenshots.
    private func demo() {
        guard #available(iOS 16.2, *) else { return }
        let args = ProcessInfo.processInfo.arguments
        let first: RyftMatchAttributes.ContentState = args.contains("-pre") ? .samplePre
            : args.contains("-final") ? .sampleFinal : args.contains("-goal") ? .sampleGoal : .sampleLive
        Task {
        for a in Activity<RyftMatchAttributes>.activities { await a.end(nil, dismissalPolicy: .immediate) }
        do {
            let act = try Activity.request(attributes: RyftMatchAttributes.sample,
                                           content: .init(state: first, staleDate: nil), pushType: nil)
            if args.contains("-cycle") {
                Task {
                    try? await Task.sleep(nanoseconds: 8_000_000_000)
                    await act.update(.init(state: .sampleGoal, staleDate: nil),
                                     alertConfiguration: AlertConfiguration(title: "Goal · Kucherov",
                                                                            body: "+3.5 · You lead 87.7–71.0",
                                                                            sound: .default))
                }
            }
        } catch {
            log.error("demo activity: \(error.localizedDescription, privacy: .public)")
        }
        }
    }
    #endif
}

private extension Data {
    var hex: String { map { String(format: "%02x", $0) }.joined() }
}
