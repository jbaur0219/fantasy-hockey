import ActivityKit
import SwiftUI
import WidgetKit

// Ryft's live matchup: Lock Screen banner and Dynamic Island, in the app's Broadcast look (product-rules "Look and feel"):
// SF Pro Heavy Italic for the big numbers, small tracked caps for labels, both team colors as a glow, a plain win bar.
// Your team is always on the left. Numbers roll to their new value like the app's scoreboard (numericText).

// MARK: - Colors and type

enum RL {
    /// The app's team colors are hsl(hue, 75%, 55%); SwiftUI wants HSB.
    static func team(_ hue: Double, l: Double = 0.55, s: Double = 0.75) -> Color {
        let v = l + s * min(l, 1 - l)
        let sv = v == 0 ? 0 : 2 * (1 - l / v)
        return Color(hue: (hue.truncatingRemainder(dividingBy: 360) + 360).truncatingRemainder(dividingBy: 360) / 360,
                     saturation: sv, brightness: v)
    }
    static let ice = Color(red: 0.29, green: 0.64, blue: 1.0)          // #4aa3ff
    static let up = Color(red: 0.19, green: 0.82, blue: 0.35)          // iOS green, dark
    static let ink = Color(red: 0.035, green: 0.047, blue: 0.075)      // the panel behind it all
    static let live = Color(red: 1.0, green: 0.27, blue: 0.23)

    static func score(_ size: CGFloat) -> Font { .system(size: size, weight: .heavy).italic().monospacedDigit() }
    static func caps(_ size: CGFloat, _ w: Font.Weight = .semibold) -> Font { .system(size: size, weight: w) }

    static func pts(_ v: Double) -> String { String(format: "%.1f", v) }
    static func signed(_ v: Double) -> String { v > 0.04 ? "+" + pts(v) : pts(v) }
}

private extension RyftMatchAttributes {
    var my: Color { RL.team(mh) }
    var their: Color { RL.team(oh) }
    /// Lighter versions for text and numbers on the dark panel (a 55% team color can be too dark to read on black).
    var myText: Color { RL.team(mh, l: 0.68, s: 0.9) }
}

private extension RyftMatchAttributes.ContentState {
    var isFinal: Bool { st == "final" || st == "week" }
    /// The small status at the top right: what's happening tonight, in as few words as possible.
    var status: String {
        switch st {
        case "pre":
            if let t = pl.first(where: { $0.s == "pre" })?.t { return "First puck \(t)" }
            return left == 1 ? "1 to play" : "\(left) to play"
        case "final": return "Tonight final"
        case "week": return "Week final"
        default:
            if live > 0 && left > 0 { return "\(live) live · \(left) to play" }
            if live > 0 { return "\(live) live" }
            return left > 0 ? "\(left) to play" : "Live"
        }
    }
}

// MARK: - Pieces

/// The team's score bug: initials on the team's color, like a broadcast graphic.
struct Bug: View {
    let text: String
    let color: Color
    var size: CGFloat = 30
    var body: some View {
        Text(text)
            .font(.system(size: size * 0.4, weight: .heavy).italic())
            .foregroundStyle(.white)
            .minimumScaleFactor(0.6)
            .lineLimit(1)
            .padding(.horizontal, 3)
            .frame(width: size, height: size)
            .background(
                RoundedRectangle(cornerRadius: size * 0.3, style: .continuous)
                    .fill(LinearGradient(colors: [color.opacity(1), color.opacity(0.62)],
                                         startPoint: .topLeading, endPoint: .bottomTrailing))
            )
            .overlay(
                RoundedRectangle(cornerRadius: size * 0.3, style: .continuous)
                    .strokeBorder(.white.opacity(0.22), lineWidth: 0.5)
            )
    }
}

/// The win bar: both team colors, split at your win chance, with a hairline gap.
struct WinBar: View {
    let pw: Int
    let my: Color
    let their: Color
    var height: CGFloat = 5
    var body: some View {
        GeometryReader { g in
            let w = g.size.width - 3
            let a = max(height, min(w - height, w * CGFloat(pw) / 100))
            HStack(spacing: 3) {
                Capsule().fill(LinearGradient(colors: [my.opacity(0.75), my], startPoint: .leading, endPoint: .trailing))
                    .frame(width: a)
                Capsule().fill(LinearGradient(colors: [their, their.opacity(0.75)], startPoint: .leading, endPoint: .trailing))
            }
        }
        .frame(height: height)
    }
}

