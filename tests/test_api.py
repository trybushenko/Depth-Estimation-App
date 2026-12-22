import base64
import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from PIL import Image

from src.backend import main
from src.backend.models import depth_model


def upload(size=(8, 6)):
    stream = BytesIO()
    Image.new("RGB", size, "red").save(stream, "PNG")
    return "test.png", stream.getvalue(), "image/png"


class API(unittest.TestCase):
    def setUp(self):
        self.depth = Mock(return_value=Image.new("RGB", (8, 6), "blue"))
        self.loader = self.enterContext(patch.object(main, "load_depth", return_value=self.depth))
        self.generator = self.enterContext(patch.object(main, "load_spatialbot"))
        self.enterContext(patch.dict(os.environ, {"SPATIALBOT_DIR": ""}))
        self.client = self.enterContext(TestClient(main.app))
        self.files = {"file": upload()}
        self.pair = [("images", upload())] * 2
        self.prompt = {"prompt": "Closest?"}

    def test_depth_only(self):
        self.assertEqual(self.client.get("/readyz").status_code, 200)
        for _ in range(2):
            result = self.client.post("/predict", files=self.files)
            with Image.open(BytesIO(base64.b64decode(result.json()["depth_map"]))) as output:
                self.assertEqual((output.format, output.size, output.getpixel((0, 0))), ("PNG", (8, 6), (0, 0, 255)))
        self.loader.assert_called_once()
        self.generator.assert_not_called()

    def test_invalid_images(self):
        for file, status in [
            (("x", b"bad", "text/plain"), 415),
            (("x", b"bad", "image/png"), 400),
            (("x", upload()[1], "image/jpeg"), 400),
            (upload((32, 1)), 413),
            (("x", b"x" * (main.MAX_BYTES + 1), "image/png"), 413),
        ]:
            with self.subTest(status=status):
                self.assertEqual(self.client.post("/predict", files={"file": file}).status_code, status)
        self.assertEqual(self.client.post("/predict").status_code, 422)
        self.depth.assert_not_called()

    def test_disabled(self):
        for path, files in [("/depthgpt", self.files), ("/analyze", self.pair)]:
            self.assertEqual(self.client.post(path, files=files, data=self.prompt).status_code, 503)
        self.generator.assert_not_called()
        self.depth.assert_not_called()

    def test_optional_routes(self):
        main.app.state.spatialbot = "/model"
        self.generator.return_value.return_value = "chair"
        result = self.client.post("/depthgpt", files=self.files, data=self.prompt).json()
        self.assertEqual(result["lvlm_response"], "chair")
        self.assertEqual(set(result), {"lvlm_response", "rgb_image", "depth_map"})
        result = self.client.post("/analyze", files=self.pair, data=self.prompt)
        self.assertEqual(result.json(), {"response": "chair"})
        self.generator.assert_called_once_with(Path("/model"))
        self.depth.assert_called_once()

    def test_bad_pair_and_prompt(self):
        self.assertEqual(self.client.post("/analyze", files=self.pair[:1], data=self.prompt).status_code, 400)
        self.assertEqual(self.client.post("/depthgpt", files=self.files, data={"prompt": " "}).status_code, 400)

    def test_generation_failure(self):
        main.app.state.spatialbot = "/model"
        self.generator.return_value.return_value = {"error": "secret"}
        response = self.client.post("/analyze", files=self.pair, data=self.prompt)
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("secret", response.text)

    def test_busy_and_failed_depth(self):
        with main.app.state.lock:
            self.assertEqual(self.client.post("/predict", files=self.files).status_code, 503)
        self.depth.side_effect = ValueError("private")
        with self.assertLogs(main.logger, level="ERROR"):
            result = self.client.post("/predict", files=self.files)
        self.assertEqual(result.status_code, 500)
        self.assertNotIn("private", result.text)

    def test_not_ready(self):
        main.app.state.predict = None
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        self.assertEqual(self.client.get("/readyz").status_code, 503)
        self.assertEqual(self.client.post("/predict", files=self.files).status_code, 503)


class Checkpoint(unittest.TestCase):
    def test_invalid_checkpoint_never_installed(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(depth_model, "urlopen", return_value=BytesIO(b"incomplete")):
                with self.assertRaises(ValueError):
                    depth_model.prepare_weights(Path(directory), True)
            self.assertEqual(list(Path(directory).iterdir()), [])
