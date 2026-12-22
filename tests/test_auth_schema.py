from dashboard import api


class RecordingCursor:
    def __init__(self):
        self.statements = []

    def execute(self, query, params=None):
        self.statements.append(" ".join(query.split()))


def test_ensure_auth_schema_creates_users_before_alter_and_is_idempotent():
    cursor = RecordingCursor()

    api._ensure_auth_schema(cursor)
    first_count = len(cursor.statements)
    api._ensure_auth_schema(cursor)

    statements = cursor.statements[:first_count]
    create_users_idx = next(
        i
        for i, sql in enumerate(statements)
        if sql.startswith("CREATE TABLE IF NOT EXISTS users (")
    )
    alter_indices = [
        i
        for i, sql in enumerate(statements)
        if sql.startswith("ALTER TABLE users ")
    ]
    index_idx = next(
        i
        for i, sql in enumerate(statements)
        if "users_google_sub_idx" in sql
    )
    sessions_idx = next(
        i
        for i, sql in enumerate(statements)
        if sql.startswith("CREATE TABLE IF NOT EXISTS user_sessions (")
    )
    audit_idx = next(
        i
        for i, sql in enumerate(statements)
        if sql.startswith("CREATE TABLE IF NOT EXISTS auth_audit_log (")
    )
    reset_idx = next(
        i
        for i, sql in enumerate(statements)
        if sql.startswith("CREATE TABLE IF NOT EXISTS password_reset_tokens (")
    )

    assert len(alter_indices) == 2
    assert all(create_users_idx < idx for idx in alter_indices)
    assert create_users_idx < index_idx
    assert create_users_idx < sessions_idx
    assert create_users_idx < reset_idx
    assert audit_idx >= 0
    assert cursor.statements[first_count:] == statements
