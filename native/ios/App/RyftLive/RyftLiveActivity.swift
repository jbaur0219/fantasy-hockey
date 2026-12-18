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
    static let ice2 = Color(red: 0.078, green: 0.39, blue: 1.0)        // #1463ff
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
            if live > 0 { return "\(live) live" }
            return left > 0 ? "\(left) to play" : "Live"
        }
    }
}

// MARK: - Pieces

/// A small team-color dot, the only place each team's color appears next to its name.
struct TeamDot: View {
    let color: Color
    var size: CGFloat = 7
    var body: some View { Circle().fill(color).frame(width: size, height: size) }
}

/// The win bar: your color (from Ryft's ice blue) up to your win chance, glowing; theirs after it.
struct WinBar: View {
    let pw: Int
    let my: Color
    let their: Color
    var height: CGFloat = 4
    var body: some View {
        GeometryReader { g in
            let w = g.size.width - 2
            let a = max(height, min(w - height, w * CGFloat(pw) / 100))
            HStack(spacing: 2) {
                Capsule().fill(LinearGradient(colors: [RL.ice2, my], startPoint: .leading, endPoint: .trailing))
                    .frame(width: a).shadow(color: my.opacity(0.85), radius: 5)
                Capsule().fill(their.opacity(0.6))
            }
        }
        .frame(height: height)
    }
}

/// A red dot for "live" (static: Live Activities don't animate on their own).
struct LiveDot: View {
    var size: CGFloat = 5
    var body: some View { Circle().fill(RL.live).frame(width: size, height: size) }
}

/// Ryft's broadcast glow: your team color from the left, theirs from the right, an ice-blue trail along the top.
/// A goal floods your side.
struct Glow: View {
    let my: Color
    let their: Color
    var goal = false
    var body: some View {
        ZStack(alignment: .top) {
            RL.ink
            RadialGradient(colors: [my.opacity(goal ? 0.85 : 0.5), .clear], center: .init(x: 0, y: 0.1),
                           startRadius: 0, endRadius: goal ? 330 : 230)
            RadialGradient(colors: [their.opacity(goal ? 0.14 : 0.24), .clear], center: .init(x: 1, y: 0.1),
                           startRadius: 0, endRadius: 210)
            LinearGradient(colors: [RL.ice2, RL.ice, RL.ice.opacity(0)], startPoint: .leading, endPoint: .trailing)
                .frame(height: 2)
                .mask(LinearGradient(colors: [.white, .white, .clear], startPoint: .leading, endPoint: .trailing))
        }
    }
}

private extension RyftMatchAttributes.ContentState {
    /// Tonight's players in one quiet line: "Kucherov 4.3 · Point 1.2 · Fiala 7 PM".
    var playersLine: String {
        pl.prefix(2).map { $0.s == "pre" ? "\($0.n) \($0.t)" : "\($0.n) \(RL.pts($0.p))" }.joined(separator: "  ·  ")
    }
    var winLabel: String {
        guard st == "week" else { return "to win" }
        return pw >= 100 ? "Won the week" : pw <= 0 ? "Lost the week" : "Tied"
    }
}

// MARK: - Lock Screen

/// One slim row, like a broadcast score bug: your score and tonight's points on the left, theirs on the right,
/// Ryft and the game status (or the goal) in the middle; then the glowing win bar and one quiet line.
struct LockView: View {
    let a: RyftMatchAttributes
    let s: RyftMatchAttributes.ContentState
    /// Your accent text; white while a goal floods your side with your color.
    var accent: Color { s.goal != nil ? .white : a.myText }

    var body: some View {
        VStack(spacing: 0) {
            HStack(alignment: .center, spacing: 8) {
                side(color: a.my, name: a.mn, score: s.me, tonight: s.tm, lead: s.me >= s.op, leading: true)
                center.frame(maxWidth: .infinity)
                side(color: a.their, name: a.on, score: s.op, tonight: s.to, lead: s.op > s.me, leading: false)
            }
            WinBar(pw: s.pw, my: a.my, their: a.their).padding(.top, 12)
            footer.padding(.top, 8)
        }
        .padding(.horizontal, 18)
        .padding(.top, 14)
        .padding(.bottom, 13)
        .foregroundStyle(.white)
    }

    @ViewBuilder var center: some View {
        VStack(spacing: 5) {
            if let g = s.goal {
                Text("GOAL").font(.system(size: 15, weight: .black).italic()).tracking(1.6)
                Text("\(g.n) \(RL.signed(g.p))").font(.system(size: 11, weight: .semibold))
                    .foregroundStyle(accent).lineLimit(1).minimumScaleFactor(0.8)
            } else {
                Image("RyftMark").resizable().scaledToFit().frame(width: 17, height: 17)
                    .clipShape(RoundedRectangle(cornerRadius: 4.5, style: .continuous))
                HStack(spacing: 4) {
                    if s.live > 0 && !s.isFinal { LiveDot(size: 4.5) }
                    Text(s.status.uppercased()).font(RL.caps(9, .semibold)).tracking(1.1)
                        .foregroundStyle(.white.opacity(0.6)).lineLimit(1).minimumScaleFactor(0.8)
                }
            }
        }
    }

