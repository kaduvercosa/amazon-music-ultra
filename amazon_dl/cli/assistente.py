"""Assistente de primeira configuração, no desenho aprovado nos irmãos.

Etapas: boas-vindas, cor primeiro (gravada na hora), login com opção de
pular, pasta validada, qualidade, nomes com exemplo, preferências,
resumo + confirmação. Ctrl+C/EOF limpos (130), sem traceback; o que já
foi gravado não se perde.
"""

from __future__ import annotations

import getpass

from amazon_dl.configuracao import settings as settings_mod
from amazon_dl.configuracao.constants import QUALITY_LABELS, QUALITY_NAMES
from amazon_dl.nucleo.exceptions import ConfigError

ETAPAS = ["Cor de destaque", "Login", "Pasta", "Qualidade", "Nomes", "Preferências"]


def _perguntar(rotulo: str, atual: str = "") -> str:
    sufixo = f" [{atual}]" if atual else ""
    resposta = input(f"{rotulo}{sufixo}:\n- ").strip()
    return resposta or atual


def executar(pasta: str | None = None, *, perguntar=_perguntar) -> int:
    settings = settings_mod.carregar(pasta)
    print("amazon-music-ultra: primeira configuração")
    for i, etapa in enumerate(ETAPAS, 1):
        print(f"  {i}. {etapa}")
    try:
        settings.accent_color = perguntar("Cor de destaque", settings.accent_color)
        settings_mod.salvar(settings, pasta)
        if perguntar is _perguntar:
            login = getpass.getpass(
                "Login (cole o cookie oculto ou deixe vazio para pular):\n- "
            ).strip()
        else:
            login = perguntar("Login", "")
        if login:
            from amazon_dl.api import auth

            auth.salvar_cookie(login, pasta)
        settings.directory = settings_mod.normalizar_pasta_download(
            perguntar("Pasta de download", settings.directory), "directory"
        )
        qualidade = perguntar(
            "Qualidade " + ", ".join(f"{k}={QUALITY_NAMES[k]}" for k in sorted(QUALITY_NAMES)),
            str(settings.quality),
        )
        settings.quality = int(qualidade)
        settings.folder_format = perguntar("Nome da pasta", settings.folder_format)
        print(f"Exemplo: {settings.folder_format}")
        settings.track_format = perguntar("Nome da faixa", settings.track_format)
        print(f"Exemplo: {settings.track_format}")
        settings.validate()
    except (KeyboardInterrupt, EOFError):
        return 130
    except (ConfigError, ValueError) as exc:
        print(f"[!] {exc}")
        return 1
    print("Resumo:")
    print(f"  Pasta: {settings.directory}")
    print(f"  Qualidade pedida: {QUALITY_NAMES[settings.quality]} ({QUALITY_LABELS[settings.quality]})")
    settings_mod.salvar(settings, pasta)
    print("Próximos passos: amdl doctor, depois amdl dl <url>")
    return 0
