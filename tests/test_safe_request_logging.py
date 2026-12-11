import logging

from fastapi.testclient import TestClient


def test_request_logs_never_include_query_string_values(caplog):
    import main

    assert logging.getLogger("uvicorn.access").disabled is True
    secret_email = "private-candidate@example.test"
    secret_message = "private-message-marker-12345"

    with caplog.at_level(logging.INFO, logger="tech_talent_usa"):
        with TestClient(main.app) as client:
            response = client.get(
                "/?email=" + secret_email + "&message=" + secret_message
            )

    assert response.status_code == 200
    assert secret_email not in caplog.text
    assert secret_message not in caplog.text
    assert "http_request method=GET route=/" in caplog.text
