import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

PLAYGROUND_ROOT = Path(__file__).parents[4] / "playground"
# The variables of the configuration below, removed from the environment so a value set on the machine running the tests cannot hide a failure.
TEST_VARIABLES = ("AUTH_PLAYGROUND_URL", "AUTH_SSO_CLIENT_SECRET", "OPENGATELLM_URL")
CONFIG_FILE_SSO = """
dependencies:
  redis:
    url: redis://localhost:6379
settings:
  auth_login_type: oidc
  auth_sso_oidc_issuer_url: https://issuer.example.com
  auth_sso_logout_redirect_uri: https://playground.example.com/logout
  auth_sso_client_id: client
  auth_sso_client_secret: ${AUTH_SSO_CLIENT_SECRET}
  auth_playground_url: ${AUTH_PLAYGROUND_URL}
  playground_opengatellm_url: ${OPENGATELLM_URL:-http://api:8000}
"""
IMPORT_CONFIGURATION = "import app.core.configuration"
LOAD_SETTINGS_LOGIN_OIDC = "from app.core.configuration import get_settings_login_oidc; print(get_settings_login_oidc().auth_playground_url)"


@pytest.fixture
def run_in_playground(tmp_path):
    def run(program: str, config: str, **variables: str) -> subprocess.CompletedProcess:
        config_file = tmp_path / "config.yml"
        config_file.write_text(config)
        # A fresh interpreter with the playground as working directory, the way `reflex export` and the container entrypoint run it.
        environment = {key: value for key, value in os.environ.items() if key not in TEST_VARIABLES}
        environment.update({"CONFIG_FILE": str(config_file), **variables})

        return subprocess.run([sys.executable, "-c", program], cwd=PLAYGROUND_ROOT, env=environment, capture_output=True, text=True)

    return run


class TestPlaygroundConfiguration:
    def test_should_build_the_application_configuration_without_the_run_time_variables(self, run_in_playground):
        # Arrange & Act
        result = run_in_playground(IMPORT_CONFIGURATION, CONFIG_FILE_SSO)

        # Assert
        assert result.returncode == 0, result.stderr

    def test_should_stop_the_application_configuration_on_a_missing_variable_it_reads(self, run_in_playground):
        # Arrange
        config = CONFIG_FILE_SSO.replace("${OPENGATELLM_URL:-http://api:8000}", "${OPENGATELLM_URL}")

        # Act
        result = run_in_playground(IMPORT_CONFIGURATION, config)

        # Assert
        assert result.returncode != 0
        assert "OPENGATELLM_URL" in result.stderr

    def test_should_stop_the_settings_login_oidc_on_a_missing_variable(self, run_in_playground):
        # Arrange & Act
        result = run_in_playground(LOAD_SETTINGS_LOGIN_OIDC, CONFIG_FILE_SSO, AUTH_SSO_CLIENT_SECRET="3VJJvfX1")

        # Assert
        assert result.returncode != 0
        assert "AUTH_PLAYGROUND_URL" in result.stderr
        assert "3VJJvfX1" not in result.stderr

    def test_should_load_the_settings_login_oidc_from_the_environment(self, run_in_playground):
        # Arrange & Act
        result = run_in_playground(
            LOAD_SETTINGS_LOGIN_OIDC,
            CONFIG_FILE_SSO,
            AUTH_SSO_CLIENT_SECRET="3VJJvfX1",
            AUTH_PLAYGROUND_URL="https://playground.example.com",
        )

        # Assert
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == "https://playground.example.com"


PLANS_MODELS_IMPORT = "import json; from app.features.plans.models import format_plan, parse_limit, policies_payload, remove_policy, upsert_policy"


