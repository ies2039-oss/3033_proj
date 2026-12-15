"""Small synthetic records for the private workspace importer."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from demo import review
from ragflow_client import Ragflow, ValidationError


class ReviewTests(unittest.TestCase):
    def test_sidebar_upload_and_relaunch(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            home = Path(tmp) / "home"
            project = Path(tmp) / "scratch clone"
            home.mkdir()
            project.mkdir()
            link = review.sidebar_shortcut(home, project)
            self.assertEqual(link, home / "3033-demo")
            (link / "sample.csv").write_text("x\n1\n")
            self.assertEqual((project / "sample.csv").read_text(), "x\n1\n")
            self.assertEqual(review.sidebar_shortcut(home, project), link)
            self.assertEqual(list(home.iterdir()), [link])

    def test_sidebar_preserves_existing_paths(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            home = Path(tmp)
            (home / "3033-demo").mkdir()
            (home / "3033-demo-2").symlink_to(home / "expired")
            project = home / "project"
            project.mkdir()
            for _ in range(2):
                self.assertEqual(review.sidebar_shortcut(home, project), home / "3033-demo-3")
            self.assertFalse((home / "3033-demo").is_symlink())
            self.assertTrue((home / "3033-demo-2").is_symlink())

    def test_sidebar_unavailable_does_not_block_startup(self):
        with patch.object(Path, "symlink_to", side_effect=PermissionError), redirect_stderr(io.StringIO()) as err:
            self.assertIsNone(review.sidebar_shortcut(Path("/home"), Path("/scratch")))
        self.assertIn("Copy CSVs into /scratch", err.getvalue())

    def test_pdf_upload_is_binary(self):
        client = Ragflow("http://localhost", "")
        data = b"%PDF-1.4\x00\xff\n%%EOF"
        with patch.object(client, "api", return_value=[{"id": "new"}]) as api:
            self.assertEqual(client.upload("kb", "paper.pdf", data), "new")
            self.assertIn(b"application/pdf\r\n\r\n" + data, api.call_args.kwargs["body"])

    def test_preserve_csv_on_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "analysis-inputs").mkdir()
            (folder / "0.csv").write_text("edited")
            raw = io.BytesIO()
            with ZipFile(raw, "w") as z:
                for i in range(7):
                    z.writestr(f"{i}.csv", "initial")
            with patch.object(review, "unlock", return_value=ZipFile(raw)):
                review.stage(folder, folder)
            self.assertEqual((folder / "0.csv").read_text(), "edited")
            self.assertEqual((folder / "analysis-inputs/0.csv").read_text(), "initial")

    def test_incomplete_catalog(self):
        with patch.object(review, "rows", return_value=[]), self.assertRaises(ValidationError):
            review.restore_pdfs(Mock(), Mock(), {}, Mock())

    def test_import_uses_hex_for_untrusted_text_and_commits_last(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            (state / "review.json").write_text(json.dumps({"agents": {"test": "a"*32}}))
            text = "I'm testing 'quotes' and π"
            data = [["test", "b"*32, "41", "10", "11", "0", "user", text.encode().hex(), "10.1"]]
            stream = io.StringIO()
            with patch.object(review, "rows", return_value=data), patch.object(review, "unlock"), \
                    patch.object(review, "CHATS", {"test": 1}), redirect_stdout(stream):
                review.history_sql(state)
            sql = stream.getvalue()
            self.assertIn(text.encode().hex(), sql)
            self.assertNotIn(text, sql)
            self.assertTrue(sql.endswith("COMMIT;\n"))
