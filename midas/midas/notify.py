"""Phone push notifications for the owner, free: ntfy.sh (no account, no app store needed besides the free ntfy app).

Set NTFY_TOPIC to a long random name (it works like a password: anyone who knows it can read the alerts), install
the ntfy app on your phone and subscribe to that topic. MIDAS then pings you for what needs you or what made money:
a REAL sale, a finished book ready to upload, a new task on your to-do list, a crash it could not heal.
Never blocks the engine, never raises, at most 30 pushes an hour (bursts are summarised in the dashboard).
"""
import threading
import time
import urllib.request

from . import config

_sent = []


def enabled():
    return bool(config.secret("NTFY_TOPIC"))


def send(title, message, priority=3, tags=("moneybag",), click=None):
    topic = config.secret("NTFY_TOPIC")
    if not topic:
        return False
    now = time.time()
    _sent[:] = [t for t in _sent if now - t < 3600]
    if len(_sent) >= 30:
        return False
    _sent.append(now)
    server = (config.secret("NTFY_SERVER") or "https://ntfy.sh").rstrip("/")

    def go():
        try:
            hdr = {"Title": title.encode("ascii", "ignore").decode()[:120] or "MIDAS", "Priority": str(priority),
                   "Tags": ",".join(tags)}
            if click:
                hdr["Click"] = click
            tok = config.secret("NTFY_TOKEN")
            if tok:
                hdr["Authorization"] = f"Bearer {tok}"
            urllib.request.urlopen(urllib.request.Request(f"{server}/{topic}", data=message[:3000].encode(), headers=hdr,
                                                          method="POST"), timeout=15).read()
        except Exception:
            pass
    threading.Thread(target=go, daemon=True, name="midas-notify").start()
    return True
