#!/usr/bin/env python3
"""
NIGHTLY BACKUPS of the volume (accounts, encrypted ESPN/Yahoo logins, move history, track record, plans) to off-site
storage, so losing the Railway volume never loses anyone's account or history.

What it does (server.py calls nightly() once a day, at about 4 AM Eastern, when nothing else is running)
  - Packs DATA_DIR into one compressed file, leaving out what the next build makes again by itself (published pages,
    the build's scratch folder, the last raw ESPN snapshot and build log).
  - Encrypts it with CREDS_KEY (the same key that protects the ESPN logins), so the storage company can't read it.
  - Uploads it as backups/fh-YYYY-MM-DD.tar.gz.enc, unless nothing changed since the last upload (then it skips).
  - Deletes uploads older than KEEP_DAYS (14). The newest one is never deleted, even if it's older.
  Light on Railway: one small upload a night (the volume is a few MB, packed and compressed), no extra process.

Storage: any S3-compatible bucket. Recommended: Backblaze B2 (10 GB free, no card needed). Cloudflare R2 works too.
Railway Variables (all five needed; without them backups are simply off):
  BACKUP_ENDPOINT   the bucket's S3 endpoint, e.g. https://s3.us-east-005.backblazeb2.com
  BACKUP_BUCKET     the bucket name
  BACKUP_KEY_ID     the access key's id      (Backblaze: keyID)
  BACKUP_SECRET     the access key's secret  (Backblaze: applicationKey)
  CREDS_KEY         the encryption key. Keep a copy somewhere safe (a password manager): without it a backup
                    can't be opened, and the ESPN logins inside it can't be read.

Restore (the volume was lost or wiped)
  - Automatic: when the server starts on an EMPTY volume (no accounts yet) and backups are set up, it restores the
    newest backup before anything else. BACKUP_RESTORE=0 turns that off.
  - By hand, from a shell with the same variables:
        python backup.py list                         # the backups in the bucket, newest last
        python backup.py restore --to /data           # newest backup into an empty folder
        python backup.py restore --name fh-2026-12-10.tar.gz.enc --to /tmp/check
        python backup.py restore --file ./fh-2026-12-10.tar.gz.enc --to /tmp/check   # a downloaded copy
        python backup.py now                          # make one right now
    restore refuses a folder that already holds accounts unless --force is given.
"""
import datetime as _dt
import hashlib
import hmac
import io
import json
import os
import re
import sys
import tarfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, urlparse

KEEP_DAYS = 14
PREFIX = "backups/"
NAME_RE = re.compile(r"^fh-(\d{4}-\d{2}-\d{2})\.tar\.gz\.enc$")
STATE_FILE = "backup_state.json"
# Left out: things every build makes again (pages, scratch, raw snapshot, logs) and half-written files.
SKIP_NAMES = {"sites", "live", "hotweb", "work", "last_snapshot.json.gz", "last_build.log", STATE_FILE}
SKIP_SUFFIX = (".tmp",)
MARKERS = ("users.json",)          # a volume holding these is "in use": never restored over without --force


class BackupError(Exception):
    pass


# ------------------------------------------------------------------ settings
def config(env=None):
    """The five settings, or None when backups aren't set up (missing any one)."""
    env = os.environ if env is None else env
    c = {k: (env.get(v) or "").strip() for k, v in (("endpoint", "BACKUP_ENDPOINT"), ("bucket", "BACKUP_BUCKET"),
                                                     ("key_id", "BACKUP_KEY_ID"), ("secret", "BACKUP_SECRET"),
                                                     ("creds_key", "CREDS_KEY"))}
    if not all(c.values()):
        return None
    if not c["endpoint"].startswith("http"):
        c["endpoint"] = "https://" + c["endpoint"]
    c["endpoint"] = c["endpoint"].rstrip("/")
    host = urlparse(c["endpoint"]).netloc
    m = re.match(r"s3\.([a-z0-9-]+)\.backblazeb2\.com$", host) or re.match(r"s3[.-]([a-z0-9-]+)\.amazonaws\.com$", host)
    c["region"] = (env.get("BACKUP_REGION") or "").strip() or (m.group(1) if m else "auto")   # R2 uses "auto"
    return c


