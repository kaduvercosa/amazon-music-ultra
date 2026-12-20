"""Descriptografia Widevine como extra opcional, com degradação elegante.

O stream HD/Ultra HD do Amazon Music é protegido por Widevine (é o que
separa este irmão do Qobuz/Tidal). O núcleo continua Python puro: sem o
extra ``[widevine]`` e sem um CDM fornecido pelo usuário, o programa
abre, configura e diagnostica normalmente e só o download protegido
falha, com erro claro nomeando o que falta. Se dá para descriptografar
no iPhone/a-Shell é a validação que decide o suporte pleno no aparelho
(pendente; ver SKILL.md).
"""

from __future__ import annotations

import importlib.util
import os

from amazon_dl.nucleo.exceptions import WidevineIndisponivelError


def extra_instalado() -> bool:
    return importlib.util.find_spec("pywidevine") is not None


def estado(cdm: str = "") -> str:
    """Resumo honesto para doctor/home, sem prometer o que não há."""
    if not extra_instalado():
        return "extra [widevine] não instalado"
    if not cdm:
        return "extra instalado, CDM não configurado (widevine_cdm)"
    if not os.path.isfile(os.path.expanduser(cdm)):
        return f"CDM não encontrado: {cdm}"
    return "extra e CDM presentes (validação na conta real pendente)"


def exigir(cdm: str = "") -> None:
    if not extra_instalado():
        raise WidevineIndisponivelError(
            "download protegido exige o extra Widevine: "
            "pip install 'amazon-music-ultra[widevine]'"
        )
    if not cdm or not os.path.isfile(os.path.expanduser(cdm)):
        raise WidevineIndisponivelError(
            "CDM Widevine não configurado: amdl config set widevine_cdm <arquivo>"
        )


def descriptografar(entrada: str, saida: str, cdm: str = "") -> str:
    exigir(cdm)
    raise WidevineIndisponivelError(
        "descriptografia ainda pendente de validação na conta real/aparelho"
    )
