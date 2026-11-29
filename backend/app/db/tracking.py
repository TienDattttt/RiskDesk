"""Launch the optional Compose tracking server on its own SQL Server database."""

import os
import sys

from app.db.bootstrap import ensure_database
from app.db.session import sql_server_url


def main() -> None:
    app_url = sql_server_url(os.environ["DATABASE_URL"])
    if not app_url.database:
        raise ValueError("DATABASE_URL must name the application database")
    tracking_url = app_url.set(database=f"{app_url.database}_mlflow")
    ensure_database(tracking_url)
    os.environ["MLFLOW_BACKEND_STORE_URI"] = tracking_url.render_as_string(hide_password=False)
    os.execvp("mlflow", ["mlflow", "server", *sys.argv[1:]])


if __name__ == "__main__":
    main()
