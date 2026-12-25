"""Offline checks for the published scores and training curves."""

import json
import math
import sys
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build import DATA, aggregate, comparison_notes, research_notes, timeline_events, timeline_feed
from export import WINDOW, Record, curve, utc_date, verify_score


def evaluation_case(reverse: bool = False) -> list[Record]:
    rows = []
    for i, seed in enumerate(range(1000, 1005)):
        level = 4 - i if reverse else i
        rows.append(
            {
                "seed": seed,
                "returns": [level - 10, level + 10] * 128,
                "lengths": [500] * 256,
                "successes": [True] * (64 * level) + [False] * (256 - 64 * level),
            }
        )
    return rows


class StudyHistoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.history = {
            "reviewed_on": "2026-12-19",
            "reference": "Development",
            "included_changes": {"base": [], "base+patch": ["flag"]},
            "changes": [
                {"id": "flag", "tasks": ["wall", "hidden-wall"]},
                {"id": "gamma"},
            ],
        }
        self.end = date(2026, 12, 17)

    def test_patch_and_task_scope_determine_applicability(self) -> None:
        original = comparison_notes(self.history, "base", {"wall"}, self.end)
        patch = comparison_notes(self.history, "base+patch", {"wall"}, self.end)
        payload = comparison_notes(self.history, "base", {"payload"}, self.end)
        self.assertEqual(original["changes"][0]["tasks"], ["wall"])
        self.assertEqual([item["id"] for item in original["changes"]], ["flag", "gamma"])
        self.assertEqual([item["id"] for item in patch["changes"]], ["gamma"])
        self.assertEqual(patch["changes"], payload["changes"])

    def test_new_change_applies_to_previous_snapshots(self) -> None:
        self.history["changes"].append({"id": "new-rule"})
        for revision in self.history["included_changes"]:
            notes = comparison_notes(self.history, revision, {"wall"}, self.end)
            self.assertEqual(notes["changes"][-1]["id"], "new-rule")

    def test_unreviewed_snapshot_or_outdated_review_cannot_claim_compatibility(self) -> None:
        with self.assertRaisesRegex(ValueError, "Review changes"):
            comparison_notes(self.history, "base+unknown", {"wall"}, self.end)
        with self.assertRaisesRegex(ValueError, "predates"):
            comparison_notes(self.history, "base", {"wall"}, date(2026, 12, 20))

    def test_training_dates_use_utc(self) -> None:
        self.assertEqual(utc_date("2026-12-17T00:02:12+01:00"), "2026-12-16")
        with self.assertRaisesRegex(ValueError, "timezone"):
            utc_date("2026-12-17T00:02:12")


class TimelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.history = {
            "reviewed_on": "2026-12-19",
            "milestones": [
                {"date": "2026-11-23", "commit": "a" * 40, "title": "WallMixed", "detail": "Two heights"},
                {"date": "2026-12-09", "release": "0.1.0a4", "title": "New alpha", "detail": "18 tasks"},
            ],
            "changes": [
                {"date": "2026-12-15", "evidence": "Training snapshot", "title": "Critic", "detail": "Flag"}
            ],
        }
        self.study = {
            "key": "mini",
            "name": "Mini eval",
            "description": "Training at γ = 0.995",
            "first_date": "2026-11-24",
            "last_date": "2026-12-17",
            "rows": [],
        }

    def test_study_is_ordered_by_start_even_when_it_spans_a_release(self) -> None:
        events = timeline_events(self.history, [self.study])
        self.assertEqual([e["kind"] for e in events], ["change", "release", "study", "change"])
        self.assertEqual(events[2]["date"], self.study["first_date"])
        self.assertEqual(events[2]["study"], "mini")
        self.assertEqual(events[0]["evidence"], "Training snapshot")

    def test_public_feed_links_all_events_and_omits_result_matrices(self) -> None:
        events = timeline_events(self.history, [self.study])
        feed = timeline_feed(self.history["reviewed_on"], events, [self.study])
        self.assertEqual(feed["version"], 1)
        self.assertEqual(feed["reviewed_on"], self.history["reviewed_on"])
        change, release, study, development = feed["events"]
        self.assertEqual([e["date"] for e in feed["events"]], [e["date"] for e in events])
        self.assertEqual([e["featured"] for e in feed["events"]], [False, True, True, False])
        results = "https://brn-dev.github.io/swarmbots-results/"
        source = "https://github.com/brn-dev/swarmbots"
        self.assertEqual(change["url"], results + "#timeline")
        self.assertEqual(release["url"], source + "/blob/v0.1.0a4/CHANGELOG.md")
        self.assertEqual(development["url"], source + "/commit/" + "a" * 40)
        self.assertEqual(study["url"], results + "#mini")
        self.assertEqual(study["title"], self.study["name"])
        self.assertEqual(study["detail"], self.study["description"])
        self.assertEqual(study["end_date"], self.study["last_date"])
        self.assertNotIn("rows", study)

    def test_released_change_links_to_its_release_and_keeps_its_original_date(self) -> None:
        change = self.history["changes"][0]
        change.update(date="2026-12-01", released_in="0.1.0a4")
        events = timeline_events(self.history, [])
        release, entry, _ = timeline_feed(self.history["reviewed_on"], events, [])["events"]
        self.assertEqual(entry["kind"], "change")
        self.assertEqual(entry["date"], "2026-12-01")
        self.assertEqual(entry["released_in"], release["release"])
        self.assertEqual(entry["url"], release["url"])
        self.assertNotIn("release", entry)

        change["released_in"] = "0.1.0a5"
        with self.assertRaisesRegex(ValueError, "Unknown release"):
            timeline_events(self.history, [])

    def test_featured_overrides_require_booleans(self) -> None:
        self.history["changes"][0]["featured"] = True
        self.study["featured"] = False
        events = timeline_events(self.history, [self.study])
        feed = timeline_feed(self.history["reviewed_on"], events, [self.study])
        self.assertEqual([e["featured"] for e in feed["events"]], [True, True, False, False])
        self.study["featured"] = "false"
        with self.assertRaisesRegex(ValueError, "boolean"):
            timeline_feed(self.history["reviewed_on"], events, [self.study])

    def test_events_need_dates_and_sources(self) -> None:
        for invalid in (
            {"date": "2026-11-10"},
            {"date": "2026-12-09", "release": "0.1.0a4", "commit": "a" * 40},
            {"date": "2026-12-20", "release": "0.1.0a5"},
        ):
            with self.subTest(event=invalid), self.assertRaises(ValueError):
                timeline_events({**self.history, "milestones": [invalid]}, [self.study])
        with self.assertRaisesRegex(ValueError, "Explain the date"):
            timeline_events({**self.history, "changes": [{"date": "2026-12-01"}]}, [self.study])

    def test_study_links_must_be_unique_and_distinct_from_timeline(self) -> None:
        with self.assertRaisesRegex(ValueError, "Reserved"):
            timeline_events(self.history, [{**self.study, "key": "timeline"}])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            timeline_events(self.history, [self.study, self.study])


