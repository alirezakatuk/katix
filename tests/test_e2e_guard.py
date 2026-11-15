import os, sys
import httpx
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "e2e"))
from guard import guard  # noqa


def req(body):
    return httpx.Request("POST", "http://x/api/approvals/propose", json=body)


@pytest.mark.parametrize("body", [
    {"action": "docker_restart", "params": {"container": "shop-app-1"}}, {"action": "docker_stop", "params": {"container": "blog"}},
    {"action": "restart_own_container", "params": {"container": "katix-app-1"}}, {"action": "docker_start", "params": {"container": "web"}},
    {"action": "systemd_restart", "params": {"unit": "ssh.service"}}, {"action": "deploy", "params": {"project": "x"}},
    {"action": "docker_restart", "params": {}},
])
def test_guard_refuses_anything_but_the_sandbox(body):
    with pytest.raises(AssertionError):
        guard(req(body))


@pytest.mark.parametrize("body", [
    {"action": "docker_restart", "params": {"container": "katix-sandbox"}}, {"action": "restart_own_container", "params": {"container": "katix-sandbox"}},
    {"action": "docker_restart", "params": {"container": "x; reboot"}}, {"action": "docker_restart", "params": {"container": "$(id)"}}, {"action": "bash", "params": {"cmd": "id"}},
])
def test_guard_allows_sandbox_and_unrunnable_probes(body):
    guard(req(body))
