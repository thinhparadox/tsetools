"""HTTP-level regression tests for the Flask application."""

import io
import os
import tempfile
import time
import unittest
import uuid

from server import APP_DIR, DEFAULT_UPLOAD_FOLDER, UPLOAD_CHUNK_SIZE, app
from tests.feature_catalog import FEATURES, GLOBAL_ACTIONS, section_markup


class UploadRegressionTests(unittest.TestCase):
    def setUp(self):
        self.upload_dir = tempfile.TemporaryDirectory()
        app.config.update(TESTING=True, UPLOAD_FOLDER=self.upload_dir.name)
        self.client = app.test_client()

    def tearDown(self):
        self.upload_dir.cleanup()

    def post_chunk(self, content, filename="sample.txt", chunk_index=0,
                   total_chunks=1, total_size=None, upload_id=None):
        if total_size is None:
            total_size = len(content)
        return self.client.post(
            "/uploads",
            data={
                "file": (io.BytesIO(content), filename),
                "filename": filename,
                "chunkIndex": str(chunk_index),
                "totalChunks": str(total_chunks),
                "totalSize": str(total_size),
                "uploadId": upload_id or str(uuid.uuid4()),
            },
            content_type="multipart/form-data",
        )

    def test_homepage_is_served(self):
        response = self.client.get("/")

        self.assertEqual(200, response.status_code)
        self.assertIn(b"<!DOCTYPE html", response.data)
        self.assertIn("TSE Tools - Inspired by AI", response.get_data(as_text=True))
        self.assertNotIn("Version 1.8a", response.get_data(as_text=True))

    def test_all_tool_sections_and_actions_are_present_in_served_page(self):
        response = self.client.get("/")
        page = response.get_data(as_text=True)
        javascript = self.client.get("/static/main.js").get_data(as_text=True)

        self.assertEqual(200, response.status_code)
        for feature, actions in FEATURES.items():
            with self.subTest(feature=feature):
                section = section_markup(page, feature)
                self.assertIsNotNone(section)
                for action in actions:
                    with self.subTest(action=action):
                        self.assertIn(action + "(", section or "")
        for action in GLOBAL_ACTIONS:
            with self.subTest(global_action=action):
                self.assertTrue(action + "(" in page or action + "(" in javascript)

    def test_frontend_script_is_served(self):
        response = self.client.get("/static/main.js")

        self.assertEqual(200, response.status_code)
        self.assertIn("function beautifyJSON", response.get_data(as_text=True))
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("function validateRFC", page)

    def test_single_chunk_upload_can_be_downloaded(self):
        content = b"regression upload contents\n"
        response = self.post_chunk(content)

        self.assertEqual(200, response.status_code)
        self.assertEqual({"success": True, "filename": "sample.txt"}, response.get_json())
        downloaded = self.client.get("/uploads/sample.txt")
        self.assertEqual(200, downloaded.status_code)
        self.assertEqual(content, downloaded.data)

    def test_chunked_upload_assembles_in_order(self):
        content = b"a" * UPLOAD_CHUNK_SIZE + b"final chunk"
        upload_id = str(uuid.uuid4())
        first = self.post_chunk(
            content[:UPLOAD_CHUNK_SIZE], chunk_index=0, total_chunks=2,
            total_size=len(content), upload_id=upload_id,
        )
        second = self.post_chunk(
            content[UPLOAD_CHUNK_SIZE:], chunk_index=1, total_chunks=2,
            total_size=len(content), upload_id=upload_id,
        )

        self.assertEqual(200, first.status_code)
        self.assertEqual({"success": True, "chunk": 0}, first.get_json())
        self.assertEqual(200, second.status_code)
        self.assertEqual(content, self.client.get("/uploads/sample.txt").data)
        self.assertFalse(os.path.exists(os.path.join(self.upload_dir.name, upload_id + ".part")))

    def test_existing_filename_gets_unique_destination(self):
        existing = os.path.join(self.upload_dir.name, "sample.txt")
        with open(existing, "wb") as output:
            output.write(b"previous upload")
        response = self.post_chunk(b"new upload")

        self.assertEqual(200, response.status_code)
        uploaded_name = response.get_json()["filename"]
        self.assertNotEqual("sample.txt", uploaded_name)
        with open(os.path.join(self.upload_dir.name, uploaded_name), "rb") as uploaded:
            self.assertEqual(b"new upload", uploaded.read())

    def test_rejects_unsupported_extension(self):
        response = self.post_chunk(b"bad", filename="payload.exe")

        self.assertEqual(400, response.status_code)
        self.assertEqual({"error": "Invalid file type"}, response.get_json())

    def test_rejects_missing_upload_metadata(self):
        response = self.client.post(
            "/uploads", data={"file": (io.BytesIO(b"data"), "sample.txt")},
            content_type="multipart/form-data",
        )

        self.assertEqual(400, response.status_code)
        self.assertEqual({"error": "Missing file or chunk metadata"}, response.get_json())

    def test_rejects_out_of_order_chunk(self):
        content = b"a" * (UPLOAD_CHUNK_SIZE + 1)
        response = self.post_chunk(
            content[UPLOAD_CHUNK_SIZE:], chunk_index=1, total_chunks=2,
            total_size=len(content), upload_id=str(uuid.uuid4()),
        )

        self.assertEqual(409, response.status_code)
        self.assertEqual({"error": "Chunks must be uploaded once, in order"}, response.get_json())

    def test_feature_job_processes_uploaded_json_without_returning_the_whole_file(self):
        content = b'[{"id":1,"name":"Ada"},{"id":2,"name":"Lin"}]'
        uploaded = self.post_chunk(content, filename="rows.json")
        name = uploaded.get_json()["filename"]
        preview = self.client.get("/uploads/" + name + "/preview")

        self.assertEqual(200, preview.status_code)
        self.assertIn("Ada", preview.get_json()["text"])
        job = self.client.post("/api/tools/jobs", json={
            "filename": name, "operation": "json_to_csv", "params": {},
        })
        self.assertEqual(202, job.status_code)
        job_id = job.get_json()["id"]
        status = {}
        for _ in range(50):
            status = self.client.get("/api/tools/jobs/" + job_id).get_json()
            if status["status"] in ("completed", "failed"):
                break
            time.sleep(0.05)

        self.assertEqual("completed", status["status"])
        self.assertEqual(2, status["rows"])
        preview_result = self.client.get("/api/tools/jobs/" + job_id + "/preview")
        self.assertEqual(200, preview_result.status_code)
        self.assertFalse(preview_result.get_json()["truncated"])
        self.assertIn("Ada", preview_result.get_json()["text"])
        download = self.client.get("/api/tools/jobs/" + job_id + "/download")
        self.assertEqual(200, download.status_code)
        self.assertIn(b"Ada", download.data)

    def test_result_preview_hides_more_than_1000_lines(self):
        rows = ",".join('{"id":%d,"name":"Ada"}' % index for index in range(1001))
        uploaded = self.post_chunk(("[" + rows + "]").encode("utf-8"), filename="many.json")
        self.assertEqual(200, uploaded.status_code)
        job = self.client.post("/api/tools/jobs", json={
            "filename": uploaded.get_json()["filename"],
            "operation": "json_to_csv",
            "params": {},
        })
        self.assertEqual(202, job.status_code)
        job_id = job.get_json()["id"]
        status = {}
        for _ in range(50):
            status = self.client.get("/api/tools/jobs/" + job_id).get_json()
            if status["status"] in ("completed", "failed"):
                break
            time.sleep(0.05)

        self.assertEqual("completed", status["status"])
        preview_result = self.client.get("/api/tools/jobs/" + job_id + "/preview")
        self.assertEqual(200, preview_result.status_code)
        self.assertTrue(preview_result.get_json()["truncated"])
        self.assertNotIn("text", preview_result.get_json())
        download = self.client.get("/api/tools/jobs/" + job_id + "/download")
        self.assertEqual(200, download.status_code)
        self.assertGreater(download.data.count(b"\n"), 1000)

    def wait_for_job(self, job_id):
        status = {}
        for _ in range(50):
            status = self.client.get("/api/tools/jobs/" + job_id).get_json()
            if status["status"] in ("completed", "failed"):
                return status
            time.sleep(0.05)
        return status

    def test_sample_files_convert_nested_fields_with_custom_delimiters(self):
        root = os.path.join(os.path.dirname(__file__), "..", "..", "testdata")
        json_bytes = open(os.path.join(root, "json2csv.json"), "rb").read()
        xml_bytes = open(os.path.join(root, "xml2csv.xml"), "rb").read()
        json_name = self.post_chunk(json_bytes, filename="json2csv.json").get_json()["filename"]
        xml_name = self.post_chunk(xml_bytes, filename="xml2csv.xml").get_json()["filename"]

        json_job = self.client.post("/api/tools/jobs", json={
            "filename": json_name, "operation": "json_to_csv", "params": {"delimiter": ";"},
        })
        json_status = self.wait_for_job(json_job.get_json()["id"])
        self.assertEqual("completed", json_status["status"])
        json_csv = self.client.get("/api/tools/jobs/" + json_job.get_json()["id"] + "/download").data.decode("utf-8")
        json_header = json_csv.split("\n", 1)[0].split(";")
        self.assertIn("title", json_header)
        self.assertIn("user.type", json_header)
        self.assertIn("location.country", json_header)
        self.assertIn("custom_fields.key", json_header)
        self.assertIn("Recruiter | HiringManager", json_csv)
        self.assertIn("App Template", json_csv)

        xml_job = self.client.post("/api/tools/jobs", json={
            "filename": xml_name,
            "operation": "xml_to_csv",
            "params": {"record_tag": "JobRequisition", "delimiter": "|"},
        })
        xml_status = self.wait_for_job(xml_job.get_json()["id"])
        self.assertEqual("completed", xml_status["status"])
        xml_csv = self.client.get("/api/tools/jobs/" + xml_job.get_json()["id"] + "/download").data.decode("utf-8")
        xml_header = xml_csv.split("\n", 1)[0].split("|")
        self.assertIn("DefaultData.RequisitionID", xml_header)
        self.assertIn("LocationData.Country", xml_header)
        self.assertIn("InterviewUsers.RecruiterName", xml_header)
        self.assertIn("MY_TEST_REQ_1", xml_csv)
        self.assertIn("Denmark", xml_csv)
        self.assertIn("Recruiter Usera", xml_csv)

    def test_default_upload_directory_is_next_to_the_application(self):
        self.assertTrue(os.path.isabs(DEFAULT_UPLOAD_FOLDER))
        self.assertEqual(os.path.join(APP_DIR, 'uploads'), DEFAULT_UPLOAD_FOLDER)

    def test_upload_creates_a_missing_folder(self):
        missing = os.path.join(self.upload_dir.name, 'nested')
        app.config['UPLOAD_FOLDER'] = missing

        response = self.post_chunk(b'abc')

        self.assertEqual(200, response.status_code)
        with open(os.path.join(missing, 'sample.txt'), 'rb') as uploaded:
            self.assertEqual(b'abc', uploaded.read())

    def test_rejects_incorrect_declared_size(self):
        response = self.post_chunk(b"short", total_chunks=2, total_size=12)

        self.assertEqual(400, response.status_code)
        self.assertEqual({"error": "Invalid upload size or chunk count"}, response.get_json())


if __name__ == "__main__":
    unittest.main()
