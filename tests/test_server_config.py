"""Regression: local mic commands must not use a production login token."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest


class ServerConfigTests(unittest.TestCase):
    def config(self, server=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith("KAKAO_SENDER_")}
        if server:
            env["KAKAO_SENDER_SERVER_URL"] = server
        script = "import config,json; print(json.dumps({k:str(v) for k,v in vars(config).items() if k.endswith('_URL') or k in ('AUTH_FILE','CRED_FILE')}))"
        return json.loads(subprocess.check_output([sys.executable, "-c", script], env=env,
                          cwd=Path(__file__).resolve().parents[1], text=True))

    def test_local_login_and_all_authenticated_apis_share_origin(self):
        local = self.config("http://127.0.0.1:13005/")
        for key in ("LOGIN_URL", "ADMIN_OTP_VERIFY_URL", "HEARTBEAT_URL", "MIC_URL",
                    "SETTINGS_URL", "AI_SERVER_URL"):
            self.assertTrue(local[key].startswith("http://127.0.0.1:13005/"), key)

    def test_tokens_and_saved_credentials_are_isolated_by_server(self):
        prod, local, other = self.config(), self.config("http://127.0.0.1:13005"), self.config("http://127.0.0.1:13006")
        for key in ("AUTH_FILE", "CRED_FILE"):
            self.assertEqual(len({prod[key], local[key], other[key]}), 3)
        self.assertTrue(prod["AUTH_FILE"].endswith(".kakao_sender_auth.json"))
        self.assertTrue(prod["CRED_FILE"].endswith(".kakao_sender_cred.bin"))


if __name__ == "__main__":
    unittest.main()