    func side(color: Color, name: String, score: Double, tonight: Double?, lead: Bool, leading: Bool) -> some View {
        VStack(alignment: leading ? .leading : .trailing, spacing: 3) {
            Text(RL.pts(score)).font(RL.score(38))
                .foregroundStyle(lead ? .white : .white.opacity(0.55))
                .contentTransition(.numericText(value: score))
                .shadow(color: leading && s.goal != nil ? .white.opacity(0.6) : .clear, radius: 12)
                .lineLimit(1).minimumScaleFactor(0.7)
            HStack(spacing: 5) {
                if leading { TeamDot(color: color, size: 6) }
                if s.st == "pre" {
                    Text(name).font(.system(size: 11, weight: .medium)).foregroundStyle(.white.opacity(0.55)).lineLimit(1)
                } else {
                    Text(RL.signed(tonight ?? 0)).font(RL.score(12))
                        .foregroundStyle(leading ? accent : .white.opacity(0.75))
                        .contentTransition(.numericText(value: tonight ?? 0))
                    Text("tonight").font(.system(size: 11, weight: .medium)).foregroundStyle(.white.opacity(0.45))
                }
                if !leading { TeamDot(color: color, size: 6) }
            }
        }
        .fixedSize()
    }

    var footer: some View {
        HStack(spacing: 4) {
            if s.st == "week" {
                Text(s.winLabel).font(.system(size: 12, weight: .semibold)).foregroundStyle(accent)
            } else {
                Text("\(s.pw)%").font(RL.score(12)).foregroundStyle(accent)
                    .contentTransition(.numericText(value: Double(s.pw)))
                Text(s.winLabel).font(.system(size: 12, weight: .medium)).foregroundStyle(.white.opacity(0.5))
            }
            Spacer(minLength: 10)
            Text(s.playersLine).font(.system(size: 11, weight: .medium)).monospacedDigit()
                .foregroundStyle(.white.opacity(0.5)).lineLimit(1).truncationMode(.tail)
        }
    }
}

// MARK: - Dynamic Island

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
                    VStack(alignment: .leading, spacing: 2) {
                        Text(RL.pts(s.me)).font(RL.score(28)).contentTransition(.numericText(value: s.me))
                            .foregroundStyle(s.me >= s.op ? .white : .white.opacity(0.5))
                        HStack(spacing: 5) {
                            TeamDot(color: a.my, size: 6)
                            Text(s.st == "pre" ? a.mi : RL.signed(s.tm ?? 0)).font(RL.score(11)).foregroundStyle(a.myText)
                        }
                    }
                    .padding(.leading, 6)
                }
                DynamicIslandExpandedRegion(.trailing) {
                    VStack(alignment: .trailing, spacing: 2) {
                        Text(RL.pts(s.op)).font(RL.score(28)).contentTransition(.numericText(value: s.op))
                            .foregroundStyle(s.op > s.me ? .white : .white.opacity(0.5))
                        HStack(spacing: 5) {
                            Text(s.st == "pre" ? a.oi : RL.signed(s.to ?? 0)).font(RL.score(11)).foregroundStyle(.white.opacity(0.7))
                            TeamDot(color: a.their, size: 6)
                        }
                    }
                    .padding(.trailing, 6)
                }
                DynamicIslandExpandedRegion(.center) {
                    HStack(spacing: 4) {
                        if let g = s.goal {
                            Text("GOAL").font(.system(size: 10, weight: .heavy).italic()).tracking(1.2)
                                .foregroundStyle(a.myText)
                            Text(g.n).font(.system(size: 11, weight: .semibold)).lineLimit(1)
                        } else {
                            if s.live > 0 && !s.isFinal { LiveDot(size: 4) }
                            Text(s.status.uppercased()).font(RL.caps(9, .medium)).tracking(1)
                                .foregroundStyle(.white.opacity(0.5)).lineLimit(1)
                        }
                    }
                    .padding(.top, 4)
                }
                DynamicIslandExpandedRegion(.bottom) {
                    VStack(spacing: 7) {
                        WinBar(pw: s.pw, my: a.my, their: a.their, height: 3)
                        HStack(spacing: 4) {
                            Text("\(s.pw)%").font(RL.score(11)).foregroundStyle(a.myText)
                            Text(s.winLabel).font(.system(size: 11, weight: .medium)).foregroundStyle(.white.opacity(0.45))
                            Spacer()
                        }
                    }
                    .padding(.horizontal, 8)
                    .padding(.top, 6)
                }
            } compactLeading: {
                HStack(spacing: 5) {
                    TeamDot(color: a.my, size: 6)
                    if s.goal != nil {
                        Text("GOAL").font(.system(size: 12, weight: .heavy).italic()).foregroundStyle(a.myText)
                    } else {
                        Text(RL.pts(s.me)).font(RL.score(14)).contentTransition(.numericText(value: s.me))
                    }
                }
                .padding(.leading, 2)
            } compactTrailing: {
                HStack(spacing: 5) {
                    if let g = s.goal {
                        Text(RL.signed(g.p)).font(RL.score(14)).foregroundStyle(a.myText)
                    } else {
                        Text(RL.pts(s.op)).font(RL.score(14)).foregroundStyle(.white.opacity(0.6))
                            .contentTransition(.numericText(value: s.op))
                        TeamDot(color: a.their, size: 6)
                    }
                }
                .padding(.trailing, 2)
            } minimal: {
                ZStack {
                    Circle().stroke(.white.opacity(0.15), lineWidth: 2)
                    Circle().trim(from: 0, to: CGFloat(s.pw) / 100)
                        .stroke(a.my, style: StrokeStyle(lineWidth: 2, lineCap: .round))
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
