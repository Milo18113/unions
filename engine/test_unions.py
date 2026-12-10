"""Tests for the sync engine. Run: python -m unittest engine/test_unions.py"""
import base64
import copy
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import unions as U  # noqa: E402

KEY = base64.b64encode(b"k" * 32).decode()
T0 = dt.datetime(2026, 12, 10, 14, 7, tzinfo=dt.timezone.utc)


def tr(n):
    return f"spotify:track:{n:022d}"


class FakeSpotify:
    def __init__(self, playlists, liked=None, missing=()):
        self.playlists = playlists          # id -> {"name","description","tracks":[uris]}
        self.liked = liked or []
        self.missing = set(missing)
        self.calls = []

    def _check(self, pid):
        if pid in self.missing or pid not in self.playlists:
            raise U.HttpError(404, "not found", pid)

    def playlist(self, pid):
        self._check(pid)
        p = self.playlists[pid]
        return {"id": pid, "name": p["name"], "description": p.get("description", "")}

    def playlist_tracks(self, pid):
        self._check(pid)
        return [{"uri": u, "name": f"Song {u[-3:]}", "artists": "Artist"} for u in self.playlists[pid]["tracks"]]

    def liked_tracks(self):
        return [{"uri": u, "name": "Liked", "artists": "A"} for u in self.liked]

    def add(self, pid, uris):
        self.calls.append(("add", pid, list(uris)))
        self.playlists[pid]["tracks"].extend(uris)

    def remove(self, pid, uris):
        self.calls.append(("remove", pid, list(uris)))
        gone = set(uris)
        self.playlists[pid]["tracks"] = [u for u in self.playlists[pid]["tracks"] if u not in gone]

    def set_description(self, pid, d):
        self.calls.append(("describe", pid, d))
        self.playlists[pid]["description"] = d


class FakeStore:
    def __init__(self, files=None):
        self.files = files or {}
        self.writes = []

    def read(self, path):
        v = self.files.get(path)
        return copy.deepcopy(v) if v is not None else None

    def write(self, files, message):
        self.writes.append((message, copy.deepcopy(files)))
        self.files = {k: copy.deepcopy(v) for k, v in files.items() if v is not None}


def token_doc(gen=1, authorized=T0 - dt.timedelta(days=10), refresh="r1"):
    return {"v": 1, "gen": gen, "client_id": "cid", "authorized_at": U.iso(authorized),
            **U.encrypt_token(refresh, KEY)}


def make_engine(config, sp, store, *, refresh=None, notes=None, now=T0, union_filter=None):
    notes = notes if notes is not None else []
    return U.Engine(
        config, store, KEY,
        spotify_factory=lambda access: sp,
        refresh=refresh or (lambda cid, rt: ("access", None)),
        notify=lambda title, msg: notes.append((title, msg)),
        now=lambda: now, run_info={"id": "1", "trigger": "schedule"},
        union_filter=union_filter,
    )


def union(uid, name, target, sources, **kw):
    return {"id": uid, "name": name, "target": target, "sources": sources, **kw}


def pl(pid, name):
    return {"type": "playlist", "id": pid, "name": name}


