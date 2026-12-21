"""Evidence for the two linked views, using a fresh advanced sample only."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ground_demo import sample  # noqa: E402


class GroundEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = sample()
        cls.steps = {s["id"]: s for s in cls.data["steps"]}
        cls.attrs = {(a["version"], a["field"]): a for a in cls.data["attrs"]}

    def test_shared_mapping_and_source(self):
        for field, source in (("METRIC_WAN", "PRINCIPAL"), ("ACCOUNTS", "ACCOUNT_ID")):
            path = []
            item = self.attrs["WRK.CLEAN@1", field]
            while item:
                path.append(item["step"])
                (dep,) = item["depends"]
                item = self.attrs.get((dep["version"], dep["field"]))
            self.assertEqual(path, ["S35", "S32", "S31", "S30", "S19"])
            self.assertEqual((dep["version"], dep["field"]), ("ODS.TERM_CONTRACT@0", source))
        self.assertEqual(len([a for a in self.attrs.values() if a["step"] == "S19"]), 9)

    def test_code_locations_and_roles(self):
        step = self.steps["S19"]
        self.assertIn("sum(principal)", step["original"].splitlines()[6 - step["line"]])
        self.assertIn("count(distinct account_id)", step["original"].splitlines()[7 - step["line"]])
        self.assertEqual({c["kind"] for c in step["conditions"]}, {"HAVING", "WHERE", "GROUP BY"})
        self.assertIn(">= 50000", step["resolved"])
        base = self.steps["S31"]
        self.assertIn("/ 10000", base["original"].splitlines()[35 - base["line"]])
        self.assertIn("%eligible", base["original"])
        self.assertIn("metric >= 50000", base["resolved"])
        self.assertTrue(self.steps["S35"]["path"].endswith("/audience.sas"))
