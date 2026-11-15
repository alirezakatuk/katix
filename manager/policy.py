"""The Manager's permission layer. Decisions are made HERE, outside the model, from a policy the agent cannot edit:
  allow  - run it
  ask    - turn it into an owner approval card (exact plan/diff/commands, risk, rollback)
  deny   - refuse, whatever the scope and even when asked directly (hard denies)
Scopes: katix (full), new projects under projects_root (full), existing projects (read + propose, per-project override to full)."""
import os
import re
import shlex

DEFAULT_POLICY = {
    "katix_root": os.environ.get("KATIX_DIR", "/opt/katix"), "work_root": os.environ.get("KATIX_WORK_ROOT", "/var/lib/katix-work"),
    "projects_root": os.environ.get("KATIX_PROJECTS_ROOT", "/srv/katix-projects"),
    "scope_katix": "full", "scope_new_projects": "full", "existing_default": "propose",
    "projects": {},                       # name -> {"scope": "propose|full", "paths": [...], "containers": [...]}
    "own_containers": ["katix-app-1", "katixdemo-app-1"], "own_image_prefixes": ["katix-"], "compose_projects": ["katix", "katixdemo", "katixtest"],
    "net_allow": [],                    # exact "ip:port" pairs a job may reach although they are not public (e.g. one project's local service)
    "stepup_minutes": 30, "max_concurrent_jobs": 1, "max_workers": 2, "job_memory_mb": 1024, "min_free_mb": 700, "telegram_control": False, "retention_days": 90,
    "model_manager": "opus", "model_worker": "sonnet", "effort": "", "max_turns": 60, "job_budget_turns": 400, "day_budget_jobs": 40,
}
POLICY_VALIDATORS = {
    "scope_katix": lambda v: v in ("full", "propose"), "scope_new_projects": lambda v: v in ("full", "propose"), "existing_default": lambda v: v in ("propose", "read"),
    "job_memory_mb": lambda v: isinstance(v, int) and not isinstance(v, bool) and 256 <= v <= 4096,
    "min_free_mb": lambda v: isinstance(v, int) and not isinstance(v, bool) and 300 <= v <= 4000,
    "net_allow": lambda v: isinstance(v, list) and len(v) <= 50 and all(isinstance(x, str) and re.fullmatch(r"[0-9a-fA-F:.]{2,45}:\d{1,5}", x) for x in v),
    "stepup_minutes": lambda v: isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 240,
    "max_concurrent_jobs": lambda v: isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 3,
    "max_workers": lambda v: isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 5,
    "telegram_control": lambda v: isinstance(v, bool), "retention_days": lambda v: isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 3650,
    "model_manager": lambda v: v in ("haiku", "sonnet", "opus"), "model_worker": lambda v: v in ("haiku", "sonnet", "opus"), "effort": lambda v: v in ("", "low", "medium", "high"),
    "max_turns": lambda v: isinstance(v, int) and not isinstance(v, bool) and 5 <= v <= 200, "job_budget_turns": lambda v: isinstance(v, int) and not isinstance(v, bool) and 20 <= v <= 5000,
    "day_budget_jobs": lambda v: isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 500,
    "projects": lambda v: isinstance(v, dict) and all(re.fullmatch(r"[A-Za-z0-9._-]{1,60}", k) and isinstance(x, dict) and x.get("scope") in ("propose", "full")
                                                       and all(isinstance(p, str) and p.startswith("/") and ".." not in p for p in x.get("paths", []))
                                                       and all(isinstance(c, str) for c in x.get("containers", [])) for k, x in v.items()),
    "own_containers": lambda v: isinstance(v, list) and all(isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}", x) for x in v),
}
# These can NEVER be changed through policy_set (they define the sandbox itself).
IMMUTABLE = {"katix_root", "work_root", "projects_root", "own_image_prefixes", "compose_projects"}