class PureLogic(unittest.TestCase):
    def test_order_puts_dependencies_first(self):
        mix = union("mix", "Mix", "T3", [{"type": "union", "id": "a", "name": "A"},
                                          {"type": "union", "id": "b", "name": "B"}])
        a = union("a", "A", "T1", [pl("p1", "P1")])
        b = union("b", "B", "T2", [pl("p2", "P2")])
        ordered, problems = U.order_unions([mix, a, b])
        ids = [u["id"] for u in ordered]
        self.assertLess(ids.index("a"), ids.index("mix"))
        self.assertLess(ids.index("b"), ids.index("mix"))
        self.assertEqual(problems, {})

    def test_loop_is_reported(self):
        a = union("a", "A", "T1", [{"type": "union", "id": "b", "name": "B"}])
        b = union("b", "B", "T2", [{"type": "union", "id": "a", "name": "A"}])
        _, problems = U.order_unions([a, b])
        self.assertIn("a", problems)
        self.assertIn("b", problems)
        self.assertIn("loop", problems["a"])

    def test_shared_target_and_self_source(self):
        a = union("a", "A", "T1", [pl("p1", "P1")])
        b = union("b", "B", "T1", [pl("p2", "P2")])
        c = union("c", "C", "T3", [pl("T3", "Itself")])
        _, problems = U.order_unions([a, b, c])
        self.assertNotIn("a", problems)
        self.assertIn("same target", problems["b"])
        self.assertIn("own playlist", problems["c"])

    def test_plan_changes(self):
        plan = U.plan_changes(desired=[tr(1), tr(2), tr(3)], current=[tr(1), tr(9), tr(8)],
                              last_target=[tr(1), tr(2), tr(8)])
        self.assertEqual(plan["to_add"], [tr(2), tr(3)])
        self.assertEqual(set(plan["to_remove"]), {tr(9), tr(8)})
        self.assertEqual(plan["restored"], [tr(2)])      # was there, removed by hand
        self.assertEqual(plan["undone"], [tr(9)])        # added by hand

    def test_description_fits_limit(self):
        names = [f"A very long playlist name number {i}" for i in range(20)]
        d = U.build_description(names)
        self.assertLessEqual(len(d), U.DESCRIPTION_LIMIT)
        self.assertIn("more", d)
        self.assertTrue(U.build_description(["A", "B"]).startswith("Auto-synced by Unions from A + B."))

    def test_token_roundtrip(self):
        doc = U.encrypt_token("secret-refresh", KEY)
        self.assertEqual(U.decrypt_token(doc, KEY), "secret-refresh")


