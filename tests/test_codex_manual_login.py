"""Offline tests of the console helper against a deterministic app-server peer."""
import importlib.util
import json
import runpy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("manual_login", ROOT / "tool/codex-manual-login.py")
login = importlib.util.module_from_spec(spec)
spec.loader.exec_module(login)

URL = "https://auth.openai.com/oauth/authorize?" + urlencode({
    "redirect_uri": "http://127.0.0.1:1455/auth/callback",
    "state": "synthetic", "code_challenge": "synthetic", "code_challenge_method": "S256",
    "response_type": "code", "client_id": "test-client", "scope": "openid profile",
})
FAKE = r'''
import json, pathlib, sys
url, mode, path = sys.argv[1:]
def emit(**message):
    print(json.dumps(message), flush=True)
def received():
    message = json.loads(input())
    with pathlib.Path(path).open("a", encoding="utf-8") as record:
        record.write(json.dumps(message) + "\n")
    return message
assert received()["method"] == "initialize"
emit(id=1, result={"userAgent":"fixture"})
assert received()["method"] == "initialized"
assert received() == {"method":"account/login/start", "params":{"type":"chatgpt"}, "id":2}
if mode == "failed-start":
    emit(id=2, error={"message":"synthetic-sensitive-error-value"})
    sys.exit(0)
if mode == "early-exit":
    sys.exit(0)
emit(id=2, result={"type":"chatgpt", "authUrl":url, "loginId":"fixture-id"})
if mode in {"cancel", "retry", "timeout", "invalid-url"}:
    assert received() == {"method":"account/login/cancel", "params":{"loginId":"fixture-id"}, "id":3}
    sys.exit(0)
emit(method="account/login/completed", params={"loginId":"another-id","success":True})
emit(method="account/login/completed", params={"loginId":"fixture-id","success":mode=="success",
                                              "error":"synthetic-sensitive-error-value"})
if mode != "success":
    received()
'''


