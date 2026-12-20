# amazon-music-ultra

Downloader de terminal para o Amazon Music (HD/Ultra HD), irmão do
[qobuz-dl-ultra](https://github.com/kaduvercosa/qobuz-dl-ultra) e do
[tidal-dl-ultra](https://github.com/kaduvercosa/tidal-dl-ultra), sobre o
[ultra-core](https://github.com/kaduvercosa/ultra-core): mesma organização,
mesmos comandos/modos, mesmo terminal e mesma complexidade. Só diverge o
que a plataforma impõe: login por cookie da própria conta, catálogo por
ASIN e stream protegido por Widevine.

> Estado: esqueleto completo e validado offline. Catálogo, manifesto e
> descriptografia dependem de validação contra a conta real (endpoints
> internos não documentados); até lá degradam com erro claro, sem
> inventar endpoint, campo ou qualidade. Ver `SKILL.md`.

## Instalação

```bash
pip install amazon-music-ultra
# descriptografia Widevine (extra opcional):
pip install 'amazon-music-ultra[widevine]'
```

Núcleo 100% Python puro: instala no a-Shell (iOS/iPadOS) sem compilar
nada. Sem o extra Widevine o programa abre, configura e diagnostica;
só o download protegido falha, com erro nomeando o que falta.

## Uso

```bash
amdl                      # home com todos os comandos
amdl config reset         # assistente de primeira configuração
amdl login                # guarda o cookie da sua conta (digitação oculta)
amdl doctor               # diagnóstico (login, Widevine, ultra-core)
amdl dl https://music.amazon.com.br/albums/B077FLX9ZQ
amdl dl <url> --dry-run   # simula sem baixar nem gravar
amdl config show
amdl config set directory "$PWD/Amazon Music Downloads"
```

Qualidade pedida por tier (SD/HD/Ultra HD); a qualidade mostrada em
terminal, tags e pasta é sempre a real do conteúdo, por faixa, nunca o
teto do tier.

## Licença

GPL-3.0-or-later. Projeto não afiliado à Amazon; use com a sua conta e
respeite os termos do serviço e a legislação aplicável.
