from fastapi import FastAPI
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from codesense.db import engine

app = FastAPI(title="CodeSense API")

@app.get("/health")
def health() -> dict[str, str]:
    return {"status":"ok"}

@app.get("/ready")
def ready() -> dict[str, str]:
    try:
        with engine.connect() as connection:
            connection.execute(text('SELECT 1'))
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Database Unavailable!") from exc
    return {'ready':'ok'}

from codesense.routes import router
app.include_router(router)
