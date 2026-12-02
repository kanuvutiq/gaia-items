# gaia-items

The seeder half of a two-stage ArchiveTeam-style project for
[Gaia Online](https://www.gaiaonline.com/).
[`gaia-grab`](https://github.com/kanuvutiq/gaia-grab)'s `pipeline.py` is
stage two: it consumes `thread:<id>`/`forum:<id>`/`profile:<id>` items a
tracker hands it. This is stage one.

## Discovery vector

Thread ids, forum ids, and profile ids are each their own flat, sequential
integer space -- confirmed live for thread/forum/profile (aquarium pages reuse the profile id space -- `/tank/<id>/` -- see gaia-grab for how this was found):

```
/forum/t.<id>/              any dummy slug still 301-redirects to the
                            real canonical thread URL
/forum/<anything>/f.<id>/   serves the real forum directly, HTTP 200, no
                            redirect even needed
/profiles/<anything>/<id>/  301-redirects to the real canonical profile URL
```

This seeder sweeps these independently (aquarium ids ARE profile ids -- see KNOWN_FRONTIER's own comment -- so a profile sweep and an aquarium sweep naturally cover the same numeric range, just hitting a different URL):

```
python3 gaia_items.py --kind thread --survey
python3 gaia_items.py --kind thread --out items.txt --state state.json --limit 5000
python3 gaia_items.py --kind forum --out items.txt --state state.json --limit 5000
python3 gaia_items.py --kind profile --out items.txt --state state.json --limit 5000
python3 gaia_items.py --kind aquarium --out items.txt --state state.json --limit 5000
```

`--state` tracks each kind's own resume point in one shared file (a
`--kind forum` run never disturbs `--kind thread`'s resume mark, and vice
versa), so re-running the same command continues a sweep instead of
restarting it.

## Scale -- stated plainly

A live 40-id random sample of the thread-id space found ~45% density
(including one confirmed login-gated-but-existing thread -- see
`gaia-grab`'s README/SUBMISSION.md for what that means and why it still
counts as "existing"). Scaled against a conservative ~120,000,000
frontier, that is on the order of **54 million threads** -- forum ids and
profile ids are separately confirmed real and dense into the tens of
millions. `--order shuffle` exists so a partial run samples broadly
rather than being permanently biased toward one end of a range.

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
