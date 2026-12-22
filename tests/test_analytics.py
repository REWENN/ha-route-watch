import sys
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from custom_components.route_watch import analytics


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.now = time.time()

    def event(self, age=0, **fields):
        return dict(at=datetime.fromtimestamp(self.now-age, timezone.utc).isoformat(),
                    voice=["private"], **fields)

    def save(self, prior=(), **fields):
        rows = [{"host":"ai.example", "hits":[dict(ip="1.1.1.1", want="SG", via="SG")]}]
        analytics.record(self.folder, prior, self.event(**fields), rows, "fast", {})

    def test_archive_once_and_retention(self):
        old = [self.event(31*86400), self.event(2*86400)]
        self.save(old)
        self.save(old)
        self.assertEqual(analytics.query(self.folder)["total"], 2)
        result = analytics.query(self.folder, 30)
        self.assertEqual(result["total"], 3)
        self.assertEqual(result["events"][-1]["kind"], "archive")
        self.assertNotIn("private", str(result))

    def test_filters_details_and_stats(self):
        self.save(actions=["refresh"], changes={"ai.example":dict(added=["1.1.1.1"], removed=[])})
        self.save(problems={"route/video.example":["other"]})
        self.assertEqual(analytics.query(self.folder, search="AI.EXAMPLE")["total"], 2)
        result=analytics.query(self.folder, category="issues")
        self.assertEqual(result["top"], [("video.example", 1)])
        self.assertEqual(result["total"],1)
        result=analytics.query(self.folder,search="1.1.1.",category="actions")
        self.assertEqual(result["changes"],1)
        self.assertEqual(result["events"][0]["routes"]["ai.example"], [["1.1.1.1","SG","SG"]])
        self.assertFalse(analytics.query(self.folder,search="invalid")["events"])

    def test_page_and_size_limit(self):
        with patch.object(analytics,"LIMIT",3), patch.object(analytics,"PAGE",2):
            for i in range(5):
                self.save(actions=[str(i)])
            result=analytics.query(self.folder,page=1)
            self.assertEqual(result["total"],3)
            self.assertEqual(result["events"][0]["actions"],["2"])

    def test_only_observed_failure_intervals_and_verified_fixes(self):
        issue = {"route/ai.example":["LV"]}
        self.save(age=3200, problems=issue)
        self.save(age=930, problems=issue)
        self.save(age=30, problems=issue)
        rows=[dict(host="ai.example", hits=[dict(ip="1.1.1.1", want="SG", via="SG")])]
        analytics.record(self.folder, [], self.event(actions=["refresh"]), rows, "full", issue)
        s=analytics.query(self.folder)["services"]["ai.example"]
        self.assertEqual(s["seconds"],900)
        self.assertEqual(s["fixed"],1)
