"""Offline unit tests for sponsor wrappers, key management, and verification."""
from types import SimpleNamespace

import pytest

from app.sponsors import (
    apply_sponsor_keys,
    ask_nosana,
    ask_qwen,
    is_configured,
    run_daytona_code,
    verify_all_sponsors,
    verify_alook,
    verify_daytona,
    verify_nosana,
    verify_qwen,
)


class _FakeSandboxProcess:
    def __init__(self, result: str = "ok", should_fail: bool = False):
        self._result = result
        self._should_fail = should_fail
        self.ran_code = None

    def code_run(self, code: str):
        self.ran_code = code
        if self._should_fail:
            raise RuntimeError("sandbox boom")
        return SimpleNamespace(result=self._result)


class _FakeSandbox:
    def __init__(self, result: str = "ok", should_fail: bool = False):
        self.process = _FakeSandboxProcess(result=result, should_fail=should_fail)


class _FakeDaytonaV0:
    def __init__(self, sandbox: _FakeSandbox):
        self._sandbox = sandbox
        self.created = 0
        self.deleted = 0

    def create(self):
        self.created += 1
        return self._sandbox

    def delete(self, sandbox):
        assert sandbox is self._sandbox
        self.deleted += 1


class _FakeDaytonaClient:
    def __init__(self, sandbox: _FakeSandbox):
        self.v0 = _FakeDaytonaV0(sandbox)


def test_is_configured_rejects_placeholders(monkeypatch):
    monkeypatch.setenv("TEST_KEY", "paste-your-key")
    assert is_configured("TEST_KEY") is False
    monkeypatch.setenv("TEST_KEY", "real-key-123")
    assert is_configured("TEST_KEY") is True


def test_daytona_deletes_sandbox_on_success():
    sb = _FakeSandbox(result='  [{"id":"opp-001"}]  ')
    client = _FakeDaytonaClient(sb)
    out = run_daytona_code("print(1)", client_factory=lambda: client)
    assert out == '[{"id":"opp-001"}]'
    assert client.v0.created == 1
    assert client.v0.deleted == 1


def test_daytona_deletes_sandbox_on_exception():
    sb = _FakeSandbox(should_fail=True)
    client = _FakeDaytonaClient(sb)
    with pytest.raises(RuntimeError, match="sandbox boom"):
        run_daytona_code("raise RuntimeError()", client_factory=lambda: client)
    assert client.v0.created == 1
    assert client.v0.deleted == 1


def test_ask_qwen_uses_openai_compatible_interface():
    class FakeCompletions:
        def create(self, model, messages):
            assert model
            assert len(messages) == 2
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="Hello student!"))]
            )

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions()))
    assert ask_qwen("hi", client_factory=lambda: fake_client) == "Hello student!"


def test_ask_nosana_returns_none_when_model_unset(monkeypatch):
    monkeypatch.delenv("NOSANA_MODEL", raising=False)
    monkeypatch.delenv("NOSANA_API_KEY", raising=False)
    assert ask_nosana("hi") is None


def test_apply_sponsor_keys_masks_secrets_and_persists_env(tmp_path, monkeypatch):
    monkeypatch.delenv("QWEN_API_KEY", raising=False)
    monkeypatch.delenv("DAYTONA_API_KEY", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("# comment\nQWEN_API_KEY=paste-your-key\n", encoding="utf-8")

    status = apply_sponsor_keys(
        {
            "QWEN_API_KEY": "sk-secret-abcd1234",
            "DAYTONA_API_KEY": "paste-ignore-me",
        },
        persist_to_env=True,
        env_path=env_file,
    )
    assert status["qwen"]["ready"] is True
    assert status["qwen"]["masked_key"] == "****1234"
    assert "sk-secret-abcd1234" not in str(status)
    assert status["daytona"]["ready"] is False

    written = env_file.read_text(encoding="utf-8")
    assert "QWEN_API_KEY=sk-secret-abcd1234" in written
    assert "paste-ignore-me" not in written


def test_verify_sponsors_live_and_missing_states(monkeypatch):
    monkeypatch.delenv("QWEN_API_KEY", raising=False)
    monkeypatch.delenv("DAYTONA_API_KEY", raising=False)
    monkeypatch.delenv("NOSANA_API_KEY", raising=False)
    monkeypatch.delenv("NOSANA_MODEL", raising=False)

    assert verify_qwen().status == "missing"
    assert verify_daytona().status == "missing"
    assert verify_nosana().status == "missing"

    class FakeCompletions:
        def __init__(self, text):
            self._text = text

        def create(self, model, messages):
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self._text))])

    fake_qwen = lambda: SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions("QWEN_OK")))
    fake_nosana = lambda: SimpleNamespace(chat=SimpleNamespace(completions=FakeCompletions("NOSANA_OK")))
    sb = _FakeSandbox(result="DAYTONA_OK Linux 6.1")
    fake_daytona_client = _FakeDaytonaClient(sb)

    monkeypatch.setenv("NOSANA_MODEL", "meta-llama/Llama-3.1-8B-Instruct")
    res = verify_all_sponsors(
        qwen_factory=fake_qwen,
        daytona_factory=lambda: fake_daytona_client,
        nosana_factory=fake_nosana,
        http_get=lambda url, timeout=2.5: SimpleNamespace(status_code=200),
    )
    assert res.verified_count == 4
    assert res.total == 4
    assert fake_daytona_client.v0.deleted == 1

    # Unreachable Alook returns helpful fix hint
    down = verify_alook(http_get=lambda url, timeout=2.5: (_ for _ in ()).throw(ConnectionError("refused")))
    assert down.status == "unreachable"
    assert "onboard" in (down.fix_hint or "")
