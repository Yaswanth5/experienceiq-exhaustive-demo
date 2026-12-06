"""Create a run from this computer: python -m backend.create_run --sessions 20

Prints the run token once. There is no web address that creates runs.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import DatabaseError

from backend.config import get_settings
from backend.database.engine import create_database_engine, create_session_factory
from backend.tracking.runs import create_run


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.create_run")
    parser.add_argument("--sessions", type=int, required=True, help="1 to 1000")
    parser.add_argument("--hours", type=float, default=2.0, help="token life, at most 24")
    options = parser.parse_args(arguments)

    path = get_settings().database_path
    if not path.is_file():  # opening a missing file would create it
        print("No database found. Nothing was created.", file=sys.stderr)
        return 1
    engine = create_database_engine(path)
    try:
        run = create_run(
            create_session_factory(engine),
            options.sessions,
            timedelta(hours=options.hours),
            datetime.now(UTC),
        )
    except (ValueError, OverflowError):
        print("Use 1 to 1000 sessions, and more than 0 to 24 hours.", file=sys.stderr)
        return 2
    except DatabaseError:
        print("Database not ready. Nothing was created.", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print(
        json.dumps(
            {
                "data_class": "simulated",
                "run_id": run.run_id,
                "run_token": run.token,
                "expires_at": run.expires_at.isoformat(),
                "session_ids": run.session_ids,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