def missing(env=None):
    """Names of the settings still missing (for the status page)."""
    env = os.environ if env is None else env
    return [v for v in ("BACKUP_ENDPOINT", "BACKUP_BUCKET", "BACKUP_KEY_ID", "BACKUP_SECRET", "CREDS_KEY")
            if not (env.get(v) or "").strip()]


# ------------------------------------------------------------------ pack / unpack
def _skip(rel):
    parts = rel.parts
    return any(p in SKIP_NAMES for p in parts) or rel.name.endswith(SKIP_SUFFIX)


def pack(data_dir):
    """The volume as one gzip'd tar, byte-for-byte the same when nothing changed (sorted, no times or owners)."""
    data_dir = Path(data_dir)
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for p in sorted(data_dir.rglob("*")):
            rel = p.relative_to(data_dir)
            if _skip(rel) or p.is_symlink() or not p.is_file():
                continue
            try:
                body = p.read_bytes()
            except OSError:
                continue                                  # vanished mid-walk: skip it, tonight's copy is still good
            ti = tarfile.TarInfo(rel.as_posix())
            ti.size, ti.mtime, ti.mode = len(body), 0, 0o600
            tar.addfile(ti, io.BytesIO(body))
    import gzip
    return gzip.compress(raw.getvalue(), 9, mtime=0)


def unpack(blob, dest):
    """Unpack a gzip'd tar into dest; refuses any path that would land outside dest."""
    dest = Path(dest).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    n = 0
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
        for m in tar.getmembers():
            if not m.isfile():
                continue
            out = (dest / m.name).resolve()
            if dest != out and dest not in out.parents:
                raise BackupError(f"unsafe path in backup: {m.name}")
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_name(out.name + ".restoring")
            tmp.write_bytes(tar.extractfile(m).read())
            os.chmod(tmp, 0o600)
            os.replace(tmp, out)
            n += 1
    return n


def encrypt(blob, key):
    from cryptography.fernet import Fernet
    return Fernet(key.encode() if isinstance(key, str) else key).encrypt(blob)


def decrypt(blob, key):
    from cryptography.fernet import Fernet, InvalidToken
    try:
        return Fernet(key.encode() if isinstance(key, str) else key).decrypt(blob)
    except InvalidToken:
        raise BackupError("this backup was made with a different CREDS_KEY") from None


# ------------------------------------------------------------------ S3 (signature v4, no extra library)
def _sign(c, method, key="", query=None, body=b"", now=None):
    """URL and headers for one signed S3 request (path style: endpoint/bucket/key)."""
    now = now or _dt.datetime.now(_dt.timezone.utc)
    amz, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    host = urlparse(c["endpoint"]).netloc
    path = "/" + quote(c["bucket"], safe="") + ("/" + quote(key, safe="/~") if key else "")
    q = "&".join(f"{quote(k, safe='~')}={quote(str(v), safe='~')}" for k, v in sorted((query or {}).items()))
    h = hashlib.sha256(body).hexdigest()
    hdrs = {"host": host, "x-amz-content-sha256": h, "x-amz-date": amz}
    signed = ";".join(sorted(hdrs))
    creq = "\n".join([method, path, q, "".join(f"{k}:{hdrs[k]}\n" for k in sorted(hdrs)), signed, h])
    scope = f"{day}/{c['region']}/s3/aws4_request"
    sts = "\n".join(["AWS4-HMAC-SHA256", amz, scope, hashlib.sha256(creq.encode()).hexdigest()])
    k = ("AWS4" + c["secret"]).encode()
    for part in (day, c["region"], "s3", "aws4_request"):
        k = hmac.new(k, part.encode(), hashlib.sha256).digest()
    sig = hmac.new(k, sts.encode(), hashlib.sha256).hexdigest()
    out = {"x-amz-content-sha256": h, "x-amz-date": amz,
           "Authorization": f"AWS4-HMAC-SHA256 Credential={c['key_id']}/{scope}, SignedHeaders={signed}, Signature={sig}"}
    return c["endpoint"] + path + ("?" + q if q else ""), out


