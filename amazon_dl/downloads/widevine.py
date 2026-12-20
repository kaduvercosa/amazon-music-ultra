"""Chave Widevine com o CDM (.wvd) do próprio usuário, extra opcional.

O stream do Amazon Music é protegido por Widevine (é o que separa
este irmão do Qobuz/Tidal). Desenho da referência amzdl: o PSSH do
manifesto vira desafio de licença no CDM, a Amazon troca o desafio
pela licença e dela sai a chave de conteúdo que descriptografa o
CENC (``downloads/cenc.py``, Python puro).

O núcleo continua Python puro: sem o extra ``[widevine]``
(pywidevine) e sem um ``.wvd`` fornecido pelo usuário, o programa
abre, configura e diagnostica normalmente e só o download protegido
falha, com erro claro nomeando o que falta. Nenhum CDM de terceiro é
embutido ou baixado; o arquivo é credencial do usuário, fica só no
aparelho dele e nunca deve ser enviado em chat (docs/WIDEVINE.md).
"""

from __future__ import annotations

import base64
import importlib.util
import os
from collections.abc import Callable

from amazon_dl.nucleo.exceptions import DownloadError, WidevineIndisponivelError


def extra_instalado() -> bool:
    return importlib.util.find_spec("pywidevine") is not None


def estado(cdm: str = "", origem: str = "") -> str:
    """Resumo honesto para doctor/home, sem prometer o que não há.

    Mostra o caminho do ``.wvd`` (nunca o conteúdo) e se ele veio da
    configuração ou da descoberta automática em Documents.
    """
    if not extra_instalado():
        return "extra [widevine] não instalado"
    if not cdm:
        return (
            "extra instalado, CDM não achado: coloque seu .wvd em "
            "Documents (descoberta automática) ou amdl config set "
            "widevine_cdm <arquivo.wvd>"
        )
    if not os.path.isfile(os.path.expanduser(cdm)):
        return f"CDM não encontrado: {cdm} (coloque o .wvd em Documents)"
    de_onde = "descoberto em Documents" if origem == "descoberto" else "configurado"
    return f"extra e CDM presentes ({de_onde}: {cdm}; docs/WIDEVINE.md)"


def exigir(cdm: str = "") -> None:
    if not extra_instalado():
        raise WidevineIndisponivelError(
            "download protegido exige o extra Widevine: "
            "pip install 'amazon-music-ultra[widevine]' "
            "(detalhes em docs/WIDEVINE.md)"
        )
    if not cdm:
        raise WidevineIndisponivelError(
            "CDM Widevine não achado: coloque seu .wvd em Documents "
            "(descoberta automática) ou amdl config set widevine_cdm "
            "<arquivo.wvd> (o que é e como conseguir: docs/WIDEVINE.md)"
        )
    if not os.path.isfile(os.path.expanduser(cdm)):
        raise WidevineIndisponivelError(
            f"CDM Widevine não encontrado: {cdm} "
            "(coloque o .wvd em Documents ou confira widevine_cdm; "
            "docs/WIDEVINE.md)"
        )


def obter_chave(
    pssh: bytes,
    cdm_caminho: str,
    trocar_licenca: Callable[[str], str],
    *,
    kid: bytes | None = None,
) -> bytes:
    """PSSH + .wvd do usuário -> chave de conteúdo (16 bytes).

    ``trocar_licenca`` recebe o desafio em base64 e devolve a licença
    em base64 (é a chamada ``getLicenseForPlaybackV2`` do cliente).
    Com ``kid`` conhecido (do tenc), casa a chave certa; sem ele, usa
    a primeira chave CONTENT da licença.
    """
    exigir(cdm_caminho)
    if not pssh:
        raise DownloadError("manifesto sem PSSH Widevine; não dá para pedir a chave")
    try:
        from pywidevine.cdm import Cdm
        from pywidevine.device import Device
        from pywidevine.pssh import PSSH
    except ImportError as exc:  # pragma: no cover - exigir já cobre
        raise WidevineIndisponivelError(
            "extra Widevine incompleto: pip install 'amazon-music-ultra[widevine]'"
        ) from exc
    try:
        aparelho = Device.load(os.path.expanduser(cdm_caminho))
    except Exception as exc:
        raise WidevineIndisponivelError(
            "não consegui ler o CDM configurado em widevine_cdm "
            f"({exc.__class__.__name__}); confira se é um .wvd válido "
            "(docs/WIDEVINE.md)"
        ) from exc
    cdm = Cdm.from_device(aparelho)
    sessao = cdm.open()
    try:
        desafio = cdm.get_license_challenge(sessao, PSSH(pssh))
        licenca_base64 = trocar_licenca(base64.b64encode(desafio).decode("ascii"))
        try:
            licenca = base64.b64decode(licenca_base64, validate=True)
        except ValueError as exc:
            raise DownloadError("licença Widevine ilegível (base64 inválido)") from exc
        cdm.parse_license(sessao, licenca)
        chaves = [chave for chave in cdm.get_keys(sessao) if chave.type == "CONTENT"]
    except (DownloadError, WidevineIndisponivelError):
        raise
    except Exception as exc:
        raise DownloadError(
            f"troca de licença Widevine falhou ({exc.__class__.__name__}); "
            "confira o .wvd e tente de novo (docs/WIDEVINE.md)"
        ) from exc
    finally:
        cdm.close(sessao)
    if not chaves:
        raise DownloadError("licença Widevine sem chave de conteúdo")
    if kid is not None:
        for chave in chaves:
            if bytes(chave.kid.bytes) == kid:
                return bytes(chave.key)
    return bytes(chaves[0].key)
