"""Retire the accounts and model entry created by legacy demo setup."""

from alembic import op


revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        UPDATE users SET is_active = 0, auth_version = auth_version + 1
        WHERE is_active = 1 AND (
            (email = 'admin@example.test' AND full_name = N'Quản trị viên mẫu') OR
            (email = 'analyst@example.test' AND full_name = N'Chuyên viên phân tích mẫu') OR
            (email = 'viewer@example.test' AND full_name = N'Người xem mẫu')
        )
    """)
    op.execute("""
        DELETE FROM model_versions
        WHERE version = 'demo-v1' AND stage = 'development'
          AND artifact_path = 'demo/financial-distress.joblib'
    """)


def downgrade() -> None:
    # Keep legacy demo credentials disabled after an application rollback.
    pass