def _req(c, method, key="", query=None, body=b"", ok=(200,)):
    import requests
    last = None
    for attempt in range(3):
        url, hdrs = _sign(c, method, key, query, body)
        try:
            r = requests.request(method, url, headers=hdrs, data=body or None, timeout=120)
        except Exception as e:                     # network blip: try again
            last = f"{type(e).__name__}: {e}"
            time.sleep(2 * (attempt + 1))
            continue
        if r.status_code in ok:
            return r
        last = f"HTTP {r.status_code}: {r.text[:300]}"
        if r.status_code < 500:
            break                                  # wrong key / bucket: retrying won't help
        time.sleep(2 * (attempt + 1))
    raise BackupError(f"{method} {key or c['bucket']} failed ({last})")


def put(c, key, body):
    _req(c, "PUT", key, body=body)


def get(c, key):
    return _req(c, "GET", key).content


def delete(c, key):
    _req(c, "DELETE", key, ok=(200, 204))


def listing(c):
    """Backup names in the bucket, oldest first."""
    names, token = [], None
    while True:
        q = {"list-type": "2", "prefix": PREFIX}
        if token:
            q["continuation-token"] = token
        root = ET.fromstring(_req(c, "GET", query=q).content)
        ns = root.tag[:root.tag.index("}") + 1] if root.tag.startswith("{") else ""
        for el in root.iter(f"{ns}Key"):
            n = el.text[len(PREFIX):] if el.text.startswith(PREFIX) else el.text
            if NAME_RE.match(n):
                names.append(n)
        nxt = root.find(f"{ns}NextContinuationToken")
        if nxt is None or not nxt.text:
            break
        token = nxt.text
    return sorted(set(names))


def expired(names, today, keep_days=KEEP_DAYS):
    """Which names to delete: older than keep_days, but never the newest."""
    cut = today - _dt.timedelta(days=keep_days)
    keep_last = names[-1:] if names else []
    return [n for n in names if n not in keep_last and _dt.date.fromisoformat(NAME_RE.match(n).group(1)) < cut]


