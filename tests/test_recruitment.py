import importlib
import os
from pathlib import Path

def test_recruitment_store_is_separate_and_initializes(tmp_path, monkeypatch):
    monkeypatch.setenv("RECRUITMENT_TOKEN_PEPPER", "test-only-pepper-value-0123456789abcdef")
    db = tmp_path / "recruitment-test.sqlite3"
    monkeypatch.setenv("RECRUITMENT_DATABASE_PATH", str(db))
    import recruitment
    importlib.reload(recruitment)
    recruitment.init_recruitment_store()
    assert db.exists()
    with recruitment.connect() as conn:
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"recruiters", "jobs", "applications", "candidate_report_tokens", "recruitment_audit"} <= names
    assert "enquiries" not in names

def test_password_hash_uses_salt_and_verifies(tmp_path, monkeypatch):
    monkeypatch.setenv("RECRUITMENT_TOKEN_PEPPER", "test-only-pepper-value-0123456789abcdef")
    monkeypatch.setenv("RECRUITMENT_DATABASE_PATH", str(tmp_path / "auth.sqlite3"))
    import recruitment
    importlib.reload(recruitment)
    hashed = recruitment.hash_secret("Correct-Horse-Battery-123!")
    assert hashed != "Correct-Horse-Battery-123!"
    assert recruitment.verify_secret("Correct-Horse-Battery-123!", hashed)
    assert not recruitment.verify_secret("wrong-password", hashed)

def test_report_token_is_hmac_digest(tmp_path, monkeypatch):
    monkeypatch.setenv("RECRUITMENT_TOKEN_PEPPER", "test-only-pepper-value-0123456789abcdef")
    monkeypatch.setenv("RECRUITMENT_DATABASE_PATH", str(tmp_path / "token.sqlite3"))
    import recruitment
    importlib.reload(recruitment)
    token = "a-random-private-token"
    assert recruitment.token_digest(token) != token
    assert recruitment.token_digest(token) == recruitment.token_digest(token)


def test_postgres_schema_uses_postgres_binary_and_identity_types(monkeypatch):
    monkeypatch.delenv("RECRUITMENT_DATABASE_URL", raising=False)
    import recruitment
    importlib.reload(recruitment)
    schema = recruitment.postgres_schema_sql()
    assert "BIGSERIAL PRIMARY KEY" in schema
    assert "resume_bytes BYTEA NOT NULL" in schema
    assert "AUTOINCREMENT" not in schema
    assert " BLOB " not in schema


def test_postgres_row_compatibility_supports_named_and_numeric_indexes():
    import recruitment
    row = recruitment.HybridRow([("id", 7), ("email", "owner@example.com")])
    assert row["id"] == 7
    assert row[0] == 7
    assert row[1] == "owner@example.com"


def test_postgres_schema_uses_bigint_for_foreign_keys(monkeypatch):
    monkeypatch.delenv("RECRUITMENT_DATABASE_URL", raising=False)
    import recruitment
    importlib.reload(recruitment)
    schema = recruitment.postgres_schema_sql()
    assert "recruiter_id BIGINT NOT NULL REFERENCES recruiters(id)" in schema
    assert "job_id BIGINT NOT NULL REFERENCES jobs(id)" in schema
    assert "application_id BIGINT NOT NULL REFERENCES applications(id)" in schema
    assert "created_by BIGINT NOT NULL REFERENCES recruiters(id)" in schema


def test_recruitment_health_reports_configured_backend(tmp_path, monkeypatch):
    monkeypatch.setenv("RECRUITMENT_DATABASE_PATH", str(tmp_path / "health.sqlite3"))
    monkeypatch.delenv("RECRUITMENT_DATABASE_URL", raising=False)
    import recruitment
    importlib.reload(recruitment)
    assert recruitment.recruitment_health()["store"] == "isolated_local_sqlite"
    assert recruitment.recruitment_health()["persistent_storage_configured"] is False
    assert recruitment.recruitment_health()["real_candidate_data_enabled"] is False


def test_postgres_connection_translates_qmark_placeholders():
    import recruitment

    class FakeConnection:
        def __init__(self):
            self.call = None

        def execute(self, statement, params):
            self.call = (statement, params)
            return "cursor"

    raw = FakeConnection()
    wrapped = recruitment.PostgresConnection(raw)
    result = wrapped.execute("SELECT * FROM jobs WHERE id=? AND status=?", (9, "published"))
    assert result == "cursor"
    assert raw.call == ("SELECT * FROM jobs WHERE id=%s AND status=%s", (9, "published"))


def test_postgres_schema_contains_no_sqlite_only_ddl(monkeypatch):
    monkeypatch.delenv("RECRUITMENT_DATABASE_URL", raising=False)
    import recruitment
    importlib.reload(recruitment)
    schema = recruitment.postgres_schema_sql().upper()
    assert "AUTOINCREMENT" not in schema
    assert " BLOB" not in schema
    assert "INTEGER PRIMARY KEY" not in schema
    assert "PRAGMA" not in schema


def test_render_production_refuses_ephemeral_sqlite(tmp_path, monkeypatch):
    monkeypatch.setenv("RECRUITMENT_TOKEN_PEPPER", "test-only-pepper-value-0123456789abcdef")
    monkeypatch.setenv("RECRUITMENT_DATABASE_PATH", str(tmp_path / "must-not-use.sqlite3"))
    monkeypatch.setenv("RENDER_SERVICE_ID", "srv-test-production")
    monkeypatch.delenv("RECRUITMENT_DATABASE_URL", raising=False)
    import recruitment
    importlib.reload(recruitment)
    import pytest
    with pytest.raises(RuntimeError, match="RECRUITMENT_DATABASE_URL is required on Render"):
        recruitment.init_recruitment_store()
