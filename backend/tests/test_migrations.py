from io import StringIO
from pathlib import Path

from alembic import command
from alembic.config import Config


def test_offline_upgrade_with_empty_revision_history_has_no_ddl(tmp_path):
    output = StringIO()
    config = Config(Path(__file__).resolve().parents[1] / "alembic.ini", output_buffer=output)
    config.set_main_option("version_locations", str(tmp_path))

    command.upgrade(config, "head", sql=True)

    assert output.getvalue() == ""
