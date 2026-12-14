import pytest


@pytest.mark.django_db
@pytest.mark.disable_mocked_authentification_user
@pytest.mark.parametrize(
    "environment,expected_rule",
    [("prod", "Allow: /"), ("recette", "Disallow: /"), ("preprod", "Disallow: /")],
)
def test_robots_txt_disallows_everything_except_in_prod(client, settings, environment, expected_rule):
    settings.ENVIRONMENT = environment

    response = client.get("/robots.txt")

    assert response.status_code == 200
    assert response["Content-Type"] == "text/plain"
    assert response.content.decode() == f"User-agent: *\n{expected_rule}\n"
