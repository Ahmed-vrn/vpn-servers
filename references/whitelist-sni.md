# Whitelist SNI Domains (Russia)

Using an SNI from a Russian whitelisted domain significantly increases the
chance of passing TSPU. Domains are matched by suffix, so `sub.yandex.ru`
matches `yandex.ru`.

## Universal
- `yandex.ru`, `yandex.net`, `yastatic.net`
- `vk.com`, `userapi.com`, `vkvideo.ru`
- `mail.ru`, `ok.ru`, `max.ru`
- `gosuslugi.ru`, `mos.ru`, `rt.ru`, `rbc.ru`
- `ozon.ru`, `wildberries.ru`, `avito.ru`, `2gis.ru`, `dzen.ru`, `rutube.ru`
- `sberbank.ru`, `tinkoff.ru`, `vtb.ru`
- `x5.ru`, `5post-gate.x5.ru`

The full hint list lives in `scripts/common.py` (`RU_SNI_HINTS`) and is extended
by `sources_ru.py` (`RU_WHITELIST_SNI`). It is used for **ranking** (which links
to test first), as the carrier allow-list, and for the v3 Russia-Suitability
Score:

```
score = min(100, RU_SNI_share * 65 + anti_TSPU_share * 35)
anti_TSPU = VLESS-Reality(pbk+sid) | XHTTP/SplitHTTP | Hysteria2/TUIC | SS-2022
admitted_full = links <= 800 AND (RU_SNI_share >= 15%/35% OR (RU_SNI >= 15 AND score >= 40))
otherwise, if >= 10 links qualify -> Smart Russia-Sieve (cap VPN_RU_SIEVE_MAX, default 600)
```

A plain `VMess` list without whitelist SNI or a modern transport scores 0 and is
never admitted as a full subscription. Unencrypted VMess is also the profile
TSPU blocks first.

## MTS-specific (strictest)
- `sun6-21.userapi.com`, `web.max.ru`, `download.max.ru`, `calls.max.ru`
- plus the universal list above

## Megafon-specific
- `rutube.ru`, `vkvideo.ru`, `ozon.ru`, `kinopoisk.ru`, `wildberries.ru`
- plus the universal list above

## Beeline-specific
- `yandex.ru`, `yandex.net`, `vk.com`, `mail.ru`
- plus the universal list above

## Tele2
- lenient: any SNI is accepted.

Links are filtered by `retest.filter_links()` before testing. A profile only
filters when `requires_ru_sni` is set (Megafon and MTS). Beeline/Tele2 keep any
SNI, and `auto` filters only when a whitelist environment is detected.

The lists are best-effort guidance from public Russian whitelist profiles, not
a guarantee: the live connectivity test always makes the final decision.
