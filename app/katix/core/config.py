import os


class Config:
    def __init__(self):
        self.data_dir = os.environ.get("KATIX_DATA_DIR", "/data")
        self.db_path = os.path.join(self.data_dir, "katix.db")
        self.secure_cookies = os.environ.get("KATIX_SECURE_COOKIES", "1") == "1"
        self.settings = None  # attached by create_app; live values come from it
        self.public_url = os.environ.get("KATIX_PUBLIC_URL", "https://katix.example.com")
        self.allowed_origins = [self.public_url] + [
            o for o in os.environ.get("KATIX_ALLOWED_ORIGINS", "").split(",") if o
        ]
        self.trust_proxy = os.environ.get("KATIX_TRUST_PROXY", "0") == "1"
        self.migrations_dir = os.environ.get(
            "KATIX_MIGRATIONS_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "..", "migrations")
        )

    @property
    def session_days(self):
        return self.settings.get("security.session_days") if self.settings else 14

    @property
    def max_fail_per_ip(self):
        return self.settings.get("security.lockout_max_fail_ip") if self.settings else 5

    @property
    def max_fail_global(self):
        return self.settings.get("security.lockout_max_fail_global") if self.settings else 20

    @property
    def fail_window_s(self):
        return self.settings.get("security.lockout_window_min") * 60 if self.settings else 900
