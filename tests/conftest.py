import pytest
from deskora import create_app


@pytest.fixture
def app(tmp_path):
    db_file = tmp_path / "test_deskora.db"
    application = create_app(
        "testing",
        test_config={
            "DATABASE": str(db_file),
            "SECRET_KEY": "test-secret",
        },
    )
    yield application


@pytest.fixture
def client(app):
    return app.test_client()


def login(client, email, password):
    return client.post(
        "/auth/login",
        data={"email": email, "password": password},
        follow_redirects=True,
    )
