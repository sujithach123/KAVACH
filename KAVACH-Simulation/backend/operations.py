"""Compose the authoritative V2 operational router."""

from fastapi import APIRouter

from . import (
    operations_programmes,
    operations_bookings,
    operations_stock,
    operations_pickup,
    operations_reports,
)


def operational_router(db, auth):
    router = APIRouter(prefix="/api/v2", tags=["programme operations"])
    for domain in (
        operations_programmes,
        operations_bookings,
        operations_stock,
        operations_pickup,
        operations_reports,
    ):
        domain.register_routes(router, db, auth)
    return router
