"""Unit tests for scripts/resolve-versions.py. Run: python3 -m unittest discover -s test"""
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = importlib.util.spec_from_file_location(
    "resolve_versions", os.path.join(HERE, "..", "scripts", "resolve-versions.py"))
resolver = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(resolver)


def release(version, date):
    downloads = [
        {"edition": "targeted", "target": "ubuntu2404", "arch": arch, "archive": {"sha256": arch}}
        for arch in ("x86_64", "aarch64")
    ]
    return {"version": version, "date": date, "production_release": True,
            "release_candidate": False, "downloads": downloads}


FEED = {"versions": [
    release("7.0.1", "09/01/2023"),
    release("8.0.0", "10/01/2024"),
    release("8.0.9", "05/01/2025"),
    release("9.0.0", "09/01/2026"),
]}


def tags(*args, env=None, today="2026-12-01"):
    """Run the resolver and return {version: tags}."""
    with tempfile.NamedTemporaryFile("w", suffix=".json") as feed:
        json.dump(FEED, feed)
        feed.flush()
        argv = ["resolve-versions.py", "--full-json", feed.name, "--images-only", "--today", today, *args]
        out = io.StringIO()
        with mock.patch.object(resolver, "resolve_mongosh", return_value=("2.0.0", "a", "b")), \
                mock.patch.object(sys, "argv", argv), \
                mock.patch.dict(os.environ, env or {}), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            resolver.main()
    return {i["version"]: i["tags"] for i in json.loads(out.getvalue())}


class TagsTest(unittest.TestCase):
    def test_newest_tracked_major_is_latest(self):
        self.assertEqual(tags(), {
            "9.0.0": ["9.0.0", "9.0", "9", "latest"],
            "8.0.9": ["8.0.9", "8.0", "8"],
        })

    def test_building_only_an_older_major_leaves_latest_alone(self):
        self.assertEqual(tags("--majors", "8.0"), {"8.0.9": ["8.0.9", "8.0", "8"]})

    def test_a_major_that_is_too_new_is_not_latest(self):
        self.assertEqual(tags("--majors", "9.0 8.0", today="2026-09-05"), {
            "9.0.0": ["9.0.0", "9.0", "9"],
            "8.0.9": ["8.0.9", "8.0", "8", "latest"],
        })

    def test_pinned_tracked_majors_decide_latest(self):
        self.assertEqual(tags(env={"TRACKED_MAJORS": "8.0 7.0"}), {
            "8.0.9": ["8.0.9", "8.0", "8", "latest"],
            "7.0.1": ["7.0.1", "7.0", "7"],
        })


if __name__ == "__main__":
    unittest.main()
