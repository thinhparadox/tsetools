"""Unit tests for the upload helper functions."""

import os
import tempfile
import unittest

from server import ALLOWED_EXTENSIONS, RESULT_DISPLAY_LINE_LIMIT, UPLOAD_CHUNK_SIZE, allowed_file, result_display_text


class AllowedFileTests(unittest.TestCase):
    def test_accepts_each_supported_extension(self):
        for extension in ALLOWED_EXTENSIONS:
            with self.subTest(extension=extension):
                self.assertTrue(allowed_file("document." + extension))

    def test_extension_matching_is_case_insensitive(self):
        self.assertTrue(allowed_file("document.JSON"))
        self.assertTrue(allowed_file("document.CsV"))

    def test_rejects_unsupported_or_missing_extensions(self):
        for filename in ("document.exe", "document", "document.json.exe"):
            with self.subTest(filename=filename):
                self.assertFalse(allowed_file(filename))


class UploadChunkSizeTests(unittest.TestCase):
    def test_chunk_size_is_two_mebibytes(self):
        self.assertEqual(2 * 1024 * 1024, UPLOAD_CHUNK_SIZE)


class ResultDisplayTests(unittest.TestCase):
    def write_result(self, text):
        handle = tempfile.NamedTemporaryFile('w', encoding='utf-8', delete=False)
        self.addCleanup(lambda: os.path.exists(handle.name) and os.remove(handle.name))
        handle.write(text)
        handle.close()
        return handle.name

    def test_returns_text_at_the_line_limit(self):
        path = self.write_result('row\n' * RESULT_DISPLAY_LINE_LIMIT)
        self.assertEqual('row\n' * RESULT_DISPLAY_LINE_LIMIT, result_display_text(path))

    def test_hides_text_past_the_line_limit(self):
        path = self.write_result('row\n' * (RESULT_DISPLAY_LINE_LIMIT + 1))
        self.assertIsNone(result_display_text(path))


if __name__ == "__main__":
    unittest.main()
