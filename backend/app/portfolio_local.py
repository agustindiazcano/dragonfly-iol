"""Copia opcional de la última cartera por país, protegida con DPAPI de usuario."""

import argparse
import ctypes
import json
import logging
import os
import sys
import tempfile
from ctypes import wintypes
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .main import Portfolio

COUNTRIES = ("argentina", "estados_Unidos")
logger = logging.getLogger(__name__)


class _Blob(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("data", ctypes.c_void_p)]


def _crypt(data: bytes, *, decrypt: bool = False) -> bytes:
    """Usar el perfil de Windows actual, sin interfaz ni alcance de máquina."""
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    operation = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    operation.argtypes = [
        ctypes.POINTER(_Blob),
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_Blob),
    ]
    operation.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buffer = ctypes.create_string_buffer(data)
    source = _Blob(len(data), ctypes.addressof(buffer))
    result = _Blob()
    if not operation(
        ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)
    ):  # CRYPTPROTECT_UI_FORBIDDEN
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(result.data, result.length)
    finally:
        kernel.LocalFree(result.data)


def _path(country: str) -> Path:
    root = Path(os.environ.get("LOCALAPPDATA", ""))
    if (
        sys.platform != "win32"
        or "K_SERVICE" in os.environ
        or not root.is_absolute()
        or country not in COUNTRIES
    ):
        raise ValueError("Se requiere Windows local y un país válido.")
    return root / "Wiel" / "cartera" / f"{country}.dpapi"


def save_latest(country: str, portfolio: "Portfolio") -> None:
    """Guardar solo el modelo validado. Un fallo local no invalida la consulta."""
    if (
        os.getenv("WIEL_SAVE_PORTFOLIO", "").strip().lower() != "true"
        or sys.platform != "win32"
        or "K_SERVICE" in os.environ
    ):
        return
    try:
        path = _path(country)
        snapshot = {
            "country": country,
            "saved_at": datetime.now(UTC).isoformat(),
            "portfolio": portfolio.model_dump(
                mode="json",
                include={
                    "currency",
                    "exchange_rate",
                    "total_valuation",
                    "balances",
                    "positions",
                },
            ),
        }
        encrypted = _crypt(json.dumps(snapshot, allow_nan=False).encode("utf-8"))
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as directory:
            temp = Path(directory) / path.name
            temp.write_bytes(encrypted)
            temp.replace(path)
    except (OSError, ValueError, TypeError, AttributeError):
        logger.warning("No se pudo guardar la copia local cifrada de la cartera.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Leer una copia local de la cartera de Wiel."
    )
    parser.add_argument("country", choices=COUNTRIES)
    country = parser.parse_args().country
    try:
        snapshot = json.loads(_crypt(_path(country).read_bytes(), decrypt=True))
        if not isinstance(snapshot, dict) or snapshot.get("country") != country:
            raise ValueError
    except (OSError, ValueError, AttributeError):
        parser.exit(
            1, "No hay una copia legible para este país y usuario de Windows.\n"
        )
    print(json.dumps(snapshot, indent=2))


if __name__ == "__main__":
    main()
