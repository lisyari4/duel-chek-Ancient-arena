import unittest
from pathlib import Path
from ancient_arena.source_data import SourceDatabase

class SourceDataTests(unittest.TestCase):
    def test_database_loaded(self):
        db = SourceDatabase(Path(__file__).resolve().parents[1] / "data" / "source_db")
        self.assertEqual(len(db.abilities), 532)
        self.assertEqual(len(db.items), 256)
        self.assertEqual(len(db.units), 240)
        self.assertEqual(len(db.waves), 120)
        self.assertEqual(len(db.search("waves", "120")), 1)

if __name__ == "__main__":
    unittest.main()
