import base64
import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
import zipfile

from tools.verify_candidate import REQUIRED_RUNTIME, REQUIRED_SOURCE, verify, archive_files

VERSION = "0.1.0a2.dev3"
ROOT = f"alumicitadel-{VERSION}"
INFO = ROOT + ".dist-info/"
META = (f"Metadata-Version: 2.4\nName: alumicitadel\nVersion: {VERSION}\n"
        "Requires-Python: >=3.11\nLicense-Expression: MIT\n\n").encode()


class CandidateVerificationTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.dist = self.root / "dist"
        self.dist.mkdir()
        self.wheel = self.dist / (ROOT+"-py3-none-any.whl")
        self.tar = self.dist / (ROOT+".tar.gz")
        self.runtime = {name: b"synthetic fixture" for name in REQUIRED_RUNTIME}
        self.source = {**{name: b"synthetic fixture" for name in REQUIRED_SOURCE},
                       **self.runtime, "PKG-INFO": META,
                       "pyproject.toml": f'[project]\nname="alumicitadel"\nversion="{VERSION}"\ndependencies=[]\n'.encode()}
        self.wheel_files = {**self.runtime, INFO+"METADATA": META}
        self.build()

    def build(self, *, invalid_record=False):
        record = []
        for name, body in self.wheel_files.items():
            digest=base64.urlsafe_b64encode(hashlib.sha256(body).digest()).decode().rstrip("=")
            record.append(f"{name},sha256={digest},{len(body)}")
        if invalid_record:
            record.pop()
        record.append(INFO+"RECORD,,")
        with zipfile.ZipFile(self.wheel,"w") as z:
            for name, body in self.wheel_files.items():
                z.writestr(name,body)
            z.writestr(INFO+"RECORD","\n".join(record)+"\n")
        with tarfile.open(self.tar,"w:gz") as archive:
            for name,body in self.source.items():
                item=tarfile.TarInfo(ROOT+"/"+name)
                item.size=len(body)
                archive.addfile(item,io.BytesIO(body))
        self.manifest()

    def manifest(self):
        (self.root/"SHA256SUMS.txt").write_text("".join(
            f"{hashlib.sha256(x.read_bytes()).hexdigest()}  dist/{x.name}\n" for x in (self.wheel,self.tar)
        ),encoding="ascii")

    def test_valid_candidate(self):
        report=verify(self.root,VERSION)
        self.assertTrue(report["runtime_content_matches"])
        self.assertTrue(report["wheel_record_valid"])
        self.assertFalse(report["published"])

    def test_checksum_tamper_and_extra_file(self):
        self.wheel.write_bytes(b"tampered")
        with self.assertRaisesRegex(ValueError,"checksum mismatch"):
            verify(self.root,VERSION)
        self.build()
        (self.dist/"extra.txt").write_text("extra")
        with self.assertRaisesRegex(ValueError,"exactly one"):
            verify(self.root,VERSION)

    def test_source_wheel_mismatch_even_with_matching_hashes(self):
        self.source["alumicitadel/cli.py"]=b"changed source"
        self.build()
        with self.assertRaisesRegex(ValueError,"runtime files differ"):
            verify(self.root,VERSION)

    def test_record_omission(self):
        self.build(invalid_record=True)
        with self.assertRaisesRegex(ValueError,"RECORD omits"):
            verify(self.root,VERSION)

    def test_path_traversal_and_symlink_rejected(self):
        with zipfile.ZipFile(self.wheel,"w") as z:
            z.writestr("../outside.py",b"no")
        with self.assertRaisesRegex(ValueError,"Unsafe archive"):
            archive_files(self.wheel)
        with tarfile.open(self.tar,"w:gz") as a:
            item=tarfile.TarInfo(ROOT+"/bad")
            item.type=tarfile.SYMTYPE
            item.linkname="/outside"
            a.addfile(item)
        with self.assertRaisesRegex(ValueError,"Unsupported source"):
            archive_files(self.tar)

    def test_dependency_and_wrong_version_rejected(self):
        self.wheel_files[INFO+"METADATA"]=META.replace(b"\n\n",b"\nRequires-Dist: unexpected\n\n")
        self.build()
        with self.assertRaisesRegex(ValueError,"runtime dependency"):
            verify(self.root,VERSION)
        with self.assertRaisesRegex(ValueError,"exactly one"):
            verify(self.root,"0.1.0b1")
