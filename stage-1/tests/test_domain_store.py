import unittest
import os
import tempfile
from domain import validate_version, compare_versions, VersionRange, validate_package_name, validate_id
from store import Store

class TestDomainAndStore(unittest.TestCase):
    def test_versions(self):
        self.assertEqual(validate_version("1.10.0"), (1, 10, 0))
        self.assertEqual(validate_version("0.0.0"), (0, 0, 0))
        self.assertEqual(compare_versions("1.10.0", "1.9.0"), 1)
        self.assertEqual(compare_versions("1.9.0", "1.10.0"), -1)
        self.assertEqual(compare_versions("1.0.0", "1.0.0"), 0)

        with self.assertRaises(ValueError):
            validate_version("01.0.0")
        with self.assertRaises(ValueError):
            validate_version("1.0")
        with self.assertRaises(ValueError):
            validate_version("1.0.-1")

    def test_names_and_ids(self):
        self.assertEqual(validate_package_name("libz"), "libz")
        with self.assertRaises(ValueError):
            validate_package_name("Libz")
        self.assertEqual(validate_id("t1"), "t1")
        with self.assertRaises(ValueError):
            validate_id("t1/d1")

    def test_ranges(self):
        vr = VersionRange("1.0.0", "1.2.0")
        self.assertTrue(vr.contains("1.0.0"))
        self.assertTrue(vr.contains("1.1.9"))
        self.assertFalse(vr.contains("1.2.0"))
        self.assertFalse(vr.contains("0.9.9"))

        with self.assertRaises(ValueError):
            VersionRange("1.2.0", "1.0.0")

    def test_store_reset(self):
        fd, path = tempfile.mkstemp()
        os.close(fd)
        try:
            store = Store(path)
            reset_payload = {
                "teams": [{"team_id": "t1", "token": "token-t1"}],
                "deployments": [{"deployment_id": "d1", "team_id": "t1", "criticality": 3, "windows": [0, 3]}],
                "feed_token": "token-feed",
                "scanner_token": "token-scanner",
                "ops_token": "token-ops"
            }
            store.reset(reset_payload)
            self.assertEqual(store.get_highest_accepted_day(), 0)
        finally:
            if os.path.exists(path):
                os.remove(path)

if __name__ == "__main__":
    unittest.main()
