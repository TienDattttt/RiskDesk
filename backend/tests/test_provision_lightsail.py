"""Unit tests for Lightsail SQL Server least-privilege principal provisioning."""

import pytest

from app.db.provision_lightsail import (
    build_principal_statements,
    quote_tsql_literal,
    validate_identifier,
)


@pytest.mark.parametrize("name", ["fin_distress", "riskdesk_migrator", "riskdesk_app", "_db1"])
def test_validate_identifier_accepts_safe_names(name):
    assert validate_identifier(name) == name


@pytest.mark.parametrize("bad", ["", "bad]name", "a; DROP TABLE users", "1starts_digit", "has space", "a" * 65])
def test_validate_identifier_rejects_injection(bad):
    with pytest.raises(ValueError):
        validate_identifier(bad)


def test_quote_tsql_literal_escapes_single_quotes():
    assert quote_tsql_literal("p'a'ss") == "N'p''a''ss'"


def test_build_principal_statements_grants_least_privilege_roles():
    master_sql, db_sql = build_principal_statements(
        "fin_distress",
        "riskdesk_migrator",
        "MigratorPass123!A'B",
        "riskdesk_app",
        "AppRuntimePass456!C",
    )
    master_joined = "\n".join(master_sql)
    db_joined = "\n".join(db_sql)

    assert "CREATE LOGIN [riskdesk_migrator]" in master_joined
    assert "CREATE LOGIN [riskdesk_app]" in master_joined
    assert "N'MigratorPass123!A''B'" in master_joined
    assert "CHECK_POLICY = ON" in master_joined
    assert "DEFAULT_DATABASE = [fin_distress]" in master_joined
    assert "sysadmin" not in master_joined.lower()
    assert "serveradmin" not in master_joined.lower()

    assert "CREATE USER [riskdesk_migrator] FOR LOGIN [riskdesk_migrator]" in db_joined
    assert "ALTER ROLE [db_owner] ADD MEMBER [riskdesk_migrator]" in db_joined
    assert "CREATE USER [riskdesk_app] FOR LOGIN [riskdesk_app]" in db_joined
    assert "ALTER ROLE [db_datareader] ADD MEMBER [riskdesk_app]" in db_joined
    assert "ALTER ROLE [db_datawriter] ADD MEMBER [riskdesk_app]" in db_joined
    assert "ALTER ROLE [db_owner] ADD MEMBER [riskdesk_app]" not in db_joined
    assert "db_ddladmin" not in db_joined.lower()


@pytest.mark.parametrize(
    "migrator_login, migrator_pw, app_login, app_pw",
    [
        ("riskdesk_migrator", "short", "riskdesk_app", "LongValidPass123!"),
        ("riskdesk_migrator", "LongValidPass123!", "riskdesk_app", ""),
        ("riskdesk_migrator", "IdenticalPass123!", "riskdesk_app", "IdenticalPass123!"),
        ("same_login", "MigratorPass123!", "same_login", "AppRuntimePass456!"),
    ],
)
def test_build_principal_statements_rejects_weak_or_conflicting_credentials(
    migrator_login, migrator_pw, app_login, app_pw,
):
    with pytest.raises(ValueError):
        build_principal_statements("fin_distress", migrator_login, migrator_pw, app_login, app_pw)


def test_build_principal_statements_relinks_orphaned_users_after_restore():
    _, db_sql = build_principal_statements(
        "fin_distress",
        "riskdesk_migrator",
        "MigratorPass123!A",
        "riskdesk_app",
        "AppRuntimePass456!B",
    )
    db_joined = "\n".join(db_sql)
    assert "ALTER USER [riskdesk_migrator] WITH LOGIN = [riskdesk_migrator]" in db_joined
    assert "ALTER USER [riskdesk_app] WITH LOGIN = [riskdesk_app]" in db_joined
