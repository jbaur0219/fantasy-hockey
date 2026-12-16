# Ryft for iPhone (App Store app)

A Capacitor app. The app's screens are **built into the app** (`www/`, made from `web/` by `build_bundle.py`); the data
comes from the Ryft server. It is not a website in a frame (Apple guideline 4.2).

## How it fits together

| Piece | Where |
|---|---|
| Opens the built-in app, or newer app code the server has (fixes reach phones without a new App Store build) | `index.html` |
| Bridge: sends `data.json` / `api/...` to the server with the account's token, haptics, badge, push, ESPN sign-in | `ryft.js` |
| ESPN's real sign-in in a sheet; reads `espn_s2` + `SWID` once signed in (private, throwaway cookie store) | `ios/App/App/ESPNSignInViewController.swift` |
| Keychain token, alternate icons, badge, Apple's sign-in browser (Yahoo) | `ios/App/App/RyftNativePlugin.swift` |
| `/login`, `/connect/espn`, `/connect/yahoo` served from the bundled pages | `ios/App/App/RyftBridgeViewController.swift` |
| Server side: tokens + CORS for `capacitor://localhost`, `/api/handoff`, `/api/account/delete`, public leagues, Apple push | `server.py`, `auth.py`, `espn_link.py`, `apns.py` |

Test it without a Mac: `python tools/qa/page.py && python tools/qa/native_sim.py` (Chromium, real server code,
screenshots in `/tmp/fhqa/native/`).

## On the Mac (one time)

1. Install **Xcode** (App Store) and **Node 24** (`brew install node@24`, or nodejs.org).
2. Buy the **Apple Developer Program** ($99/year) at developer.apple.com/programs, signed in with your Apple ID.
3. In Terminal:
   ```
   git clone https://github.com/jbaur0219/fantasy-hockey.git && cd fantasy-hockey/native
   npm install
   npm run sync          # builds www/ and copies it into the Xcode project
   npm run open          # opens Xcode
   ```
4. In Xcode, click **App** (left) > **Signing & Capabilities**: pick your Team. Click **+ Capability** and add
   **Push Notifications**. (The bundle id is `app.ryft.ios`; change it there if Apple says it's taken.)
5. Plug in your iPhone, pick it at the top, press **Run** (the play button). First time: on the iPhone, Settings >
   General > VPN & Device Management > trust your developer account; Settings > Privacy & Security > Developer Mode on.

## Alerts (Apple push)

developer.apple.com > Certificates, Identifiers & Profiles > **Keys** > **+**, tick *Apple Push Notifications service*,
download the `.p8` file (only downloadable once). Then in Railway > Variables add:
`APNS_KEY` (the file's whole text), `APNS_KEY_ID` (the key's id), `APNS_TEAM_ID` (Membership > Team ID).
Until then the app works; alerts just don't send to it.

## TestFlight (you and friends)

1. appstoreconnect.apple.com > **Apps** > **+** > New App: iOS, name *Ryft*, bundle id `app.ryft.ios`.
2. In Xcode: top bar device = **Any iOS Device**, then **Product > Archive**, then **Distribute App > App Store
   Connect > Upload**.
3. In App Store Connect > your app > **TestFlight**: add yourself under Internal Testing; for friends make an External
   group (Apple reviews the first build, usually within a day) and send them the public link.
4. Each new build: bump **Build** in Xcode (App > General), `npm run sync`, Archive, Upload. Small fixes don't need a
   new build: the app takes new app code from the server by itself.

## App Store review notes (for later)

Give Apple a demo account with a team (Review Information), say in the notes that Ryft reads the person's own ESPN
league with their permission and is not made by ESPN, no ESPN logos in the screenshots, and point out Yahoo + public
leagues. Account deletion is in Settings. The ESPN lawyer review in the roadmap comes before the public launch.
