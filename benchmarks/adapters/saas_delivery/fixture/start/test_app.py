import unittest

import features


class TestFeatures(unittest.TestCase):
    def test_all_notes_without_a_query(self):
        self.assertEqual(features.select_notes([{"id": 1}], {}), [{"id": 1}])


if __name__ == "__main__":
    unittest.main()
