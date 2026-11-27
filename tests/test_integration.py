import os
import tempfile
import unittest
from pathlib import Path

os.environ["STUFFMAP_SYNC_TOKEN"] = "integration-test-token-123456"
os.environ["STUFFMAP_SYNC_DATA_DIR"] = tempfile.mkdtemp()

from app.archive import create_archive, restore_archive, validate_archive
from app.backup import create_backup, restore_backup, validate_backup
from app.database import connect, init_database
from app.models import Change
from app.sync_store import acknowledge_cursor, apply_changes, pull_changes


class SyncIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_database()

    def setUp(self):
        self.db = connect()
        self.db.execute("BEGIN")
        self.db.executescript(
            "DELETE FROM sync_changes; DELETE FROM sync_client_operations; "
            "DELETE FROM sync_client_cursors; DELETE FROM locations;"
        )

    def tearDown(self):
        if self.db.in_transaction:
            self.db.execute("ROLLBACK")
        self.db.close()

    def test_trigger_push_retry_and_cursor(self):
        # The same operation_id is the client journal retry contract.
        change = Change(
            operation_id="trigger-op-1",
            table="locations",
            data={"id": "loc-1", "name": "Дом"},
        )
        first = apply_changes(self.db, [change], "phone")
        retry = apply_changes(self.db, [change], "phone")
        self.assertEqual((first[1], first[2]), (1, 0))
        self.assertEqual((retry[1], retry[2]), (0, 1))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM locations").fetchone()[0], 1)
        rev, _, rows, _ = pull_changes(self.db, 0, 10, "phone")
        self.assertEqual(len(rows), 1)
        self.assertEqual(acknowledge_cursor(self.db, "phone", rev), rev)
        self.assertEqual(pull_changes(self.db, 0, 10, "phone")[3], rev)

    def test_archive_includes_and_restores_photos(self):
        from app.config import settings
        settings.photos_dir.mkdir(parents=True, exist_ok=True)
        (settings.photos_dir / "photo-test.jpg").write_bytes(b"photo-content")
        archive = create_archive()
        validate_archive(archive)
        (settings.photos_dir / "photo-test.jpg").write_bytes(b"changed")
        rollback = restore_archive(archive)
        self.assertTrue(Path(rollback).is_file())
        self.assertEqual((settings.photos_dir / "photo-test.jpg").read_bytes(), b"photo-content")

    def test_backup_restore_is_validated(self):
        backup = create_backup()
        validate_backup(backup)
        self.assertTrue(Path(backup).is_file())
        rollback = restore_backup(backup)
        self.assertTrue(Path(rollback).is_file())


if __name__ == "__main__":
    unittest.main()