class EngineRuns(unittest.TestCase):
    def setUp(self):
        self.sp = FakeSpotify({
            "p1": {"name": "Dark Techno", "tracks": [tr(1), tr(2)]},
            "p2": {"name": "Melodic Techno", "tracks": [tr(2), tr(3)]},
            "T1": {"name": "All Techno", "tracks": []},
        })
        self.config = {"version": 1, "unions": [union("u1", "All Techno", "T1", [pl("p1", "Dark Techno"),
                                                                                  pl("p2", "Melodic Techno")])]}
        self.store = FakeStore({"token.json": token_doc()})

    def test_first_sync_then_idempotent(self):
        run = make_engine(self.config, self.sp, self.store).run()
        self.assertEqual(run["state"], "ok")
        self.assertEqual(self.sp.playlists["T1"]["tracks"], [tr(1), tr(2), tr(3)])
        self.assertTrue(self.sp.playlists["T1"]["description"].startswith("Auto-synced by Unions"))
        st = self.store.files["state.json"]
        self.assertEqual(st["unions"]["u1"]["state"], "synced")
        self.assertEqual(st["unions"]["u1"]["tracks"], 3)
        self.assertEqual(st["runs"][0]["results"][0]["added"], 3)

        self.sp.calls.clear()
        run = make_engine(self.config, self.sp, self.store).run()
        self.assertEqual(self.sp.calls, [])
        self.assertEqual(run["results"][0]["added"], 0)

    def test_hand_edits_are_undone(self):
        make_engine(self.config, self.sp, self.store).run()
        self.sp.playlists["T1"]["tracks"].remove(tr(2))      # removed by hand
        self.sp.playlists["T1"]["tracks"].append(tr(99))     # added by hand
        run = make_engine(self.config, self.sp, self.store).run()
        r = run["results"][0]
        self.assertEqual(sorted(self.sp.playlists["T1"]["tracks"]), [tr(1), tr(2), tr(3)])
        self.assertEqual((r["restored"], r["undone"]), (1, 1))

    def test_source_change_propagates(self):
        make_engine(self.config, self.sp, self.store).run()
        self.sp.playlists["p1"]["tracks"] = [tr(1), tr(4)]   # tr(2) still in p2
        self.sp.playlists["p2"]["tracks"] = [tr(3)]          # tr(2) gone everywhere
        make_engine(self.config, self.sp, self.store).run()
        self.assertEqual(sorted(self.sp.playlists["T1"]["tracks"]), [tr(1), tr(3), tr(4)])

    def test_missing_source_keeps_its_songs_and_alerts_once(self):
        make_engine(self.config, self.sp, self.store).run()
        self.sp.missing.add("p1")
        notes = []
        run = make_engine(self.config, self.sp, self.store, notes=notes).run()
        r = run["results"][0]
        self.assertEqual(r["state"], "warning")
        self.assertIn("Dark Techno", r["message"])
        self.assertEqual(sorted(self.sp.playlists["T1"]["tracks"]), [tr(1), tr(2), tr(3)])
        src = {s["key"]: s for s in self.store.files["state.json"]["unions"]["u1"]["sources"]}
        self.assertEqual(src["playlist:p1"]["state"], "missing")
        self.assertEqual(len(notes), 1)

        # still missing next hour: no second alert, new songs from p2 still flow in
        self.sp.playlists["p2"]["tracks"].append(tr(5))
        make_engine(self.config, self.sp, self.store, notes=notes).run()
        self.assertEqual(len(notes), 1)
        self.assertIn(tr(5), self.sp.playlists["T1"]["tracks"])

        # the user removes the source: its songs leave the union
        self.config["unions"][0]["sources"] = [pl("p2", "Melodic Techno")]
        make_engine(self.config, self.sp, self.store, notes=notes).run()
        self.assertEqual(sorted(self.sp.playlists["T1"]["tracks"]), [tr(2), tr(3), tr(5)])
        self.assertEqual(self.store.files["state.json"]["alerts"]["active"], {})

    def test_all_sources_missing_changes_nothing(self):
        make_engine(self.config, self.sp, self.store).run()
        self.sp.missing.update({"p1", "p2"})
        self.sp.calls.clear()
        run = make_engine(self.config, self.sp, self.store).run()
        self.assertEqual(run["results"][0]["state"], "warning")
        self.assertEqual([c for c in self.sp.calls if c[0] != "describe"], [])

    def test_union_of_unions_and_liked(self):
        self.sp.playlists["T2"] = {"name": "Mix", "tracks": []}
        self.sp.liked = [tr(7)]
        mix = union("mix", "Mix", "T2", [{"type": "union", "id": "u1", "name": "All Techno"},
                                          {"type": "liked", "name": "Liked Songs"}])
        self.config["unions"].insert(0, mix)                # listed first, must still run second
        make_engine(self.config, self.sp, self.store).run()
        self.assertEqual(sorted(self.sp.playlists["T2"]["tracks"]), [tr(1), tr(2), tr(3), tr(7)])

    def test_paused_union_is_left_alone(self):
        self.config["unions"][0]["paused"] = True
        run = make_engine(self.config, self.sp, self.store).run()
        self.assertEqual(run["results"][0]["state"], "paused")
        self.assertEqual(self.sp.playlists["T1"]["tracks"], [])

    def test_filter_runs_one_union(self):
        self.sp.playlists["T2"] = {"name": "Other", "tracks": []}
        self.config["unions"].append(union("u2", "Other", "T2", [pl("p1", "Dark Techno")]))
        run = make_engine(self.config, self.sp, self.store, union_filter="u2").run()
        self.assertEqual([r["union"] for r in run["results"]], ["u2"])
        self.assertEqual(self.sp.playlists["T1"]["tracks"], [])

    def test_deleted_target_is_an_error_not_a_crash(self):
        self.sp.missing.add("T1")
        notes = []
        run = make_engine(self.config, self.sp, self.store, notes=notes).run()
        self.assertEqual(run["state"], "failed")
        self.assertEqual(run["results"][0]["state"], "error")
        self.assertEqual(len(notes), 1)


