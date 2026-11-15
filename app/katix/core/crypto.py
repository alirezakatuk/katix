"""At-rest encryption for secret settings. The key lives OUTSIDE the database file (env or a 0600 file in the data dir)."""
import base64
import hashlib
import os

from cryptography.fernet import Fernet, InvalidToken


def load_key(data_dir: str) -> bytes:
    env = os.environ.get("KATIX_SECRET_KEY")
    if env:
        return base64.urlsafe_b64encode(hashlib.sha256(env.encode()).digest())
    path = os.path.join(data_dir, ".secret.key")
    if os.path.exists(path):
        return open(path, "rb").read().strip()
    key = Fernet.generate_key()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(key)
    return key


class Box:
    def __init__(self, key: bytes):
        self.f = Fernet(key)

    def enc(self, s: str) -> str:
        return "enc:" + self.f.encrypt(s.encode()).decode()

    def dec(self, s: str) -> str | None:
        if not s.startswith("enc:"):
            return None
        try:
            return self.f.decrypt(s[4:].encode()).decode()
        except InvalidToken:
            return None


def passphrase_box(passphrase: str, salt: bytes) -> Box:
    k = hashlib.scrypt(passphrase.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return Box(base64.urlsafe_b64encode(k))
