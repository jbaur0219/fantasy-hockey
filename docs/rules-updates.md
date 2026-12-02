# Rules updates (newest first)

New rules and feedback go HERE, as a small edit to this file in the repo (Edit + push), never by rewriting
`claude/product-rules.md` in the project. Rules here override older ones in product-rules.md.
Read this file together with product-rules.md at the start of every session.

## Rules
- **Don't rewrite the rules doc to add one line** (user, 2026-12-02 12:19 AM: "you need to find a way to update the rules doc without rewriting the whole thing this has happened too much"). The project tool can only replace a whole doc, so new rules and log lines are added here with a small edit and a push to main. product-rules.md stays as the base and isn't rewritten for single updates.
- **Shootout goals score nothing** (user, 2026-12-02 12:11 AM, screenshot of BUF at EDM, Final, with "Ryan Nugent-Hopkins Goal Snap Shot · SO 0:00 · Unassisted +2.0 them" circled: "A goal in the shootout doesn't count towards their score... it's just here it thinks it does. Fix it"). On the game page's Goals list a shootout goal is still listed but gets no "+ you" / "+ them" tag (`gmSO` in app.js). Real scores were already right, because live points come from the box score, which leaves out the shootout. Anything new that scores plays must skip the shootout. Commit 9b5d289 on main. Not checked on a phone.

## Learning log
- 2026-12-02 12:19 AM: asked to stop rewriting the whole rules doc -> this file (see first rule).
- 2026-12-02 12:11 AM: shootout goal credited +2.0 on the game page -> "Shootout goals score nothing".
