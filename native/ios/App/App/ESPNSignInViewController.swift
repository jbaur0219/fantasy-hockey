import UIKit
import WebKit

/// "Sign in with ESPN": ESPN's real sign-in page in a sheet. The person signs in exactly as they do on espn.com
/// (Ryft never sees their password). When ESPN's site sets its sign-in cookie (espn_s2), we take it and SWID and close.
///
/// The page uses a private, throwaway cookie store, so nothing from ESPN stays on the phone and every sign-in starts
/// clean. Only those two cookies are read, and only from espn.com.
final class ESPNSignInViewController: UIViewController, WKNavigationDelegate, WKHTTPCookieStoreObserver,
                                      UIAdaptivePresentationControllerDelegate, WKUIDelegate {
    struct Cookies { let s2: String; let swid: String }
    struct Failure: Error { let message: String; let code: String }

    // ESPN's sign-in page; after signing in, ESPN sends the person on to Fantasy Hockey (which also sets espn_s2)
    private static let start = URL(string: "https://www.espn.com/login?redirectUrl=https%3A%2F%2Ffantasy.espn.com%2Fhockey%2Fwelcome")!
    // ESPN often ignores redirectUrl and lands on its home page after sign-in. espn_s2 is only set once a Fantasy page
    // loads, so from anywhere else on espn.com we go to Fantasy Hockey ourselves (once), behind a "Finishing" cover.
    // (fantasy.espn.com/hockey/ itself is a 404 on phones, 2026-12-18: that dead end is where Jack got stuck)
    private static let fantasy = URL(string: "https://fantasy.espn.com/hockey/welcome")!
    private var sawLogin = false
    private var hopped = false
    private let cover = UIView()

    private let done: (Result<Cookies, Failure>) -> Void
    private var finished = false
    private var webView: WKWebView!
    private var popup: WKWebView?          // a window ESPN's sign-in opens (kept as a real window so it can talk back)
    private var storeID: UUID?             // this sign-in's own cookie store, deleted when the sheet closes
    private var poll: Timer?
    private let bar = UIProgressView(progressViewStyle: .bar)
    private var progressObs: NSKeyValueObservation?

    init(done: @escaping (Result<Cookies, Failure>) -> Void) {
        self.done = done
        super.init(nibName: nil, bundle: nil)
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    override func viewDidLoad() {
        super.viewDidLoad()
        title = "Sign in to ESPN"
        view.backgroundColor = .systemBackground
        navigationItem.leftBarButtonItem = UIBarButtonItem(barButtonSystemItem: .cancel, target: self,
                                                           action: #selector(cancel))
        let cfg = WKWebViewConfiguration()
        // A fresh store of its own for each sign-in (deleted after), not the in-memory one: ESPN's Disney sign-in
        // runs in a go.com frame and its session didn't stick in the in-memory store (build 8, 2026-12-18).
        if #available(iOS 17.0, *) {
            let id = UUID()
            storeID = id
            cfg.websiteDataStore = WKWebsiteDataStore(forIdentifier: id)
        } else {
            cfg.websiteDataStore = .nonPersistent()
        }
        cfg.preferences.javaScriptCanOpenWindowsAutomatically = true
        cfg.applicationNameForUserAgent = "Version/18.0 Mobile/15E148 Safari/604.1"   // reads as Safari to ESPN
        webView = WKWebView(frame: .zero, configuration: cfg)
        webView.navigationDelegate = self
        webView.uiDelegate = self
        #if DEBUG
        if #available(iOS 16.4, *) { webView.isInspectable = true }   // Safari > Develop > Simulator
        #endif
        webView.allowsBackForwardNavigationGestures = true
        webView.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(webView)

        let note = UILabel()
        note.text = "Ryft only reads your ESPN sign-in so it can read your league. Your password goes to ESPN, never to Ryft."
        note.font = .preferredFont(forTextStyle: .footnote)
        note.textColor = .secondaryLabel
        note.numberOfLines = 0
        note.textAlignment = .center
        note.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(note)

        bar.translatesAutoresizingMaskIntoConstraints = false
        bar.progressTintColor = UIColor(red: 0.08, green: 0.39, blue: 1, alpha: 1)    // Ryft ice blue
        view.addSubview(bar)

        NSLayoutConstraint.activate([
            bar.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor),
            bar.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            bar.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            webView.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor),
            webView.leadingAnchor.constraint(equalTo: view.leadingAnchor),
            webView.trailingAnchor.constraint(equalTo: view.trailingAnchor),
            note.topAnchor.constraint(equalTo: webView.bottomAnchor, constant: 10),
            note.leadingAnchor.constraint(equalTo: view.layoutMarginsGuide.leadingAnchor),
            note.trailingAnchor.constraint(equalTo: view.layoutMarginsGuide.trailingAnchor),
            note.bottomAnchor.constraint(equalTo: view.safeAreaLayoutGuide.bottomAnchor, constant: -10),
        ])
        cover.backgroundColor = .systemBackground
        cover.isHidden = true
        cover.translatesAutoresizingMaskIntoConstraints = false
        let spin = UIActivityIndicatorView(style: .large)
        spin.startAnimating()
        let lbl = UILabel()
        lbl.text = "Finding your ESPN leagues…"
        lbl.numberOfLines = 0
        lbl.font = .preferredFont(forTextStyle: .headline)
        lbl.textAlignment = .center
        let stack = UIStackView(arrangedSubviews: [spin, lbl])
        stack.axis = .vertical
        stack.spacing = 14
        stack.translatesAutoresizingMaskIntoConstraints = false
        cover.addSubview(stack)
        view.addSubview(cover)
        NSLayoutConstraint.activate([
            cover.topAnchor.constraint(equalTo: webView.topAnchor),
            cover.bottomAnchor.constraint(equalTo: webView.bottomAnchor),
            cover.leadingAnchor.constraint(equalTo: webView.leadingAnchor),
            cover.trailingAnchor.constraint(equalTo: webView.trailingAnchor),
            stack.centerXAnchor.constraint(equalTo: cover.centerXAnchor),
            stack.centerYAnchor.constraint(equalTo: cover.centerYAnchor, constant: -40),
            stack.leadingAnchor.constraint(equalTo: cover.leadingAnchor, constant: 24),
            stack.trailingAnchor.constraint(equalTo: cover.trailingAnchor, constant: -24),
        ])
        progressObs = webView.observe(\.estimatedProgress, options: [.new]) { [weak self] wv, _ in
            guard let self = self else { return }
            self.bar.setProgress(Float(wv.estimatedProgress), animated: true)
            self.bar.isHidden = wv.estimatedProgress >= 1
        }
        webView.configuration.websiteDataStore.httpCookieStore.add(self)
        webView.load(URLRequest(url: ESPNSignInViewController.start))
        // the cookie observer is the main signal; this is the backstop (it doesn't always fire for HttpOnly cookies)
        poll = Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true) { [weak self] _ in
            self?.check()
            self?.route()
        }
    }

    func cookiesDidChange(in cookieStore: WKHTTPCookieStore) { check() }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        check()
        route()
    }

    /// Where the sheet is now decides the next step. Runs on every page load and on the 1-second poll, so ESPN pages
    /// that change address without a full load (single-page sign-in) are caught too.
    private func route() {
        guard !finished, let url = webView?.url, let host = url.host?.lowercased() else { return }
        let onLogin = url.path.lowercased().contains("login") || host.contains("disney") || host.contains("go.com")
        if onLogin { sawLogin = true; return }
        let onFantasy = host == "fantasy.espn.com"
        if onFantasy {
            // signed in but no cookie yet: give ESPN a moment, then let them see the page (it may ask them to sign in)
            DispatchQueue.main.asyncAfter(deadline: .now() + 4) { [weak self] in self?.cover.isHidden = true }
            return
        }
        // signed in and dropped somewhere else on espn.com (often the home page): take them to Fantasy Hockey
        if sawLogin, !hopped, host.hasSuffix("espn.com") {
            hopped = true
            cover.isHidden = false
            webView?.load(URLRequest(url: ESPNSignInViewController.fantasy))
        }
    }

    private func check() {
        guard !finished, let store = webView?.configuration.websiteDataStore.httpCookieStore else { return }
        store.getAllCookies { [weak self] cookies in
            guard let self = self, !self.finished else { return }
            let espn = cookies.filter { $0.domain.hasSuffix("espn.com") }
            guard let s2 = espn.first(where: { $0.name == "espn_s2" })?.value, s2.count >= 60,
                  let swid = espn.first(where: { $0.name == "SWID" })?.value, !swid.isEmpty else { return }
            self.finish(.success(Cookies(s2: s2, swid: swid)))
        }
    }

    private func finish(_ r: Result<Cookies, Failure>) {
        guard !finished else { return }
        finished = true
        poll?.invalidate()
        webView?.configuration.websiteDataStore.httpCookieStore.remove(self)
        dropStore()
        if case .success = r {
            UINotificationFeedbackGenerator().notificationOccurred(.success)
        }
        DispatchQueue.main.async {
            if self.presentingViewController != nil {
                self.dismiss(animated: true) { self.done(r) }
            } else {
                self.done(r)
            }
        }
    }

    @objc private func cancel() {
        finish(.failure(Failure(message: "ESPN sign-in was cancelled.", code: "CANCELLED")))
    }

    // swiped the sheet down
    func presentationControllerDidDismiss(_ presentationController: UIPresentationController) {
        guard !finished else { return }
        finished = true
        poll?.invalidate()
        dropStore()
        done(.failure(Failure(message: "ESPN sign-in was cancelled.", code: "CANCELLED")))
    }

    /// Delete this sign-in's cookie store once nothing uses it (only the two cookies were ever read from it).
    private func dropStore() {
        guard #available(iOS 17.0, *), let id = storeID else { return }
        storeID = nil
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { [weak self] in
            self?.popup?.removeFromSuperview()
            self?.popup = nil
            self?.webView?.removeFromSuperview()
            self?.webView = nil
            DispatchQueue.main.asyncAfter(deadline: .now() + 1) {
                WKWebsiteDataStore.remove(forIdentifier: id) { _ in }
            }
        }
    }

    // A window ESPN's sign-in opens (window.open / target=_blank) is a real window over the sheet, sharing the
    // sheet's cookies and keeping window.opener, so it can hand the sign-in back. Loading it in the same page (as
    // build 7 and 8 did) cut that link.
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        popup?.removeFromSuperview()
        let child = WKWebView(frame: self.webView.frame, configuration: configuration)
        child.navigationDelegate = self
        child.uiDelegate = self
        child.customUserAgent = self.webView.customUserAgent
        #if DEBUG
        if #available(iOS 16.4, *) { child.isInspectable = true }
        #endif
        child.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(child)
        NSLayoutConstraint.activate([
            child.topAnchor.constraint(equalTo: self.webView.topAnchor),
            child.bottomAnchor.constraint(equalTo: self.webView.bottomAnchor),
            child.leadingAnchor.constraint(equalTo: self.webView.leadingAnchor),
            child.trailingAnchor.constraint(equalTo: self.webView.trailingAnchor),
        ])
        popup = child
        return child
    }

    func webViewDidClose(_ webView: WKWebView) {
        guard webView === popup else { return }
        popup?.removeFromSuperview()
        popup = nil
        check()
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { check() }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        let e = error as NSError
        if e.code == NSURLErrorCancelled { return }
        let alert = UIAlertController(title: "Couldn’t reach ESPN", message: "Check your connection and try again.",
                                      preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "Try Again", style: .default) { [weak self] _ in
            self?.webView.load(URLRequest(url: ESPNSignInViewController.start))
        })
        alert.addAction(UIAlertAction(title: "Cancel", style: .cancel) { [weak self] _ in self?.cancel() })
        present(alert, animated: true)
    }
}
