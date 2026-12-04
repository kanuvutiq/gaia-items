# gaia-items

The seeder half of a two-stage ArchiveTeam-style project for
[Gaia Online](https://www.gaiaonline.com/).
[`gaia-grab`](https://github.com/snavorious/gaia-grab)'s `pipeline.py` is
stage two: it consumes `thread:<id>`/`forum:<id>`/`profile:<id>`/
`aquarium:<id>`/`journal:<id>`/`guild:<id>`/`guild_forum:<id>`/
`guild_topic:<id>` items a tracker hands it. This is stage one.

## Discovery vector

Thread ids, forum ids, and profile ids are each their own flat, sequential
integer space -- confirmed live:

```
/forum/t.<id>/              any dummy slug still 301-redirects to the
                            real canonical thread URL
/forum/<anything>/f.<id>/   serves the real forum directly, HTTP 200, no
                            redirect even needed
/profiles/<anything>/<id>/  301-redirects to the real canonical profile URL
```

Aquarium and journal ids reuse the profile id space exactly (`/tank/<id>/`,
`/journal/?mode=archive&u=<id>` -- see `gaia-grab` for how this was found).

Guilds are a wholly separate subsystem -- player-run communities with
their own forums -- found later in this project's own development by
checking the site more broadly rather than stopping once
threads/forums/profiles/aquarium looked complete. They have **three of
their own, independent flat id spaces**, each confirmed live the same way
(and each frontier below confirmed by binary search: a real guild/forum/
topic just under it, a real not-found page just over):

```
/guilds/id.<id>/                guild home page
/guilds/viewforum.php?f=<id>    a guild (sub-)forum's topic listing
/guilds/viewtopic.php?t=<id>    a guild topic's posts
```

This seeder sweeps all eight kinds independently:

```
python3 gaia_items.py --kind thread --survey
python3 gaia_items.py --kind thread --out items.txt --state state.json --limit 5000
python3 gaia_items.py --kind forum --out items.txt --state state.json --limit 5000
python3 gaia_items.py --kind profile --out items.txt --state state.json --limit 5000
python3 gaia_items.py --kind aquarium --out items.txt --state state.json --limit 5000
python3 gaia_items.py --kind journal --out items.txt --state state.json --limit 5000
python3 gaia_items.py --kind guild --out items.txt --state state.json --limit 5000
python3 gaia_items.py --kind guild_forum --out items.txt --state state.json --limit 5000
python3 gaia_items.py --kind guild_topic --out items.txt --state state.json --limit 5000
```

`--state` tracks each kind's own resume point in one shared file (a
`--kind forum` run never disturbs `--kind thread`'s resume mark, and vice
versa), so re-running the same command continues a sweep instead of
restarting it.

## Scale -- a real measurement for every kind, not a guess

Every number below is a live, 40-id uniform-random sample over the stated
range (`--survey --survey-sample-size 40`), run against the real site,
not an assumption:

| kind | range sampled | density | **estimated total** |
|---|---:|---:|---:|
| thread | [1, 120,000,000] | 45.0% | **≈ 54,000,000** |
| aquarium | [1, 35,000,000] | 100%\*\* | **≈ 35,000,000**\*\* |
| guild_topic | [1, 26,000,000] | 65.0% | **≈ 16,900,000** |
| profile | [1, 35,000,000] | 65.0% | **≈ 22,750,000** |
| journal | [1, 35,000,000] | 7.5% | **≈ 2,620,000** |
| guild_forum | [1, 1,400,000] | 57.5% | **≈ 805,000** |
| guild | [1, 460,000] | 52.5% | **≈ 242,000** |
| forum | [1, 1,600] | 25.0% | **≈ 400** |

journal's own 7.5% density is real and much lower than the others for an
intuitive reason: it measures how many Gaia *accounts* (out of all
accounts ever created) ever wrote in the separate, opt-in Journal feature
at all -- most never did -- not how many *journal entries* exist (a user
who did use it typically wrote several; see `gaia-grab`'s own live test,
13 real entries from one single sampled user).

\*\* aquarium's 100% is real but needs an honest caveat, found directly
while measuring it: `/tank/<id>/` renders a real tank page template for
plausible-looking ids well beyond ones with a real, currently-registered
profile (confirmed live -- an id with no real profile, HTTP 200 "General
Error" at `/profiles/`, still renders a real tank template with none of
that error, at the exact same numeric id). Only genuinely out-of-range
ids (far past any plausible account, e.g. 999999999999) get the
homepage-fallback this checks for. This is still a meaningful, correct
distinction for this content type -- it reliably tells a real page worth
archiving from a wasted fetch -- it just means "100%" measures "renders a
real tank" rather than "has a named, currently-registered owner", which
are not quite the same claim for this one subsystem specifically.

**What this is not**: a guarantee every id in range exists, or that an
existing one is freely viewable -- a deleted thread, a never-assigned id,
and a genuinely login-gated thread (a real, confirmed, if uncommon case --
see `gaia-grab`) are all expected, normal outcomes the grab pipeline
discovers and records, not failures of this seeder. Every id in range is
handed to the tracker regardless of any pre-check; this seeder's own
`id_exists()` is used only by `--survey`'s density sample, never to filter
what gets seeded.

## Tests

```
python3 tests/test_items.py
```

Fully offline -- mocks every HTTP call.

## License

MIT.
