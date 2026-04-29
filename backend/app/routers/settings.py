"""Settings API: keys, models, resume upload, gmail."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from ..deps import get_cycle_service
from ..schemas import SettingsResponse, UpdateKeysRequest, UpdateModelsRequest
from ..services import settings_store
from ..services.cycle_service import CycleService

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("", response_model=SettingsResponse)
def get_settings():
    return settings_store.redacted()


@router.put("/keys", response_model=SettingsResponse)
def put_keys(payload: UpdateKeysRequest):
    settings_store.update_keys(payload.model_dump(exclude_none=True))
    return settings_store.redacted()


@router.put("/models", response_model=SettingsResponse)
def put_models(payload: UpdateModelsRequest):
    settings_store.update_models(payload.model_dump(exclude_none=True))
    return settings_store.redacted()


@router.post("/resume", response_model=SettingsResponse)
async def upload_resume(
    file: UploadFile = File(...),
    cycle_service: CycleService = Depends(get_cycle_service),
):
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="resume must be a .pdf file")
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty file")
    settings_store.save_resume(data, filename=file.filename or "resume.pdf")
    cycle_service.reload_resume()
    return settings_store.redacted()


@router.get("/gmail")
def gmail_status():
    return settings_store.gmail_status()


@router.post("/gmail/credentials", response_model=SettingsResponse)
async def upload_gmail_credentials(file: UploadFile = File(...)):
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="empty file")
    settings_store.save_credentials_json(data)
    return settings_store.redacted()


@router.delete("/gmail", response_model=SettingsResponse)
def disconnect_gmail():
    settings_store.delete_token()
    return settings_store.redacted()
