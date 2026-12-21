"""Exercise the public CLI with simulated HTTP responses and isolated credentials."""
import base64
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from PIL import Image
from requests import Request
from requests.exceptions import ReadTimeout

SPEC = importlib.util.spec_from_file_location("apinebula_4k", Path(__file__).parents[1] / "plugin/skills/apinebula-imagegen/scripts/apinebula_image.py")
m = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m)


def picture(size=(18, 12), fmt="PNG"):
    buf = io.BytesIO()
    Image.new("RGB", size, "green").save(buf, fmt)
    return buf.getvalue()


class Image4KTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="4K 图片 ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.prompt = self.root / "prompt.txt"
        self.prompt.write_text("雨夜", encoding="utf-8")
        self.client = MagicMock()
        self.client.get.return_value.status_code = 200
        self.client.get.return_value.json.return_value = {"data": [
            {"id": "gpt-image-2.6-flare"}, {"id": "gpt-image-2.7-flare"}, {"id": "gpt-image-3"}]}
        self.response = self.client.post.return_value
        self.response.status_code = 200
        self.response.json.return_value = {"data": [{"b64_json": base64.b64encode(picture()).decode()}]}
        self.stdout = io.StringIO()
        self.env = {"APINEBULA_API_KEY": "ordinary-key", "APINEBULA_IMAGE2_4K_API_KEY": "special-key"}
        groups = {k: dict(v, file=self.root / k) for k, v in m.GROUPS.items()}
        cm = MagicMock()
        cm.__enter__.return_value = self.client
        for item in (patch.object(m, "session", return_value=cm), patch.dict(m.os.environ, self.env, clear=True),
                     patch.object(m, "GROUPS", groups), patch("sys.stdout", self.stdout),
                     patch.object(m, "upload_tmpfiles", side_effect=AssertionError("no third-party upload"))):
            item.start()
            self.addCleanup(item.stop)

    def submit(self, name="first", *args, model="image2-4k"):
        self.path = self.root / name / "state.json"
        argv = ["submit", "--prompt-file", str(self.prompt), "--out-dir", str(self.path.parent),
                "--session-file", str(self.root / "session.json")]
        if model:
            argv.extend(["--model", model])
        return m.main_with_args(argv + list(args))

    def state(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    def test_alias_families_and_default_key_precedence(self):
        for name in ("image2-4k", "gpt-image-2.6-flare", "gpt-image-2-4k"):
            self.assertEqual(m.group_for(name), "image2-4k")
        self.assertEqual(m.requested_model(), "gpt-image")
        with patch.dict(m.os.environ, {"APINEBULA_IMAGE2_4K_API_KEY": "special-key"}, clear=True):
            self.assertEqual(m.requested_model(), "image2-4k")
        self.assertEqual(m.resolve_model("image2-4k", ["gpt-image-2-4k"])[0], "gpt-image-2-4k")
        with self.assertRaises(m.UserError):
            m.resolve_model("image2-4k", None)
        with self.assertRaises(m.UserError):
            m.resolve_model("image2-4k", ["gpt-image-2.6"])

    def test_models_and_official_1k_group(self):
        for group, key, expected in (("image2-4k", "special-key", "gpt-image-2.7-flare"),
                                     ("gpt-image-2-1k", "ordinary-key", "gpt-image-3")):
            self.assertEqual(m.main_with_args(["models", "--group", group]), 0)
            call = self.client.get.call_args
            self.assertEqual(call.args[0], "https://apinebula.cc/v1/models")
            self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer " + key)
            self.assertEqual(json.loads(self.stdout.getvalue().splitlines()[-1])["default_model"], expected)

    def test_generation_prefers_inline_and_reports_actual_dimensions(self):
        raw = picture((3840, 2160), "JPEG")
        self.response.json.return_value = {"data": [{"b64_json": base64.b64encode(raw).decode(),
                                                       "url": "https://cdn.example.com/img?sig=secret"}]}
        self.assertEqual(self.submit(), 0)
        self.client.get.assert_called_once()
        self.client.post.assert_called_once()
        call = self.client.post.call_args
        self.assertEqual(call.args[0], "https://img-api.apinebula.cc/v1/images/generations")
        self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer special-key")
        self.assertEqual(call.kwargs["timeout"], (15, 1800))
        self.assertFalse(call.kwargs["allow_redirects"])
        self.assertEqual(call.kwargs["json"], {"model": "gpt-image-2.7-flare", "prompt": "雨夜",
                         "size": "3840x2160", "quality": "high", "response_format": "b64_json"})
        self.assertEqual(self.state()["size"], [3840, 2160])
        self.assertNotIn("warning", self.state())
        self.assertEqual((self.path.parent / "image.jpg").read_bytes(), raw)
        for value in ("special-key", "sig=secret", "b64_json"):
            self.assertNotIn(value, self.stdout.getvalue() + self.path.read_text(encoding="utf-8"))

    def test_edits_preserve_reference_bytes_and_continue_locally(self):
        ref = self.root / "参考.png"
        ref.write_bytes(picture((1024, 1024)))
        self.assertEqual(self.submit("edit", "--image", str(ref), "--image", str(ref)), 0)
        call = self.client.post.call_args
        self.assertEqual(call.args[0], "https://img-api.apinebula.cc/v1/images/edits")
        self.assertEqual(call.kwargs["data"]["input_fidelity"], "high")
        self.assertEqual(call.kwargs["data"]["size"], "3840x2160")
        prepared = Request("POST", call.args[0], data=call.kwargs["data"], files=call.kwargs["files"]).prepare()
        self.assertTrue(prepared.headers["Content-Type"].startswith("multipart/form-data"))
        self.assertEqual(prepared.body.count(b'name="image"'), 2)
        self.assertNotIn(ref.name.encode(), prepared.body)
        self.assertEqual([(field, part[1], part[2]) for field, part in call.kwargs["files"]],
                         [("image", ref.read_bytes(), "image/png")] * 2)
        self.assertEqual(self.submit("again", "--continue", model=None), 0)
        self.assertEqual(self.client.post.call_args.kwargs["files"][0][1][1], picture())
        self.assertEqual(self.client.post.call_count, 2)
        self.assertEqual(self.state()["provider"], "image2-4k")
        self.assertEqual(self.submit("async", "--continue", model="gpt-image"), 1)
        self.client.request.assert_not_called()

    def test_url_only_result_uses_anonymous_download_and_warns_for_mismatch(self):
        self.response.json.return_value = {"data": [{"b64_json": None, "url": "https://cdn.example.com/img?sig=secret"}]}
        image = MagicMock(is_redirect=False)
        image.iter_content.return_value = [picture()]
        self.client.get.side_effect = [self.client.get.return_value, image]
        self.assertEqual(self.submit(), 0)
        self.assertNotIn("headers", self.client.get.call_args.kwargs)
        self.assertEqual(self.state()["size"], [18, 12])
        self.assertIn("3840x2160", self.state()["warning"])
        self.assertEqual(m.main_with_args(["status", "--state", str(self.path)]), 0)
        self.assertEqual(self.client.get.call_count, 2)
        self.assertNotIn("sig=secret", self.stdout.getvalue() + json.dumps(self.state()))

    def test_transport_failure_and_repeat_are_never_reposted(self):
        self.client.post.side_effect = ReadTimeout("sig=secret")
        self.assertEqual(self.submit(), 1)
        self.assertEqual(self.state()["phase"], "submission_outcome_unknown")
        self.assertEqual(self.state()["diagnostic"]["reason"], "read_timeout")
        self.assertEqual(self.submit(), 1)
        for command in ("status", "resume"):
            self.assertEqual(m.main_with_args([command, "--state", str(self.path)]), 1)
        self.client.post.assert_called_once()
        self.assertNotIn("sig=secret", self.stdout.getvalue() + json.dumps(self.state()))

    def test_refused_or_missing_images_do_not_update_session(self):
        for i, (code, body, phase) in enumerate(((403, {"error": {"message": "PROVIDER_BODY_SENTINEL"}}, "failed"),
                                                  (200, {"data": []}, "failed"),
                                                  (200, {"data": [{"b64_json": "broken"}]}, "failed"),
                                                  (502, {"message": "PROVIDER_BODY_SENTINEL"}, "submission_outcome_unknown"))):
            self.response.status_code = code
            self.response.json.return_value = body
            self.assertEqual(self.submit(str(i)), 1)
            self.assertEqual(self.state()["phase"], phase)
            self.assertNotIn("PROVIDER_BODY_SENTINEL", json.dumps(self.state()))
            self.assertEqual(self.client.post.call_count, i + 1)
        self.assertFalse((self.root / "session.json").exists())

    def test_invalid_options_stop_before_post(self):
        for param, value in (("--quality", "low"), ("--image-size", "4K"), ("--aspect-ratio", "9:16"),
                             ("--upload-provider", "s3"), ("--upload-provider", "tmpfiles")):
            self.assertEqual(self.submit("invalid", param, value), 1)
            self.assertFalse(self.path.exists())
        self.client.post.assert_not_called()

    def test_download_interruption_does_not_expose_url_or_repeat_post(self):
        self.response.json.return_value = {"data": [{"url": "https://cdn.example.com/img?sig=secret"}]}
        self.client.get.side_effect = [self.client.get.return_value, ReadTimeout("sig=secret")]
        self.assertEqual(self.submit(), 1)
        self.assertEqual(self.state()["error"], "download_failed")
        self.assertNotIn("sig=secret", self.stdout.getvalue() + json.dumps(self.state()))
        self.client.post.assert_called_once()
        self.assertFalse((self.root / "session.json").exists())

    def test_4k_does_not_use_an_ordinary_key_as_backup(self):
        with patch.dict(m.os.environ, {"APINEBULA_API_KEY": "ordinary-key"}, clear=True):
            self.assertEqual(self.submit(), 1)
        self.client.get.assert_not_called()
        self.client.post.assert_not_called()
        self.assertIn("configure-key --group image2-4k", self.stdout.getvalue())

    def test_retired_4k_id_migrates_to_flare_unless_pinned(self):
        self.assertEqual(self.submit("pinned", "--strict-model", model="gpt-image-2-4k"), 1)
        self.client.post.assert_not_called()
        self.assertEqual(self.submit("migrate", model="gpt-image-2-4k"), 0)
        self.client.post.assert_called_once()
        self.assertEqual(self.state()["model"], "gpt-image-2.7-flare")
        self.assertEqual(self.state()["model_requested"], "gpt-image-2-4k")

    def test_discovery_failure_does_not_guess_a_4k_model(self):
        self.client.get.return_value.status_code = 503
        self.assertEqual(self.submit(), 1)
        self.assertEqual(self.client.get.call_count, 2)
        self.client.post.assert_not_called()
        self.assertFalse(self.path.exists())
