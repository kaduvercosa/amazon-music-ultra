"""Cliente da API mobile assinada do Amazon Music (desenho amzdl).

Mesmo fluxo dos projetos de referência públicos: metadados pela API
mobile assinada com ADP (``muse``/lookup), manifesto DASH
(``dmls/getDashManifestsV2``), licença Widevine
(``dmls/getLicenseForPlaybackV2``), letras pelo xray e autorização do
aparelho (``stratus``/authorizeDevice) para obter o ``customer_id``
que o manifesto exige. Nada de endpoint/campo inventado: o que a
resposta não trouxer degrada com erro claro, sem chutar.

Transporte injetável para teste offline; o padrão é httpx com os
cookies do site guardados no login. Login só por cookie (sem
credencial de aparelho) não assina: erro claro mandando rodar o login
OAuth, em vez de fingir que baixa.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

from amazon_dl.api import auth, regioes
from amazon_dl.api.assinatura import cabecalhos_adp
from amazon_dl.api.models import Album, Faixa, Playlist, ResultadoBusca
from amazon_dl.api.oauth import APP_VERSION, DEVICE_TYPE
from amazon_dl.downloads.manifesto import Manifesto, parse_mpd
from amazon_dl.nucleo.exceptions import AmazonUltraError, AuthError, DownloadError

HARLEY_VERSION = "3.12.3.86"
USER_AGENT_APP = f"MusicAndroid/{APP_VERSION}"
USER_AGENT_HARLEY = f"Harley/{HARLEY_VERSION} {DEVICE_TYPE}/{APP_VERSION}"
USER_AGENT_NAVEGADOR = (
    "Mozilla/5.0 (Linux; Android 11; Pixel 5 Build/RD2A.211001.002; wv) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 "
    "Chrome/108.0.5359.128 Mobile Safari/537.36"
)

# (método, url, cabeçalhos, corpo) -> (status, cabeçalhos, corpo)
Transporte = Callable[[str, str, dict[str, str], bytes], tuple[int, dict[str, str], bytes]]

_TIPOS_BUSCA = {
    "track": "catalog_track",
    "album": "catalog_album",
    "artist": "catalog_artist",
    "playlist": "catalog_playlist",
}


def _transporte_httpx(proxy: str = "") -> Transporte:
    def enviar(
        metodo: str, url: str, cabecalhos: dict[str, str], corpo: bytes
    ) -> tuple[int, dict[str, str], bytes]:
        import httpx

        ultimo_erro: Exception | None = None
        for _tentativa in range(3):
            try:
                with httpx.Client(
                    proxy=proxy or None, follow_redirects=True, timeout=60.0
                ) as cliente:
                    resposta = cliente.request(
                        metodo, url, headers=cabecalhos, content=corpo
                    )
            except httpx.HTTPError as exc:
                ultimo_erro = exc
                continue
            if resposta.status_code >= 500:
                ultimo_erro = DownloadError(f"HTTP {resposta.status_code}")
                continue
            return resposta.status_code, dict(resposta.headers), resposta.content
        raise DownloadError(
            f"rede: {type(ultimo_erro).__name__} ao falar com a Amazon "
            "após 3 tentativas"
        )

    return enviar


class ClienteAmazon:
    """Sessão OAuth registrada -> catálogo, manifesto, licença e letras."""

    def __init__(
        self,
        sessao: auth.Sessao,
        *,
        pasta_perfil: str | None = None,
        transporte: Transporte | None = None,
        proxy: str = "",
    ) -> None:
        self.sessao = sessao
        self.pasta_perfil = pasta_perfil
        self.regiao = regioes.regiao(sessao.regiao)
        self._transporte = transporte or _transporte_httpx(proxy)
        self._cache_metadados: dict[str, dict[str, Any]] = {}

    # -- base assinada -------------------------------------------------
    def _exigir_aparelho(self) -> None:
        if not (self.sessao.adp_token and self.sessao.device_private_key):
            raise AuthError(
                "login por cookie não baixa: a API mobile exige o aparelho "
                "registrado. Rode `amdl login` (OAuth) e tente de novo"
            )

    def _post_assinado(
        self,
        url: str,
        alvo: str,
        dados: dict[str, Any],
        *,
        user_agent: str = USER_AGENT_APP,
        extras: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        self._exigir_aparelho()
        corpo = json.dumps(dados, separators=(",", ":")).encode("utf-8")
        caminho = urlsplit(url).path
        cabecalhos = {
            "User-Agent": user_agent,
            "android-app-version": APP_VERSION,
            "content-encoding": "amz-1.0",
            "accept": "application/json",
            "accept-encoding": "gzip",
            "accept-charset": "utf-8",
            "content-type": "application/json; charset=UTF-8",
            "x-amz-target": alvo,
            "x-amz-requestid": str(uuid.uuid4()),
        }
        if extras:
            cabecalhos.update(extras)
        cabecalhos.update(
            cabecalhos_adp(
                "POST",
                caminho,
                corpo,
                adp_token=self.sessao.adp_token,
                chave_privada=self.sessao.device_private_key,
            )
        )
        if self.sessao.cookie:
            cabecalhos["Cookie"] = self.sessao.cookie
        status, _cab, resposta = self._transporte("POST", url, cabecalhos, corpo)
        if status != 200:
            raise self._erro_http(status, resposta, alvo)
        try:
            dados_resposta = json.loads(resposta.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise DownloadError("resposta da Amazon ilegível (não é JSON)") from exc
        if not isinstance(dados_resposta, dict):
            raise DownloadError("resposta da Amazon em formato inesperado")
        return dados_resposta

    @staticmethod
    def _erro_http(status: int, corpo: bytes, alvo: str) -> AmazonUltraError:
        detalhe = ""
        try:
            dados = json.loads(corpo.decode("utf-8", "replace"))
            if isinstance(dados, dict):
                detalhe = str(
                    dados.get("message") or dados.get("__type") or dados.get("error") or ""
                )[:200]
        except ValueError:
            detalhe = ""
        operacao = alvo.rsplit(".", 1)[-1]
        if status in (401, 403):
            return AuthError(
                f"Amazon recusou a sessão em {operacao} (HTTP {status}"
                + (f": {detalhe}" if detalhe else "")
                + "); rode `amdl login` de novo"
            )
        return DownloadError(
            f"Amazon respondeu HTTP {status} em {operacao}"
            + (f": {detalhe}" if detalhe else "")
        )

    def _chamada(
        self,
        servico: str,
        alvo: str,
        dados: dict[str, Any],
        *,
        user_agent: str = USER_AGENT_APP,
        extras: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        url = (
            f"https://music.amazon.{self.regiao.dominio}/"
            f"{self.regiao.continente}/api/{servico}/"
        )
        return self._post_assinado(url, alvo, dados, user_agent=user_agent, extras=extras)

    # -- autorização do aparelho / customer_id -------------------------
    def garantir_customer_id(self) -> str:
        """authorizeDevice uma vez; sessões antigas não têm o campo."""
        if self.sessao.customer_id:
            return self.sessao.customer_id
        serial = self.sessao.device_serial
        resposta = self._chamada(
            "stratus",
            "com.amazon.stratus.StratusServiceExternal.authorizeDevice",
            {
                "capabilities": ["RETRIEVE_OWNED_CONTENT", "RETRIEVE_ROBIN_CONTENT"],
                "customerInfo": {
                    "customerId": "",
                    "deviceId": serial,
                    "deviceType": DEVICE_TYPE,
                },
                "deviceId": serial,
                "deviceType": DEVICE_TYPE,
                "targetDeviceId": serial,
                "targetDeviceType": DEVICE_TYPE,
            },
        )
        aparelho = resposta.get("device")
        customer_id = ""
        if isinstance(aparelho, dict):
            customer_id = str(aparelho.get("customerId") or "")
        if not customer_id:
            raise AuthError(
                "authorizeDevice não devolveu customerId; rode `amdl login` de novo"
            )
        self.sessao.customer_id = customer_id
        # Só persiste se o disco ainda tem esta sessão: um logout
        # durante a chamada não pode ser desfeito pela gravação.
        atual = auth.carregar_sessao(self.pasta_perfil)
        if (
            atual.device_serial == self.sessao.device_serial
            and atual.refresh_token == self.sessao.refresh_token
            and (atual.refresh_token or atual.cookie)
        ):
            auth.salvar_sessao(self.sessao, self.pasta_perfil)
        return customer_id

    # -- metadados ------------------------------------------------------
    def metadados(self, asins: list[str]) -> dict[str, Any]:
        chave = ",".join(asins)
        if chave in self._cache_metadados:
            return self._cache_metadados[chave]
        resposta = self._chamada(
            "muse",
            "com.amazon.musicensembleservice.MusicEnsembleService.lookup",
            {
                "allowedParentalControls": {"hasExplicitLanguage": True},
                "asins": asins,
                "currencyOfPreference": None,
                "customerIP": None,
                "customerId": None,
                "deviceId": self.sessao.device_serial,
                "deviceType": DEVICE_TYPE,
                "features": (
                    "ownership expandTracklist hasLyrics includeVideo "
                    "requestAudioVideo popularity expandTracklist "
                    "fullAlbumDetails includePurchaseDetails "
                    "trackLibraryAvailability collectionLibraryAvailability "
                    "migratedLikeAvailability playlistLibraryAvailability"
                ).split(),
                "filters": None,
                "lang": self.regiao.locale,
                "marketplaceId": None,
                "debug": True,
                "metadataLang": None,
                "musicRequestIdentityContextToken": None,
                "musicTerritory": self.regiao.pais,
                "requestedContent": "FULL_CATALOG",
                "sessionId": None,
                "stub": None,
            },
        )
        self._cache_metadados[chave] = resposta
        return resposta

    @staticmethod
    def _lista(resposta: dict[str, Any], *nomes: str) -> list[dict[str, Any]]:
        for nome in nomes:
            valor = resposta.get(nome)
            if isinstance(valor, list):
                return [item for item in valor if isinstance(item, dict)]
        return []

    def faixa(self, asin: str) -> Faixa:
        resposta = self.metadados([asin])
        faixas = self._lista(resposta, "trackList", "tracksList")
        albuns = self._lista(resposta, "albumList", "albumsList")
        if not faixas:
            raise DownloadError(f"faixa {asin} não encontrada no catálogo da conta")
        album_bruto = albuns[0] if albuns else {}
        return _faixa_de(faixas[0], album_bruto)

    def album(self, asin: str) -> Album:
        resposta = self.metadados([asin])
        albuns = self._lista(resposta, "albumList", "albumsList")
        if not albuns:
            raise DownloadError(f"álbum {asin} não encontrado no catálogo da conta")
        bruto = albuns[0]
        album = _album_de(bruto)
        completas = {
            str(f.get("asin") or f.get("globalAsin") or ""): f
            for f in self._lista(resposta, "trackList", "tracksList")
        }
        stubs = bruto.get("tracks")
        faixas: list[Faixa] = []
        if isinstance(stubs, list) and stubs:
            for stub in stubs:
                if not isinstance(stub, dict):
                    continue
                asin_faixa = str(stub.get("asin") or stub.get("globalAsin") or "")
                mesclada = {**stub, **completas.get(asin_faixa, {})}
                faixas.append(_faixa_de(mesclada, bruto))
        else:
            faixas = [_faixa_de(f, bruto) for f in completas.values()]
        faixas = [f for f in faixas if f.asin]
        faixas.sort(key=lambda f: (f.disco or 1, f.numero or 0))
        total_discos = max((f.disco or 1 for f in faixas), default=1)
        for faixa in faixas:
            faixa.total_faixas = faixa.total_faixas or album.total_faixas or len(faixas)
            faixa.total_discos = faixa.total_discos or total_discos
            faixa.capa_url = faixa.capa_url or album.capa_url
        album.faixas = faixas
        return album

    def playlist(self, asin: str) -> Playlist:
        if "-" in asin and len(asin) > 12:
            resposta = self._chamada(
                "playlists",
                "com.amazon.musicplaylist.model.MusicPlaylistService.getPlaylistsByIdV2",
                {
                    "contentEncoding": True,
                    "customerInfo": {
                        "customerId": "",
                        "deviceId": self.sessao.device_serial,
                        "deviceType": DEVICE_TYPE,
                    },
                    "featureSet": ["SUPPORT_MIXED_ID_TYPES", "INCLUDE_FOLLOWER_COUNT"],
                    "playlistIds": [asin],
                    "requestedMetadata": (
                        "albumArtistAsin albumArtistName albumAsin albumContributors "
                        "albumCoverImageFull albumCoverImageLarge albumCoverImageMedium "
                        "albumCoverImageSmall albumCoverImageTiny albumCoverImageXL albumName "
                        "albumPrimaryGenre albumRating albumReleaseDate artistAsin artistName "
                        "asin assetType assetEligibility audioUpgradeDate bitrate composer "
                        "contributors creationDate customMeta discNum dmid duration eligibility "
                        "fileExtension fullAlbumPurchased gracenoteId instantImport "
                        "isMusicSubscription internalTags lastUpdatedDate localFilePath "
                        "lyricist marketplace matchType matchVersion md5 fileName objectId "
                        "orderId parentalControls performer physicalOrderId primaryGenre "
                        "primeStatus publisher purchased purchaseDate rating rogueBackfillDate "
                        "fileSize songWriter sortAlbumArtistName sortAlbumName sortArtistName "
                        "sortTitle status storageLocation title trackNum errorCode uploaded"
                    ).split(),
                },
            )
        else:
            resposta = self._chamada(
                "playlists",
                "com.amazon.musicplaylist.model.MusicPlaylistService.getCatalogPlaylistByAsin",
                {
                    "asin": asin,
                    "contentEncoding": True,
                    "customerInfo": {
                        "customerId": "",
                        "deviceId": self.sessao.device_serial,
                        "deviceType": DEVICE_TYPE,
                    },
                    "musicTerritory": self.regiao.pais,
                },
            )
        return _playlist_de(resposta, asin)

    def artista(self, asin: str) -> dict[str, Any]:
        resposta = self.metadados([asin])
        artistas = self._lista(resposta, "artistList", "artistsList")
        if not artistas:
            raise DownloadError(f"artista {asin} não encontrado no catálogo da conta")
        return artistas[0]

    # -- busca ------------------------------------------------------------
    def buscar(self, termo: str, tipo: str = "album", limite: int = 20) -> list[ResultadoBusca]:
        tipo_catalogo = _TIPOS_BUSCA.get(tipo, "catalog_album")
        self.garantir_customer_id()
        resposta = self._chamada(
            "textsearch/search/v1_1",
            "com.amazon.tenzing.textsearch.v1_1.TenzingTextSearchServiceExternalV1_1.search",
            {
                "customerIdentity": {
                    "customerId": self.sessao.customer_id,
                    "deviceId": self.sessao.device_serial,
                    "deviceType": DEVICE_TYPE,
                    "musicRequestIdentityContextToken": None,
                    "sessionId": "123-1234567-5555555",
                },
                "explain": None,
                "features": {
                    "spellCorrection": {
                        "accepted": None,
                        "allowCorrection": True,
                        "rejected": None,
                    },
                    "spiritual": None,
                    "upsell": {"allowUpsellForCatalogContent": False},
                },
                "locale": self.regiao.locale,
                "musicTerritory": self.regiao.pais,
                "query": termo,
                "queryMetadata": None,
                "resultSpecs": [
                    {
                        "contentRestrictions": {
                            "allowedParentalControls": {"hasExplicitLanguage": True},
                            "assetQuality": {"quality": []},
                            "contentTier": "PRIME" if self.regiao.pais == "IN" else "UNLIMITED",
                            "eligibility": None,
                        },
                        "documentSpecs": [
                            {
                                "fields": [
                                    "__default",
                                    "parentalControls.hasExplicitLanguage",
                                    "contentTier",
                                    "artOriginal",
                                    "contentEncoding",
                                ],
                                "filters": None,
                                "type": tipo_catalogo,
                            }
                        ],
                        "label": tipo_catalogo,
                        "maxResults": max(1, min(limite, 100)),
                        "pageToken": None,
                        "topHitSpec": None,
                    }
                ],
            },
        )
        resultados: list[ResultadoBusca] = []
        vistos: set[str] = set()
        categorias = resposta.get("results")
        if isinstance(categorias, list):
            for categoria in categorias:
                if not isinstance(categoria, dict):
                    continue
                hits = categoria.get("hits")
                if not isinstance(hits, list):
                    continue
                for hit in hits:
                    if not isinstance(hit, dict):
                        continue
                    documento = hit.get("document")
                    if not isinstance(documento, dict):
                        continue
                    resultado = _resultado_busca_de(documento, tipo)
                    if resultado is None or resultado.asin in vistos:
                        continue
                    vistos.add(resultado.asin)
                    resultados.append(resultado)
        return resultados[:limite]

    # -- manifesto e licença ---------------------------------------------
    def manifestos(self, asins: list[str]) -> dict[str, Manifesto]:
        """Manifesto DASH por ASIN (até 10 por chamada, como a referência)."""
        customer_id = self.garantir_customer_id()
        saida: dict[str, Manifesto] = {}
        for inicio in range(0, len(asins), 10):
            lote = asins[inicio : inicio + 10]
            agente = (
                f"Harley/{HARLEY_VERSION} Harley/{APP_VERSION} "
                f"( {uuid.uuid4()} {lote[0]} )"
            )
            resposta = self._chamada(
                "dmls/getDashManifestsV2",
                "com.amazon.digitalmusiclocator.DigitalMusicLocatorServiceExternal.getDashManifestsV2",
                {
                    "appInfo": {"musicAgent": agente},
                    "contentIdList": [
                        {"identifier": asin, "identifierType": "ASIN"} for asin in lote
                    ],
                    "contentProtectionList": ["GROUP_PSSH", "TRACK_PSSH"],
                    "customerInfo": {
                        "entitlementList": [
                            "NIGHTWING",
                            "SONIC_RUSH",
                            "HAWKFIRE",
                            "ROBIN",
                            "KATANA",
                            "MERCURY",
                        ],
                        "marketplaceId": self.regiao.marketplace_id,
                        "territoryId": self.regiao.pais,
                    },
                    "customerId": customer_id,
                    "deviceToken": {
                        "deviceId": self.sessao.device_serial,
                        "deviceTypeId": DEVICE_TYPE,
                    },
                    "musicDashVersionList": ["SIREN_KATANA"],
                    "try3dAsinSubstitution": False,
                    "tryAsinSubstitution": True,
                },
                user_agent=USER_AGENT_HARLEY,
                extras={"Accept": "application/json, text/javascript, */*"},
            )
            respostas = resposta.get("contentResponseList")
            if not isinstance(respostas, list) or not respostas:
                raise DownloadError("manifesto: Amazon não devolveu contentResponseList")
            for item in respostas:
                if not isinstance(item, dict):
                    continue
                identificador = item.get("contentIdentifier")
                asin = ""
                if isinstance(identificador, dict):
                    asin = str(identificador.get("identifier") or "")
                status = str(item.get("contentResponseStatusCode") or "")
                xml = item.get("manifest")
                if status != "SUCCESS" or not isinstance(xml, str) or not xml.strip():
                    # Falha de um ASIN vira ausência no dict; quem chama
                    # transforma em erro daquele item, sem derrubar o lote.
                    continue
                saida[asin] = parse_mpd(xml, asin=asin)
        return saida

    def manifesto(self, asin: str) -> Manifesto:
        manifestos = self.manifestos([asin])
        if asin in manifestos:
            return manifestos[asin]
        if manifestos:
            return next(iter(manifestos.values()))
        raise DownloadError(f"manifesto de {asin} não devolvido")

    def licenca(self, asin: str, desafio_base64: str) -> str:
        """Desafio Widevine (base64) -> licença (base64)."""
        agente = (
            f"Harley/{HARLEY_VERSION} Harley/{APP_VERSION} "
            f"( {uuid.uuid4()} {asin} )"
        )
        resposta = self._chamada(
            "dmls/getLicenseForPlaybackV2",
            "com.amazon.digitalmusiclocator.DigitalMusicLocatorServiceExternal.getLicenseForPlaybackV2",
            {
                "DrmType": "WIDEVINE",
                "appInfo": {"musicAgent": agente},
                "deviceToken": {
                    "deviceId": self.sessao.device_serial,
                    "deviceTypeId": DEVICE_TYPE,
                },
                "licenseChallenge": desafio_base64,
                "persistent": False,
            },
            user_agent=USER_AGENT_NAVEGADOR,
            extras={
                "Origin": f"https://music.amazon.{self.regiao.dominio}",
                "Referer": f"https://music.amazon.{self.regiao.dominio}/",
            },
        )
        licenca = resposta.get("license")
        if not isinstance(licenca, str) or not licenca:
            raise DownloadError("licença Widevine não devolvida pela Amazon")
        return licenca

    # -- letras -------------------------------------------------------------
    def letra(self, asin: str) -> dict[str, Any]:
        """Resposta crua do xray para a faixa (parse em letras/amazon.py)."""
        tld = {"FE": "co.jp", "NA": "com", "EU": "eu"}[self.regiao.continente]
        resposta = self._post_assinado(
            f"https://music-xray-service.amazon.{tld}/",
            "com.amazon.musicxray.MusicXrayService.getLyricsByTrackAsinBatch",
            {
                "trackAsinsAndMarketplaceList": [
                    {"asin": asin, "musicTerritory": self.regiao.pais}
                ]
            },
        )
        lista = resposta.get("lyricsResponseList")
        if isinstance(lista, list) and lista and isinstance(lista[0], dict):
            return lista[0]
        return resposta

    # -- download do stream --------------------------------------------------
    def baixar_stream(self, url: str) -> bytes:
        """GET da BaseURL inteira (o fMP4 completo), com os cookies da sessão."""
        cabecalhos = {"User-Agent": USER_AGENT_HARLEY}
        if self.sessao.cookie:
            cabecalhos["Cookie"] = self.sessao.cookie
        status, _cab, corpo = self._transporte("GET", url, cabecalhos, b"")
        if status != 200:
            raise DownloadError(f"download do stream respondeu HTTP {status}")
        if not corpo:
            raise DownloadError("download do stream veio vazio")
        return corpo

    def baixar_capa(self, url: str) -> bytes:
        status, _cab, corpo = self._transporte(
            "GET", url, {"User-Agent": USER_AGENT_APP}, b""
        )
        if status != 200 or not corpo:
            raise DownloadError(f"capa respondeu HTTP {status}")
        return corpo


# -- parse de metadados ----------------------------------------------------


def _dict(valor: Any) -> dict[str, Any]:
    return valor if isinstance(valor, dict) else {}


def _texto(valor: Any) -> str:
    return valor.strip() if isinstance(valor, str) else ""


def _inteiro(valor: Any) -> int | None:
    if isinstance(valor, bool):
        return None
    if isinstance(valor, int):
        return valor
    if isinstance(valor, str) and valor.strip().isdigit():
        return int(valor.strip())
    return None


def _data_e_ano(bruto: dict[str, Any]) -> tuple[str, int | None]:
    """originalReleaseDate/merchantReleaseDate em ms -> (AAAA-MM-DD, ano)."""
    for chave in ("originalReleaseDate", "merchantReleaseDate"):
        valor = bruto.get(chave)
        if isinstance(valor, (int, float)) and valor > 0:
            instante = datetime.fromtimestamp(valor / 1000, tz=timezone.utc)
            return instante.strftime("%Y-%m-%d"), instante.year
        if isinstance(valor, str) and len(valor) >= 4 and valor[:4].isdigit():
            return valor[:10], int(valor[:4])
    return "", None


def _sem_rotulo_explicito(nome: str) -> str:
    for sufixo in (" [Explicit]", " [Clean]"):
        if nome.endswith(sufixo):
            return nome[: -len(sufixo)].strip()
    return nome


def _album_de(bruto: dict[str, Any]) -> Album:
    produto = _dict(bruto.get("productDetails"))
    artista = _dict(bruto.get("artist"))
    data, ano = _data_e_ano(bruto)
    return Album(
        asin=str(bruto.get("asin") or bruto.get("globalAsin") or bruto.get("requestedAsin") or ""),
        titulo=_sem_rotulo_explicito(_texto(bruto.get("title"))),
        artista=_texto(bruto.get("primaryArtistName")) or _texto(artista.get("name")),
        artista_asin=str(artista.get("asin") or ""),
        ano=ano,
        data=data,
        capa_url=_texto(bruto.get("image")),
        genero=_texto(produto.get("primaryGenreName")),
        gravadora=_texto(produto.get("label")) or _texto(produto.get("merchantName")),
        copyright=_texto(produto.get("copyright")),
        total_faixas=_inteiro(bruto.get("trackCount")),
    )


def _faixa_de(bruto: dict[str, Any], album_bruto: dict[str, Any]) -> Faixa:
    album = _album_de(album_bruto) if album_bruto else Album(asin="", titulo="")
    artista = _dict(bruto.get("artist"))
    album_ref = _dict(bruto.get("album"))
    controles = _dict(bruto.get("parentalControls"))
    explicita = controles.get("hasExplicitLanguage")
    duracao = bruto.get("duration")
    compositores_brutos = bruto.get("songWriters")
    compositores = (
        [str(c).strip() for c in compositores_brutos if str(c).strip()]
        if isinstance(compositores_brutos, list)
        else []
    )
    data, ano = _data_e_ano(album_bruto) if album_bruto else ("", None)
    return Faixa(
        asin=str(bruto.get("asin") or bruto.get("globalAsin") or ""),
        titulo=_sem_rotulo_explicito(_texto(bruto.get("title"))),
        artista=_texto(artista.get("name")) or album.artista,
        artista_asin=str(artista.get("asin") or ""),
        album=_texto(album_ref.get("title")) or album.titulo,
        album_asin=str(album_ref.get("asin") or "") or album.asin,
        artista_album=album.artista,
        numero=_inteiro(bruto.get("trackNum")),
        total_faixas=album.total_faixas,
        disco=_inteiro(bruto.get("discNum")),
        duracao_segundos=float(duracao) if isinstance(duracao, (int, float)) else None,
        ano=ano,
        data=data,
        isrc=_texto(bruto.get("isrc")),
        explicita=explicita if isinstance(explicita, bool) else None,
        capa_url=album.capa_url,
        compositores=compositores,
        genero=album.genero,
        gravadora=album.gravadora,
        copyright=album.copyright,
    )


def _playlist_de(resposta: dict[str, Any], asin: str) -> Playlist:
    bruto = _dict(resposta.get("playlist")) or resposta
    metadados = _dict(bruto.get("metadata"))
    capa = ""
    arte = metadados.get("fourSquareArt")
    if isinstance(arte, dict):
        capa = _texto(arte.get("url"))
    playlist = Playlist(
        asin=asin,
        titulo=_texto(metadados.get("title")) or _texto(bruto.get("title")) or asin,
        capa_url=capa,
        curador=_texto(metadados.get("curatedBy")),
    )
    faixas_brutas = bruto.get("tracks")
    if isinstance(faixas_brutas, list):
        for item in faixas_brutas:
            if not isinstance(item, dict):
                continue
            faixa = _faixa_playlist_de(item)
            if faixa is not None:
                playlist.faixas.append(faixa)
    if not playlist.faixas:
        raise DownloadError(f"playlist {asin} sem faixas na resposta da Amazon")
    return playlist


def _faixa_playlist_de(item: dict[str, Any]) -> Faixa | None:
    dados = _dict(item.get("metadata")) or item
    asin = str(
        dados.get("asin")
        or dados.get("trackAsin")
        or item.get("asin")
        or item.get("trackAsin")
        or ""
    )
    if not asin:
        return None
    duracao = dados.get("duration")
    return Faixa(
        asin=asin,
        titulo=_sem_rotulo_explicito(_texto(dados.get("title"))),
        artista=_texto(dados.get("artistName")),
        artista_asin=str(dados.get("artistAsin") or ""),
        album=_texto(dados.get("albumName")),
        album_asin=str(dados.get("albumAsin") or ""),
        artista_album=_texto(dados.get("albumArtistName")),
        numero=_inteiro(dados.get("trackNum")),
        disco=_inteiro(dados.get("discNum")),
        duracao_segundos=float(duracao) if isinstance(duracao, (int, float)) else None,
        capa_url=_texto(dados.get("albumCoverImageLarge"))
        or _texto(dados.get("albumCoverImageFull")),
        genero=_texto(dados.get("albumPrimaryGenre")) or _texto(dados.get("primaryGenre")),
    )


def _resultado_busca_de(documento: dict[str, Any], tipo: str) -> ResultadoBusca | None:
    asin = str(
        documento.get("asin")
        or documento.get("albumAsin")
        or documento.get("artistAsin")
        or documento.get("seriesAsin")
        or ""
    )
    if not asin:
        return None
    titulo = _texto(documento.get("title")) or _texto(documento.get("name"))
    artista = (
        _texto(documento.get("primaryArtistName"))
        or _texto(documento.get("artistName"))
        or _texto(documento.get("artist"))
    )
    return ResultadoBusca(asin=asin, tipo=tipo, titulo=titulo or asin, artista=artista)
