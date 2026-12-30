"""Rate limits on logins, sign-ups and study plans (docs/RULES.md "Trust and safety")."""
from threading import Lock
from time import monotonic

from flask import abort, current_app

MINUTE, HOUR, DAY = 60, 3600, 86400
# each rule is (uses, seconds)
FAILED_LOGINS = ((5, 15 * MINUTE),)   # per email and IP address together
SIGNUPS = ((20, HOUR),)               # per IP address, which campus Wi-Fi may share
CODE_SENDS = ((3, HOUR), (10, DAY))   # per account, and again per address so nobody can be mail-bombed
PLAN_BUILDS = ((5, HOUR), (20, DAY))  # per student: each can be a slow LLM call on this machine's GPU
AI_PLAN_CALLS = ((200, DAY),)         # whole site: caps the bill however many accounts there are
MAX_KEYS = 10_000                     # past this, keys unused for a day are forgotten


class Limiter:
    """Sliding-window counts, one list of times per key."""

    # ponytail: in memory, so counts reset on restart and each server process counts alone; move them to a
    # database table if there are ever several processes. Behind a reverse proxy the server must be told
    # to trust it, or every client has the proxy's address (CONTRIBUTING.md "Deploying").
    def __init__(self):
        self.hits, self.lock = {}, Lock()

    def take(self, key, rules):
        """Count one use of key. False, counting nothing, if any of the rules is already full."""
        with self.lock:
            now = monotonic()
            if len(self.hits) > MAX_KEYS:
                self.hits = {k: v for k, v in self.hits.items() if now - v[-1] < DAY}
            longest = max(seconds for _, seconds in rules)
            times = [t for t in self.hits.get(key, ()) if now - t < longest]
            full = any(sum(now - t < seconds for t in times) >= uses for uses, seconds in rules)
            if not full:
                times.append(now)
            self.hits[key] = times
            return not full

    def give_back(self, key):
        """Uncount the latest use of key."""
        with self.lock:
            times = self.hits.get(key, [])
            if len(times) > 1:
                times.pop()
            else:
                self.hits.pop(key, None)


def take(key, rules):
    """Limiter.take on the running app's counts."""
    return current_app.extensions["limiter"].take(key, rules)


def give_back(key):
    """Limiter.give_back on the running app's counts."""
    current_app.extensions["limiter"].give_back(key)


def forget(key):
    """Drop every counted use of key on the running app."""
    current_app.extensions["limiter"].hits.pop(key, None)


def limit(key, rules, message):
    """Count one use of key, or answer 429 with the message."""
    if not take(key, rules):
        abort(429, message)
