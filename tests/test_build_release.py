import tempfile
import unittest
import zipfile
from pathlib import Path

import tools.build_release as build_release


class BuildReleaseTests(unittest.TestCase):
    def test_verify_archive_accepts_required_customer_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive_path = Path(tmp) / "bundle.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                for name in sorted(build_release.REQUIRED_ARCHIVE_FILES):
                    archive.writestr(name, "ok")
                for index in range(20):
                    archive.writestr(f"spool-for-plex/src/file{index}.py", "ok")
            self.assertEqual(build_release.verify_archive(archive_path), [])

    def test_verify_archive_rejects_env_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive_path = Path(tmp) / "bundle.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("spool-for-plex/.env", "secret")
            errors = build_release.verify_archive(archive_path)
            self.assertTrue(any("forbidden" in error for error in errors))

    def test_sha256_file_matches_known_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "artifact.txt"
            path.write_bytes(b"abc")
            self.assertEqual(
                build_release.sha256_file(path),
                "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            )


if __name__ == "__main__":
    unittest.main()