/// A pulsing-looking red dot for "live" (static: Live Activities don't animate on their own).
struct LiveDot: View {
    var size: CGFloat = 6
    var body: some View {
        Circle().fill(RL.live).frame(width: size, height: size)
            .shadow(color: RL.live.opacity(0.8), radius: 3)
    }
}

/// One of your players in action: last name over points (or puck drop).
struct PlayerChip: View {
    let p: RyftMatchAttributes.Player
    var body: some View {
        VStack(alignment: .leading, spacing: 1) {
            HStack(spacing: 4) {
                if p.s == "live" { LiveDot(size: 4.5) }
                Text(p.n).font(.system(size: 12, weight: .semibold)).lineLimit(1).minimumScaleFactor(0.8)
                    .foregroundStyle(.white.opacity(p.s == "final" ? 0.7 : 0.95))
            }
            HStack(spacing: 4) {
                if p.s == "pre" {
                    Text(p.t).font(.system(size: 11, weight: .medium)).foregroundStyle(.white.opacity(0.5))
                    Text(RL.pts(p.p)).font(RL.score(11)).foregroundStyle(.white.opacity(0.4))
                } else {
                    Text(RL.signed(p.p)).font(RL.score(13))
                        .foregroundStyle(p.p > 0.04 ? RL.up : .white.opacity(0.55))
                        .contentTransition(.numericText(value: p.p))
                    Text(p.s == "final" ? "Final" : p.t).font(.system(size: 10, weight: .medium))
                        .foregroundStyle(.white.opacity(0.45)).lineLimit(1)
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// Ryft's glow behind the whole banner: your color from the left, theirs from the right.
struct Glow: View {
    let my: Color
    let their: Color
    var goal = false
    var body: some View {
        ZStack {
            RL.ink
            RadialGradient(colors: [my.opacity(goal ? 0.62 : 0.38), .clear], center: .init(x: 0.02, y: 0.3),
                           startRadius: 0, endRadius: goal ? 260 : 210)
            RadialGradient(colors: [their.opacity(0.26), .clear], center: .init(x: 1.0, y: 0.35),
                           startRadius: 0, endRadius: 190)
            LinearGradient(colors: [.white.opacity(0.05), .clear], startPoint: .top, endPoint: .center)
        }
    }
}

// MARK: - Lock Screen

struct LockView: View {
    let a: RyftMatchAttributes
    let s: RyftMatchAttributes.ContentState

    var body: some View {
        VStack(spacing: 9) {
            header
            scores
            VStack(spacing: 5) {
                WinBar(pw: s.pw, my: a.my, their: a.their)
                HStack {
                    Text("\(s.pw)%").font(RL.score(12)).foregroundStyle(a.myText)
                        .contentTransition(.numericText(value: Double(s.pw)))
                    Spacer()
                    Text(s.st == "week" ? (s.pw >= 100 ? "YOU WON" : s.pw <= 0 ? "YOU LOST" : "TIED") : "WIN CHANCE")
                        .font(RL.caps(9)).tracking(1.4).foregroundStyle(.white.opacity(0.45))
                    Spacer()
                    Text("\(100 - s.pw)%").font(RL.score(12)).foregroundStyle(.white.opacity(0.6))
                }
            }
            if !s.pl.isEmpty {
                Rectangle().fill(.white.opacity(0.1)).frame(height: 0.5)
                HStack(alignment: .top, spacing: 8) {
                    ForEach(Array(s.pl.prefix(3).enumerated()), id: \.offset) { _, p in PlayerChip(p: p) }
                }
            }
        }
        .padding(.horizontal, 16)
        .padding(.top, 13)
        .padding(.bottom, 13)
        .foregroundStyle(.white)
    }

    @ViewBuilder var header: some View {
        if let g = s.goal {
            HStack(spacing: 7) {
                Image(systemName: "light.beacon.max.fill").font(.system(size: 10, weight: .bold))
                Text("GOAL").font(.system(size: 11, weight: .black).italic()).tracking(1.2)
                Text(g.n).font(.system(size: 12, weight: .bold)).lineLimit(1)
                Spacer(minLength: 4)
                Text(RL.signed(g.p)).font(RL.score(13))
            }
            .foregroundStyle(.white)
            .frame(height: 15)
            .padding(.horizontal, 2)
            // the pill reaches past the header's own height, so the goal never pushes the scores down
            .background(Capsule().fill(LinearGradient(colors: [a.my, a.my.opacity(0.7)], startPoint: .leading,
                                                      endPoint: .trailing))
                .padding(.horizontal, -8).padding(.vertical, -4)
                .shadow(color: a.my.opacity(0.6), radius: 8))
        } else {
            HStack(spacing: 6) {
                Image("RyftMark").resizable().scaledToFit().frame(width: 15, height: 15)
                    .clipShape(RoundedRectangle(cornerRadius: 3.5, style: .continuous))
                Text("RYFT").font(RL.caps(10, .bold)).tracking(1.6).foregroundStyle(.white.opacity(0.9))
                Text(a.wk.uppercased()).font(RL.caps(10)).tracking(1.1).foregroundStyle(.white.opacity(0.45))
                    .lineLimit(1)
                Spacer(minLength: 4)
                if s.live > 0 && !s.isFinal { LiveDot() }
                Text(s.status.uppercased()).font(RL.caps(10)).tracking(1.1)
                    .foregroundStyle(s.live > 0 && !s.isFinal ? .white.opacity(0.9) : .white.opacity(0.5))
                    .lineLimit(1)
            }
        }
    }

    var scores: some View {
        HStack(alignment: .center, spacing: 14) {
            side(bug: a.mi, color: a.my, name: a.mn, score: s.me, tonight: s.tm, lead: s.me >= s.op, leading: true)
            side(bug: a.oi, color: a.their, name: a.on, score: s.op, tonight: s.to, lead: s.op > s.me, leading: false)
        }
    }

    func side(bug: String, color: Color, name: String, score: Double, tonight: Double?, lead: Bool,
              leading: Bool) -> some View {
        HStack(spacing: 9) {
            if leading { Bug(text: bug, color: color, size: 34) }
            VStack(alignment: leading ? .leading : .trailing, spacing: 0) {
                HStack(alignment: .firstTextBaseline, spacing: 5) {
                    if !leading, let t = tonight, s.st != "pre" { tonightTag(t) }
                    Text(RL.pts(score)).font(RL.score(34))
                        .foregroundStyle(lead ? .white : .white.opacity(0.55))
                        .contentTransition(.numericText(value: score))
                        .shadow(color: leading && s.goal != nil ? color.opacity(0.9) : .clear, radius: 10)
                        .lineLimit(1).minimumScaleFactor(0.7)
                        .layoutPriority(1)
                    if leading, let t = tonight, s.st != "pre" { tonightTag(t) }
                }
                Text(name).font(.system(size: 11, weight: .medium)).foregroundStyle(.white.opacity(0.55))
                    .lineLimit(1)
            }
            if !leading { Bug(text: bug, color: color, size: 34) }
        }
        .frame(maxWidth: .infinity, alignment: leading ? .leading : .trailing)
    }

    func tonightTag(_ t: Double) -> some View {
        Text(RL.signed(t)).font(RL.score(12)).foregroundStyle(t > 0.04 ? RL.up : .white.opacity(0.45))
            .contentTransition(.numericText(value: t))
            .accessibilityLabel("\(RL.signed(t)) tonight")
    }
}

// MARK: - Dynamic Island

struct IslandScore: View {
    let text: String
    let color: Color
    let bright: Bool
    var body: some View {
        Text(text).font(RL.score(15)).foregroundStyle(bright ? color : .white.opacity(0.85))
    }
}

struct RyftLiveActivity: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: RyftMatchAttributes.self) { ctx in
            LockView(a: ctx.attributes, s: ctx.state)
                .activityBackgroundTint(RL.ink)
                .activitySystemActionForegroundColor(.white)
                .background(Glow(my: ctx.attributes.my, their: ctx.attributes.their, goal: ctx.state.goal != nil))
                .widgetURL(URL(string: "ryft://matchup"))
        } dynamicIsland: { ctx in
            let a = ctx.attributes, s = ctx.state
            return DynamicIsland {
                DynamicIslandExpandedRegion(.leading) {
                    HStack(spacing: 8) {
                        Bug(text: a.mi, color: a.my, size: 30)
                        VStack(alignment: .leading, spacing: 0) {
                            Text(RL.pts(s.me)).font(RL.score(26)).contentTransition(.numericText(value: s.me))
                                .foregroundStyle(s.me >= s.op ? .white : .white.opacity(0.6))
                        }
                    }
                    .padding(.leading, 4)
                }
                DynamicIslandExpandedRegion(.trailing) {
                    HStack(spacing: 8) {
                        VStack(alignment: .trailing, spacing: 0) {
                            Text(RL.pts(s.op)).font(RL.score(26)).contentTransition(.numericText(value: s.op))
                                .foregroundStyle(s.op > s.me ? .white : .white.opacity(0.6))
                        }
                        Bug(text: a.oi, color: a.their, size: 30)
                    }
                    .padding(.trailing, 4)
                }
                DynamicIslandExpandedRegion(.center) {
                    if let g = s.goal {
                        HStack(spacing: 4) {
                            Image(systemName: "light.beacon.max.fill").font(.system(size: 10, weight: .bold))
                            Text("GOAL").font(.system(size: 11, weight: .black).italic())
                        }
                        .foregroundStyle(a.myText)
                        .accessibilityLabel("Goal, \(g.n)")
                    } else {
                        HStack(spacing: 4) {
                            if s.live > 0 && !s.isFinal { LiveDot(size: 5) }
                            Text(s.status.uppercased()).font(RL.caps(9)).tracking(1).foregroundStyle(.white.opacity(0.55))
                                .lineLimit(1)
                        }
                    }
                }
                DynamicIslandExpandedRegion(.bottom) {
                    VStack(spacing: 8) {
                        if let g = s.goal {
                            HStack {
                                Text(g.n).font(.system(size: 14, weight: .bold))
                                Text("scores").font(.system(size: 14)).foregroundStyle(.white.opacity(0.6))
                                Spacer()
                                Text(RL.signed(g.p)).font(RL.score(16)).foregroundStyle(RL.up)
                            }
                        }
                        HStack(spacing: 8) {
                            Text("\(s.pw)%").font(RL.score(12)).foregroundStyle(a.myText)
                            WinBar(pw: s.pw, my: a.my, their: a.their, height: 5)
                            Text("\(100 - s.pw)%").font(RL.score(12)).foregroundStyle(.white.opacity(0.6))
                        }
                        if s.goal == nil && !s.pl.isEmpty {
                            HStack(alignment: .top, spacing: 8) {
                                ForEach(Array(s.pl.prefix(3).enumerated()), id: \.offset) { _, p in PlayerChip(p: p) }
                            }
                        }
                    }
                    .padding(.horizontal, 6)
                    .padding(.top, 4)
                }
            } compactLeading: {
                HStack(spacing: 5) {
                    if s.goal != nil {
                        Image(systemName: "light.beacon.max.fill").font(.system(size: 10, weight: .bold))
                            .foregroundStyle(a.myText)
                        Text("GOAL").font(.system(size: 12, weight: .black).italic()).foregroundStyle(a.myText)
                    } else {
                        RoundedRectangle(cornerRadius: 2.5, style: .continuous).fill(a.my).frame(width: 5, height: 14)
                        IslandScore(text: RL.pts(s.me), color: .white, bright: false)
                            .contentTransition(.numericText(value: s.me))
                    }
                }
                .padding(.leading, 2)
            } compactTrailing: {
                HStack(spacing: 5) {
                    if let g = s.goal {
                        Text(RL.signed(g.p)).font(RL.score(14)).foregroundStyle(RL.up)
                    } else {
                        IslandScore(text: RL.pts(s.op), color: .white, bright: false)
                            .opacity(0.7)
                            .contentTransition(.numericText(value: s.op))
                        RoundedRectangle(cornerRadius: 2.5, style: .continuous).fill(a.their).frame(width: 5, height: 14)
                    }
                }
                .padding(.trailing, 2)
            } minimal: {
                ZStack {
                    Circle().stroke(a.their.opacity(0.45), lineWidth: 2.5)
                    Circle().trim(from: 0, to: CGFloat(s.pw) / 100)
                        .stroke(a.my, style: StrokeStyle(lineWidth: 2.5, lineCap: .round))
                        .rotationEffect(.degrees(-90))
                    Text("\(s.pw)").font(.system(size: 9, weight: .heavy).italic()).foregroundStyle(.white)
                }
                .padding(1)
            }
            .keylineTint(a.my)
            .widgetURL(URL(string: "ryft://matchup"))
        }
    }
}

// MARK: - Previews

#if DEBUG
#Preview("Lock · live", as: .content, using: RyftMatchAttributes.sample) {
    RyftLiveActivity()
} contentStates: {
    RyftMatchAttributes.ContentState.sampleLive
    RyftMatchAttributes.ContentState.sampleGoal
    RyftMatchAttributes.ContentState.samplePre
    RyftMatchAttributes.ContentState.sampleFinal
}
#endif
