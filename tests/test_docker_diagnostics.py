import os
import subprocess
import unittest
from unittest.mock import patch
from alumicitadel.container_model import inspect_local_docker
from alumicitadel.validation import validate_operator

IMAGE="sha256:"+"a"*64
DEMO={"state":"completed","unacknowledged_messages":0,"memory_records":1}

class DockerDiagnosticTests(unittest.TestCase):
    def test_local_engine_and_inventory_no_remote_context_or_pull(self):
        with patch("alumicitadel.container_model.shutil.which",return_value="/trusted/docker"),patch("alumicitadel.container_model.subprocess.run") as run,patch.dict(os.environ,{"DOCKER_HOST":"tcp://other.invalid:2375","DOCKER_CONTEXT":"remote"}):
            run.side_effect=[subprocess.CompletedProcess([],0,b"linux",b""),subprocess.CompletedProcess([],0,IMAGE.encode(),b"")]
            self.assertEqual(inspect_local_docker(IMAGE),{"engine":"linux ready","image":"installed"})
            calls=run.call_args_list
            self.assertEqual(len(calls),2)
            for call in calls:
                self.assertIn("--host",call.args[0])
                self.assertNotIn("tcp://other.invalid:2375",call.args[0])
                self.assertNotIn("DOCKER_CONTEXT",call.kwargs["env"])
                self.assertNotIn("DOCKER_HOST",call.kwargs["env"])
                self.assertNotIn("pull",call.args[0])
            self.assertEqual(calls[1].args[0][-4:],["inspect","--format","{{.Id}}",IMAGE])

    def test_missing_cli_and_invalid_image(self):
        with patch("alumicitadel.container_model.shutil.which",return_value=None):
            self.assertEqual(inspect_local_docker(IMAGE),{"engine":"CLI unavailable","image":"not confirmed"})
            with self.assertRaises(ValueError):inspect_local_docker("python:latest")

    def test_wrong_engine_does_not_inspect_image(self):
        with patch("alumicitadel.container_model.shutil.which",return_value="/trusted/docker"),patch("alumicitadel.container_model.subprocess.run") as run:
            run.return_value.stdout=b"windows"
            self.assertEqual(inspect_local_docker(IMAGE),{"engine":"unsupported engine OS","image":"not confirmed"})
            run.assert_called_once()

    def test_validate_requires_explicit_image_and_confirmed_inventory(self):
        with self.assertRaises(ValueError):validate_operator(run_docker=True)
        with patch("alumicitadel.cli.diagnose",return_value={"docker":{"engine":"linux ready","image":"not confirmed"}}),patch("alumicitadel.validation.run_demo",return_value=DEMO) as demo:
            report=validate_operator(docker_image=IMAGE,run_docker=True)
            demo.assert_called_once_with()
            self.assertIn("skipped",report["docker_worker"])
            self.assertFalse(report["requested_checks_passed"])

    def test_validate_executes_disposable_worker_only_when_requested(self):
        with patch("alumicitadel.cli.diagnose",return_value={"docker":{"engine":"linux ready","image":"installed"}}),patch("alumicitadel.validation.run_demo",return_value=DEMO) as demo:
            self.assertTrue(validate_operator(docker_image=IMAGE)["requested_checks_passed"])
            demo.assert_called_once_with()
            demo.reset_mock()
            report=validate_operator(docker_image=IMAGE,run_docker=True)
            self.assertTrue(report["requested_checks_passed"])
            self.assertEqual(report["docker_worker"],"passed")
            self.assertEqual(demo.call_args_list[-1].kwargs,{"docker_image":IMAGE})
