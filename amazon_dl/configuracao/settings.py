"""Settings do amazon-music-ultra: config.ini, perfis e caminho no iOS.

Mesma tabela de chaves dos irmãos (``ultra_core.configuracao``: nome,
polaridade e default únicos, migração de chaves antigas, ``get``/``set``/
``completar`` preservando comentários) mais os extras da plataforma
(região, Widevine, multi-tags...). Credencial nunca mora no INI.

A normalização de pasta no iOS/a-Shell é a mesma correção dos irmãos
(2026-12-15): ``~/...``, relativo e absoluto dentro do container sem
``/Documents`` resolvem para dentro de ``~/Documents``; pasta externa
(iCloud/Arquivos) fica intacta; vazio/raiz é recusado nomeando a chave.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field

from ultra_core import configuracao as cfg_core
from ultra_core.configuracao import ChaveConfig

from amazon_dl.configuracao.accent import normalizar_accent, resolver_accent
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

# Extras da plataforma sobre a tabela comum do núcleo.
CHAVES_EXTRAS: tuple[ChaveConfig, ...] = (
    ChaveConfig("region", "texto", "", descricao="região da conta (com.br, com, co.uk...)"),
    ChaveConfig("widevine_cdm", "texto", "", descricao="arquivo CDM Widevine do usuário"),
    ChaveConfig("check_storage", "bool", "true", descricao="verificar espaço antes de baixar"),
    ChaveConfig("multi_value_tags", "bool", "false", descricao="tags com vários valores"),
    ChaveConfig("synced_lyrics", "bool", "true", descricao="preferir letra sincronizada"),
    ChaveConfig("only_synced_lyrics", "bool", "false", descricao="só letra sincronizada"),
    ChaveConfig("albums_only", "bool", "false", descricao="só álbuns completos"),
    ChaveConfig("no_m3u", "bool", "false", descricao="não gerar .m3u de playlist"),
    ChaveConfig("playlist_as_albums", "bool", "false", descricao="playlist como álbuns"),
    ChaveConfig("smart_discography", "bool", "false", descricao="discografia inteligente"),
    ChaveConfig("verify_after_download", "bool", "false", descricao="verificar após baixar"),
    ChaveConfig("adaptive_workers", "bool", "false", descricao="workers adaptativos"),
    ChaveConfig("pipeline", "bool", "true", descricao="pipeline download/pós"),
    ChaveConfig("segment_workers", "int", "0", minimo=0, maximo=16),
    ChaveConfig("download_parts", "int", "1", minimo=1, maximo=4),
    ChaveConfig("limit_rate", "texto", "", descricao="limite de taxa (ex.: 5M)"),
    ChaveConfig("proxy", "texto", "", descricao="proxy HTTP(S); vazio = direto/env"),
    ChaveConfig("events_file", "texto", "", descricao="arquivo NDJSON de eventos"),
    ChaveConfig("on_complete", "texto", "", descricao="comando ao concluir um lançamento"),
    ChaveConfig("on_error", "texto", "", descricao="comando em erro de lançamento"),
    ChaveConfig("on_finish", "texto", "", descricao="comando ao terminar o lote"),
    ChaveConfig("hook_timeout", "int", "60", minimo=1),
    ChaveConfig("multiple_disc_prefix", "texto", "CD {disc_number:02d}"),
    ChaveConfig("multiple_disc_one_dir", "bool", "false"),
    ChaveConfig("continuous_track_numbers", "bool", "false"),
    ChaveConfig("artists_with_comma", "bool", "false"),
    ChaveConfig("max_workers", "int", "5", minimo=1, maximo=32),
    ChaveConfig("assistente_incompleto", "int", "0", minimo=0, maximo=6, completavel=False),
)


def _eh_ios() -> bool:
    return sys.platform in ("ios", "darwin") and os.path.isdir(
        os.path.expanduser("~/Documents")
    ) and "/Containers/Data/Application/" in os.path.expanduser("~")


def normalizar_pasta_download(caminho: str, chave: str = "directory") -> str:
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
        marcador = "/Containers/Data/Application/"
        if marcador in expandido and not (
            expandido == documentos or expandido.startswith(documentos + os.sep)
        ):
            resto = expandido.split(marcador, 1)[1]
            partes = resto.split(os.sep)[1:]
            if partes and partes[0] == "Documents":
                partes = partes[1:]
            expandido = os.path.normpath(os.path.join(documentos, *partes)) if partes else documentos
    return expandido


def pasta_perfil(nome: str) -> str:
    limpo = (nome or "").strip()
    if not limpo or limpo in (".", "..") or "/" in limpo or "\\" in limpo:
        raise ConfigError(f"nome de perfil inválido: {nome!r}")
    return os.path.join(pasta_config_padrao(), "perfis", limpo)


def pasta_config_padrao() -> str:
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
    playlist_folder: str = DEFAULT_PLAYLIST_FOLDER_FORMAT
    multiple_disc_track_format: str = "{disc_number}.{track_number} - {track_title_base}"
    max_workers: int = 5
    check_storage: bool = True
    multi_value_tags: bool = False
    og_cover: bool = True
    embed_art: bool = True
    save_cover_file: bool = True
    embedded_art_size: str = "org"
    saved_art_size: str = "org"
    lyrics: bool = True
    synced_lyrics: bool = True
    only_synced_lyrics: bool = False
    save_lrc: bool = True
    lyrics_providers: str = ""
    lyrics_word_sync: bool = False
    lyrics_translation_lang: str = "pt"
    interactive_layout: str = "auto"
    interactive_sort_date: bool = False
    progress_bar: bool = True
    progress_json: bool = False
    default_limit: int = 500
    delay: float = 0.0
    retries: int = 5
    requests_per_minute: int = 240
    no_credits: bool = False
    musicbrainz: bool = False
    no_database: bool = False
    write_sentinel: bool = True
    disable_keyring: bool = False
    region: str = ""
    widevine_cdm: str = ""
    albums_only: bool = False
    no_m3u: bool = False
    playlist_as_albums: bool = False
    smart_discography: bool = False
    verify_after_download: bool = False
    adaptive_workers: bool = False
    pipeline: bool = True
    segment_workers: int = 0
    download_parts: int = 1
    limit_rate: str = ""
    proxy: str = ""
    events_file: str = ""
    on_complete: str = ""
    on_error: str = ""
    on_finish: str = ""
    hook_timeout: int = 60
    multiple_disc_prefix: str = "CD {disc_number:02d}"
    multiple_disc_one_dir: bool = False
    continuous_track_numbers: bool = False
    artists_with_comma: bool = False
    assistente_incompleto: int = 0

    @property
    def playlist_folder_format(self) -> str:
        return self.playlist_folder

    @playlist_folder_format.setter
    def playlist_folder_format(self, valor: str) -> None:
        self.playlist_folder = valor

    @property
    def ui_density(self) -> str:
        return self.interactive_layout

    @ui_density.setter
    def ui_density(self, valor: str) -> None:
        self.interactive_layout = valor

    def validate(self) -> None:
        # accent_color nunca é erro: nome válido vira o RGB da cor e
        # inválido vira a cor padrão com aviso (configuracao/accent.py).
        self.accent_color = resolver_accent(self.accent_color)
        self.directory = normalizar_pasta_download(self.directory, "directory")
        if self.quality not in QUALITY_MAP:
            raise ConfigError(f"quality inválida: {self.quality} (use 0, 1 ou 2)")
        if not 1 <= int(self.max_workers) <= 32:
            raise ConfigError(f"max_workers inválido: {self.max_workers} (use 1-32)")
        if self.region and self.region not in _REGIOES_CONHECIDAS:
            raise ConfigError(
                f"region inválida: {self.region!r} (ex.: com.br, com, co.uk; "
                "veja `amdl login --help`)"
            )


_REGIOES_CONHECIDAS = frozenset(
    {"com.br", "com", "co.uk", "de", "fr", "es", "it", "ca", "co.jp", "com.au", "in", "com.mx"}
)
_CAMPOS = {f.name for f in Settings.__dataclass_fields__.values()}


def caminho_config(pasta: str | None = None) -> str:
    return os.path.join(pasta or pasta_config_padrao(), NOME_CONFIG)


def carregar(pasta: str | None = None) -> Settings:
    caminho = caminho_config(pasta)
    valores: dict[str, object] = {}
    if os.path.isfile(caminho):
        try:
            cfg = cfg_core.ler_config(caminho)
            secao = cfg_core.secao_padrao(cfg, SECAO)
            # accent_color resolvido ANTES da tabela do núcleo: o
            # ultra-core 0.9.1 só aceita R;G;B e levantava ErroConfig
            # para "red"/inválido, bloqueando até o login e o próprio
            # `config set` que corrigiria. Nome válido vira o RGB da
            # cor; inválido, a cor padrão com aviso -- só em memória,
            # o config.ini do usuário não é reescrito.
            if cfg.has_option(secao, "accent_color"):
                cfg.set(
                    secao,
                    "accent_color",
                    resolver_accent(cfg.get(secao, "accent_color")),
                )
            valores = cfg_core.ler_valores(
                cfg,
                secao,
                extras=CHAVES_EXTRAS,
                padroes_programa={
                    "directory": default_download_folder(),
                    "quality": DEFAULT_QUALITY,
                    "folder_format": DEFAULT_FOLDER_FORMAT,
                    "track_format": DEFAULT_TRACK_FORMAT,
                    "playlist_folder": DEFAULT_PLAYLIST_FOLDER_FORMAT,
                },
            )
        except cfg_core.ErroConfig as exc:
            raise ConfigError(str(exc)) from exc
    conhecidos = {k: v for k, v in valores.items() if k in _CAMPOS}
    settings = Settings(**conhecidos)  # type: ignore[arg-type]
    settings.validate()
    return settings


def salvar(settings: Settings, pasta: str | None = None) -> str:
    settings.validate()
    destino_pasta = pasta or pasta_config_padrao()
    os.makedirs(destino_pasta, exist_ok=True)
    caminho = caminho_config(destino_pasta)
    tabela = cfg_core.tabela_completa(CHAVES_EXTRAS)
    linhas = [f"[{SECAO}]"]
    for nome in sorted(_CAMPOS):
        valor = getattr(settings, nome)
        texto = str(valor).lower() if isinstance(valor, bool) else str(valor)
        descricao = tabela[nome].descricao if nome in tabela else ""
        if descricao:
            linhas.append(f"# {descricao}")
        linhas.append(f"{nome} = {texto}")
    cfg_core.gravar_texto(caminho, "\n".join(linhas) + "\n")
    return caminho


def definir(chave: str, valor: str, pasta: str | None = None) -> Settings:
    chave = (chave or "").strip().lower()
    if chave in cfg_core.CHAVES_SENSIVEIS:
        raise ConfigError(f"'{chave}' é credencial e não é editável por aqui (use `amdl login`)")
    if chave not in _CAMPOS and chave not in cfg_core.tabela_completa(CHAVES_EXTRAS):
        raise ConfigError(f"chave desconhecida: {chave} (veja `amdl config show`)")
    # Valida o domínio do Amazon ANTES de gravar: valor inválido nunca
    # entra no arquivo para bloquear a CLI depois.
    if chave == "quality" and valor.strip() not in ("0", "1", "2"):
        raise ConfigError(f"quality inválida: {valor!r} (use 0, 1 ou 2)")
    if chave == "region" and valor.strip() and valor.strip() not in _REGIOES_CONHECIDAS:
        raise ConfigError(f"region inválida: {valor!r} (ex.: com.br, com, co.uk)")
    if chave == "directory":
        normalizar_pasta_download(valor, "directory")
    if chave == "accent_color":
        # Nome de cor básico vale: grava o R;G;B canônico (o núcleo só
        # valida/grava esse formato). Inválido aqui é erro claro sem
        # gravar -- diferente do valor já no config.ini, que nunca
        # bloqueia comando nenhum.
        aplicado, aviso = normalizar_accent(valor)
        if aviso:
            raise ConfigError(aviso)
        valor = aplicado
    caminho = caminho_config(pasta)
    if not os.path.isfile(caminho):
        salvar(Settings(), pasta)
    try:
        cfg_core.definir(caminho, SECAO, chave, valor, extras=CHAVES_EXTRAS)
    except cfg_core.ErroConfig as exc:
        raise ConfigError(str(exc)) from exc
    return carregar(pasta)


def aviso_accent(pasta: str | None = None) -> str | None:
    """Aviso do ``accent_color`` bruto do arquivo, ou None se válido.

    Para o doctor: inválido não bloqueia nada (cai na cor padrão com
    aviso na partida), mas é lá que a pessoa descobre o porquê da cor
    diferente da escrita no config.ini. Nome válido não é aviso.
    """
    import configparser

    caminho = caminho_config(pasta)
    if not os.path.isfile(caminho):
        return None
    try:
        cfg = configparser.ConfigParser(interpolation=None)
        cfg.read(caminho, encoding="utf-8")
        secao = SECAO if cfg.has_section(SECAO) else "DEFAULT"
        bruto = cfg.get(secao, "accent_color", fallback="")
    except Exception:
        return None  # config ilegível já é erro próprio na leitura
    _aplicado, aviso = normalizar_accent(bruto)
    return aviso


def completar(pasta: str | None = None) -> list[str]:
    caminho = caminho_config(pasta)
    if not os.path.isfile(caminho):
        salvar(carregar(pasta), pasta)
        return []
    try:
        return cfg_core.completar(caminho, SECAO, extras=CHAVES_EXTRAS)
    except cfg_core.ErroConfig as exc:
        raise ConfigError(str(exc)) from exc
