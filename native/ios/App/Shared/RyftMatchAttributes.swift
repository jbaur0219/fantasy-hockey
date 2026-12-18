import Foundation
import ActivityKit
import SwiftUI

/// Your live fantasy matchup on the Lock Screen and in the Dynamic Island.
///
/// Compiled into both the app (it starts nothing itself: it hands the push tokens to the server) and the RyftLive widget
/// extension (it draws the activity). The server (liveact.py) starts, updates and ends it with Apple push; the JSON it sends
/// must match these names exactly, so keep the two in step. Short keys keep every push well under Apple's 4 KB.
public struct RyftMatchAttributes: ActivityAttributes {
    /// What changes during the night.
    public struct ContentState: Codable, Hashable {
        /// Matchup scores right now (the whole week, live).
        public var me: Double
        public var op: Double
        /// Your win chance, 0-100.
        public var pw: Int
        /// Your starters tonight: in a game now, still to play, done.
        public var live: Int
        public var left: Int
        public var done: Int
        /// "pre" before the first puck, "live", "final" once your last game tonight is over, "week" when the week is decided.
        public var st: String
        /// Your players in action tonight, best first (at most 4).
        public var pl: [Player]
        /// Set for about two minutes after one of your starters scores.
        public var goal: Goal?
        /// Tonight's points so far for each side.
        public var tm: Double?
        public var to: Double?

        public init(me: Double, op: Double, pw: Int, live: Int, left: Int, done: Int, st: String, pl: [Player],
                    goal: Goal? = nil, tm: Double? = nil, to: Double? = nil) {
            self.me = me; self.op = op; self.pw = pw; self.live = live; self.left = left; self.done = done
            self.st = st; self.pl = pl; self.goal = goal; self.tm = tm; self.to = to
        }
    }

    public struct Player: Codable, Hashable {
        /// Last name.
        public var n: String
        /// Fantasy points tonight (live or final); projection before puck drop.
        public var p: Double
        /// "live", "final" or "pre".
        public var s: String
        /// Short game line: "P2 12:41", "Final", "7 PM".
        public var t: String

        public init(n: String, p: Double, s: String, t: String) { self.n = n; self.p = p; self.s = s; self.t = t }
    }

    public struct Goal: Codable, Hashable {
        /// Scorer's last name, and the points the goal (and its assists) gave you.
        public var n: String
        public var p: Double
        public init(n: String, p: Double) { self.n = n; self.p = p }
    }

    /// What stays the same all night.
    public var mn: String      // your team's name
    public var on: String      // opponent's name
    public var mi: String      // initials for the score bug
    public var oi: String
    public var mh: Double      // team hues (degrees), the same colors the app uses (pairHues)
    public var oh: Double
    public var wk: String      // "Week 10 · Day 4 of 7"

    public init(mn: String, on: String, mi: String, oi: String, mh: Double, oh: Double, wk: String) {
        self.mn = mn; self.on = on; self.mi = mi; self.oi = oi; self.mh = mh; self.oh = oh; self.wk = wk
    }
}

public extension RyftMatchAttributes {
    /// A sample night, for previews and the Simulator demo.
    static let sample = RyftMatchAttributes(mn: "Baur's Bruisers", on: "Your Mom's Aho", mi: "BB", oi: "YA",
                                            mh: 214, oh: 356, wk: "Week 10 · Day 4 of 7")
}

public extension RyftMatchAttributes.ContentState {
    static let sampleLive = RyftMatchAttributes.ContentState(
        me: 84.2, op: 71.0, pw: 64, live: 3, left: 2, done: 1, st: "live",
        pl: [.init(n: "Kucherov", p: 3.5, s: "live", t: "P2 12:41"),
             .init(n: "Thompson", p: 1.2, s: "live", t: "P2 8:03"),
             .init(n: "Hellebuyck", p: 4.4, s: "live", t: "P1 2:10"),
             .init(n: "Fiala", p: 2.1, s: "pre", t: "10 PM")],
        tm: 9.1, to: 4.6)
    static let sampleGoal: RyftMatchAttributes.ContentState = {
        var s = sampleLive
        s.me = 87.7; s.pw = 69; s.tm = 12.6
        s.pl[0].p = 7.0
        s.goal = .init(n: "Kucherov", p: 3.5)
        return s
    }()
    static let samplePre = RyftMatchAttributes.ContentState(
        me: 75.1, op: 66.4, pw: 58, live: 0, left: 6, done: 0, st: "pre",
        pl: [.init(n: "Kucherov", p: 3.1, s: "pre", t: "7 PM"),
             .init(n: "Thompson", p: 2.4, s: "pre", t: "7 PM"),
             .init(n: "Hellebuyck", p: 4.0, s: "pre", t: "8 PM")],
        tm: 0, to: 0)
    static let sampleFinal = RyftMatchAttributes.ContentState(
        me: 96.8, op: 79.3, pw: 81, live: 0, left: 0, done: 6, st: "final",
        pl: [.init(n: "Kucherov", p: 7.0, s: "final", t: "Final"),
             .init(n: "Hellebuyck", p: 6.2, s: "final", t: "Final"),
             .init(n: "Thompson", p: 3.4, s: "final", t: "Final")],
        tm: 21.7, to: 12.9)
}