class TestPlansHelpers:
    def test_should_parse_an_empty_limit_as_unlimited_when_the_input_is_cleared(self, run_in_playground):
        # Arrange
        program = PLANS_MODELS_IMPORT + "; print(json.dumps([parse_limit(''), parse_limit(None), parse_limit('12'), parse_limit('0')]))"

        # Act
        result = run_in_playground(program, CONFIG_FILE_SSO)

        # Assert
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout) == [None, None, 12, 0]

    def test_should_name_and_sort_policies_by_router_when_formatting_a_plan(self, run_in_playground):
        # Arrange
        program = (
            PLANS_MODELS_IMPORT
            + """
plan = {"id": 1, "name": "p", "created": 0, "updated": 0, "policies": [
    {"router_id": 2, "tpm": None, "tpd": None, "rpm": 5, "rpd": None},
    {"router_id": 1, "tpm": 1, "tpd": None, "rpm": None, "rpd": None}]}
formatted = format_plan(plan, {2: "b", 1: "a"})
print(json.dumps([policy["router"] for policy in formatted.policies] + [formatted.policies[0]["tpm"]] + [formatted.policies[1]["tpm"]]))
"""
        )

        # Act
        result = run_in_playground(program, CONFIG_FILE_SSO)

        # Assert
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout) == ["a", "b", 1, None]

    def test_should_label_a_policy_with_its_router_id_when_the_router_is_unknown(self, run_in_playground):
        # Arrange
        program = (
            PLANS_MODELS_IMPORT
            + """
plan = {"id": 1, "name": "p", "created": 0, "updated": 0, "policies": [{"router_id": 9, "tpm": None, "tpd": None, "rpm": None, "rpd": None}]}
policy = format_plan(plan, {}).policies[0]
print(json.dumps([policy["router"], policy["router_id"]]))
"""
        )

        # Act
        result = run_in_playground(program, CONFIG_FILE_SSO)

        # Assert
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout) == ["#9", 9]

    def test_should_replace_the_policy_of_the_same_router_when_upserting(self, run_in_playground):
        # Arrange
        program = (
            PLANS_MODELS_IMPORT
            + """
original = [{"router_id": 1, "tpm": None, "tpd": None, "rpm": 5, "rpd": None}]
same = upsert_policy(original, {"router_id": 1, "tpm": None, "tpd": None, "rpm": 7, "rpd": None})
other = upsert_policy(original, {"router_id": 2, "tpm": None, "tpd": None, "rpm": 7, "rpd": None})
print(json.dumps([len(same), same[0]["rpm"], len(other), len(original), original[0]["rpm"]]))
"""
        )

        # Act
        result = run_in_playground(program, CONFIG_FILE_SSO)

        # Assert
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout) == [1, 7, 2, 1, 5]

    def test_should_keep_the_other_policies_when_removing_one(self, run_in_playground):
        # Arrange
        program = (
            PLANS_MODELS_IMPORT
            + """
r1 = {"router_id": 1, "tpm": None, "tpd": None, "rpm": None, "rpd": None}
r2 = {"router_id": 2, "tpm": None, "tpd": None, "rpm": None, "rpd": None}
print(json.dumps([remove_policy([r1, r2], 1) == [r2], remove_policy([r1], 1)]))
"""
        )

        # Act
        result = run_in_playground(program, CONFIG_FILE_SSO)

        # Assert
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout) == [True, []]

    def test_should_send_only_api_fields_when_building_the_policies_payload(self, run_in_playground):
        # Arrange
        program = (
            PLANS_MODELS_IMPORT
            + """
policies = [{"router_id": 1, "router": "a", "tpm": None, "tpd": 3, "rpm": 4, "rpd": None}]
print(json.dumps(policies_payload(policies)))
"""
        )

        # Act
        result = run_in_playground(program, CONFIG_FILE_SSO)

        # Assert
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout) == [{"router_id": 1, "tpm": None, "tpd": 3, "rpm": 4, "rpd": None}]


class TestPlansPage:
    def test_should_register_the_plans_route_when_the_page_is_not_disabled(self, run_in_playground):
        # Arrange & Act
        result = run_in_playground("from app.app import app; print(sorted(app._unevaluated_pages))", CONFIG_FILE_SSO)

        # Assert
        assert result.returncode == 0, result.stderr
        assert "plans" in result.stdout

    def test_should_not_register_the_plans_route_when_the_page_is_disabled(self, run_in_playground):
        # Arrange
        config = CONFIG_FILE_SSO + "  playground_disabled_pages: [plans]\n"

        # Act
        result = run_in_playground("from app.app import app; print(sorted(app._unevaluated_pages))", config)

        # Assert
        assert result.returncode == 0, result.stderr
        assert "plans" not in result.stdout
        assert "roles" in result.stdout