# ------------------------------------------------------------------ the nightly run
def _state(data_dir):
    try:
        return json.loads((Path(data_dir) / STATE_FILE).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(data_dir, st):
    p = Path(data_dir) / STATE_FILE
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(st, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def run(data_dir, today, c=None, env=None):
    """Make tonight's backup. Returns {"ok", "skipped", "name", "bytes", "deleted", "error"} and records it."""
    c = c or config(env)
    st = _state(data_dir)
    res = {"at": time.strftime("%Y-%m-%d %H:%M:%S"), "day": today.isoformat()}
    if not c:
        res.update(ok=False, off=True, error="not set up: add " + ", ".join(missing(env)) + " in Railway")
    else:
        try:
            blob = pack(data_dir)
            digest = hashlib.sha256(blob).hexdigest()
            name = f"fh-{today.isoformat()}.tar.gz.enc"
            if digest == st.get("digest") and st.get("name"):
                res.update(ok=True, skipped=True, name=st["name"], bytes=st.get("bytes"))
            else:
                enc = encrypt(blob, c["creds_key"])
                put(c, PREFIX + name, enc)
                res.update(ok=True, skipped=False, name=name, bytes=len(enc))
                st.update(digest=digest, name=name, bytes=len(enc))
            gone = expired(listing(c), today)
            for n in gone:
                delete(c, PREFIX + n)
            res["deleted"] = gone
        except Exception as e:
            res.update(ok=False, error=f"{type(e).__name__}: {e}"[:400])
    st["last"] = res
    st["fails"] = 0 if res.get("ok") or res.get("off") else int(st.get("fails") or 0) + 1
    if res.get("ok"):
        st["last_ok"] = res["at"]
    st["day"] = today.isoformat()
    _save_state(data_dir, st)
    return dict(res, fails=st["fails"])


def done_today(data_dir, today):
    return _state(data_dir).get("day") == today.isoformat()


def report(data_dir, env=None):
    """Plain-text status for the owner page /admin/backups."""
    st = _state(data_dir)
    miss = missing(env)
    lines = ["Nightly backups", ""]
    if miss:
        lines.append("Off: add " + ", ".join(miss) + " in Railway Variables.")
    else:
        lines.append(f"On: once a night at about 4 AM Eastern, kept {KEEP_DAYS} days.")
    last = st.get("last")
    if last and not last.get("off"):
        if last.get("ok"):
            what = "nothing changed, kept the last one" if last.get("skipped") else "uploaded"
            lines.append(f"Last run {last['at']}: {what} ({last.get('name')}, {int(last.get('bytes') or 0) / 1024:.0f} KB).")
        else:
            lines.append(f"Last run {last['at']}: FAILED. {last.get('error')}")
    if st.get("last_ok"):
        lines.append(f"Last good backup: {st['last_ok']}.")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ restore
def in_use(data_dir):
    return any((Path(data_dir) / m).exists() for m in MARKERS)


def restore(data_dir, c=None, name=None, file=None, force=False, env=None):
    """Put a backup into data_dir. Newest from the bucket unless name or a local file is given."""
    c = c or config(env)
    if in_use(data_dir) and not force:
        raise BackupError(f"{data_dir} already has accounts; pass --force to restore over it")
    if file:
        enc, name = Path(file).read_bytes(), Path(file).name
    else:
        if not c:
            raise BackupError("backups aren't set up: " + ", ".join(missing(env)))
        if not name:
            names = listing(c)
            if not names:
                raise BackupError("the bucket has no backups yet")
            name = names[-1]
        enc = get(c, PREFIX + name)
    key = (c or {}).get("creds_key") or (os.environ if env is None else env).get("CREDS_KEY", "").strip()
    if not key:
        raise BackupError("CREDS_KEY is needed to open a backup")
    n = unpack(decrypt(enc, key), data_dir)
    return {"name": name, "files": n}


def auto_restore(data_dir, log=print, env=None):
    """On boot: an empty volume with backups set up gets the newest backup. Never touches a volume in use."""
    env = os.environ if env is None else env
    if env.get("BACKUP_RESTORE", "") == "0" or in_use(data_dir):
        return None
    c = config(env)
    if not c:
        return None
    try:
        r = restore(data_dir, c, env=env)
        log(f"EMPTY VOLUME: restored backup {r['name']} ({r['files']} files)")
        return r
    except BackupError as e:
        if "no backups yet" not in str(e):
            log(f"empty volume, restore from backup FAILED: {e}")
    except Exception as e:
        log(f"empty volume, restore from backup FAILED: {type(e).__name__}: {e}")
    return None


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description="Backups of the app's volume")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("now")
    r = sub.add_parser("restore")
    r.add_argument("--to", default=os.environ.get("DATA_DIR") or "data")
    r.add_argument("--name")
    r.add_argument("--file")
    r.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "list":
            c = config()
            if not c:
                raise BackupError("not set up: " + ", ".join(missing()))
            print("\n".join(listing(c)) or "(no backups yet)")
        elif a.cmd == "now":
            data = os.environ.get("DATA_DIR") or "data"
            print(json.dumps(run(data, _dt.date.today()), indent=1))
        else:
            print(json.dumps(restore(a.to, name=a.name, file=a.file, force=a.force)))
    except BackupError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
