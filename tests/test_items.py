#!/usr/bin/env python3
"""Unit tests for gaia_items.py (no network needed)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
import gaia_items as GI


def test_id_exists_true_false_and_login_gated():
    real = GI.fetch
    GI.fetch = lambda url, **kw: (200, "<html>real thread content</html>")
    try:
        assert GI.id_exists("thread", 1, log=lambda *_: None) is True
    finally:
        GI.fetch = real

    GI.fetch = lambda url, **kw: (200, "no page here (error 404)")
    try:
        assert GI.id_exists("thread", 2, log=lambda *_: None) is False
    finally:
        GI.fetch = real

    # A real, confirmed case: a login-gated thread returns HTTP 401, and
    # very much exists (it isn't deleted) -- it must count as existing,
    # not be silently filtered out of the density estimate as if it were
    # the same as a 404.
    GI.fetch = lambda url, **kw: (401, "<title>Log In | Gaia Online</title>")
    try:
        assert GI.id_exists("thread", 3, log=lambda *_: None) is True
    finally:
        GI.fetch = real
    print("test_items: id_exists treats a login-gated (HTTP 401) id as "
          "existing, the same as any other real content")


def test_state_tracks_each_kind_independently():
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, "state.json")
    state = GI.load_state(path)
    assert state == {"thread_last_id": 0, "forum_last_id": 0,
                     "profile_last_id": 0, "aquarium_last_id": 0}
    state["thread_last_id"] = 100
    GI.save_state(path, state)
    reloaded = GI.load_state(path)
    assert reloaded["thread_last_id"] == 100
    assert reloaded["forum_last_id"] == 0   # untouched
    print("test_items: state tracks thread/forum/profile resume points "
          "independently in one shared file")


def test_main_seeds_a_range_and_advances_state():
    tmp = tempfile.mkdtemp()
    out = os.path.join(tmp, "items.txt")
    state_path = os.path.join(tmp, "state.json")
    rc = GI.main(["--kind", "forum", "--start", "10", "--end", "13",
                 "--out", out, "--state", state_path, "--limit", "100",
                 "--quiet"])
    assert rc == 0
    lines = open(out).read().splitlines()
    assert lines == ["forum:10", "forum:11", "forum:12", "forum:13"]
    state = GI.load_state(state_path)
    assert state["forum_last_id"] == 13
    assert state["thread_last_id"] == 0   # a forum-kind run never touches this
    print("test_items: main() seeds a given range for one kind and "
          "advances only that kind's resume mark")


def test_main_shuffle_does_not_advance_state():
    tmp = tempfile.mkdtemp()
    out = os.path.join(tmp, "items.txt")
    state_path = os.path.join(tmp, "state.json")
    rc = GI.main(["--kind", "thread", "--start", "10", "--end", "20",
                 "--out", out, "--state", state_path, "--order", "shuffle",
                 "--seed", "1", "--limit", "100", "--quiet"])
    assert rc == 0
    state = GI.load_state(state_path)
    assert state["thread_last_id"] == 0
    print("test_items: a shuffled sampling run never advances the "
          "resume mark, so nothing gets silently skipped")


def main():
    test_id_exists_true_false_and_login_gated()
    test_state_tracks_each_kind_independently()
    test_main_seeds_a_range_and_advances_state()
    test_main_shuffle_does_not_advance_state()
    print("test_items: all passed")


if __name__ == "__main__":
    main()