class ResearchNoteTests(unittest.TestCase):
    def setUp(self) -> None:
        notes = json.loads((DATA / "notes.json").read_text(encoding="utf-8"))
        self.note = next(n for n in notes if n["key"] == "ppo-model-size")

    def test_published_ratios_and_seed_comparisons(self) -> None:
        rows = research_notes([self.note], {"mini"})[0]["kl"]
        for row in rows:
            self.assertTrue(all(b > a for a, b in zip(row["small"], row["large"], strict=True)))
        self.assertEqual([round(sum(row["large"]) / sum(row["small"]), 2) for row in rows], [2.45, 2.08, 2.32])

    def test_revision_keeps_original_position_and_new_notes_can_omit_kl(self) -> None:
        first = {**self.note, "key": "older", "date": "2026-12-01", "updated": "2026-12-28"}
        second = {**self.note, "key": "newer", "date": "2026-12-02"}
        result = research_notes([first, second], {"mini"})
        self.assertEqual([n["key"] for n in result], ["newer", "older"])
        self.assertNotIn("kl", result[0])

    def test_ambiguous_routes_and_broken_references_are_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "Reserved"):
            timeline_events({"milestones": [], "changes": []}, [{"key": "research"}])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            research_notes([self.note, self.note], {"mini"})
        with self.assertRaisesRegex(ValueError, "Unknown related"):
            research_notes([self.note], set())
        with self.assertRaisesRegex(ValueError, "predates"):
            research_notes([{**self.note, "updated": "2000-01-01"}], {"mini"})


class EvaluationTests(unittest.TestCase):
    def test_population_sd_uses_seed_means(self) -> None:
        score = aggregate([evaluation_case()], 500)
        self.assertEqual(score["episodes"], 1280)
        self.assertEqual(score["mean_return"], 2)
        self.assertAlmostEqual(score["return_sd_eval_seeds"], math.sqrt(2))
        self.assertEqual(score["success_rate"], 0.5)
        self.assertAlmostEqual(score["success_sd_eval_seeds"], math.sqrt(2) / 4)

    def test_opposite_cases_cancel_within_each_seed(self) -> None:
        score = aggregate([evaluation_case(), evaluation_case(reverse=True)], 500)
        self.assertEqual(score["episodes"], 2560)
        self.assertEqual(score["mean_return"], 2)
        self.assertEqual(score["success_rate"], 0.5)
        self.assertEqual(score["return_sd_eval_seeds"], 0)
        self.assertEqual(score["success_sd_eval_seeds"], 0)

    def test_each_case_needs_every_seed_once(self) -> None:
        rows = evaluation_case()
        for invalid in (rows[:-1], rows[:-1] + [rows[0]]):
            with self.subTest(seeds=[r["seed"] for r in invalid]), self.assertRaises(ValueError):
                aggregate([rows, invalid], 500)

    def test_export_rejects_stale_completion_summary(self) -> None:
        rows = evaluation_case()
        summary = {"num_episodes": 1280, "mean_return": 2, "success_rate": 0.5}
        verify_score(summary, rows)
        rows[0]["successes"][0] = True
        with self.assertRaises(ValueError):
            verify_score(summary, rows)


class TrainingCurveTests(unittest.TestCase):
    def test_weight_metrics_independently_and_keep_empty_windows(self) -> None:
        rows = [
            {
                "timesteps": 100,
                "metrics": {
                    "ep_rew": {"mean": 0, "n": 9},
                    "ep_success_rate": {"mean": 0, "n": 1},
                },
            },
            {
                "timesteps": WINDOW,
                "metrics": {
                    "ep_rew": {"mean": 4, "n": 3},
                    "ep_success_rate": {"mean": 100, "n": 3},
                },
            },
            {
                "timesteps": WINDOW * 2 + 1,
                "metrics": {
                    "ep_rew": {"mean": 5, "n": 1},
                    "ep_success_rate": {"mean": 0, "n": 1},
                },
            },
        ]
        with TemporaryDirectory() as folder:
            path = Path(folder) / "episode-windows.jsonl"
            path.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
            self.assertEqual(curve(path, WINDOW * 3), [[1, 75], None, [5, 0]])
            self.assertEqual(curve(path, WINDOW * 2), [[1, 75], None])
