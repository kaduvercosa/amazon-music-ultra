"""Assistente de primeira configuração, no desenho aprovado nos irmãos.

0 boas-vindas em caixa listando as 6 etapas; 1 cor de destaque primeiro
(seletor do núcleo, aplicada e gravada na hora); 2 login guiado com
opção de pular e login existente reconhecido; 3 pasta validada/criada;
4 qualidade com explicação; 5 nomes com atual + exemplo renderizado;
6 preferências; resumo em caixa + confirmação; próximos passos curtos.
Uma pergunta por bloco, prompt ``- `` na linha seguinte, título de etapa
e rótulos em accent. Ctrl+C/EOF limpos (130); cor/login já feitos ficam
gravados e a retomada não repete o que já foi feito.
"""

from __future__ import annotations

import getpass
import os
from collections.abc import Callable

from ultra_core.ui.cor import escolher_accent

from amazon_dl.cli import login as login_mod
from amazon_dl.configuracao import settings as settings_mod
from amazon_dl.configuracao.constants import QUALITY_LABELS, QUALITY_NAMES
from amazon_dl.nucleo.exceptions import ConfigError
from amazon_dl.ui.apresentacao import apresentacao

ETAPAS = ["Cor de destaque", "Login", "Pasta", "Qualidade", "Nomes", "Preferências"]
Perguntar = Callable[[str, str], str]


def _perguntar(rotulo: str, atual: str = "") -> str:
    sufixo = f" [{atual}]" if atual else ""
    resposta = input(f"{rotulo}{sufixo}:\n- ").strip()
    return resposta or atual


def _etapa(numero: int, nome: str, accent: str) -> None:
    ap = apresentacao(accent)
    print("\n" + "\n".join(ap.pares([(f"[ Etapa {numero} de 6 · {nome} ]", "")])))


def _sim_nao(perguntar: Perguntar, rotulo: str, atual: bool) -> bool:
    padrao = "s" if atual else "n"
    while True:
        resposta = perguntar(rotulo, padrao).strip().lower()
        if resposta in ("s", "sim", "y", "yes", "true", "1"):
            return True
        if resposta in ("n", "nao", "não", "no", "false", "0"):
            return False
        print("[!] responda s ou n")


def _exemplo_pasta(formato: str) -> str:
    try:
        return formato.format(
            album_artist="The Weeknd",
            artist="The Weeknd",
            album="Hurry Up Tomorrow",
            year=2025,
            quality_tag="FLAC 24/96",
            quality="ULTRA_HD",
            playlist_name="Favoritas",
        )
    except (KeyError, IndexError, ValueError) as exc:
        raise ConfigError(f"formato de pasta inválido: {exc}") from exc


def _exemplo_faixa(formato: str) -> str:
    try:
        return formato.format(
            track_number="01",
            title="Wake Me Up",
            track_title="Wake Me Up",
            artist="The Weeknd",
            album_artist="The Weeknd",
            album="Hurry Up Tomorrow",
            disc_number="01",
        )
    except (KeyError, IndexError, ValueError) as exc:
        raise ConfigError(f"formato de faixa inválido: {exc}") from exc


