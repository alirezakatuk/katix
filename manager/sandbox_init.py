#!/usr/bin/env python3
"""Runs INSIDE the new mount/pid namespace (started by `unshare`), as root, then drops every capability and execs the job command.
Builds the filesystem view the kernel will enforce: everything read-only, a few rw binds, secrets/state/docker hidden, private /tmp and /dev, no docker socket.
Fails CLOSED: any setup error aborts before the job command starts. Usage: sandbox_init.py <profile.json> -- cmd args..."""
import json
import os
import subprocess
import sys

SKIP_RO = ("/proc", "/sys", "/dev")


def sh(*a, check=True):
    r = subprocess.run(a, capture_output=True, text=True)
    if check and r.returncode != 0:
        sys.stderr.write("sandbox setup failed: %s: %s\n" % (" ".join(a), r.stderr.strip()))
        sys.exit(97)
    return r.returncode == 0


def mounts():
    out = []
    for line in open("/proc/self/mountinfo"):
        f = line.split()
        out.append(f[4].replace("\\040", " "))
    return out


def main():
    prof = json.load(open(sys.argv[1]))
    cmd = sys.argv[sys.argv.index("--") + 1:]
    sh("mount", "--make-rprivate", "/")
    # private /dev: only the harmless nodes (no raw disks, no /dev/mem, no docker devices)
    os.makedirs("/run/.sbdev", exist_ok=True)
    sh("mount", "--bind", "/dev", "/run/.sbdev")
    sh("mount", "-t", "tmpfs", "-o", "mode=755,nosuid", "tmpfs", "/dev")
    for n in ("null", "zero", "full", "random", "urandom", "tty"):
        open("/dev/" + n, "a").close()
        sh("mount", "--bind", "/run/.sbdev/" + n, "/dev/" + n)
    os.makedirs("/dev/shm", exist_ok=True)
    sh("mount", "-t", "tmpfs", "tmpfs", "/dev/shm")
    sh("umount", "-l", "/run/.sbdev")
    # hide: directories become empty tmpfs, files become /dev/null (inaccessible, not merely read-only)
    for p in prof["hide"]:
        if os.path.isdir(p) and not os.path.islink(p):
            sh("mount", "-t", "tmpfs", "-o", "size=1k,mode=000", "tmpfs", p)
        elif os.path.exists(p):
            sh("mount", "--bind", "/dev/null", p)
    for p in ("/var/run/docker.sock", "/run/docker.sock", "/run/containerd/containerd.sock"):
        if os.path.exists(p):
            sh("mount", "--bind", "/dev/null", p)
    # private /tmp
    sh("mount", "-t", "tmpfs", "-o", "size=%s" % prof.get("tmp_size", "512m"), "tmpfs", "/tmp")
    os.chmod("/tmp", 0o1777)
    # everything read-only (each mount point separately: remount applies per mount)
    for mp in sorted(set(mounts()), key=len):
        if mp.startswith(SKIP_RO) or mp == "/dev/shm":
            continue
        ok = sh("mount", "-o", "remount,bind,ro", mp, check=False)
        if not ok and mp == "/":
            sys.stderr.write("sandbox setup failed: cannot make / read-only\n")
            sys.exit(97)
    sh("mount", "-o", "remount,bind,ro", "/sys", check=False)
    # the only writable places
    for p in prof["rw"]:
        os.makedirs(p, exist_ok=True)
        sh("mount", "--bind", p, p)
        sh("mount", "-o", "remount,bind,rw,nosuid,nodev", p)
    # /tmp stays rw (private tmpfs): re-assert after the ro sweep
    sh("mount", "-o", "remount,rw,nosuid,nodev", "/tmp")
    # network: the job has only loopback (own netns, made by `unshare --net`); the sole way out is the relay -> filtering proxy on the host
    if prof.get("proxy_sock"):
        import fcntl, struct, socket
        sk = socket.socket()
        fl = struct.unpack("16sH", fcntl.ioctl(sk, 0x8913, struct.pack("16sH", b"lo", 0)))[1]
        fcntl.ioctl(sk, 0x8914, struct.pack("16sH", b"lo", fl | 1))           # lo up
        subprocess.Popen(["setpriv", "--no-new-privs", "--bounding-set=-all", "--inh-caps=-all", "--ambient-caps=-all", "--", sys.executable,
                          os.path.join(os.path.dirname(os.path.abspath(__file__)), "netrelay.py"), str(prof.get("proxy_port", 3128)), prof["proxy_sock"]],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        import time
        for _ in range(100):                                  # the job must not start before the relay accepts connections
            t = socket.socket()
            try:
                t.connect(("127.0.0.1", prof.get("proxy_port", 3128)))
                t.close()
                break
            except OSError:
                t.close()
                time.sleep(0.05)
        else:
            sys.stderr.write("sandbox setup failed: network relay did not start\n")
            sys.exit(97)
        px = "http://127.0.0.1:%d" % prof.get("proxy_port", 3128)
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            os.environ[k] = px
        for k in ("NO_PROXY", "no_proxy"):
            os.environ[k] = ""
    for k, v in prof.get("env", {}).items():
        os.environ[k] = v
    os.chdir(prof.get("cwd", "/"))
    os.execvp("setpriv", ["setpriv", "--no-new-privs", "--bounding-set=-all", "--inh-caps=-all", "--ambient-caps=-all", "--"] + cmd)


if __name__ == "__main__":
    main()
