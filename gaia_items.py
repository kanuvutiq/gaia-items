#!/usr/bin/env python3
"""gaia_items.py - the seeder half of a two-stage ArchiveTeam project.

`gaia-grab`'s `pipeline.py` is stage two: it consumes `thread:<id>`/
`forum:<id>`/`profile:<id>`/`aquarium:<id>`/`journal:<id>`/`guild:<id>`/
`guild_forum:<id>`/`guild_topic:<id>` items a tracker hands it. This is
stage one.

Discovery vector: Gaia Online thread ids, forum ids, and profile ids are
each their own flat, sequential integer space -- confirmed live for all
three: `/forum/t.<id>/` (any dummy text in the slug position still
301-redirects to the real canonical thread URL), `/forum/<anything>/f.<id>/`
(serves the real forum directly, HTTP 200, no redirect even needed), and
`/profiles/<anything>/<id>/` (301-redirects to the real canonical profile
URL) were all tested this way, live. Aquarium and journal ids reuse the
profile id space exactly (no new space to sweep). Guilds are a wholly
separate subsystem, confirmed live to have THREE of their own independent
flat id spaces (`--kind guild|guild_forum|guild_topic`), each tested the
same way (binary-searched for its real frontier -- see KNOWN_FRONTIER).
This seeder sweeps all eight kinds independently, the same pattern this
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
    # aquarium AND journal ids ARE profile ids -- /tank/<id>/ and
    # /journal/?mode=archive&u=<id> both use the exact same numeric user
    # id as /profiles/<name>/<id>/ (confirmed live) -- neither is a
    # separate independent space to sweep.
    "aquarium": 35_000_000,
    "journal": 35_000_000,
    # Guilds are a wholly separate subsystem with their own three id
    # spaces, confirmed live by binary-searching each frontier directly
    # (a real guild/forum/topic found just below each of these, "Oops!"/
    # "CRITICAL ERROR"/"Database Error" just above):
    "guild": 460_000,           # real guild id.441255 confirmed active
    "guild_forum": 1_400_000,   # real forum f=1346321 confirmed active
    "guild_topic": 26_000_000,  # real topic t=25671384 confirmed active
}
URL_TEMPLATE = {
    "thread": BASE + "/forum/t.%d/",
    "forum": BASE + "/forum/x/f.%d/",
    "profile": BASE + "/profiles/x/%d/",
    "aquarium": BASE + "/tank/%d/",
    "journal": BASE + "/journal/?mode=archive&u=%d",
    "guild": BASE + "/guilds/id.%d/",
    "guild_forum": BASE + "/guilds/viewforum.php?f=%d",
    "guild_topic": BASE + "/guilds/viewtopic.php?t=%d",
}
ALL_KINDS = ["thread", "forum", "profile", "aquarium", "journal", "guild",
            "guild_forum", "guild_topic"]
# Guilds (and journals) are a legacy subsystem with their own, much less
# sanitized not-found pages than the modern /forum/ system -- real,
# different titles depending on what's wrong, confirmed live (see
# gaia-grab's gaiacore.py for the full account) -- so existence for these
# kinds is checked by page <title>, not the generic body-text markers
# below that work for thread/forum/profile/aquarium.
_TITLE_EXISTS_MARKER = {
    "journal": "Archive Listing",
}
_BODY_EXISTS_MARKER = {
    # Confirmed live: /tank/<id>/ ALSO returns a plain HTTP 200 for any id
    # at all, real or not -- an invalid id is served the generic site
    # homepage under the same URL, with none of a real tank page's own
    # markers (see gaia-grab's gaiacore.py, AQUARIUM_PAGE_MARKER).
    "aquarium": '<body id="tank">',
}
_TITLE_NOT_FOUND_MARKERS = {
    "guild": ("Oops!",),
    "guild_forum": ("CRITICAL ERROR",),
    "guild_topic": ("Database Error",),
    # Confirmed live, found the same way the aquarium's own always-200
    # not-found flaw was: /profiles/<id>/ for a nonexistent id ALSO
    # returns a plain HTTP 200 -- a generic "General Error" page, not the
    # clean body text _NOT_FOUND_MARKERS looks for. Without this, every
    # nonexistent profile id would have been wrongly counted as existing.
    "profile": ("General Error",),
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
    if kind in _TITLE_EXISTS_MARKER:
        return _TITLE_EXISTS_MARKER[kind] in text
    if kind in _BODY_EXISTS_MARKER:
        return _BODY_EXISTS_MARKER[kind] in text
    if kind in _TITLE_NOT_FOUND_MARKERS:
        return not any(m in text for m in _TITLE_NOT_FOUND_MARKERS[kind])
    return not any(m.lower() in text.lower() for m in _NOT_FOUND_MARKERS)


def load_state(path):
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            state = json.load(fh)
    else:
        state = {}
    for kind in ALL_KINDS:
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
    ap.add_argument("--kind", choices=ALL_KINDS, default="thread")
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
