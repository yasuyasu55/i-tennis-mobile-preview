"""保持方針の回帰テスト: merge_source（履歴へ移す）と release_guard（削除を拒否）が矛盾しないこと。"""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pipeline"))
import run_update as ru
import validate
from release_guard import EXPECTED_SOURCES, check_release

SID = "toyohashi_tennis_association"


def rec(i, sid=SID):
    return {"id": "t-%d" % i, "source_id": sid, "title": "大会%d" % i, "venue": "会場", "event_types": ["ダブルス"],
            "audience_types": ["一般"], "parse_status": "success", "source_snapshot_date": "2026-10-09"}


def st(missed, **kw):
    d = {"source_id": SID, "first_seen_at": "2026-10-09", "last_seen_at": "2026-10-09", "missed_runs": missed}
    d.update(kw)
    return d


class RetentionPolicyTests(unittest.TestCase):
    def setUp(self):
        self.prev = [rec(1), rec(2), rec(3)]
        self.new = [rec(1)]            # 2と3が見つからない

    def merge(self, state, **kw):
        history, events = [], []
        out = ru.merge_source(self.prev, copy.deepcopy(self.new), state, history, SID, "2026-12-07", events, **kw)
        return out, history, events

    def test_first_and_second_miss_keep_records(self):
        for missed_before in (0, 1):
            state = {"t-2": st(missed_before), "t-3": st(missed_before), "t-1": st(0)}
            out, hist, ev = self.merge(state)
            self.assertEqual({r["id"] for r in out}, {"t-1", "t-2", "t-3"})
            self.assertEqual(hist, [])
            self.assertEqual(state["t-2"]["missed_runs"], missed_before + 1)

    def test_third_miss_default_keeps_record_and_marks_pending(self):
        state = {"t-2": st(2), "t-3": st(2), "t-1": st(0)}
        out, hist, ev = self.merge(state)
        self.assertEqual({r["id"] for r in out}, {"t-1", "t-2", "t-3"})
        self.assertEqual(hist, [])
        self.assertTrue(state["t-2"]["removal_pending"])
        self.assertEqual(state["t-2"]["pending_since"], "2026-12-07")
        self.assertEqual(state["t-2"]["missed_runs"], ru.MISS_LIMIT - 1)
        self.assertEqual([e["event"] for e in ev], ["removal_pending", "removal_pending"])

    def test_pending_event_is_not_repeated(self):
        state = {"t-2": st(2, removal_pending=True, pending_since="2026-12-07"), "t-3": st(2, removal_pending=True, pending_since="2026-12-07"), "t-1": st(0)}
        out, hist, ev = self.merge(state)
        self.assertEqual(ev, [])
        self.assertEqual(len(out), 3)
        self.assertEqual(state["t-2"]["pending_since"], "2026-12-07")

    def test_found_again_clears_pending(self):
        self.new = [rec(1), rec(2)]
        state = {"t-2": st(2, removal_pending=True, pending_since="2026-12-07"), "t-3": st(0), "t-1": st(0)}
        out, hist, ev = self.merge(state)
        self.assertEqual(state["t-2"]["missed_runs"], 0)
        self.assertNotIn("removal_pending", state["t-2"])

    def test_explicit_auto_move_still_works_when_enabled(self):
        state = {"t-2": st(2), "t-3": st(0), "t-1": st(0)}
        out, hist, ev = self.merge(state, auto_history_move=True)
        self.assertNotIn("t-2", {r["id"] for r in out})
        self.assertEqual([h["id"] for h in hist], ["t-2"])
        self.assertNotIn("t-2", state)

    def test_default_policy_is_off(self):
        self.assertFalse(ru.AUTO_HISTORY_MOVE)

    def test_default_merge_result_passes_release_guard(self):
        rows = [dict(rec(i, sid), id="%s-%d" % (key, i)) for key, sid in EXPECTED_SOURCES.items() for i in (1, 2, 3)]
        prev = [r for r in rows]
        new_src = [r for r in prev if r["source_id"] == SID][:1]
        state, hist, ev = {r["id"]: st(2 if r["source_id"] == SID else 0) for r in prev}, [], []
        merged = ru.merge_source([r for r in prev if r["source_id"] == SID], copy.deepcopy(new_src), state, hist, SID, "2026-12-07", ev)
        proposed = [r for r in prev if r["source_id"] != SID] + merged
        summary = {"results": {k: {"status": "ok", "records": len([r for r in proposed if r["source_id"] == s])} for k, s in EXPECTED_SOURCES.items()}, "validation_errors": []}
        self.assertEqual(check_release({"tournaments": prev}, {"tournaments": proposed}, summary), [])

    def test_auto_move_result_is_rejected_by_guard(self):
        """方針がONのときは削除になり、ガードが止める（矛盾が再発したら検知できる）。"""
        prev = [rec(1), rec(2)]
        state, hist, ev = {"t-1": st(0), "t-2": st(2)}, [], []
        merged = ru.merge_source(prev, [rec(1)], state, hist, SID, "2026-12-07", ev, auto_history_move=True)
        self.assertTrue(set(r["id"] for r in prev) - set(r["id"] for r in merged))
        summary = {"results": {k: {"status": "failed"} for k in EXPECTED_SOURCES}}
        summary["results"]["toyohashi"] = {"status": "ok", "records": len(merged)}
        self.assertIn("自動公開の第一段階では既存大会を削除しない",
                      check_release({"tournaments": prev}, {"tournaments": merged}, summary))

    def test_validator_accepts_pending_and_rejects_bad(self):
        data = {"tournaments": [rec(1)]}
        ok = {"miss_limit": 3, "auto_history_move": False, "entries": {"t-1": st(2, removal_pending=True, pending_since="2026-12-07")}}
        self.assertEqual(validate.validate_state(ok, data), [])
        bad = {"miss_limit": 3, "entries": {"t-1": st(2, removal_pending=True)}}
        self.assertTrue(validate.validate_state(bad, data))
        over = {"miss_limit": 3, "entries": {"t-1": st(3)}}
        self.assertTrue(validate.validate_state(over, data))
        on = {"miss_limit": 3, "auto_history_move": True, "entries": {"t-1": st(2, removal_pending=True, pending_since="2026-12-07")}}
        self.assertTrue(validate.validate_state(on, data))


if __name__ == "__main__":
    unittest.main()
