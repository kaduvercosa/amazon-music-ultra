"""Settings do amazon-music-ultra: config.ini, perfis e caminho no iOS.

Mesmas chaves e mesma semântica dos irmãos onde a plataforma não impõe
diferença. A normalização de pasta no iOS/a-Shell é a mesma correção dos
irmãos (2026-12-15): ``~/...``, relativo e absoluto dentro do container
sem ``/Documents`` resolvem para dentro de ``~/Documents``; pasta externa
(iCloud/Arquivos) fica intacta; vazio/raiz é recusado nomeando a chave.
"""

from __future__ import annotations

import configparser
import os
import sys
from dataclasses import dataclass, field

from amazon_dl.configuracao.constants import (
    DEFAULT_FOLDER_FORMAT,
    DEFAULT_PLAYLIST_FOLDER_FORMAT,
    DEFAULT_QUALITY,
    DEFAULT_TRACK_FORMAT,
    QUALITY_MAP,
)
from amazon_dl.nucleo.exceptions import ConfigError

SECAO = "amazon-music-ultra"
NOME_CONFIG = "config.ini"
NOME_CREDENCIAIS = "credentials.json"


def _eh_ios() -> bool:
    return sys.platform in ("ios", "darwin") and os.path.isdir(
        os.path.expanduser("~/Documents")
    ) and "/Containers/Data/Application/" in os.path.expanduser("~")


def normalizar_pasta_download(caminho: str, chave: str = "directory") -> str:
    """Resolve a pasta configurada; recusa vazio/raiz com erro claro."""
    bruto = (caminho or "").strip()
    if not bruto:
        raise ConfigError(f"{chave} vazia: configure uma pasta de download")
    if bruto == "~" or bruto.startswith("~/"):
        expandido = os.path.join(os.path.expanduser("~"), bruto[2:].lstrip("/"))
    elif "$PWD" in bruto:
        expandido = bruto.replace("$PWD", os.getcwd())
    else:
        expandido = os.path.expandvars(os.path.expanduser(bruto))
    if not os.path.isabs(expandido):
        base = os.path.expanduser("~/Documents") if _eh_ios() else os.getcwd()
        expandido = os.path.join(base, expandido)
    expandido = os.path.normpath(expandido)
    if expandido == os.path.sep:
        raise ConfigError(f"{chave} aponta para a raiz ({caminho!r}); escolha uma pasta")
    if _eh_ios():
        casa = os.path.normpath(os.path.expanduser("~"))
        documentos = os.path.join(casa, "Documents")
        # Dentro do container mas fora do Documents: remapeia preservando
        # as subpastas (inclusive UUID antigo de outra instalação).
        marcador = "/Containers/Data/Application/"
        if marcador in expandido and not (
            expandido == documentos or expandido.startswith(documentos + os.sep)
        ):
            resto = expandido.split(marcador, 1)[1]
            partes = resto.split(os.sep)[1:]  # fora o UUID
            if partes and partes[0] == "Documents":
                partes = partes[1:]
            expandido = os.path.normpath(os.path.join(documentos, *partes)) if partes else documentos
    return expandido


def pasta_perfil(nome: str) -> str:
    """Pasta de um perfil nomeado; nome não pode escapar da pasta de perfis."""
    limpo = (nome or "").strip()
    if not limpo or limpo in (".", "..") or "/" in limpo or "\\" in limpo:
        raise ConfigError(f"nome de perfil inválido: {nome!r}")
    return os.path.join(pasta_config_padrao(), "perfis", limpo)


def pasta_config_padrao() -> str:
    """Pasta de config do programa (perfil padrão)."""
    env = os.environ.get("AMAZON_MUSIC_ULTRA_CONFIG_DIR")
    if env:
        return os.path.normpath(os.path.expanduser(env))
    if _eh_ios():
        return os.path.join(os.path.expanduser("~/Documents"), ".amazon-music-ultra")
    return os.path.join(os.path.expanduser("~"), ".config", "amazon-music-ultra")