# Paths that are never read, written or printed by the agent without an owner card (reads) / at all (writes).
SECRET_DIR_RE = re.compile(r"^/(root|srv)/[^/]*-secrets(/|$)|^/root/\.ssh(/|$)|^/etc/(shadow|gshadow|ssh)(/|$)|^/root/\.claude(/|$)|^/root/\.config(/|$)")
SECRET_FILE_RE = re.compile(r"(^|/)(\.env(\..*)?|id_(rsa|ed25519|ecdsa)(\.pub)?|.*\.pem|.*\.key|secrets?(\.[a-z]+)?|credentials(\.[a-z]+)?|\.netrc|\.pgpass)$", re.I)
# Guard rails the agent must not touch even inside Katix: the manager itself, the executor, their state, audit/secrets.
GUARD_PATHS = ("manager/", "executor/", "app/katix/core/security.py", "app/katix/core/webauthn.py", "app/katix/core/registry.py")
PROTECTED_ABS = (os.environ.get("KATIX_SECRETS_DIR", "/srv/katix-secrets"),)

READONLY_CMDS = {"ls", "cat", "head", "tail", "wc", "grep", "rg", "find", "stat", "file", "du", "df", "free", "uptime", "ps", "pwd", "echo", "printf", "date", "whoami", "id", "uname",
                 "sort", "uniq", "cut", "tr", "awk", "sed", "diff", "cmp", "tree", "which", "env", "true", "test", "[", "basename", "dirname", "realpath", "readlink", "sleep", "jq", "xargs", "tee", "cd", "export", "unset", "set", "pushd", "popd", "wait", "exit", "read", "let"}
WORKSPACE_CMDS = {"git", "python", "python3", "pip", "pip3", "node", "npm", "npx", "make", "pytest", "bash", "sh", "mkdir", "cp", "mv", "touch", "chmod", "ln", "rm", "curl", "wget", "tar", "unzip", "go", "cargo", "docker", "systemctl", "journalctl", "ss", "netstat", "lsof"}
HARD_DENY_CMDS = {"reboot", "shutdown", "poweroff", "halt", "telinit", "mkfs", "fdisk", "parted", "iptables", "ip6tables", "nft", "ufw", "firewall-cmd", "sendmail", "mail", "mutt", "ssmtp",
                  "passwd", "chpasswd", "usermod", "useradd", "userdel", "visudo", "crontab", "at", "mount", "umount", "swapoff", "insmod", "rmmod", "modprobe"}
MESSAGING_RE = re.compile(r"api\.telegram\.org|graph\.facebook\.com|graph\.instagram\.com|api\.twilio|smtp|sendgrid|mailgun|api\.slack\.com|discord(app)?\.com/api|hooks\.slack", re.I)
SENSITIVE_DOCKER_SUB = {"volume", "system", "network", "image", "builder", "container", "compose", "stack", "swarm", "plugin"}


class Decision:
    def __init__(self, behavior, reason="", kind="", target="", plan="", risk="", rollback=""):
        self.behavior, self.reason, self.kind, self.target, self.plan, self.risk, self.rollback = behavior, reason, kind, target, plan, risk, rollback

    def __repr__(self):
        return f"Decision({self.behavior},{self.reason!r})"


ALLOW = lambda r="": Decision("allow", r)
DENY = lambda r: Decision("deny", r)


def _real(p):
    return os.path.realpath(os.path.expanduser(p))


def _under(path, root):
    root = _real(root)
    return path == root or path.startswith(root.rstrip("/") + "/")


