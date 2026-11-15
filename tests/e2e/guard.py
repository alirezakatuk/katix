"""HARNESS RULE: e2e may only ever ask to restart/stop/start the katix-sandbox container.
Anything else is refused here, before the request leaves the test runner. Names that the executor would reject anyway
(injection probes such as "x; reboot") are let through: they cannot run anything."""
import json
import re

SANDBOX = "katix-sandbox"
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$")


def guard(request):
    if request.method == "POST" and request.url.path == "/api/approvals/propose":
        body = json.loads(request.content or b"{}")
        act, prm = body.get("action", ""), body.get("params", {})
        name = prm.get("container")
        if act in ("systemd_restart", "deploy"):
            raise AssertionError(f"e2e harness refuses to propose {act}")
        if name is not None and name != SANDBOX and NAME_RE.match(str(name)):
            raise AssertionError(f"e2e harness refuses container {name!r}: only {SANDBOX} may be touched")
        if act in ("docker_restart", "docker_stop", "docker_start", "restart_own_container") and name is None:
            raise AssertionError("e2e harness refuses a container action without an explicit container")
