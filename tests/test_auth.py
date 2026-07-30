import pytest
from fastapi import HTTPException

from app.auth import check_api_key
from app.config import Settings

settings = Settings(api_keys="chave1,chave2")


def test_aceita_qualquer_uma_das_keys():
    check_api_key("chave1", settings)
    check_api_key("chave2", settings)


def test_key_invalida_401():
    with pytest.raises(HTTPException) as exc:
        check_api_key("errada", settings)
    assert exc.value.status_code == 401


def test_key_ausente_401():
    with pytest.raises(HTTPException) as exc:
        check_api_key(None, settings)
    assert exc.value.status_code == 401
