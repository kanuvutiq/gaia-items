#!/usr/bin/env python3
"""gaia_items.py - the seeder half of a two-stage ArchiveTeam project.

`gaia-grab`'s `pipeline.py` is stage two: it consumes `thread:<id>`/
`forum:<id>`/`profile:<id>` items a tracker hands it. This is stage one.

Discovery vector: Gaia Online thread ids, forum ids, and profile ids are
each their own flat, sequential integer space -- confirmed live for all
three: `/forum/t.<id>/` (any dummy text in the slug position still
301-redirects to the real canonical thread URL), `/forum/<anything>/f.<id>/`
(serves the real forum directly, HTTP 200, no redirect even needed), and
`/profiles/<anything>/<id>/` (301-redirects to the real canonical profile
URL) were all tested this way, live. This seeder sweeps all three spaces
independently (`--kind thread|forum|profile`), the same pattern this
warrior's bowlroll.net/Tieba siblings use for their own sequential id
spaces, with one shared `--state` file tracking each kind's own resume
point (never disturbing another kind's).

Real density, measured, not assumed: a 40-id uniform-random sample across
thread ids `[1, 120000000]` found ~45% resolve to a currently-fetchable
thread. One of those 40 (confirmed, not a fluke -- see `gaia-grab`'s
SUBMISSION.md) was a genuine login-gated thread (HTTP 401, "Whoops! You
must log in or sign up."), found by sampling bare thread ids directly --
not by the site's own navigation, which never surfaced one in 46+50
forums checked separately. This is exactly why `gaia-grab`'s own
`detect_login_gate()` runs on every single item it ever processes, not
just a sampled subset -- see that project's README for the full,
honest account of what was and wasn't found.

Examples:
  python3 gaia_items.py --kind thread --survey
  python3 gaia_items.py --kind thread --out items.txt --state state.json --limit 5000
  python3 gaia_items.py --kind forum --out items.txt --state state.json --limit 5000
  python3 gaia_items.py --kind profile --out items.txt --state state.json --limit 5000
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request

UA = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"
BASE = "https://www.gaiaonline.com"

# Known, live-confirmed frontiers (the highest real id seen at the time
# this was written) plus a safety margin for activity between runs --
# same "recent-activity feed as a frontier proxy" reasoning as this
# warrior's bowlroll.net/Tieba seeders use, just without a dedicated
# "latest id" API endpoint to poll for Gaia, so these are fixed
# live-observed values an operator should periodically bump upward
# (`--end` overrides this for any one run without editing the file).
KNOWN_FRONTIER = {
    "thread": 120_000_000,   # a real thread at 115,223,915 was active Apr 2026
    "forum": 1_600,          # real forums confirmed up to f.1575 (Halloween 2026)
    "profile": 35_000_000,   # a real profile at 30,746,229 was active 2026
    # aquarium ids ARE profile ids -- /tank/<id>/ uses the exact same
    # numeric user id as /profiles/<name>/<id>/ (confirmed live: the same
    # id 30746229 used in testing resolves a real tank AND a real
    # profile) -- not a fourth independent space to sweep separately.
    "aquarium": 35_000_000,
}
URL_TEMPLATE = {
    "thread": BASE + "/forum/t.%d/",
    "forum": BASE + "/forum/x/f.%d/",
    "profile": BASE + "/profiles/x/%d/",
    "aquarium": BASE + "/tank/%d/",
}


def fetch(url, retries=4, log=print):
    last_exc = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=20) as resp:
                return resp.getcode(), resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")
        except Exception as exc:
            last_exc = exc
            log("retrying %s after %s" % (url, exc))
            time.sleep(3.0 * (attempt + 1))
    raise last_exc


_NOT_FOUND_MARKERS = ("no page here", "error 404", "Page Not Found")


def id_exists(kind, id_, log=print):
    """A cheap existence check -- used only by --survey's density sample,
    never to filter what gets seeded (every id in range is handed to the
    tracker regardless; the grab pipeline discovers and records the real
    outcome, including a login gate, which this check deliberately does
    NOT try to distinguish from "exists" -- a gated thread very much
    exists and should be seeded same as any other)."""
    url = URL_TEMPLATE[kind] % id_
    status, text = fetch(url, log=log)
    if status == 401:
        return True   # a real, confirmed login-gated-but-existing case
    if status != 200:
        return False
    return not any(m.lower() in text.lower() for m in _NOT_FOUND_MARKERS)


def load_state(path):
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            state = json.load(fh)
    else:
        state = {}
    for kind in ("thread", "forum", "profile", "aquarium"):
        state.setdefault("%s_last_id" % kind, 0)
    return state


def save_state(path, state):
    if not path:
        return
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh)
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kind", choices=["thread", "forum", "profile", "aquarium"],
                    default="thread")
    ap.add_argument("--out", help="append <kind>:<id> lines here")
    ap.add_argument("--state", help="JSON file tracking the last id "
                    "seeded for EACH kind, so a re-run continues instead "
                    "of starting over (shared across --kind runs)")
    ap.add_argument("--start", type=int, help="first id (default: resume "
                    "from --state, or 1)")
    ap.add_argument("--end", type=int, help="last id, inclusive (default: "
                    "the known live-observed frontier for this kind, see "
                    "KNOWN_FRONTIER)")
    ap.add_argument("--limit", type=int, default=10000)
    ap.add_argument("--order", choices=["index", "shuffle"], default="index")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--survey", action="store_true",
                    help="report a live density sample (30 random ids), "
                    "write nothing")
    ap.add_argument("--survey-sample-size", type=int, default=30)
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    log = (lambda *a: None) if args.quiet else (lambda m: print(m, file=sys.stderr))
    state_key = "%s_last_id" % args.kind

    state = load_state(args.state)
    start = args.start if args.start is not None else state[state_key] + 1
    end = args.end if args.end is not None else KNOWN_FRONTIER[args.kind]

    if args.survey:
        rng = random.Random(0)
        sample = rng.sample(range(1, end), min(args.survey_sample_size, end - 1))
        ok = sum(1 for i in sample if id_exists(args.kind, i, log=log))
        density = ok / len(sample)
        print("%s range [1, %d]: %d/%d sampled exist (%.1f%% density) "
              "-> estimated ~%.2e real %s(s)"
              % (args.kind, end, ok, len(sample), density * 100,
                density * end, args.kind))
        return 0

    ids = list(range(start, end + 1))
    if args.order == "shuffle":
        random.Random(args.seed).shuffle(ids)
    ids = ids[:args.limit]

    if not ids:
        log("nothing to seed: %s range [%d, %d] is empty" % (args.kind, start, end))
        return 0

    if args.out:
        with open(args.out, "a", encoding="utf-8") as fh:
            for i in ids:
                fh.write("%s:%d\n" % (args.kind, i))
    else:
        for i in ids:
            print("%s:%d" % (args.kind, i))

    if args.order == "index":
        state[state_key] = max(ids)
        save_state(args.state, state)

    log("seeded %d %s id(s): %s:%d .. %s:%d"
       % (len(ids), args.kind, args.kind, min(ids), args.kind, max(ids)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
