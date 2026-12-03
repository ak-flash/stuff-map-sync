import os
import tempfile
import unittest

os.environ.setdefault("STUFFMAP_SYNC_TOKEN", "test-token-1234567890")
os.environ.setdefault("STUFFMAP_SYNC_DATA_DIR", tempfile.mkdtemp())

from app.database import connect, init_database
from app.models import Change, TrashRow
from app.sync_store import SyncError, acknowledge_cursor, apply_changes, pull_changes, purge_trash


class SyncStoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_database()

    def setUp(self):
        self.db = connect()
        self.db.execute("BEGIN")
        self.db.executescript(
            "DELETE FROM sync_changes; DELETE FROM sync_client_operations; DELETE FROM sync_client_cursors; "
            "DELETE FROM item_relations; DELETE FROM item_custom_fields; DELETE FROM item_tags; DELETE FROM regions; "
            "DELETE FROM photos; DELETE FROM items; DELETE FROM containers; DELETE FROM zones; DELETE FROM locations;"
        )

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

    def test_purge_trash_removes_batch_and_dependents(self):
        self.db.executescript(
            """
            INSERT INTO locations (id,name,delete_batch_id,deleted_at) VALUES ('ploc-1','Дом','pbatch',100);
            INSERT INTO locations (id,name) VALUES ('ploc-2','Дача');
            INSERT INTO zones (id,location_id,name,delete_batch_id,deleted_at) VALUES ('pzone-1','ploc-1','Кухня','pbatch',100);
            INSERT INTO containers (id,zone_id,name,is_default,delete_batch_id,deleted_at)
                VALUES ('pbox-1','pzone-1','Ящик',0,'pbatch',100);
            INSERT INTO items (id,container_id,name,delete_batch_id,deleted_at) VALUES ('pitem-1','pbox-1','Молоко','pbatch',100);
            INSERT INTO items (id,container_id,name) VALUES ('pitem-2','pbox-2','Соль');
            INSERT INTO photos (id,entity_type,entity_id,blob_id) VALUES ('pphoto-1','item','pitem-1','blob');
            INSERT INTO photos (id,entity_type,entity_id,blob_id) VALUES ('pphoto-2','item','pitem-2','blob-2');
            INSERT INTO regions (id,photo_id,entity_type,entity_id,points) VALUES ('preg-1','pphoto-1','zone','pzone-1','[]');
            INSERT INTO item_tags (item_id,tag_id) VALUES ('pitem-1','ptag-1');
            INSERT INTO item_custom_fields (item_id,custom_field_id,value) VALUES ('pitem-1','pfield-1','2 л');
            INSERT INTO item_relations (item_a_id,item_b_id,role_a,role_b) VALUES ('pitem-1','pitem-2','a','b');
            """
        )
        result = purge_trash(self.db, [TrashRow(table="zones", id="pzone-1")])
        self.assertEqual(result["removed"], 4)
        for table, key in (("locations", "ploc-1"), ("zones", "pzone-1"), ("containers", "pbox-1"), ("items", "pitem-1")):
            self.assertIsNone(self.db.execute(f'SELECT id FROM {table} WHERE id=?', (key,)).fetchone())
        self.assertIsNotNone(self.db.execute("SELECT id FROM locations WHERE id='ploc-2'").fetchone())
        self.assertIsNotNone(self.db.execute("SELECT id FROM items WHERE id='pitem-2'").fetchone())
        self.assertIsNone(self.db.execute("SELECT id FROM photos WHERE entity_id='pitem-1'").fetchone())
        self.assertIsNotNone(self.db.execute("SELECT id FROM photos WHERE id='pphoto-2'").fetchone())
        self.assertIsNone(self.db.execute("SELECT id FROM regions WHERE id='preg-1'").fetchone())
        self.assertIsNone(self.db.execute("SELECT item_id FROM item_tags WHERE item_id='pitem-1'").fetchone())
        self.assertIsNone(self.db.execute("SELECT item_id FROM item_custom_fields WHERE item_id='pitem-1'").fetchone())
        self.assertIsNone(self.db.execute("SELECT item_a_id FROM item_relations WHERE item_a_id='pitem-1'").fetchone())

    def test_purge_trash_rejects_live_rows_and_purges_all(self):
        self.db.executescript(
            """
            INSERT INTO locations (id,name) VALUES ('plive-1','Живое место');
            INSERT INTO locations (id,name,delete_batch_id,deleted_at) VALUES ('pold-1','Удалённое','pbatch-2',100);
            """
        )
        with self.assertRaises(SyncError):
            purge_trash(self.db, [TrashRow(table="locations", id="plive-1")])
        self.assertEqual(purge_trash(self.db, purge_all=True)["removed"], 1)
        self.assertIsNone(self.db.execute("SELECT id FROM locations WHERE id='pold-1'").fetchone())
        self.assertIsNotNone(self.db.execute("SELECT id FROM locations WHERE id='plive-1'").fetchone())


if __name__ == "__main__":
    unittest.main()
