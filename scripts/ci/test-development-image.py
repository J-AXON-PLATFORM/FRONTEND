#!/usr/bin/env python3
"""Closed regression tests for the Development image publisher."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "development_image.py"
SPEC = importlib.util.spec_from_file_location("development_image", SCRIPT)
assert SPEC and SPEC.loader
development_image = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(development_image)

SHA = "a" * 40
CREATED = "2026-11-29T12:34:56Z"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_valid_release(directory: Path) -> None:
    archive = directory / development_image.ARCHIVE_NAME
    archive.write_bytes(b"verified-image")
    sbom = directory / development_image.SBOM_NAME
    sbom.write_text(
        json.dumps(
            {
                "bomFormat": "CycloneDX",
                "specVersion": "1.6",
                "serialNumber": "urn:uuid:00000000-0000-4000-8000-000000000000",
                "version": 1,
                "metadata": {},
                "components": [{"type": "library", "name": "example", "version": "1"}],
            }
        ),
        encoding="utf-8",
    )
    manifest = {
        "schemaVersion": 1,
        "component": "frontend",
        "platform": "linux/amd64",
        "commitSha": SHA,
        "created": CREATED,
        "image": development_image.IMAGE_NAME,
        "tag": f"dev-{SHA}",
        "localImage": "jaxon-frontend:ci",
        "localImageId": f"sha256:{'b' * 64}",
        "archive": {"name": archive.name, "sha256": digest(archive)},
        "sbom": {"name": sbom.name, "sha256": digest(sbom), "format": "CycloneDX"},
    }
    manifest_path = directory / development_image.MANIFEST_NAME
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    (directory / development_image.CHECKSUMS_NAME).write_text(
        "".join(
            f"{digest(directory / name)}  {name}\n"
            for name in (
                development_image.ARCHIVE_NAME,
                development_image.SBOM_NAME,
                development_image.MANIFEST_NAME,
            )
        ),
        encoding="ascii",
    )


class DevelopmentImageTest(unittest.TestCase):
    def test_valid_release_is_accepted(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            write_valid_release(directory)
            manifest = development_image.verify_directory(directory, SHA, load_archive=False)
            self.assertEqual(manifest["commitSha"], SHA)

    def test_tampered_archive_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            write_valid_release(directory)
            (directory / development_image.ARCHIVE_NAME).write_bytes(b"tampered")
            with self.assertRaises(development_image.ImageError):
                development_image.verify_directory(directory, SHA, load_archive=False)

    def test_additional_file_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            write_valid_release(directory)
            (directory / "unexpected").write_text("x", encoding="utf-8")
            with self.assertRaises(development_image.ImageError):
                development_image.verify_directory(directory, SHA, load_archive=False)

    def test_wrong_commit_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            write_valid_release(directory)
            with self.assertRaises(development_image.ImageError):
                development_image.verify_directory(directory, "c" * 40, load_archive=False)

    def test_invalid_sbom_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "sbom.json"
            path.write_text('{"bomFormat":"CycloneDX"}', encoding="utf-8")
            with self.assertRaises(development_image.ImageError):
                development_image.validate_sbom(path)

    def test_sbom_with_unrelated_fields_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "sbom.json"
            path.write_text(
                '{"bomFormat":"CycloneDX","unexpected":"value"}',
                encoding="utf-8",
            )
            with self.assertRaises(development_image.ImageError):
                development_image.validate_sbom(path)

    def test_ambiguous_remote_failure_is_not_absence(self) -> None:
        result = development_image.subprocess.CompletedProcess(
            ["docker"], 1, stdout="", stderr="unauthorized: access denied"
        )
        self.assertFalse(development_image.remote_is_missing(result))

    def test_missing_remote_is_recognized_narrowly(self) -> None:
        result = development_image.subprocess.CompletedProcess(
            ["docker"], 1, stdout="", stderr="manifest unknown"
        )
        self.assertTrue(development_image.remote_is_missing(result))

    def test_release_identity_is_closed(self) -> None:
        with self.assertRaises(development_image.ImageError):
            development_image.validate_sha("A" * 40)
        with self.assertRaises(development_image.ImageError):
            development_image.validate_created("2026-11-29T12:34:56+00:00")


if __name__ == "__main__":
    unittest.main()
