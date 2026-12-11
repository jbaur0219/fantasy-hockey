# Getting told when the app breaks

Four alarms, all free. Steps 1 and 2 take about 10 minutes together. Nothing here adds noticeable Railway usage: the uptime check is one tiny request every 3 minutes, and Sentry only sends something when an error happens.

App address used below: `https://fantasy-hockey-production-d36aafbf.up.railway.app` (swap in your own domain if you add one).

## 1. Site is down: Better Stack uptime check (phone alert)

Why Better Stack and not UptimeRobot: UptimeRobot's free plan is now for non-commercial use only, and you plan to charge eventually. Better Stack's free plan gives 10 monitors checked every 3 minutes, with phone, email and app alerts.

1. Sign up at https://betterstack.com/uptime (Google sign-in is fine). Pick the free plan.
2. Click **Create monitor**.
   - Alert us when: **URL becomes unavailable**
   - URL to monitor: `https://fantasy-hockey-production-d36aafbf.up.railway.app/health`
   - Check frequency: **3 minutes**
   - On-call escalation: tick **Push notification** and **E-mail** (and **Call** if you want to be woken up).
   - Click **Create monitor**.
3. Install the **Better Stack** app on your iPhone (App Store), sign in, and allow notifications. That's what makes your phone buzz when the site goes down.
4. Test it once: on the monitor page click **Send test alert** (or similar) and check your phone.

`/health` answers in a few bytes and works even with sign-in turned on, so the check never needs a password.

## 2. App crashes or scripts break: Sentry (email, optional app)

1. Sign up at https://sentry.io/signup/ and choose the free **Developer** plan (5,000 errors a month; the app limits repeats so it won't get near that).
2. When it asks you to create a project, choose **Python**, name it `fantasy-hockey`, and finish.
3. Copy the **DSN** it shows (looks like `https://abc123@o123.ingest.us.sentry.io/456`). If you skipped past it: Settings > Projects > fantasy-hockey > **Client Keys (DSN)**.
4. In Railway, open the service > **Variables** > **New Variable**: name `SENTRY_DSN`, value the DSN. Railway redeploys by itself.
5. Done. Sentry emails you when a new kind of error shows up. The free **Sentry** iPhone app can push them too.

What gets sent: server crashes, failed builds (with the last lines of the build log), and script errors from phones running the app. No names, passwords, cookies or ESPN logins. Remove the variable to turn it all off.

## 3. Updates stop going through (already built in, nothing to sign up for)

The server now pushes **"Fantasy Hockey: updates are failing"** to your phone when the morning update fails, or when 3 updates in a row fail (at most one push every 6 hours). This needs `SEND_ALERTS=1` in Railway, the same switch as your other alerts. The older "app is not updating" push (after 14 hours) and the "ESPN sign-in expired" push still work as before.

Optional extra, for when the server is up but builds quietly stop: in Better Stack go to **Heartbeats** > **Create heartbeat**, set it to expect a ping every **12 hours** (builds pause 1 AM to 7 AM), copy its URL, and add it in Railway Variables as `BUILD_HEARTBEAT_URL`. The server pings it after every good update.

## 4. The 10 AM GitHub job fails: GitHub email

GitHub emails you when a scheduled job (the 10 AM projection check, the watcher) fails, as long as this is on:

1. Open https://github.com/settings/notifications
2. Under **System > Actions**, make sure **Email** is ticked and **Only notify for failed workflows** is checked.
