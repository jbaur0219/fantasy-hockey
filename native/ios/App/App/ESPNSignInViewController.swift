import UIKit
import WebKit

/// "Sign in with ESPN": ESPN's real sign-in page in a sheet. The person signs in exactly as they do on espn.com
/// (Ryft never sees their password). When ESPN's site sets its sign-in cookie (espn_s2), we take it and SWID and close.
///
/// The page uses a private, throwaway cookie store, so nothing from ESPN stays on the phone and every sign-in starts
/// clean. Only those two cookies are read, and only from espn.com.
final class ESPNSignInViewController: UIViewController, WKNavigationDelegate, WKHTTPCookieStoreObserver,
                                      UIAdaptivePresentationControllerDelegate {
    struct Cookies { let s2: String; let swid: String }
    struct Failure: Error { let message: String; let code: String }

    // ESPN's sign-in page; after signing in, ESPN sends the person on to Fantasy Hockey (which also sets espn_s2)
    private static let start = URL(string: "https://www.espn.com/login?redirectUrl=https%3A%2F%2Ffantasy.espn.com%2Fhockey%2F")!

    private let done: (Result<Cookies, Failure>) -> Void
    private var finished = false
    private var webView: WKWebView!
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
        cfg.websiteDataStore = .nonPersistent()
        cfg.applicationNameForUserAgent = "Version/18.0 Mobile/15E148 Safari/604.1"   // reads as Safari to ESPN
        webView = WKWebView(frame: .zero, configuration: cfg)
        webView.navigationDelegate = self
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
        progressObs = webView.observe(\.estimatedProgress, options: [.new]) { [weak self] wv, _ in
            guard let self = self else { return }
            self.bar.setProgress(Float(wv.estimatedProgress), animated: true)
            self.bar.isHidden = wv.estimatedProgress >= 1
        }
        webView.configuration.websiteDataStore.httpCookieStore.add(self)
        webView.load(URLRequest(url: ESPNSignInViewController.start))
        // the cookie observer is the main signal; this is the backstop (it doesn't always fire for HttpOnly cookies)
        poll = Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true) { [weak self] _ in self?.check() }
    }

    func cookiesDidChange(in cookieStore: WKHTTPCookieStore) { check() }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { check() }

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
        done(.failure(Failure(message: "ESPN sign-in was cancelled.", code: "CANCELLED")))
    }

    // pop-up windows (target=_blank, used by some sign-in steps) open in the same sheet
    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if navigationAction.targetFrame == nil, let url = navigationAction.request.url {
            webView.load(URLRequest(url: url))      // target=_blank sign-in steps stay in the sheet
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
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
