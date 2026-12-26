"""Fake Directory API. A name starting FAIL is rejected, GARBLED returns bad data."""

from typing import Any

from fastapi import FastAPI, Response
from fastapi.responses import JSONResponse

app = FastAPI()
store: list[dict[str, Any]] = []


@app.post("/hospitals/")
async def create(payload: dict[str, Any]) -> Response:
    if payload["name"].startswith("FAIL"):
        return JSONResponse({"detail": "rejected"}, status_code=400)
    if payload["name"].startswith("GARBLED"):
        return Response("not json")
    record = {**payload, "id": len(store) + 1, "active": False}
    store.append(record)
    return JSONResponse(record)


@app.get("/hospitals/batch/{batch_id}")
async def list_batch(batch_id: str) -> list[dict[str, Any]]:
    return [r for r in store if r["creation_batch_id"] == batch_id]


@app.patch("/hospitals/batch/{batch_id}/activate")
async def activate(batch_id: str) -> dict[str, bool]:
    for record in await list_batch(batch_id):
        record["active"] = True
    return {"ok": True}


@app.delete("/hospitals/batch/{batch_id}")
async def delete(batch_id: str) -> dict[str, bool]:
    store[:] = [r for r in store if r["creation_batch_id"] != batch_id]
    return {"ok": True}
