import secrets
from typing import Annotated

from fastapi import Depends, Header, HTTPException

from app.config import Settings, get_settings


def check_api_key(api_key: str | None, settings: Settings) -> None:
    if api_key is not None and any(
        secrets.compare_digest(api_key, valid) for valid in settings.api_key_list
    ):
        return
    raise HTTPException(status_code=401, detail="API key ausente ou inválida")


def require_api_key(
    x_api_key: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
) -> None:
    check_api_key(x_api_key, settings)
