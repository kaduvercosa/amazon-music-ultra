"""Exceções do amazon-music-ultra, em pt-BR e sem traceback cru na tela."""


class AmazonUltraError(Exception):
    """Erro esperado do programa (mostrado sem traceback)."""


class ConfigError(AmazonUltraError):
    """Configuração inválida ou pasta inutilizável."""


class AuthError(AmazonUltraError):
    """Login ausente, expirado ou recusado."""


class NaoVerificadoError(AmazonUltraError):
    """Caminho que depende de endpoint/campo ainda não verificado na conta real.

    Regra da família ultra: nunca inventar fato de API. Onde o Amazon
    ainda não foi validado contra a conta real, o programa degrada com
    este erro claro em vez de chutar endpoint, campo ou máximo.
    """


class WidevineIndisponivelError(AmazonUltraError):
    """Extra de descriptografia ausente ou sem CDM utilizável."""


class DownloadError(AmazonUltraError):
    """Falha de um item do lote (não derruba os vizinhos)."""
