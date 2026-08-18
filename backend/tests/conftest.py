"""Shared pytest setup: load backend/.env so tests read credentials from
environment variables instead of hardcoding them."""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def mysql_cfg():
    """Direct (non-proxy) read-only MySQL config sourced from env."""
    import pymysql
    return dict(
        host=os.environ["MYSQL_HOST"],
        port=int(os.environ.get("MYSQL_PORT", "3306")),
        user=os.environ["MYSQL_USER"],
        password=os.environ["MYSQL_PASSWORD"],
        database=os.environ["MYSQL_DB"],
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=20,
    )
