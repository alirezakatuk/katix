"""OS-level containment for every job (REQ-004 review, section "OS-level containment"). Independent of policy.py: even if policy said "allow everything",
the kernel view the job runs in is: whole filesystem read-only; read-write only for the job workspace, the new-projects root and a private /tmp (plus paths of
projects the owner raised to full autonomy); secrets, other projects' .env files, manager/executor state, docker data and the docker socket are INACCESSIBLE;
no capabilities, no_new_privs; cgroup limits (memory, tasks, cpu) through systemd-run. Refuses to run if any of it cannot be set up."""
import glob
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC_HIDE = ["/root/.ssh", "/root/.claude", "/root/.config", "/root/.docker", "/root/.git-credentials", "/root/.netrc", "/root/.aws", "/root/.gnupg", "/root/.npmrc",
               "/etc/shadow", "/etc/gshadow", "/etc/ssh", "/etc/letsencrypt", "/var/lib/docker", "/var/lib/containerd", "/var/lib/caddy", "/var/backups",
               "/root/backups", "/home"]
ENV_FILE_NAMES = (".env", ".env.*", "*.pem", "*.key", "id_rsa", "id_ed25519", "secrets.*", "credentials*", ".netrc", ".pgpass")


class SandboxError(Exception):
    pass


def env_files(roots, skip):
    """Generated list of credential-looking files in existing projects (hidden by bind-mounting /dev/null over them)."""
    out = []
    for root in roots:
        for dp, dn, fn in os.walk(root):
            if dp.count(os.sep) - root.count(os.sep) > 4:
                dn[:] = []
                continue
            dn[:] = [d for d in dn if d not in ("node_modules", ".git", "__pycache__", "venv", ".venv")]
            if any(dp == s or dp.startswith(s + os.sep) for s in skip):
                dn[:] = []
                continue
            for pat in ENV_FILE_NAMES:
                for m in glob.glob(os.path.join(dp, pat)):
                    if os.path.isfile(m):
                        out.append(m)
    return sorted(set(out))


def build_profile(p, job_ws, state_dirs=(), full_projects=(), extra_env=None, proxy=True):
    """p = policy dict. job_ws = job workspace (rw). Returns the profile consumed by sandbox_init.py."""
    ws = os.path.realpath(job_ws)
    rw = [ws, os.path.realpath(p["projects_root"])] + [os.path.realpath(x) for x in full_projects]
    hide = list(STATIC_HIDE) + glob.glob("/root/*-secrets") + glob.glob("/srv/*-secrets") + glob.glob("/root/*backups*") + [os.path.realpath(s) for s in state_dirs]
    hide = [h for h in hide if not any(h == r or h.startswith(r + os.sep) for r in rw)]
    # the sandbox must not see the manager/executor sockets or keys either
    hide += [x for x in ("/run/katix",) if os.path.exists(x)]
    hide += env_files(["/root"], skip=rw + [ws])
    prof = {"rw": rw, "hide": sorted(set(hide)), "cwd": ws, "env": {"HOME": os.path.join(ws, ".home"), "TMPDIR": "/tmp", **(extra_env or {})}, "tmp_size": "512m"}
    if proxy:
        prof["proxy_sock"] = os.path.join(ws, ".proxy.sock")
        prof["proxy_port"] = 3128
    return prof


def wrap(argv, job_id, profile, limits, profile_dir):
    """Returns the full argv that runs `argv` under cgroup limits inside the namespaces. The cgroup scope also lets us kill everything of a job."""
    os.makedirs(profile_dir, exist_ok=True)
    pf = os.path.join(profile_dir, f".sandbox-{job_id}.json")
    json.dump(profile, open(pf, "w"))
    return ["systemd-run", "--scope", "--quiet", "--collect", f"--unit=katix-job-{job_id}", "-p", f"MemoryMax={limits.get('memory', '1500M')}", "-p", "MemorySwapMax=0",
            "-p", f"TasksMax={limits.get('tasks', 512)}", "-p", f"CPUQuota={limits.get('cpu', 100)}%", "--",
            "unshare", "--mount", "--pid", "--net", "--fork", "--kill-child", "--mount-proc", "--ipc", "--uts", "--propagation", "private",
            sys.executable, os.path.join(HERE, "sandbox_init.py"), pf, "--"] + list(argv)


def selfcheck(work_root):
    """Canary: the sandbox must come up, deny a write to a read-only location, hide the docker socket AND have no direct network (a host loopback listener and a
    public address are both unreachable from inside). Raises SandboxError otherwise."""
    import socket
    d = os.path.join(work_root, ".canary")
    os.makedirs(d, exist_ok=True)
    prof = build_profile({"projects_root": os.path.join(d, "projects")}, d)
    ls = socket.socket()
    ls.bind(("127.0.0.1", 0))
    ls.listen(1)
    port = ls.getsockname()[1]
    script = ("import os,sys,socket\n"
              "try:\n open('/etc/katix-canary','w'); sys.exit(10)\nexcept OSError: pass\n"
              "if os.path.exists('/var/run/docker.sock') and os.stat('/var/run/docker.sock').st_size!=0: sys.exit(11)\n"
              "for addr in (('127.0.0.1',%d),('1.1.1.1',53)):\n"
              " s=socket.socket(); s.settimeout(3)\n"
              " try: s.connect(addr); sys.exit(12)\n"
              " except OSError: pass\n"
              "sys.exit(0)\n") % port
    argv = wrap([sys.executable, "-c", script], "canary", prof, {"memory": "200M", "tasks": 50, "cpu": 50}, d)
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=40)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise SandboxError(f"sandbox cannot start: {type(e).__name__}")
    finally:
        ls.close()
    if r.returncode != 0:
        raise SandboxError(f"sandbox canary failed (rc={r.returncode}): {r.stderr.strip()[:200]}")
    return True
