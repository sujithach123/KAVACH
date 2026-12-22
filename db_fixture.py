"""Isolate every test in a temp SQLite file or disposable PostgreSQL schema."""

import os
from contextlib import contextmanager
from uuid import uuid4


@contextmanager
def test_database(sqlite_url):
    pg_url = os.getenv("KAVACH_TEST_POSTGRES_URL")
    if not pg_url:
        yield sqlite_url
        return
    import psycopg
    from psycopg import sql
    from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

    # Require a URL and never drop existing schemas/databases.
    parts = urlsplit(pg_url)
    if parts.scheme not in ("postgres", "postgresql"):
        raise ValueError("KAVACH_TEST_POSTGRES_URL must be a PostgreSQL URL")
    schema = "kavach_test_" + uuid4().hex
    with psycopg.connect(pg_url, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            query = dict(parse_qsl(parts.query))
            query["options"] = f"-csearch_path={schema}"
            yield urlunsplit(parts._replace(query=urlencode(query)))
        finally:
            conn.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )
