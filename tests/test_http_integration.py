import os
import tempfile
import unittest

os.environ["STUFFMAP_SYNC_TOKEN"] = "http-test-token-123456"
os.environ["STUFFMAP_SYNC_DATA_DIR"] = tempfile.mkdtemp()

from fastapi.testclient import TestClient

from app.database import init_database
from app.main import app


class HttpSyncIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_database()

    def setUp(self):
        from app.database import connect
        db = connect()
        db.executescript(
            "DELETE FROM sync_changes; DELETE FROM sync_client_operations; "
            "DELETE FROM sync_client_cursors; DELETE FROM locations;"
        )
        db.close()
        self.client = TestClient(app, base_url="http://localhost")
        self.headers = {"Authorization": "Bearer http-test-token-123456"}

    def test_http_push_retry_pull_and_cursor(self):
        payload = {
            "device_id": "http-phone",
            "changes": [{
                "operation_id": "http-op-1",
                "table": "locations",
                "op": "upsert",
                "data": {"id": "http-location", "name": "Дом"},
            }],
        }
        first = self.client.post("/api/sync/push", json=payload, headers=self.headers)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()["applied"], 1)
        retry = self.client.post("/api/sync/push", json=payload, headers=self.headers)
        self.assertEqual(retry.status_code, 200, retry.text)
        self.assertEqual(retry.json()["applied"], 0)
        self.assertEqual(retry.json()["skipped"], 1)

        pulled = self.client.get(
            "/api/sync/pull?since=0&limit=10",
            headers={**self.headers, "X-StuffMap-Device": "http-phone"},
        )
        self.assertEqual(pulled.status_code, 200, pulled.text)
        revision = pulled.json()["rev"]
        self.assertEqual(len(pulled.json()["changes"]), 1)

        cursor = self.client.post(
            "/api/sync/cursor",
            json={"device_id": "http-phone", "revision": revision},
            headers=self.headers,
        )
        self.assertEqual(cursor.status_code, 200, cursor.text)
        self.assertEqual(cursor.json()["acknowledged_rev"], revision)

    def test_http_requires_token(self):
        response = self.client.get("/api/snapshot")
        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