class TokenHandling(unittest.TestCase):
    def setUp(self):
        self.sp = FakeSpotify({"p1": {"name": "P1", "tracks": [tr(1)]}, "T1": {"name": "U", "tracks": []}})
        self.config = {"unions": [union("u1", "U", "T1", [pl("p1", "P1")])]}

    def test_rotated_token_is_saved_before_syncing(self):
        store = FakeStore({"token.json": token_doc(refresh="old")})
        make_engine(self.config, self.sp, store, refresh=lambda c, r: ("a", "new")).run()
        self.assertEqual(store.writes[0][0], "Save rotated Spotify token")
        self.assertEqual(U.decrypt_token(store.files["token.json"], KEY), "new")

    def test_reconnect_during_run_wins(self):
        store = FakeStore({"token.json": token_doc(gen=1, refresh="old")})

        def refresh(cid, rt):
            # the dashboard reconnects while we sync
            store.files["token.json"] = token_doc(gen=2, refresh="fresh")
            return "a", None
        make_engine(self.config, self.sp, store, refresh=refresh).run()
        self.assertEqual(store.files["token.json"]["gen"], 2)
        self.assertEqual(U.decrypt_token(store.files["token.json"], KEY), "fresh")

    def test_expired_token_fails_run_and_alerts(self):
        store = FakeStore({"token.json": token_doc()})

        def refresh(cid, rt):
            raise U.ReauthRequired()
        notes = []
        run = make_engine(self.config, self.sp, store, refresh=refresh, notes=notes).run()
        self.assertEqual(run["state"], "failed")
        self.assertIn("Reconnect", run["error"])
        self.assertEqual(len(notes), 1)
        self.assertTrue(store.files["state.json"]["token"]["needs_reconnect"])

    def test_expiry_warning_once(self):
        old = T0 - dt.timedelta(days=170)
        store = FakeStore({"token.json": token_doc(authorized=old)})
        notes = []
        make_engine(self.config, self.sp, store, notes=notes).run()
        make_engine(self.config, self.sp, store, notes=notes).run()
        self.assertEqual(len(notes), 1)
        self.assertEqual(store.files["state.json"]["token"]["days_left"], 10)

    def test_alerts_can_be_turned_off(self):
        old = T0 - dt.timedelta(days=170)
        store = FakeStore({"token.json": token_doc(authorized=old)})
        self.config["settings"] = {"alerts": {"token": False}}
        notes = []
        make_engine(self.config, self.sp, store, notes=notes).run()
        self.assertEqual(notes, [])

    def test_network_blip_alerts_only_when_it_repeats(self):
        store = FakeStore({"token.json": token_doc()})

        def refresh(cid, rt):
            raise U.HttpError(0, "timed out", "token")
        notes = []
        run = make_engine(self.config, self.sp, store, refresh=refresh, notes=notes).run()
        self.assertIn("Couldn't reach Spotify", run["error"])
        self.assertEqual(notes, [])
        make_engine(self.config, self.sp, store, refresh=refresh, notes=notes).run()
        self.assertEqual(len(notes), 1)
        make_engine(self.config, self.sp, store, notes=notes).run()   # recovers
        self.assertEqual(store.files["state.json"]["alerts"]["signin_failures"], 0)
        self.assertEqual(store.files["state.json"]["alerts"]["active"], {})

    def test_wrong_key_asks_to_reconnect(self):
        doc = token_doc()
        doc["ct"] = U.encrypt_token("x", base64.b64encode(b"z" * 32).decode())["ct"]
        store = FakeStore({"token.json": doc})
        notes = []
        run = make_engine(self.config, self.sp, store, notes=notes).run()
        self.assertIn("Reconnect", run["error"])
        self.assertEqual(len(notes), 1)

    def test_not_connected(self):
        store = FakeStore()
        run = make_engine(self.config, self.sp, store).run()
        self.assertEqual(run["state"], "failed")
        self.assertIn("isn't connected", run["error"])


class Paging(unittest.TestCase):
    def test_list_that_moves_while_paging_is_read_again(self):
        songs = [{"track": {"uri": tr(i), "name": str(i), "artists": []}} for i in range(1, 6)]
        calls = {"n": 0}

        class S(U.Spotify):
            def __init__(self):
                self.h = {}

            def _get(self, url):
                calls["n"] += 1
                if calls["n"] == 1:   # first page, 5 songs in total
                    return {"items": songs[:3], "total": 5, "next": "p2"}
                if calls["n"] == 2:   # a song was liked meanwhile: everything shifted by one
                    return {"items": [songs[2], songs[3]], "total": 6, "next": None}
                fresh = [{"track": {"uri": tr(9), "name": "new", "artists": []}}] + songs
                return {"items": fresh, "total": 6, "next": None}

        uris = [t["uri"] for t in S().liked_tracks()]
        self.assertEqual(sorted(uris), sorted([tr(9)] + [tr(i) for i in range(1, 6)]))
        self.assertEqual(calls["n"], 3)


if __name__ == "__main__":
    unittest.main()