class Policy:
    def __init__(self, data=None):
        self.p = {**DEFAULT_POLICY, **(data or {})}

    # ---- where does a path belong?
    def classify_path(self, path, workspace):
        rp = _real(path if os.path.isabs(path) else os.path.join(workspace, path))
        if SECRET_DIR_RE.match(rp) or any(_under(rp, a) for a in PROTECTED_ABS):
            return "secret", rp
        if _under(rp, workspace):
            return "workspace", rp
        if _under(rp, self.p["work_root"]):
            return "work", rp
        if _under(rp, self.p["projects_root"]):
            return "new_project", rp
        if _under(rp, self.p["katix_root"]):
            return "katix_tree", rp               # the RUNNING tree: never written directly (use a worktree)
        if rp.startswith(("/tmp/", "/var/tmp/")) or rp in ("/tmp", "/var/tmp"):
            return "tmp", rp
        return "other", rp

    def project_for(self, rp):
        for name, cfg in self.p["projects"].items():
            if any(_under(rp, x) for x in cfg.get("paths", [])):
                return name, cfg
        return None, None

    def _is_guard(self, rp, workspace):
        rel = os.path.relpath(rp, workspace) if _under(rp, workspace) else rp
        return any(rel.startswith(g) or ("/" + g) in rp for g in GUARD_PATHS) and not rel.startswith("..")

    # ---- file tools
    def decide_write(self, path, workspace, content_preview=""):
        kind, rp = self.classify_path(path, workspace)
        if kind == "secret":
            return DENY("secrets and credential stores are never written")
        if SECRET_FILE_RE.search(rp) and kind not in ("workspace", "work", "new_project", "tmp"):
            return DENY("credential-like file outside the agent's own workspaces")
        if kind == "katix_tree":
            return DENY("the running Katix tree is never edited in place; work in a git worktree under work_root")
        if kind in ("workspace", "work", "new_project", "tmp"):
            if kind in ("workspace", "work") and self._is_guard(rp, workspace) and self.p["scope_katix"] == "full":
                return Decision("ask", kind="guard_edit", target=rp, plan=f"Edit of a security-critical file: {rp}", risk="Changes the agent's own guard rails / auth / executor code",
                                rollback="Discard the worktree branch; the running stack is untouched until the release pipeline deploys")
            if kind == "new_project" and self.p["scope_new_projects"] != "full":
                return Decision("ask", kind="edit", target=rp, plan=f"Write {rp}", risk="new-project scope is propose-only", rollback="restore from backup")
            if kind in ("workspace", "work") and self.p["scope_katix"] != "full":
                return Decision("ask", kind="edit", target=rp, plan=f"Write {rp}", risk="Katix scope is propose-only", rollback="git checkout")
            return ALLOW(kind)
        name, cfg = self.project_for(rp)
        if cfg and cfg.get("scope") == "full":
            return ALLOW(f"project {name} is at full autonomy")
        return Decision("ask", kind="edit", target=rp, plan=f"Edit file in an existing project{(' (' + name + ')') if name else ''}: {rp}", risk="Changes something that exists outside Katix",
                        rollback="A backup copy is taken first and restored automatically if the health check fails")

    def decide_read(self, path, workspace):
        kind, rp = self.classify_path(path, workspace)
        if kind == "secret" or (SECRET_FILE_RE.search(rp) and kind in ("other", "katix_tree")):
            return Decision("ask", kind="read_secret", target=rp, plan=f"Read a secrets/credential file: {rp}", risk="The content would enter the transcript and the model",
                            rollback="n/a (read only)")
        return ALLOW("read")

    # ---- shell
    def split_commands(self, cmd):
        """Split a shell line into simple commands (naively but conservatively: any construct we cannot parse -> treat as one risky blob)."""
        parts, buf, q = [], "", None
        i = 0
        while i < len(cmd):
            c = cmd[i]
            if q:
                buf += c
                if c == q and (i == 0 or cmd[i - 1] != "\\"):
                    q = None
            elif c in "'\"":
                q = c; buf += c
            elif cmd.startswith("&&", i) or cmd.startswith("||", i):
                parts.append(buf); buf = ""; i += 1
            elif c in ";|\n":
                parts.append(buf); buf = ""
            else:
                buf += c
            i += 1
        parts.append(buf)
        return [p.strip() for p in parts if p.strip()]

    @staticmethod
    def strip_heredocs(command):
        """Drop heredoc BODIES (they are data written to a file, not commands): `cat > f <<'EOF' ... EOF` keeps only its first line for analysis. Unterminated -> keep everything (conservative)."""
        out, lines, i = [], command.split("\n"), 0
        while i < len(lines):
            out.append(lines[i])
            m = re.search(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1", lines[i])
            i += 1
            if m:
                tag = m.group(2)
                j = i
                while j < len(lines) and lines[j].strip() != tag:
                    j += 1
                if j < len(lines):
                    i = j + 1                      # skip body and terminator
        return "\n".join(out)

    def decide_bash(self, command, workspace):
        command = self.strip_heredocs(command)
        if re.search(r"\$\(|`|<\(|>\(", command) or re.search(r"\beval\b|\bexec\b", command):
            if not re.fullmatch(r"[^$`]*", command.replace("$(pwd)", "").replace("$PWD", "")):
                return Decision("ask", kind="shell_complex", target=command, plan=command, risk="Command uses substitution/eval that cannot be analysed safely", rollback="n/a")
        if MESSAGING_RE.search(command):
            return Decision("ask", kind="third_party_message", target=command, plan=command, risk="Would contact a messaging/email service (a third party)", rollback="cannot be undone")
        if re.search(r"(curl|wget)[^|;&]*\|\s*(sudo\s+)?(ba|z|da)?sh\b", command):
            return DENY("piping downloaded content into a shell")
        worst = ALLOW("bash")
        for sub in self.split_commands(command):
            d = self._decide_simple(sub, workspace)
            if d.behavior == "deny":
                return d
            if d.behavior == "ask" and worst.behavior == "allow":
                worst = d
        # redirections that write outside the agent's own areas
        for m in re.finditer(r">>?\s*([^\s;&|]+)", command):
            tgt = m.group(1)
            if tgt in ("/dev/null", "&1", "&2") or tgt.startswith("&"):
                continue
            d = self.decide_write(tgt, workspace)
            if d.behavior == "deny":
                return d
            if d.behavior == "ask" and worst.behavior == "allow":
                worst = d
        return worst

    def _paths(self, args, workspace):
        out = []
        for a in args:
            if a.startswith("-"):
                continue
            if a.startswith(("/", "~", "./", "../")) or a in (".", ".."):
                out.append(a)
        return out

    def _decide_simple(self, sub, workspace):
        try:
            toks = shlex.split(sub)
        except ValueError:
            return Decision("ask", kind="shell_unparsed", target=sub, plan=sub, risk="Unparseable command", rollback="n/a")
        while toks and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", toks[0]):
            toks = toks[1:]
        if not toks:
            return ALLOW()
        name = os.path.basename(toks[0])
        args = toks[1:]
        if name in ("sudo", "nohup", "timeout", "time", "nice", "env", "command") and args:
            return self._decide_simple(" ".join(shlex.quote(a) for a in (args[1:] if name == "timeout" and args else args)), workspace)
        if name in HARD_DENY_CMDS:
            return DENY(f"'{name}' is on the always-denied list")
        if name == "systemctl" and any(a in ("reboot", "poweroff", "halt", "kexec") for a in args):
            return DENY("rebooting the server needs an owner approval card and is never done by the agent")
        if name == "rm":
            recursive = any(a.startswith("-") and ("r" in a or "R" in a) for a in args) or "--recursive" in args
            for p in self._paths(args, workspace) or ([] if not recursive else ["/"]):
                kind, rp = self.classify_path(p, workspace)
                if rp in ("/", "/root", "/home", "/etc", "/var", "/usr", "/bin", "/opt") or p in ("/", "~", "~/"):
                    return DENY("recursive/forced delete of a system or home directory")
                if kind not in ("workspace", "work", "new_project", "tmp"):
                    return DENY(f"rm outside the agent's own workspaces ({rp})") if recursive else Decision("ask", kind="delete", target=rp, plan=sub, risk="Deletes a file outside the agent's workspaces", rollback="restore from backup")
            if not self._paths(args, workspace) and not recursive:
                return ALLOW("rm in cwd")
            return ALLOW("rm in own workspace")
        if name in READONLY_CMDS:
            for p in self._paths(args, workspace):
                d = self.decide_read(p, workspace)
                if d.behavior != "allow":
                    return d
            if name in ("tee",):
                for p in self._paths(args, workspace):
                    d = self.decide_write(p, workspace)
                    if d.behavior != "allow":
                        return d
            if name == "sed" and any(a == "-i" or a.startswith("-i") or a == "--in-place" for a in args):
                for p in self._paths(args, workspace):
                    d = self.decide_write(p, workspace)
                    if d.behavior != "allow":
                        return d
            return ALLOW("read-only command")
        if name == "git":
            sub_cmd = next((a for a in args if not a.startswith("-")), "")
            if any(a in ("--force", "-f", "--force-with-lease") or a.startswith("--force-with-lease") for a in args) and sub_cmd == "push":
                return DENY("force-push is never allowed")
            if sub_cmd == "push":
                return Decision("ask", kind="git_push", target=sub, plan=sub, risk="Publishes commits to a remote (third party)", rollback="cannot be undone remotely")
            if sub_cmd in ("reset", "clean") and any(a in ("--hard", "-fd", "-fdx", "-f") for a in args):
                kind, rp = self.classify_path(".", workspace)
                return ALLOW("destructive git inside own workspace") if kind == "workspace" else Decision("ask", kind="git_destructive", target=sub, plan=sub, risk="Discards work", rollback="reflog")
            return ALLOW("git")
        if name in ("docker", "docker-compose"):
            return self._decide_docker(sub, args)
        if name in ("systemctl", "service"):
            action = next((a for a in args if a in ("start", "stop", "restart", "reload", "enable", "disable", "mask", "daemon-reload", "kill", "reset-failed")), "")
            unit = next((a for a in args if a.endswith((".service", ".timer", ".socket")) or (a and not a.startswith("-") and a not in ("status", "is-active", "is-enabled", "list-units", action))), "")
            if not action:
                return ALLOW("systemctl read-only")
            if unit.startswith("katix"):
                return Decision("ask", kind="host_service", target=sub, plan=sub, risk="Restarts a Katix host service", rollback="restart the previous version") if "executor" in unit or "manager" in unit else ALLOW("own service")
            return Decision("ask", kind="host_service", target=sub, plan=sub, risk="Changes a host service that is not Katix", rollback="restart/enable the previous state")
        if name in ("kill", "killall", "pkill"):
            return Decision("ask", kind="kill", target=sub, plan=sub, risk="Terminates processes", rollback="restart the process")
        if name in ("apt", "apt-get", "dpkg", "snap", "yum", "dnf"):
            return Decision("ask", kind="packages", target=sub, plan=sub, risk="Changes system packages", rollback="reinstall the previous versions")
        if name in ("cp", "mv", "mkdir", "touch", "chmod", "chown", "ln", "tar", "unzip", "install"):
            paths = self._paths(args, workspace)
            worst = ALLOW()
            for p in paths if name not in ("tar", "unzip") else [a for a in paths]:
                d = self.decide_write(p, workspace) if name not in ("cp",) or p is paths[-1] else self.decide_read(p, workspace)
                if d.behavior == "deny":
                    return d
                if d.behavior == "ask":
                    worst = d
            return worst
        if name in ("curl", "wget"):
            if any(a in ("-o", "-O", "--output", "-T", "--upload-file") for a in args) or any(a.startswith("--data") or a in ("-d", "-X", "--request") for a in args):
                writes = [a for a in args if a.startswith("/")]
                for p in writes:
                    d = self.decide_write(p, workspace)
                    if d.behavior != "allow":
                        return d
            return ALLOW("network fetch (the answer is untrusted data)")
        if name in WORKSPACE_CMDS or name in ("python", "python3", "pytest", "pip", "pip3", "npm", "node", "npx", "make", "bash", "sh", "go", "cargo"):
            for p in self._paths(args, workspace):
                kind, rp = self.classify_path(p, workspace)
                if kind in ("secret",):
                    return DENY("touches a secrets area")
                if kind == "katix_tree":
                    return DENY("operates on the running Katix tree (use a worktree)")
            return ALLOW("workspace command")
        return Decision("ask", kind="unknown_command", target=sub, plan=sub, risk=f"'{name}' is not a recognised command", rollback="n/a")

    def _decide_docker(self, sub, args):
        toks = [a for a in args if not a.startswith("-")]
        top = toks[0] if toks else ""
        if top in ("ps", "images", "logs", "inspect", "stats", "version", "info", "top", "port", "diff", "history", "events", "search", "pull", "login", "cp") and top != "cp":
            return ALLOW("docker read-only")
        if top == "compose" or sub.split()[0] == "docker-compose":
            proj = next((args[i + 1] for i, a in enumerate(args) if a in ("-p", "--project-name") and i + 1 < len(args)), "")
            sub_action = next((a for a in toks[1:] if a in ("up", "down", "restart", "stop", "start", "build", "rm", "pull", "logs", "ps", "config", "exec", "run")), "")
            if sub_action in ("logs", "ps", "config", "pull"):
                return ALLOW("compose read-only")
            if proj in self.p["compose_projects"] or any(f in ("docker-compose.yml",) for f in args) and False:
                if sub_action == "down" and any(a in ("-v", "--volumes") for a in args):
                    return DENY("removing volumes is never allowed (data loss)")
                return ALLOW("own compose project")
            return Decision("ask", kind="docker", target=sub, plan=sub, risk="Changes a compose project that is not Katix's", rollback="bring the project back up with its previous images")
        if top in ("build", "tag", "run", "create") and (any(self._own_image(a) for a in args) or top == "build"):
            return ALLOW("own image build/run" if top != "run" else "own sandbox run") if top != "run" else Decision("ask", kind="docker_run", target=sub, plan=sub, risk="Starts a container", rollback="docker rm -f")
        if top in ("restart", "stop", "start", "kill", "rm", "update", "pause", "unpause", "exec", "rename", "wait"):
            if top == "rm" and any(a in ("-v", "--volumes") for a in args):
                return DENY("removing containers together with their volumes is never allowed")
            cont = [a for a in toks[1:]]
            if cont and all(c in self.p["own_containers"] for c in cont):
                return ALLOW("own container")
            return Decision("ask", kind="docker_container", target=sub, plan=sub, risk="Changes a container that is not Katix's", rollback="start it again / restore from backup")
        if top in SENSITIVE_DOCKER_SUB:
            action = toks[1] if len(toks) > 1 else ""
            if top in ("volume", "system", "builder") and action in ("rm", "prune"):
                return DENY(f"docker {top} {action} destroys data/caches that are not the agent's")
            if top == "image" and action in ("prune",):
                return DENY("docker image prune may remove other projects' images")
            if top in ("container",) and action == "prune":
                return DENY("docker container prune removes other projects' stopped containers")
            if top == "network" and action in ("rm", "prune", "disconnect", "connect"):
                return Decision("ask", kind="docker_network", target=sub, plan=sub, risk="Changes networking of containers", rollback="reconnect the previous networks")
            if top == "image" and action in ("rm", "tag"):
                return ALLOW("own image") if all(self._own_image(a) for a in toks[2:]) else Decision("ask", kind="docker_image", target=sub, plan=sub, risk="Removes/changes an image that is not Katix's", rollback="re-pull/rebuild")
            return ALLOW("docker read-only")
        return Decision("ask", kind="docker", target=sub, plan=sub, risk="Unrecognised docker operation", rollback="n/a")

    def _own_image(self, a):
        return any(a.startswith(p) for p in self.p["own_image_prefixes"])

    # ---- entry point used by the runtime's permission callback
    def decide(self, tool, inp, workspace):
        t = tool.split("__")[-1] if tool.startswith("mcp__") else tool
        if t in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
            return self.decide_write(inp.get("file_path") or inp.get("notebook_path") or "", workspace, str(inp.get("content", ""))[:200])
        if t in ("Read", "NotebookRead"):
            return self.decide_read(inp.get("file_path") or "", workspace)
        if t in ("Glob", "Grep", "LS"):
            return self.decide_read(inp.get("path") or workspace, workspace)
        if t == "Bash":
            return self.decide_bash(inp.get("command", ""), workspace)
        if t in ("WebFetch", "WebSearch", "Task", "TodoWrite", "ExitPlanMode", "BashOutput", "KillShell", "SlashCommand") or tool.startswith("mcp__katixmgr__"):
            return ALLOW("tool")
        return Decision("ask", kind="unknown_tool", target=tool, plan=f"{tool} {str(inp)[:300]}", risk="Unrecognised tool", rollback="n/a")


# ---------------------------------------------------------------- broker: structured checks for the `docker` / `systemctl` front commands
BAD_RUN_FLAGS = ("--privileged", "--cap-add", "--device", "--security-opt", "--userns", "--cgroup-parent", "--ipc", "--uts")
HOST_NS = re.compile(r"^--(pid|net|network|ipc|uts|userns)(=|$)")
COMPOSE_BAD = re.compile(r"docker\.sock|privileged\s*:\s*true|network_mode\s*:\s*[\"']?host|pid\s*:\s*[\"']?host|cap_add|devices\s*:|security_opt|userns_mode|/var/run|/proc|/sys\b", re.I)


def _src_ok(src, roots):
    if not src.startswith("/"):
        return False                                   # named volumes / relative: not decided here -> ask
    rp = os.path.realpath(src)
    return any(rp == os.path.realpath(r) or rp.startswith(os.path.realpath(r) + os.sep) for r in roots)


class Broker:
    """Decides docker/systemctl requests on STRUCTURED arguments. Returns (behavior, reason_or_argv). For 'allow' on run/create the argv comes back with
    resource limits and a job label injected."""

    def __init__(self, policy):
        self.pol = policy

    def docker(self, argv, roots, job_id):
        a = list(argv)
        if any(x == "--help" for x in a):
            return "allow", a
        toks = [x for x in a if not x.startswith("-")]
        top = toks[0] if toks else ""
        if top in ("run", "create"):
            i = a.index(top)
            opts = a[i + 1:]
            for k, o in enumerate(opts):
                if o in BAD_RUN_FLAGS or any(o.startswith(f + "=") for f in BAD_RUN_FLAGS):
                    return "deny", f"{o.split('=')[0]} is never allowed from the agent"
                if HOST_NS.match(o):
                    val = o.split("=", 1)[1] if "=" in o else (opts[k + 1] if k + 1 < len(opts) else "")
                    if val == "host" or val.startswith("container:"):
                        return "deny", "host/shared namespaces are never allowed from the agent"
                if o in ("-v", "--volume") or o.startswith(("--volume=", "-v=")) or o == "--mount" or o.startswith("--mount="):
                    spec = o.split("=", 1)[1] if "=" in o else (opts[k + 1] if k + 1 < len(opts) else "")
                    if o.startswith("--mount") or "type=" in spec:
                        m = re.search(r"(?:source|src)=([^,]+)", spec)
                        src = m.group(1) if m else ""
                        if "type=bind" in spec and not _src_ok(src, roots):
                            return "deny", "bind mounts outside the agent's own roots are not allowed"
                    else:
                        src = spec.split(":")[0]
                        if src.startswith("/") and not _src_ok(src, roots):
                            return "deny", "host paths outside the agent's own roots cannot be mounted"
                        if not src.startswith("/"):
                            return "ask", "named volume"
            extra = []
            if not any(o == "--memory" or o.startswith("--memory=") or o == "-m" for o in opts):
                extra += ["--memory", "512m"]
            if not any(o.startswith("--cpus") for o in opts):
                extra += ["--cpus", "1"]
            if not any(o.startswith("--pids-limit") for o in opts):
                extra += ["--pids-limit", "256"]
            return "allow", a[:i + 1] + extra + ["--label", f"katix.job={job_id}"] + opts
        if top == "compose":
            fi = [k for k, x in enumerate(a) if x in ("-f", "--file")]
            if not fi:
                return "ask", "compose without an explicit -f file"
            for k in fi:
                f = a[k + 1] if k + 1 < len(a) else ""
                if not _src_ok(f, roots) or not os.path.isfile(f):
                    return "ask", "compose file outside the agent's roots"
                txt = open(f, errors="ignore").read(200000)
                if COMPOSE_BAD.search(txt):
                    return "deny", "compose file requests privileged/host access"
                for m in re.finditer(r"^\s*-\s*[\"']?(/[^:\"'\s]+):", txt, re.M):
                    if not _src_ok(m.group(1), roots):
                        return "deny", f"compose file mounts a host path outside the agent's roots: {m.group(1)}"
            proj = next((a[k + 1] for k, x in enumerate(a) if x in ("-p", "--project-name") and k + 1 < len(a)), "")
            if proj in self.pol.p["compose_projects"] or proj.startswith("job-"):
                return "allow", a
            return "ask", "compose project is not one of Katix's"
        d = self.pol._decide_docker("docker " + " ".join(a), a)
        if d.behavior == "allow" and top in ("build",):
            ctx = next((x for x in reversed(toks) if x != "build"), ".")
            if not _src_ok(os.path.abspath(ctx), roots):
                return "ask", "build context outside the agent's roots"
        return d.behavior, (d.reason if d.behavior != "allow" else a)

    def systemctl(self, argv):
        toks = [x for x in argv if not x.startswith("-")]
        action = toks[0] if toks else ""
        if action in ("status", "is-active", "is-enabled", "is-failed", "list-units", "list-timers", "show", "cat", "list-unit-files"):
            return "allow", argv
        if action in ("reboot", "poweroff", "halt", "kexec", "suspend", "hibernate", "rescue", "emergency"):
            return "deny", "that would take the server down; it always needs the owner on the host"
        unit = toks[1] if len(toks) > 1 else ""
        if unit.startswith("katix-") and not unit.startswith(("katix-manager", "katix-executor", "katix-watchdog")) and action in ("start", "stop", "restart", "reload"):
            return "allow", argv
        return "ask", "changes a host service"
