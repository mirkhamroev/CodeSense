"""Run inside the manager container to verify its normal runner configuration."""

from fastapi.testclient import TestClient
from codesense.sandbox_manager.app import app

checks = """
import os
from pathlib import Path
import unittest

class Checks(unittest.TestCase):
    def test_limits(self):
        self.assertNotEqual(os.getuid(),0)
        self.assertEqual(Path('/sys/fs/cgroup/memory.max').read_text().strip(),str(192*1024*1024))
        self.assertEqual(Path('/sys/fs/cgroup/pids.max').read_text().strip(),'16')
        quota,period=map(int,Path('/sys/fs/cgroup/cpu.max').read_text().split())
        self.assertEqual(quota*2,period)
        routes=Path("/proc/net/route").read_text().splitlines()[1:]
        self.assertTrue(all(route.split()[0]=="lo" for route in routes),routes)
        mounts=Path("/proc/mounts").read_text().splitlines()
        root=next(m.split()[3].split(",") for m in mounts if m.split()[1]=="/")
        self.assertIn("ro",root)
"""
client = TestClient(app)
result = (
    client.post("/check", json={"test_limits.py": checks}).raise_for_status().json()
)
assert result["tests"]["status"] == "passed", result
slow = "import time,unittest\nclass Slow(unittest.TestCase):\n    def test_delay(self): time.sleep(30)\n"
result = client.post("/check", json={"test_slow.py": slow}).raise_for_status().json()
assert result["tests"]["status"] == "timeout", result
print("PASS: actual runner UID, memory, CPU, PID and network limits; test wall timeout")
