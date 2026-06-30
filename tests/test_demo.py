from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from dblog_poc import algorithm, db


class DemoTest(unittest.TestCase):
    def test_demo_syncs_sink_to_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source_path = Path(tmp) / "source.db"
            sink_path = Path(tmp) / "sink.db"

            db.reset_demo(source_path, sink_path)

            with db.connect(source_path) as source, db.connect(sink_path) as sink:
                result = algorithm.run_demo(source, sink, chunk_size=2)
                self.assertEqual(db.read_accounts(source), db.read_accounts(sink))
                self.assertEqual(result.applied_cdc_events, 3)
                self.assertGreaterEqual(result.chunks, 1)
                self.assertGreaterEqual(result.upserted_snapshot_rows, 1)
                self.assertTrue({"create", "update", "delete"}.issubset(db.change_kinds(source)))


if __name__ == "__main__":
    unittest.main()
