import io
import os
import unittest
from unittest.mock import patch
from zipfile import ZipFile
os.environ.setdefault("DATABASE_URL","postgresql+psycopg://localhost/test")
from codesense.indexing.snapshots import store_shards

class LargeImport(unittest.TestCase):
    def test_archive_above_old_limit(self):
        archive=io.BytesIO()
        with ZipFile(archive,"w") as z:
            for i in range(60):
                z.writestr(f"root/file{i}.txt","x"*190000)
            z.writestr("root/node_modules/pkg/index.js","vendor")
        with ZipFile(archive) as z,patch("codesense.indexing.snapshots.put"):
            result=store_shards(z,"fixture")
        self.assertEqual(result["files"],60)
        self.assertEqual(result["skipped_files"],1)
        self.assertGreater(len(result["source_parts"]),1)
