import io
import tarfile
import zipfile
from unittest import mock

from offhand import archive
from offhand.store import UsageError, collect, create_job, read_json
from tests.support import Case


class ArchiveTest(Case):
    def zip(self, name, entries):
        path = self.root / name
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as file:
            for entry, data in entries:
                file.writestr(entry, data)
        return path

    def tar(self, name, entries):
        path = self.root / name
        with tarfile.open(path, "w:gz") as file:
            for info, data in entries:
                info.size = len(data)
                file.addfile(info, io.BytesIO(data))
        return path

    def submit(self, *paths):
        return create_job("x", "batch", *collect([str(path) for path in paths]))

    def names(self, job_dir):
        root = job_dir / "input"
        return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())

    def skipped(self, job_dir):
        return {e["name"]: e["reason"] for e in read_json(job_dir / "job.json")["skipped"]}

    def rejected(self, path, text):
        with self.assertRaisesRegex(UsageError, text):
            self.submit(path)
        home = self.root / "home"
        self.assertEqual(list((home / "jobs").glob("*")) + list((home / "incoming").glob("*")), [])
        self.assertEqual(list(self.root.rglob("escaped*")), [])

    def test_zip_and_tar_are_unpacked(self):
        zipped = self.zip(
            "docs.zip",
            [
                ("a.txt", "a"),
                ("sub/ノート.txt", "b"),
                ("inner.zip", "z"),
                (".git/config", "secret"),
                ("__MACOSX/a.txt", "junk"),
                ("what?.txt", "c"),
                ("CON.txt", "d"),
            ],
        )
        tarred = self.tar("more.tar.gz", [(tarfile.TarInfo("./c.txt"), b"c")])
        job_dir = self.submit(zipped, tarred)
        self.assertEqual(
            self.names(job_dir),
            ["docs/_CON.txt", "docs/a.txt", "docs/sub/ノート.txt", "docs/what_.txt", "more/c.txt"],
        )
        self.assertEqual(self.skipped(job_dir), {"docs/inner.zip": "nested archive", "docs/.git": "ignored folder"})

    def test_archive_found_in_a_folder_is_not_unpacked(self):
        self.file("folder/docs.zip", self.zip("docs.zip", [("a.txt", "a")]).read_bytes())
        job_dir = self.submit(self.root / "source" / "folder")
        self.assertEqual(self.names(job_dir), ["folder/docs.zip"])

    def test_path_traversal_is_rejected(self):
        for name in ("../escaped.txt", "a/../../escaped.txt", "/escaped.txt", "C:/escaped.txt", "..\\escaped.txt"):
            with self.subTest(name=name):
                self.rejected(self.zip("bad.zip", [("ok.txt", "1"), (name, "x")]), "unsafe path")
        self.rejected(self.tar("bad.tgz", [(tarfile.TarInfo("../../escaped.txt"), b"x")]), "unsafe path")

    def test_links_and_special_files_are_rejected(self):
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE):
            info = tarfile.TarInfo("link")
            info.type, info.linkname = kind, "/etc/passwd"
            self.rejected(self.tar("bad.tar.gz", [(info, b"")]), "link or special file")
        info = zipfile.ZipInfo("link")
        info.external_attr = 0o120777 << 16
        self.rejected(self.zip("bad.zip", [(info, "/etc/passwd")]), "link or special file")

    def test_bombs_are_rejected(self):
        self.rejected(self.zip("ratio.zip", [("zeros.txt", b"0" * (20 * 1024 * 1024))]), "compression ratio")
        with mock.patch.object(archive, "MAX_FILES", 3):
            self.rejected(self.zip("many.zip", [(f"{i}.txt", "x") for i in range(4)]), "more than 3 files")
        with mock.patch.object(archive, "MAX_BYTES", 100):
            self.rejected(self.tar("big.tgz", [(tarfile.TarInfo("a"), b"x" * 101)]), "unpacks to more than")

    def test_broken_archive_is_rejected(self):
        self.rejected(self.file("broken.zip", "not a zip"), "cannot be read")
        self.rejected(self.file("broken.tar.gz", "not a tar"), "cannot be read")
