"""One connection pool for the app. `with pool.connection() as conn:` is one transaction:
it commits when the block ends and rolls back if it raises."""
import os

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

pool = ConnectionPool(
    os.environ["DATABASE_URL"],
    min_size=0,  # hold no idle connection, so Neon can suspend and the free compute hours last
    max_size=5,
    max_idle=60,
    # prepare_threshold=None: no server-side prepared statements, which a pooled (PgBouncer) URL can break.
    kwargs={"row_factory": dict_row, "prepare_threshold": None},
    open=True,
)