def executar(
    pasta: str | None = None,
    *,
    perguntar: Perguntar = _perguntar,
    oculto: Callable[[str], str] | None = None,
) -> int:
    oculto = oculto or getpass.getpass
    settings = settings_mod.carregar(pasta)
    interativo_real = perguntar is _perguntar
    ap = apresentacao(settings.accent_color)
    print(
        "\n".join(
            ap.painel(
                "amazon-music-ultra — primeira configuração",
                linhas=[f"{i}. {etapa}" for i, etapa in enumerate(ETAPAS, 1)]
                + ["Enter aceita o valor mostrado. Ctrl+C sai sem perder o feito."],
            )
        )
    )
    try:
        # 1. Cor primeiro, gravada na hora e valendo nas telas seguintes.
        _etapa(1, "Cor de destaque", settings.accent_color)
        if interativo_real:
            settings.accent_color = escolher_accent(
                ler=lambda prompt: input(prompt),
                escrever=print,
            )
        else:
            settings.accent_color = perguntar("Cor de destaque (R;G;B)", settings.accent_color)
        settings_mod.salvar(settings, pasta)

        # 2. Login guiado (mesmo fluxo do `amdl login`), pulável.
        _etapa(2, "Login", settings.accent_color)
        if interativo_real:
            _guardou, regiao = login_mod.executar_login(
                pasta,
                accent=settings.accent_color,
                regiao_atual=settings.region,
                permitir_pular=True,
                perguntar=lambda prompt: input(prompt),
                oculto=oculto,
            )
            if regiao:
                settings.region = regiao
        else:
            login = perguntar("Login (cookie ou vazio para pular; OAuth no interativo)", "")
            if login:
                from amazon_dl.api import auth

                sessao = auth.normalizar_cookie(login)
                sessao.regiao = settings.region
                auth.salvar_sessao(sessao, pasta)
        settings_mod.salvar(settings, pasta)

        # 3. Pasta validada e criada na hora.
        _etapa(3, "Pasta", settings.accent_color)
        settings.directory = settings_mod.normalizar_pasta_download(
            perguntar("Pasta de download", settings.directory), "directory"
        )
        os.makedirs(settings.directory, exist_ok=True)
        print(f"Pasta pronta: {settings.directory}")

        # 4. Qualidade pedida (tier; a real é por faixa).
        _etapa(4, "Qualidade", settings.accent_color)
        for codigo in sorted(QUALITY_NAMES):
            print(f"  {codigo}. {QUALITY_NAMES[codigo]}: {QUALITY_LABELS[codigo]}")
        print("  A qualidade mostrada é sempre a real de cada faixa.")
        while True:
            bruto = perguntar("Qualidade pedida", str(settings.quality)).strip()
            if bruto.isdigit() and int(bruto) in QUALITY_NAMES:
                settings.quality = int(bruto)
                break
            print("[!] escolha 0 (SD), 1 (HD) ou 2 (Ultra HD)")

        # 5. Nomes com atual + exemplo.
        _etapa(5, "Nomes", settings.accent_color)
        settings.folder_format = perguntar("Nome da pasta", settings.folder_format)
        print(f"Exemplo: {_exemplo_pasta(settings.folder_format)}")
        settings.track_format = perguntar("Nome da faixa", settings.track_format)
        print(f"Exemplo: {_exemplo_faixa(settings.track_format)}")
        settings.playlist_folder = perguntar("Nome da pasta de playlist", settings.playlist_folder)

        # 6. Preferências.
        _etapa(6, "Preferências", settings.accent_color)
        settings.lyrics = _sim_nao(perguntar, "Buscar letras? [s/n]", settings.lyrics)
        if settings.lyrics:
            settings.save_lrc = _sim_nao(perguntar, "Gravar arquivo .lrc? [s/n]", settings.save_lrc)
            settings.synced_lyrics = _sim_nao(
                perguntar, "Preferir letra sincronizada? [s/n]", settings.synced_lyrics
            )
        settings.og_cover = _sim_nao(
            perguntar, "Buscar capa em alta resolução na Apple? [s/n]", settings.og_cover
        )
        settings.multi_value_tags = _sim_nao(
            perguntar, "Tags com vários valores (multi-tags)? [s/n]", settings.multi_value_tags
        )
        while True:
            bruto = perguntar("Downloads paralelos (1-16)", str(settings.max_workers)).strip()
            if bruto.isdigit() and 1 <= int(bruto) <= 16:
                settings.max_workers = int(bruto)
                break
            print("[!] escolha um número de 1 a 16")
        settings.validate()
    except (KeyboardInterrupt, EOFError):
        print("\nConfiguração interrompida; cor e login já feitos ficaram gravados.")
        return 130
    except (ConfigError, ValueError) as exc:
        print(f"[!] {exc}")
        return 1

    ap = apresentacao(settings.accent_color)
    print(
        "\n"
        + "\n".join(
            ap.painel(
                "Resumo",
                pares=[
                    ("Pasta", settings.directory),
                    (
                        "Qualidade pedida",
                        f"{QUALITY_NAMES[settings.quality]} ({QUALITY_LABELS[settings.quality]})",
                    ),
                    ("Região", settings.region or "não definida (defina no login)"),
                    ("Paralelos", str(settings.max_workers)),
                    ("Letras", "sim" if settings.lyrics else "não"),
                    ("Multi-tags", "sim" if settings.multi_value_tags else "não"),
                ],
            )
        )
    )
    try:
        confirma = perguntar("Gravar esta configuração? [S/n]", "s").strip().lower()
    except (KeyboardInterrupt, EOFError):
        return 130
    if confirma in ("n", "nao", "não", "no"):
        print("Não gravado (cor e login já feitos continuam valendo).")
        return 130
    settings.assistente_incompleto = 0
    settings_mod.salvar(settings, pasta)
    print("Próximos passos: amdl doctor, depois amdl dl <url do Amazon Music>")
    return 0
