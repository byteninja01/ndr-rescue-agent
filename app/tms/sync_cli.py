"""CLI for `make sync`: ingests open NDRs from the configured TMS sandbox."""

import asyncio
import json
import sys

from app.core.config import get_settings
from app.models.base import get_session_factory
from app.tms.client import TMSClient
from app.tms.ingestion import ensure_tenant, sync_open_ndrs


async def _run() -> int:
    settings = get_settings()
    if not settings.TMS_API_KEY:
        print("ERROR: TMS_API_KEY is not set in .env", file=sys.stderr)
        return 1

    session_factory = get_session_factory(settings.DATABASE_URL)
    client = TMSClient(base_url=settings.TMS_BASE_URL, api_key=settings.TMS_API_KEY)

    with session_factory() as db:
        tenant = ensure_tenant(db, settings.TMS_API_KEY, settings.DATA_ENCRYPTION_KEY, name="sandbox")
        result = await sync_open_ndrs(db, client, tenant, settings.DATA_ENCRYPTION_KEY)

    print(
        json.dumps(
            {
                "complete": result.complete,
                "partial": result.partial,
                "pages_fetched": result.pages_fetched,
                "pages_failed": result.pages_failed,
                "ndrs_upserted": result.ndrs_upserted,
                "ndrs_created": result.ndrs_created,
                "retries": result.retries,
                "duration_sec": result.duration_sec,
                "error": result.error,
            },
            indent=2,
        )
    )
    return 0 if result.complete else 2


def main() -> None:
    """Entrypoint for python -m app.tms.sync_cli."""
    raise SystemExit(asyncio.run(_run()))


if __name__ == "__main__":
    main()