def default_download_folder() -> str:
    base = os.path.expanduser("~/Documents") if _eh_ios() else os.path.expanduser("~")
    return os.path.join(base, "Amazon Music Downloads")


@dataclass
class Settings:
    directory: str = field(default_factory=default_download_folder)
    quality: int = DEFAULT_QUALITY
    allow_quality_fallback: bool = True
    accent_color: str = ""
    folder_format: str = DEFAULT_FOLDER_FORMAT
    track_format: str = DEFAULT_TRACK_FORMAT
    playlist_folder_format: str = DEFAULT_PLAYLIST_FOLDER_FORMAT
    max_workers: int = 5
    check_storage: bool = True
    multi_value_tags: bool = False
    og_cover: bool = True
    lyrics: bool = True
    synced_lyrics: bool = True
    save_lrc: bool = True
    ui_density: str = "normal"
    # Amazon: região da conta (ex.: com.br, com, co.uk). Sem valor
    # inventado: vazio até o login/assistente confirmar na conta real.
    region: str = ""
    # Caminho do CDM Widevine fornecido pelo usuário (extra opcional).
    widevine_cdm: str = ""

    def validate(self) -> None:
        self.directory = normalizar_pasta_download(self.directory, "directory")
        if self.quality not in QUALITY_MAP:
            raise ConfigError(f"quality inválida: {self.quality} (use 0-2)")
        if not 1 <= int(self.max_workers) <= 32:
            raise ConfigError(f"max_workers inválido: {self.max_workers} (use 1-32)")
        if self.ui_density not in ("compacta", "normal", "detalhada"):
            raise ConfigError(f"ui_density inválida: {self.ui_density!r}")


_CAMPOS = {f.name: f.type for f in Settings.__dataclass_fields__.values()}


def _converter(nome: str, bruto: str) -> object:
    tipo = str(_CAMPOS.get(nome, "str"))
    if "bool" in tipo:
        return bruto.strip().lower() in ("1", "true", "sim", "yes", "on")
    if "int" in tipo:
        return int(bruto)
    return bruto


def caminho_config(pasta: str | None = None) -> str:
    return os.path.join(pasta or pasta_config_padrao(), NOME_CONFIG)


def carregar(pasta: str | None = None) -> Settings:
    """Lê o config.ini; ausente = padrões. Chave desconhecida é ignorada."""
    cfg = configparser.ConfigParser(interpolation=None)
    caminho = caminho_config(pasta)
    if os.path.isfile(caminho):
        cfg.read(caminho, encoding="utf-8")
    valores: dict[str, object] = {}
    if cfg.has_section(SECAO):
        for nome in _CAMPOS:
            if cfg.has_option(SECAO, nome):
                valores[nome] = _converter(nome, cfg.get(SECAO, nome))
    settings = Settings(**valores)  # type: ignore[arg-type]
    settings.validate()
    return settings


def salvar(settings: Settings, pasta: str | None = None) -> str:
    settings.validate()
    destino_pasta = pasta or pasta_config_padrao()
    os.makedirs(destino_pasta, exist_ok=True)
    cfg = configparser.ConfigParser(interpolation=None)
    cfg[SECAO] = {
        nome: str(getattr(settings, nome)).lower()
        if isinstance(getattr(settings, nome), bool)
        else str(getattr(settings, nome))
        for nome in _CAMPOS
    }
    caminho = caminho_config(destino_pasta)
    with open(caminho, "w", encoding="utf-8") as fh:
        cfg.write(fh)
    return caminho


def definir(chave: str, valor: str, pasta: str | None = None) -> Settings:
    if chave not in _CAMPOS:
        raise ConfigError(f"chave desconhecida: {chave} (veja `amdl config show`)")
    settings = carregar(pasta)
    setattr(settings, chave, _converter(chave, valor))
    salvar(settings, pasta)
    return settings