class ManualLoginTests(unittest.TestCase):
    def run_peer(self, mode, url=URL, **options):
        with tempfile.TemporaryDirectory() as temp:
            receipt = Path(temp) / "messages"
            output = []
            def key():
                if url in output:
                    return {"cancel": "q", "retry": "r"}.get(mode, "")
                return ""
            try:
                login.login_attempt([sys.executable, "-I", "-c", FAKE, url, mode, str(receipt)],
                                    output.append, key, **options)
            finally:
                self.output = output
                self.messages = [json.loads(line) for line in receipt.read_text().splitlines()]

    def test_prints_verbatim_url_and_only_accepts_matching_success(self):
        self.run_peer("success")
        self.assertEqual(self.output.count(URL), 1)
        self.assertEqual([m["method"] for m in self.messages],
                         ["initialize", "initialized", "account/login/start"])

    def test_decline_and_startup_errors_do_not_leak_data(self):
        for mode in ("declined", "failed-start", "early-exit"):
            with self.subTest(mode=mode), self.assertRaises(login.LoginError) as failure:
                self.run_peer(mode)
            self.assertNotIn("synthetic-sensitive", str(failure.exception) + str(self.output))
            if mode == "declined":
                self.assertEqual(self.messages[-1]["method"], "account/login/cancel")

    def test_timeout_cancel_and_retry_release_the_outstanding_attempt(self):
        for mode, error in (("cancel", KeyboardInterrupt), ("retry", login.RetryLogin), ("timeout", login.LoginError)):
            with self.subTest(mode=mode), self.assertRaises(error):
                self.run_peer(mode, login_timeout=0.2)
            self.assertEqual(self.messages[-1]["method"], "account/login/cancel")
            self.assertEqual(self.messages[-1]["params"], {"loginId": "fixture-id"})

    def test_extended_console_keys_are_not_cancel_or_retry(self):
        from collections import deque
        from types import SimpleNamespace

        for prefix in ("\0", "\xe0"):
            for code in ("\x51", "\x52"):
                with self.subTest(prefix=ord(prefix), code=ord(code)):
                    keys = deque([prefix, code, "Q", "r", "Ｑ", "ｑ", "Ｒ", "ｒ", "Ｗ", "\x1b"])
                    crt = SimpleNamespace(kbhit=lambda: bool(keys), getwch=keys.popleft)
                    with (patch.object(login, "os", SimpleNamespace(name="nt")),
                          patch.object(sys.stdin, "isatty", return_value=True),
                          patch.dict(sys.modules, msvcrt=crt)):
                        self.assertEqual([login.console_key() for _ in range(10)],
                                         ["", "q", "r", "q", "q", "r", "r", "ｗ", "\x1b", ""])
                        keys.append("\xe0")
                        self.assertEqual(login.console_key(), "")  # lone Unicode character, no blocking read

    def test_only_complete_percent_escapes_and_fields_reach_the_console(self):
        for suffix in ("%", "%2", "%ZZ", "...", "&", "&not-a-field", "&hint=%FF"):
            with self.subTest(suffix=suffix):
                with self.assertRaises(login.LoginError):
                    self.run_peer("invalid-url", URL + suffix, login_timeout=0.25)
                self.assertNotIn(URL + suffix, self.output)
                self.assertEqual(self.messages[-1]["method"], "account/login/cancel")
        intact = URL + "&hint=hello%20world%25"
        self.run_peer("success", intact)
        self.assertIn(intact, self.output)

    def test_partial_or_ambiguous_official_url_is_not_displayed(self):
        endpoint, query = URL.split("?")
        for field in query.split("&"):
            key = field.partition("=")[0]
            for malformed in (query.replace(field, ""), query.replace(field, key + "="), query + "&" + field):
                with self.subTest(key=key), self.assertRaises(login.LoginError):
                    login.authorization_url(endpoint + "?" + malformed)
        for bad in (URL.replace("=S256", "=plain"), URL.replace("=code&", "=other&")):
            with self.assertRaises(login.LoginError):
                self.run_peer("invalid-url", bad, login_timeout=0.4)
            self.assertNotIn(bad, self.output)
        self.assertEqual(login.authorization_url(URL + "&extra=ignored"), URL + "&extra=ignored")

    def test_both_windows_google_probes_require_visible_authorization_fields(self):
        check = runpy.run_path(str(ROOT / "ci/ai-windows/login-probe.py"))["has_google_signin_url"]
        base = b"https://accounts.google.com/o/oauth2/v2/auth?"
        query = b"client_id=fixture&redirect_uri=example%3A%2Fcallback&response_type=code&scope=openid"
        url = base + query
        for valid in (url, url.replace(b"/v2/", b"/"), b"\x1b[31m" + url + b"\x1b[0m",
                      url[:55] + b"\r\n" + url[55:],
                      url[:48] + b"\r\n" + url[48:].replace(b"response_type=code&scope=openid",
                                                           b"scope=openid&response_type=code\r\nEnter code: ")):
            self.assertTrue(check(valid))
        for invalid in (b"https://accounts.google.com/", base, url.replace(b"=code&", b"=other&"),
                        b"\x1b]8;;" + url + b"\x1b\\Sign in\x1b]8;;\x1b\\"):
            self.assertFalse(check(invalid))
        for field in query.split(b"&"):
            for broken in (query.replace(field, b""), query + b"&" + field):
                self.assertFalse(check(base + broken))

    def test_codex_bat_waits_for_complete_visible_url_before_cancel(self):
        check = runpy.run_path(str(ROOT / "ci/ai-windows/login-probe.py"))["has_codex_signin_url"]
        url = URL.encode() + b"&inert=" + b"a" * 650
        prompt = "\r\n等待官方本机回调，最长 10 分钟。".encode()
        for width in (38, 58, 120, 512):
            wrapped = b"\r\n".join(url[i:i + width] for i in range(0, len(url), width))
            for end in range(1, len(wrapped) + 1):
                self.assertFalse(check(wrapped[:end], vars(login)))
            self.assertTrue(check(b"\x1b[33m" + wrapped + b"\x1b[0m" + prompt, vars(login)))
        for broken in (url + b"&state=duplicate", url + b"%2", url + b"&", url + b"...",
                       url.replace(b"%2Fcallback", b"%2Fmissing"),
                       b"\x1b]8;;" + url + b"\x1b\\Sign in\x1b]8;;\x1b\\"):
            self.assertFalse(check(broken + prompt, vars(login)))

    def test_google_probes_wait_for_visible_link_boundary_across_partial_reads(self):
        check = runpy.run_path(str(ROOT / "ci/ai-windows/login-probe.py"))["has_google_signin_url"]
        url = (b"https://accounts.google.com/o/oauth2/v2/auth?client_id=fixture&redirect_uri=example%3A%2Fcallback"
               b"&response_type=code&scope=openid%20profile%20email&state=inert")
        prompt = b"\r\nEnter code: "
        for width in (38, 58, 120, 512):
            wrapped = b"\r\n".join(url[i:i + width] for i in range(0, len(url), width))
            for end in range(1, len(wrapped) + 1):
                with self.subTest(width=width, end=end):
                    self.assertFalse(check(wrapped[:end], streaming=True))
            for boundary in (prompt, b"\n\n", b"\nCode: ", b"\r\nPaste code here: "):
                self.assertTrue(check(wrapped + boundary, streaming=True))
        for continuation in (b"https://example", b"urn:test"):
            wrapped = url + b"\r\n" + continuation
            self.assertFalse(check(wrapped, streaming=True))
            self.assertFalse(check(wrapped + b"&scope=duplicate" + prompt, streaming=True))
            self.assertTrue(check(wrapped + prompt, streaming=True))
        for broken in (url + b"\r\n&scope=duplicate", url + b"%2", url + b"&", url[:-5] + b"...",
                       url[:-5] + b"\xe2\x80\xa6", b"\x1b]8;;" + url + b"\x1b\\Sign in\x1b]8;;\x1b\\"):
            self.assertFalse(check(broken + prompt, streaming=True))

    def test_rejects_unexpected_issuer_and_callback(self):
        candidates = [URL + "&redirect_uri=", URL.replace("auth.openai.com", "example.test"), URL.replace("127.0.0.1", "example.test"),
                      URL.replace("/oauth/authorize", "/oauth/other"), URL.replace("1455", "0")]
        for url in candidates:
            with self.subTest(url=url), self.assertRaises(login.LoginError):
                self.run_peer("invalid-url", url)
            self.assertNotIn(url, self.output)
            self.assertEqual(self.messages[-1]["method"], "account/login/cancel")

    def test_retry_restarts_only_the_official_stdio_flow(self):
        with patch.object(login.sys.stdout, "isatty", return_value=True), \
                patch("builtins.print"), patch.object(login, "login_attempt", side_effect=[login.RetryLogin, None]) as run:
            self.assertEqual(login.main("pinned-codex"), 0)
        self.assertEqual(run.call_count, 2)
        for call in run.call_args_list:
            self.assertEqual(call.args[0], ["pinned-codex", "app-server", "--listen", "stdio://"])


if __name__ == "__main__":
    unittest.main()
