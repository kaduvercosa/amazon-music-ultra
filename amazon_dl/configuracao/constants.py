# ==============================================================================
# MÓDULO: constants.py (AMAZON-MUSIC-ULTRA)
# DESCRIÇÃO: Qualidades e formatos padrão de nome. Espelha o papel do
#            constants.py do tidal-dl-ultra/qobuz-dl-ultra.
# ==============================================================================
#
# Qualidade: número -> tier pedido.
#   0 SD       = AAC (taxa por faixa)
#   1 HD       = FLAC 16-bit/44,1 kHz (lossless)
#   2 ULTRA_HD = FLAC 24-bit, taxa por faixa
# O rótulo do tier NUNCA promete a taxa do conteúdo: a qualidade real é
# por faixa e só manifesto/arquivo dizem (regra "qualidade real em tudo").
# Os nomes SD/HD/Ultra HD são os nomes públicos dos tiers do Amazon
# Music; o valor exato que a API interna espera NÃO foi verificado na
# conta real e não é inventado aqui (ver api/cliente.py).
QUALITY_MAP = {0: "SD", 1: "HD", 2: "ULTRA_HD"}
QUALITY_BY_NAME = {v: k for k, v in QUALITY_MAP.items()}
QUALITY_LABELS = {
    0: "AAC, taxa por faixa",
    1: "FLAC 16-bit/44,1 kHz",
    2: "FLAC 24-bit, taxa por faixa",
}
QUALITY_NAMES = {0: "SD", 1: "HD", 2: "Ultra HD"}
DEFAULT_QUALITY = 2

# Templates padrão de nome, iguais aos irmãos.
DEFAULT_FOLDER_FORMAT = "{album_artist} - {album} ({year}) [{quality_tag}]"
DEFAULT_TRACK_FORMAT = "{track_number}. {title}"
DEFAULT_PLAYLIST_FOLDER_FORMAT = "{playlist_name}"
