"""Local sandbox API. Only the webhook route accepts Stripe input."""
import os
from contextlib import asynccontextmanager
from secrets import compare_digest

import psycopg
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .sandbox import approve, create_tables, receive, review


def postgres():
    # libpq reads PGHOST, PGDATABASE, PGUSER and PGPASSWORD.
    return psycopg.connect(connect_timeout=5, autocommit=True)


class Confirmation(BaseModel):
    confirm_event: str
    revision: str


def create_app(connect=postgres):
    @asynccontextmanager
    async def lifespan(app):
        app.state.secret = os.environ["STRIPE_WEBHOOK_SECRET"]
        app.state.token = os.environ["REVIEW_TOKEN"]
        if not app.state.secret or len(app.state.token) < 32 or not app.state.token.isascii():
            raise RuntimeError("Set a listener signing secret and a separate random review token")
        if app.state.secret == app.state.token:
            raise RuntimeError("Review and webhook credentials must differ")
        with connect() as db:
            create_tables(db)
        yield

    app = FastAPI(title="DisputeLens sandbox", lifespan=lifespan)

    @app.exception_handler(psycopg.Error)
    async def unavailable(request, exc):
        return JSONResponse({"detail": "Storage unavailable"}, status_code=503)

    def reviewer(authorization: str = Header(default="")):
        if not compare_digest(authorization.encode(), b"Bearer " + app.state.token.encode()):
            raise HTTPException(401, "Reviewer token required")

    def ingest(raw, signature):
        try:
            with connect() as db:
                return {"status": receive(db, raw, signature, app.state.secret)}
        except (ValueError, KeyError, TypeError, AttributeError, IndexError):
            raise HTTPException(400, "Invalid sandbox event") from None

    @app.post("/stripe")
    async def webhook(request: Request):
        raw = bytearray()
        async for part in request.stream():
            if len(raw) + len(part) > 1048576:
                raise HTTPException(413, "Payload too large")
            raw.extend(part)
        return await run_in_threadpool(ingest, bytes(raw), request.headers.get("stripe-signature", ""))

    @app.get("/reviews", dependencies=[Depends(reviewer)])
    def queue():
        with connect() as db:
            rows = db.execute("SELECT event,dispute,reason FROM sandbox_reviews ORDER BY event")
            return [dict(event=e, dispute=d, reason=r) for e, d, r in rows]

    @app.get("/reviews/{event}", dependencies=[Depends(reviewer)])
    def inspect(event: str):
        with connect() as db:
            try:
                return review(db, event)
            except ValueError:
                raise HTTPException(404, "Review unavailable") from None

    @app.post("/reviews/{event}/approve", dependencies=[Depends(reviewer)])
    def confirm(event: str, body: Confirmation):
        if body.confirm_event != event:
            raise HTTPException(400, "Confirm the event you reviewed")
        with connect() as db:
            try:
                recorded = approve(db, event, body.revision)
            except ValueError:
                raise HTTPException(404, "Review unavailable") from None
            if not recorded:
                raise HTTPException(409, "Case changed, already approved or requires a specialist")
            return {"state": "approved", "event": event}

    return app


app = create_app()
