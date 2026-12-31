import subprocess
import unittest
from unittest.mock import patch
from alumicitadel.container_model import DockerMockModel,DockerUnavailable

IMAGE="sha256:"+"a"*64

class ContainerModelTests(unittest.TestCase):
    def test_only_digest_pinned_local_image(self):
        for name in ("python:latest","https://registry.example/image","sha256:abc"):
            with self.assertRaises(ValueError):
                DockerMockModel(name)

    def test_unavailable_fails_closed(self):
        with patch("alumicitadel.container_model.shutil.which",return_value=None):
            with self.assertRaises(DockerUnavailable):
                DockerMockModel(IMAGE).generate("study")

    @patch("alumicitadel.container_model.shutil.which",return_value="/trusted/docker")
    @patch("alumicitadel.container_model.subprocess.run")
    def test_isolation_flags_and_no_host_mount(self, run, which):
        run.return_value.stdout=b"Simulated response\n"
        self.assertEqual(DockerMockModel(IMAGE).generate("study"),"Simulated response")
        args=run.call_args.args[0]
        for flag,value in (("--pull","never"),("--network","none"),("--cap-drop","ALL"),
                           ("--security-opt","no-new-privileges"),("--user","65534:65534"),
                           ("--memory","128m"),("--pids-limit","32"),("--log-driver","none")):
            self.assertEqual(args[args.index(flag)+1],value)
        self.assertIn("--read-only",args)
        self.assertNotIn("--privileged",args)
        self.assertNotIn("--mount",args)
        self.assertNotIn("-v",args)
        self.assertFalse(run.call_args.kwargs["shell"])
        self.assertNotIn("DOCKER_HOST",run.call_args.kwargs["env"])
        self.assertNotIn("study",args)

    @patch("alumicitadel.container_model.shutil.which",return_value="/trusted/docker")
    @patch("alumicitadel.container_model.subprocess.run")
    def test_timeout_attempts_targeted_cleanup_no_fallback(self,run,which):
        run.side_effect=[subprocess.TimeoutExpired("docker",1),subprocess.CompletedProcess([],0)]
        with self.assertRaises(DockerUnavailable):
            DockerMockModel(IMAGE,1).generate("study")
        self.assertEqual(run.call_count,2)
        start=run.call_args_list[0].args[0]
        cleanup=run.call_args_list[1].args[0]
        self.assertEqual(cleanup[-3:],["rm","-f",start[start.index("--name")+1]])
