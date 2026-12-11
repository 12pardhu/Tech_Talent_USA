from fastapi.testclient import TestClient


def test_recruiter_password_recovery_requires_key_and_revokes_sessions(tmp_path, monkeypatch):
    import main
    import recruitment

    monkeypatch.setattr(recruitment, "DB_PATH", str(tmp_path / "recruitment.sqlite3"))
    monkeypatch.setattr(recruitment, "TOKEN_PEPPER", "unit-test-token-pepper-value-at-least-32-chars")
    monkeypatch.setattr(main, "SQLITE_PATH", str(tmp_path / "enquiries.sqlite3"))
    monkeypatch.setattr(main, "DATABASE_URL", None)
    monkeypatch.setenv("RECRUITMENT_SETUP_KEY", "test-setup-key-value-123456")
    monkeypatch.setenv("RECRUITMENT_RECOVERY_KEY", "test-recovery-key-value-123456789")
    monkeypatch.setenv("RECRUITMENT_STAGING_MODE", "true")

    with TestClient(main.app, base_url="https://techtalentusa.com",
                    headers={"Origin": "https://techtalentusa.com"}) as client:
        created = client.post("/api/v1/recruitment/setup", json={
            "email": "admin@example.com",
            "password": "Initial-Password-123!",
            "setup_key": "test-setup-key-value-123456",
        })
        assert created.status_code == 200
        login = client.post("/api/v1/recruitment/login", json={
            "email": "admin@example.com", "password": "Initial-Password-123!"
        })
        assert login.status_code == 200
        assert "access_token" not in login.json()
        assert "httponly" in login.headers.get("set-cookie", "").lower()

        denied = client.post("/api/v1/recruitment/recover", json={
            "email": "admin@example.com",
            "password": "Replacement-Password-456!",
            "recovery_key": "incorrect-recovery-key-value-123456",
        })
        assert denied.status_code == 403

        recovered = client.post("/api/v1/recruitment/recover", json={
            "email": "admin@example.com",
            "password": "Replacement-Password-456!",
            "recovery_key": "test-recovery-key-value-123456789",
        })
        assert recovered.status_code == 200
        assert client.get("/api/v1/recruitment/recruiter/me").status_code == 401
        assert client.post("/api/v1/recruitment/login", json={
            "email": "admin@example.com", "password": "Initial-Password-123!"
        }).status_code == 401
        assert client.post("/api/v1/recruitment/login", json={
            "email": "admin@example.com", "password": "Replacement-Password-456!"
        }).status_code == 200
