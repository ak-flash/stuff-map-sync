import os
import tempfile
import unittest

os.environ.setdefault("STUFFMAP_SYNC_TOKEN", "test-token-1234567890")
os.environ.setdefault("STUFFMAP_SYNC_DATA_DIR", tempfile.mkdtemp())

from app.database import connect, init_database
from app.models import Change
from app.sync_store import acknowledge_cursor, apply_changes, pull_changes


class SyncStoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_database()

    def setUp(self):
        self.db = connect()
        self.db.execute("BEGIN")
        self.db.executescript("DELETE FROM sync_changes; DELETE FROM sync_client_operations; DELETE FROM sync_client_cursors; DELETE FROM locations;")

    def tearDown(self):
        if self.db.in_transaction:
            self.db.execute("ROLLBACK")
        self.db.close()

    def test_operation_retry_is_idempotent(self):
        change = Change(operation_id="op-1", table="locations", data={"id": "loc-1", "name": "Дом"})
        first = apply_changes(self.db, [change], "phone")
        second = apply_changes(self.db, [change], "phone")
        self.assertEqual(first[1], 1)
        self.assertEqual(second[1], 0)
        self.assertEqual(second[2], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM locations").fetchone()[0], 1)

    def test_cursor_is_monotonic_and_returned_by_pull(self):
        apply_changes(self.db, [Change(operation_id="op-2", table="locations", data={"id": "loc-2", "name": "Гараж"})], "phone")
        rev, more, rows, acknowledged = pull_changes(self.db, 0, 10, "phone")
        self.assertEqual(acknowledged, 0)
        self.assertEqual(len(rows), 1)
        self.assertEqual(acknowledge_cursor(self.db, "phone", rev), rev)
        self.assertEqual(acknowledge_cursor(self.db, "phone", 0), rev)
        self.assertEqual(pull_changes(self.db, 0, 10, "phone")[3], rev)


if __name__ == "__main__":
    unittest.main()
