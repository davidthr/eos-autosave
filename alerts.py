"""Opt-in encrypted Web Push. Only use known public browser push services."""

import base64
import json
import logging
import os
import re
import threading
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid
from pywebpush import webpush, WebPushException

key_lock = threading.Lock()


def key(data):
    with key_lock:
        path = data / "webpush.pem"
        if not path.exists():
            vapid = Vapid()
            vapid.generate_keys()
            tmp = data / "webpush.tmp"
            vapid.save_key(str(tmp))
            os.chmod(tmp, 0o600)
            tmp.replace(path)
        return Vapid.from_file(str(path))


def public(data):
    raw = key(data).public_key.public_bytes(
        Encoding.X962, PublicFormat.UncompressedPoint
    )
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def register(q, d):
    sub = d["subscription"]
    endpoint = sub["endpoint"]
    url = urlsplit(endpoint)
    if url.scheme != "https" or url.netloc not in (
        "fcm.googleapis.com",
        "updates.push.services.mozilla.com",
        "web.push.apple.com",
        "push.services.mozilla.com",
        "wns2-bl2p.notify.windows.com",
    ):
        raise ValueError("push service")
    if d.get("remove"):
        q("DELETE FROM subscriptions WHERE endpoint=?", (endpoint,))
        return
    email = d.get("contact", "").strip()
    if len(email) > 254 or not re.fullmatch(
        r"[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", email
    ):
        raise ValueError("contact")
    payload = {
        "contact": email,
        "endpoint": endpoint,
        "keys": {k: sub["keys"][k] for k in ("auth", "p256dh")},
    }
    q("REPLACE INTO subscriptions VALUES(?,?)", (endpoint, json.dumps(payload)))


def send(q, data, items):
    for row in q("SELECT * FROM subscriptions"):
        try:
            sub = json.loads(row["payload"])
            contact = sub.pop("contact")
            webpush(
                subscription_info=sub,
                data=json.dumps(items, ensure_ascii=False),
                vapid_private_key=key(data),
                vapid_claims={"sub": "mailto:" + contact},
                ttl=3600,
                timeout=8,
            )
        except WebPushException as err:
            if err.response is not None and err.response.status_code in (404, 410):
                q("DELETE FROM subscriptions WHERE endpoint=?", (row["endpoint"],))
            else:
                logging.warning("Push delivery failed")
        except Exception:
            logging.warning("Push connection failed")
