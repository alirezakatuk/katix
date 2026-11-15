"""Owner bootstrap: `python -m katix.admin init|reset-totp`. Runs inside the container, never over the network."""
import getpass
import os
import sys

import pyotp

from .core import db as dbm
from .core import security as sec
from .core.config import Config


def main(argv):
    cfg = Config()
    con = dbm.connect(cfg.db_path)
    dbm.migrate(con, cfg.migrations_dir)
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "init":
        if con.execute("SELECT 1 FROM owner").fetchone():
            print("owner already exists; use reset-password")
            return 1
        pw = getpass.getpass("Password (min 12 chars): ")
        if len(pw) < 12 or pw != getpass.getpass("Repeat: "):
            print("password too short or mismatch")
            return 1
        secret = sec.new_totp_secret()
        con.execute(
            "INSERT INTO owner(id,pw_hash,totp_secret,created_at) VALUES (1,?,?,?)",
            (sec.hash_password(pw), secret, dbm.utcnow()),
        )
        dbm.audit(con, "cli", "owner_init", {})
        print("TOTP secret (add to your authenticator app):", secret)
        print("URI:", pyotp.TOTP(secret).provisioning_uri(name="owner", issuer_name="Katix"))
        return 0
    if cmd == "reset-password":
        pw = getpass.getpass("New password (min 12 chars): ")
        if len(pw) < 12:
            return 1
        con.execute("UPDATE owner SET pw_hash=? WHERE id=1", (sec.hash_password(pw),))
        con.execute("DELETE FROM sessions")
        dbm.audit(con, "cli", "password_reset", {})
        return 0
    if cmd == "setup-link":     # first-run onboarding without SSH: prints a single-use link valid for 24 h (or --hours N)
        from .api import setup as SU
        hours = float(argv[argv.index("--hours") + 1]) if "--hours" in argv else 24
        try:
            tok = SU.issue_token(con, ttl_s=min(hours, 24) * 3600)
        except ValueError:
            print("an owner already exists; this command only works on a fresh installation")
            return 1
        base = cfg.public_url.rstrip("/")
        print(f"Open this link on your phone (single use, valid {min(hours, 24):g} h):\n\n  {base}/setup#{tok}\n")
        return 0
    if cmd == "demo-seed":
        from .main import create_app
        from . import demo
        app = create_app(cfg)
        if len(argv) > 2 and argv[2] in ("fa", "en"):
            app.state.settings.apply({"ui.language": argv[2]}, "cli")     # data language of the demo dataset = UI language
        print(demo.seed(app))
        return 0
    if cmd == "restore":
        # OFFLINE: stop the app first (docker compose stop katix-app), then: docker compose run --rm katix-app python -m katix.admin restore /data/backups/<file>
        from .modules import backup as BK
        if len(argv) < 3:
            print("usage: restore <archive.db.gz>")
            return 2
        info = BK.restore_file(argv[2], cfg.db_path)
        print("restored; integrity ok:", info["integrity_ok"], "rows:", info["rows"])
        return 0
    if cmd == "backup":      # used by the Manager's release pipeline: consistent snapshot + restore test; prints one JSON line
        import json
        from .main import create_app
        from .modules import backup as BK
        app = create_app(cfg)
        meta = BK.create(app)
        v = BK.verify(app, meta["name"])
        print(json.dumps({"name": meta["name"], "restorable": v["restorable"], "schema": con.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0]}))
        return 0 if v["restorable"] else 1
    if cmd == "schema":      # number of applied migrations (the pipeline compares before/after to know whether a migration ran)
        print(con.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0])
        return 0
    if cmd == "smoke":       # run INSIDE the freshly switched container: liveness, login page, authenticated API refused, db integrity
        import json
        import urllib.error
        import urllib.request
        base, res = "http://127.0.0.1:8470", {}
        res["health"] = json.load(urllib.request.urlopen(base + "/api/health", timeout=5)).get("ok") is True
        res["login_page"] = b"Katix" in urllib.request.urlopen(base + "/", timeout=5).read()
        try:
            urllib.request.urlopen(base + "/api/tasks", timeout=5)
            res["api_requires_auth"] = False
        except urllib.error.HTTPError as e:
            res["api_requires_auth"] = e.code == 401
        res["db_integrity"] = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        res["audit_chain"] = dbm.verify_audit_chain(con)
        print(json.dumps(res))
        return 0 if all(res.values()) else 1
    print("usage: python -m katix.admin init|reset-password|setup-link|restore <file>|backup|schema|smoke")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
