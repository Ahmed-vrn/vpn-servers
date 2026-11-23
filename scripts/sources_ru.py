#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""VPN Working List v3.0 - Live Multi-Vector Russia Subscription Hunter.

Hunts across GitHub (repos, git trees, 1-hop README links), GitLab, Codeberg,
GitFlic/GitVerse and public Telegram web feeds; scores every feed with the
Russia-Suitability Score (0-100); sieves oversized global feeds down to the
Russia-ready links only; and falls back to jsDelivr when raw.githubusercontent
is throttled by a Russian ISP.

The v2 compatibility surface (``curated_urls``, ``cached_urls``, ``refresh``,
``github_discover``, ``probe``, ``read_urls``) is preserved so run.py/fetch.py
and daily_update.sh keep working unchanged.

Standard library only.  No API key required; GITHUB_TOKEN / VPN_GITHUB_TOKEN is
optional and only raises the GitHub rate limit.
"""
from __future__ import annotations

import argparse
import base64
import concurrent.futures as cf
import datetime as dt
import html
import ipaddress
import json
import os
import pathlib
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common  # noqa: E402

DATA = common.DATA
VERIFIED = os.path.join(DATA, "sources_ru_verified.txt")
DISCOVERED = os.path.join(DATA, "sources_ru_discovered.txt")
SIEVED = os.path.join(DATA, "sources_ru_sieved_links.txt")
REPORT = os.path.join(DATA, "sources_ru_report.json")
GITHUB_CFG = os.path.join(common.HOME, ".config", "vpn-list", "github.json")

# 0 on an explicit --refresh / --refresh-sources (Zero-TTL live hunt), 4h when passive.
PASSIVE_TTL = int(os.environ.get("VPN_SOURCES_TTL", "14400"))
PROBE_TIMEOUT = float(os.environ.get("VPN_SOURCE_TIMEOUT", "20"))
PROBE_WORKERS = int(os.environ.get("VPN_SOURCE_WORKERS", "10"))
MAX_SIEVED = int(os.environ.get("VPN_RU_SIEVE_MAX", "600"))
FRESH_DAYS = int(os.environ.get("VPN_GITHUB_FRESH_DAYS", "7"))
MAX_REPOS = int(os.environ.get("VPN_GITHUB_MAX_REPOS", "18"))
LINK_BUDGET = int(os.environ.get("VPN_RU_LINK_BUDGET", "1200"))

# ---------------------------------------------------------------------------
# 1. Curated registries + Russian whitelist SNIs
# ---------------------------------------------------------------------------

# The historical curated lists (whitelist/mobile/CIDR/GitVerse) stay first.
CORE: List[Tuple[str, str]] = [
    ("igareck-mobile", "https://raw.githubusercontent.com/igareck/vpn-configs-for-russia/refs/heads/main/Vless-Reality-White-Lists-Rus-Mobile.txt"),
    ("igareck-black-mobile", "https://raw.githubusercontent.com/igareck/vpn-configs-for-russia/main/BLACK_VLESS_RUS_mobile.txt"),
    ("igareck-white-cidr", "https://raw.githubusercontent.com/igareck/vpn-configs-for-russia/refs/heads/main/WHITE-CIDR-RU-all.txt"),
    ("igareck-white-cidr-checked", "https://raw.githubusercontent.com/igareck/vpn-configs-for-russia/refs/heads/main/WHITE-CIDR-RU-checked.txt"),
    ("igareck-white-sni-export", "https://raw.githubusercontent.com/igareck/vpn-configs-for-russia/HEAD/Export/v2rayN_PC/WHITE-SNI-RU-all-v2rayN.txt"),
    ("wlunlocker-all", "https://raw.githubusercontent.com/wlunlocker/vpn-configs/HEAD/whitelist_all.txt"),
    ("wlunlocker-cidr1", "https://raw.githubusercontent.com/wlunlocker/vpn-configs/HEAD/whitelist_cidr1_ru.txt"),
    ("wlunlocker-cidr2", "https://raw.githubusercontent.com/wlunlocker/vpn-configs/HEAD/whitelist_cidr2_ru.txt"),
    ("prometheus-white", "https://raw.githubusercontent.com/vladvarp/Prometheus/refs/heads/main/WhiteList/vless.txt"),
    ("steklo-whitelist", "https://raw.githubusercontent.com/OceaniaVPN/StekloVPN/main/configs/whitelist.txt"),
    ("zieng2-lite", "https://raw.githubusercontent.com/zieng2/wl/refs/heads/main/vless_lite.txt"),
    ("zieng2-universal", "https://raw.githubusercontent.com/zieng2/wl/refs/heads/main/vless_universal.txt"),
    ("aetris-white-lite", "https://raw.githubusercontent.com/flaafix/AetrisVPN-white-list-lite/refs/heads/main/AetrisVPN.txt"),
    ("flat447-lite", "https://raw.githubusercontent.com/FLAT447/v2ray-lists/HEAD/WHITE_LITE.txt"),
    ("avatars-ru", "https://raw.githubusercontent.com/aviamastersgh/vpn-free-russia/HEAD/ru_configs.txt"),
    ("harvester-ping", "https://raw.githubusercontent.com/luxxuria/harvester/HEAD/ping_tested.txt"),
    ("harvester-speed", "https://raw.githubusercontent.com/luxxuria/harvester/HEAD/speed_tested.txt"),
    ("goose-balanced", "https://raw.githubusercontent.com/gooseteam-hackers/GooseVPN/refs/heads/main/configs/balanced.txt"),
    ("goose-plus", "https://raw.githubusercontent.com/gooseteam-hackers/GooseVPN/refs/heads/main/configs/plus.txt"),
    ("kizyak-mobile", "https://raw.githubusercontent.com/Maskkost93/kizyak-vpn-4.0/refs/heads/main/kizyakbeta6.txt"),
    ("vlessfo-working", "https://sub.vlessfo.ru/vlessforu/working_configs.txt"),
    ("akres-whitelist", "https://vpn.akres.fun/bwl"),
    ("gitverse-272", "https://gitverse.ru/api/repos/272/wl/raw/branch/master/whitelist"),
    ("gitverse-pizduk-wl", "https://gitverse.ru/api/repos/Pizduk/PizdukVPN/raw/branch/master/WlSubPiz.txt"),
    ("gitverse-pizduk-auto", "https://gitverse.ru/api/repos/Pizduk/PizdukVPN/raw/branch/master/WLAutoPiz.txt"),
    # v3 additions from the live-hunter specification.
    ("rjsxrd-bypass-all", "https://raw.githubusercontent.com/whoahaow/rjsxrd/main/githubmirror/bypass/bypass-all.txt"),
    ("epodonios-all", "https://raw.githubusercontent.com/Epodonios/v2ray-configs/main/All_Configs_Sub.txt"),
    ("matin-all", "https://raw.githubusercontent.com/MatinGhanbari/v2ray-configs/main/subscriptions/v2ray/all_sub.txt"),
    ("barryfar-all", "https://raw.githubusercontent.com/barry-far/V2ray-config/main/All_Configs_Sub.txt"),
    ("solispirit-all", "https://raw.githubusercontent.com/SoliSpirit/v2ray-configs/main/all_configs.txt"),
]
# Keep the original order/count visible to callers that import CORE directly.

DEEP: List[Tuple[str, str]] = [
    ("subzio-alive", "https://raw.githubusercontent.com/Subzio/subzio/HEAD/ALIVE.txt"),
    ("subzio-whitelist", "https://raw.githubusercontent.com/Subzio/subzio/HEAD/WHITE_LIST_PROXY_COLLECTION.txt"),
    ("histeenn-sub", "https://raw.githubusercontent.com/histeenn/VLESS-PO-GRIBI/HEAD/deploy/sub.txt"),
    ("flarefeed-vless", "https://raw.githubusercontent.com/svinakraft-maker/FlareFeed/HEAD/public/vless.txt"),
    ("flarefeed-top500", "https://raw.githubusercontent.com/svinakraft-maker/FlareFeed/HEAD/public/Top500.txt"),
    ("avatars-all", "https://raw.githubusercontent.com/aviamastersgh/vpn-free-russia/HEAD/all_configs.txt"),
    ("flat447-full", "https://raw.githubusercontent.com/FLAT447/v2ray-lists/HEAD/WHITE_FULL.txt"),
    ("rjsxrd-bypass", "https://raw.githubusercontent.com/whoahaow/rjsxrd/refs/heads/main/githubmirror/bypass/bypass-all.txt"),
    # v3 deep mirrors; these are the feeds the Smart Russia-Sieve targets.
    ("rjsxrd-vless", "https://raw.githubusercontent.com/whoahaow/rjsxrd/main/githubmirror/default/vless.txt"),
    ("rjsxrd-hy2", "https://raw.githubusercontent.com/whoahaow/rjsxrd/main/githubmirror/default/hy2.txt"),
    ("rjsxrd-ss", "https://raw.githubusercontent.com/whoahaow/rjsxrd/main/githubmirror/default/ss.txt"),
]

PUBLIC_TG_CHANNELS_RU: List[str] = [
    ch.strip() for ch in os.environ.get(
        "VPN_TG_CHANNELS",
        "vless_reality_ru,v2ray_configs_pool,free_vless_keys,configs_v2ray_vless",
    ).split(",") if ch.strip()
]

RU_WHITELIST_SNI: Set[str] = set(common.RU_SNI_HINTS) | {
    "m.vk.com", "vkuseraudio.net", "vkvideo.ru", "userapi.com", "st.ozone.ru",
    "ir.ozone.ru", "wb.ru", "wbbasket.ru", "ya.ru", "esia.gosuslugi.ru",
    "online.sberbank.ru", "tinkoff.ru", "dzen.ru", "imgsmail.ru", "mycdn.me",
    "kinopoisk.ru", "rzd.ru", "pochta.ru", "kaspersky.ru", "1c.ru", "hh.ru",
    "habr.com", "kp.ru", "max.ru", "mos.ru", "nalog.gov.ru", "rt.ru",
    "t2.ru", "rostelecom.ru",
}

SHARE_LINK_RE = re.compile(
    r"(?:vless|vmess|ss|ssr|trojan|hy2|hysteria2|hysteria|tuic|wg|wireguard)://[^\s\"'<>`|\[\]\\]+",
    re.I,
)
SUB_URL_IN_TEXT_RE = re.compile(
    r"https://(?:raw\.githubusercontent\.com|gist\.githubusercontent\.com|"
    r"cdn\.jsdelivr\.net/gh|gitlab\.com/[^/\s]+/[^/\s]+/-/raw|"
    r"codeberg\.org/[^/\s]+/[^/\s]+/raw|"
    r"gitverse\.ru/api/repos/[^/\s]+/[^/\s]+/raw|"
    r"gitflic\.ru/api/v3/project/[^/\s]+/[^/\s]+/files/raw/[^/\s]+/[^/\s]+|"
    r"[a-z0-9-]+\.pages\.dev|[a-z0-9-]+\.workers\.dev|rentry\.co/[^\s\"'<>`]+)"
    r"/?[^\s\"'<>`)\]]*",
    re.I,
)
CANDIDATE_FILE_NAME_RE = re.compile(
    r"(?:sub|vless|reality|ru|russia|whitelist|bypass|sni|config|all|hy2|hysteria|xhttp|mobile|mts|megafon)"
    r"[^/]*\.(?:txt|sub|yaml|yml|conf|list)$",
    re.I,
)
FILE_SKIP = re.compile(
    r"(\.png|\.jpg|\.jpeg|\.gif|\.svg|\.mmdb|\.db|\.log|readme|license|\.ya?ml$|\.json$|\.go$|\.py$|\.rs$|\.md$)",
    re.I,
)
FILE_HINT = re.compile(
    r"(whitelist|white[_-]?(list|sni|cidr)|(^|[/_.-])wl([/_.-]|$)|mobile|lite|vless|sub|config|all[_-]?configs)",
    re.I,
)

# ---------------------------------------------------------------------------
# 2. Network helpers: token, CDN mirror, SSRF guard, atomic writers
# ---------------------------------------------------------------------------

def github_raw_to_jsdelivr(url: str) -> Optional[str]:
    """raw.githubusercontent.com/owner/repo/<ref>/path -> cdn.jsdelivr.net/gh/owner/repo@ref/path."""
    m = re.match(r"^https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/(.+)$", url)
    if not m:
        return None
    owner, repo, rest = m.groups()
    parts = rest.split("/", 1)
    if len(parts) != 2:
        return None
    ref, path = parts
    if ref == "refs" and path.startswith("heads/"):
        remainder = path[len("heads/"):]
        ref, _, path = remainder.partition("/")
    return f"https://cdn.jsdelivr.net/gh/{owner}/{repo}@{ref}/{path}"


def safe_discovery_url(url: str) -> bool:
    """Reject private/loopback/link-local targets harvested from untrusted READMEs."""
    try:
        p = urllib.parse.urlsplit(url)
        if p.scheme not in ("http", "https") or not p.hostname:
            return False
        host = p.hostname.lower().strip("[]")
        if host in ("localhost", "localhost.localdomain") or host.endswith((".local", ".internal")):
            return False
        try:
            ip = ipaddress.ip_address(host)
            return not (ip.is_private or ip.is_loopback or ip.is_link_local or
                        ip.is_reserved or ip.is_multicast or ip.is_unspecified)
        except ValueError:
            return not host.startswith("metadata.") and host not in ("metadata.google.internal",)
    except Exception:
        return False


def http_get_text(url: str, timeout: Optional[float] = None,
                  headers: Optional[Dict[str, str]] = None) -> Tuple[Optional[str], Optional[str]]:
    """Fetch text; retry raw.githubusercontent through jsDelivr when throttled."""
    req_headers = {
        "User-Agent": common.USER_AGENT,
        "Accept": "*/*",
        "Cache-Control": "no-cache",
    }
    if headers:
        req_headers.update(headers)
    timeout = PROBE_TIMEOUT if timeout is None else timeout

    targets = [url]
    mirror = github_raw_to_jsdelivr(url)
    if mirror:
        targets.append(mirror)

    last_err = None
    for target in targets:
        try:
            req = urllib.request.Request(target, headers=req_headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = getattr(resp, "status", 200)
                if status != 200:
                    last_err = "HTTP_%s" % status
                    continue
                return resp.read(12 * 1024 * 1024).decode("utf-8", "ignore"), None
        except Exception as exc:  # noqa: BLE001 - mirror is the recovery path
            last_err = "%s:%s" % (type(exc).__name__, str(exc)[:100])
    return None, last_err


def http_get(url: str, timeout: Optional[float] = None) -> bytes:
    """Compatibility byte fetch used by the old probe() interface."""
    text, err = http_get_text(url, timeout)
    if text is None:
        raise urllib.error.URLError(err or "fetch_failed")
    return text.encode("utf-8")


def _config_token() -> str:
    try:
        with open(GITHUB_CFG, encoding="utf-8") as fh:
            return str(json.load(fh).get("token") or "").strip()
    except Exception:
        return ""


def github_api_headers() -> Dict[str, str]:
    token = (os.environ.get("VPN_GITHUB_TOKEN") or os.environ.get("GITHUB_TOKEN")
             or _config_token() or "").strip()
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "vpn-working-list-ru-hunter/3.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = "Bearer " + token
    return headers


def github_get(url: str, timeout: float = 15.0) -> Tuple[Optional[str], Optional[str]]:
    """GitHub request with token; transparently retry anonymously if it expired."""
    headers = github_api_headers()
    body, err = http_get_text(url, timeout=timeout, headers=headers)
    if body is None and "Authorization" in headers and err and (
            " 401" in err or "401:" in err or " 403" in err or "403:" in err):
        anonymous = dict(headers)
        anonymous.pop("Authorization", None)
        body, err = http_get_text(url, timeout=timeout, headers=anonymous)
    return body, err


def _api(url: str, token: str = "") -> Any:
    body, err = github_get(url)
    if body is None:
        raise urllib.error.URLError(err or "github_api_failed")
    return json.loads(body)


def atomic_write_lines(path: str, lines: Iterable[str], header: str = "") -> None:
    pathlib.Path(os.path.dirname(path)).mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".%s.tmp." % os.path.basename(path),
                               dir=str(pathlib.Path(path).parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            if header:
                for line in header.splitlines():
                    fh.write("# " + line + "\n")
            for item in lines:
                if str(item).strip():
                    fh.write(str(item).strip() + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def atomic_write_text(path: str, text: str) -> None:
    pathlib.Path(os.path.dirname(path)).mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".%s.tmp." % os.path.basename(path),
                               dir=str(pathlib.Path(path).parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def norm_url(url: str) -> str:
    url = (url or "").strip().strip("'\"")
    if not url:
        return ""
    url = html.unescape(url).replace("&amp;", "&")
    m = re.match(r"https?://github\.com/([^/]+)/([^/]+)/blob/([^/]+)/(.+)", url)
    if m:
        url = "https://raw.githubusercontent.com/%s/%s/%s/%s" % m.groups()
    if "raw.githubusercontent.com" in url:
        url = url.split("#", 1)[0]
    return url.split()[0] if url.split() else ""


def read_urls(path: str) -> List[str]:
    out: List[str] = []
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                u = norm_url(line)
                if u and u not in out:
                    out.append(u)
    except OSError:
        pass
    return out


def is_fresh(path: str, ttl: Optional[int] = None) -> bool:
    try:
        return (time.time() - os.path.getmtime(path)) < (PASSIVE_TTL if ttl is None else ttl)
    except OSError:
        return False


# ---------------------------------------------------------------------------
# 3. Link extraction + Russia-Suitability scoring + Smart Russia-Sieve
# ---------------------------------------------------------------------------

def maybe_decode_base64_blob(text: str) -> str:
    compact = re.sub(r"\s+", "", text.strip())
    if len(compact) < 24 or "://" in compact:
        return text
    try:
        padded = compact + "=" * (-len(compact) % 4)
        decoded = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", "ignore")
        if SHARE_LINK_RE.search(decoded):
            return text + "\n" + decoded
    except Exception:
        pass
    return text


def extract_share_links(text: str) -> List[str]:
    expanded = maybe_decode_base64_blob(text)
    links: List[str] = []
    seen: Set[str] = set()
    for m in SHARE_LINK_RE.finditer(expanded):
        link = html.unescape(m.group(0)).rstrip(".,;)]}'\">`")
        if link and link not in seen:
            seen.add(link)
            links.append(link)
    return links


def is_ru_whitelist_sni(sni: str) -> bool:
    s = (sni or "").lower().strip().strip(".")
    if not s:
        return False
    return any(s == dom or s.endswith("." + dom) for dom in RU_WHITELIST_SNI)


def _sni_of(link: str) -> str:
    try:
        if link.startswith("vmess://"):
            b = link[8:]
            data = json.loads(base64.b64decode(b + "=" * (-len(b) % 4)).decode("utf-8", "ignore"))
            return str(data.get("sni") or data.get("host") or "")
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(link).query, keep_blank_values=True)
        q = {k.lower(): v[0] for k, v in q.items()}
        return q.get("sni") or q.get("peer") or q.get("host") or q.get("servername") or ""
    except Exception:
        return ""


def inspect_link_for_russia(link: str) -> Dict[str, bool]:
    low = link.lower()
    scheme = low.split("://", 1)[0] if "://" in low else ""
    is_reality = "security=reality" in low and "pbk=" in low
    is_xhttp = any(token in low for token in ("type=xhttp", "type=splithttp", "net=xhttp"))
    is_hy2_tuic = scheme in ("hy2", "hysteria2", "tuic")
    is_ss2022 = scheme == "ss" and ("2022-blake3" in low or "2022%2dblake3" in low)
    has_ru_sni = is_ru_whitelist_sni(_sni_of(link))
    anti = is_reality or is_xhttp or is_hy2_tuic or is_ss2022
    return {
        "has_ru_sni": has_ru_sni,
        "is_reality": is_reality,
        "is_xhttp": is_xhttp,
        "is_hy2_tuic": is_hy2_tuic,
        "is_ss2022": is_ss2022,
        "is_anti_tspu_proto": anti,
        "is_russia_ready": has_ru_sni or anti,
    }


def evaluate_subscription_for_russia(url: str, timeout: Optional[float] = None) -> Dict[str, Any]:
    """Probe one feed, compute the 0-100 Russia score and sieve oversized feeds."""
    body, err = http_get_text(url, timeout=timeout)
    if body is None:
        return {"url": url, "ok": False, "error": err or "fetch_failed", "links": 0}
    links = extract_share_links(body)
    total = len(links)
    if total < 5:
        return {"url": url, "ok": False, "error": "too_few_links(%d)" % total,
                "links": total, "bytes": len(body)}

    ru_sni_count = anti_count = reality_count = xhttp_count = 0
    sieved: List[str] = []
    seen_sieved: Set[str] = set()
    for link in links:
        traits = inspect_link_for_russia(link)
        ru_sni_count += int(traits["has_ru_sni"])
        anti_count += int(traits["is_anti_tspu_proto"])
        reality_count += int(traits["is_reality"])
        xhttp_count += int(traits["is_xhttp"])
        if traits["is_russia_ready"] and link not in seen_sieved:
            # RU-SNI links are always kept; anti-TSPU-only links get an initial
            # allowance so a huge Reality feed does not drown the SNI matches.
            if traits["has_ru_sni"] or len(sieved) < 150:
                seen_sieved.add(link)
                sieved.append(link)

    ru_share = round(ru_sni_count / float(total), 4)
    anti_share = round(anti_count / float(total), 4)
    score = min(100, int((ru_share * 65) + (anti_share * 35)))
    required_ru = 0.15 if total < 300 else 0.35
    admitted_full = (total <= 800) and (
        ru_share >= required_ru or (ru_sni_count >= 15 and score >= 40)
    )
    admitted_sieve = (not admitted_full) and len(sieved) >= 10

    return {
        "url": url,
        "ok": True,
        "error": None,
        "links": total,
        "bytes": len(body),
        "ru_sni_count": ru_sni_count,
        "ru_sni_share": ru_share,
        "anti_tspu_share": anti_share,
        "reality_share": round(reality_count / float(total), 4),
        "xhttp_share": round(xhttp_count / float(total), 4),
        "ru_suitability_score": score,
        "admitted_full": admitted_full,
        "admitted_sieve": admitted_sieve,
        "sieved_links": sieved[:MAX_SIEVED] if admitted_sieve else [],
    }


def probe(url: str, timeout: Optional[float] = None) -> Dict[str, Any]:
    """Compatibility wrapper: old keys plus the v3 suitability fields."""
    res = evaluate_subscription_for_russia(url, timeout)
    if "error" not in res:
        res["error"] = ""
    res.setdefault("ru", res.get("ru_sni_count", 0))
    res.setdefault("seconds", 0.0)
    return res


def probe_many(urls: Iterable[str], workers: Optional[int] = None) -> List[Dict[str, Any]]:
    urls = list(dict.fromkeys(u for u in urls if u))
    out: List[Dict[str, Any]] = []
    with cf.ThreadPoolExecutor(max_workers=max(1, workers or PROBE_WORKERS)) as ex:
        for res in ex.map(probe, urls):
            out.append(res)
    return out


def _score(res: Dict[str, Any]) -> Tuple[int, int, int]:
    return (res.get("ru_suitability_score", 0),
            min(res.get("ru_sni_count", 0), 200),
            res.get("links", 0))


def _short(url: str, width: int = 72) -> str:
    label = url.replace("https://raw.githubusercontent.com/", "").replace("https://", "")
    return label if len(label) <= width else label[:width - 1] + "…"


# ---------------------------------------------------------------------------
# 4. Live multi-vector hunters
# ---------------------------------------------------------------------------

def hunt_github_live(days_back: Optional[int] = None,
                     max_repos: Optional[int] = None) -> Set[str]:
    """Fresh GitHub repos -> git trees -> candidate files + 1-hop README links."""
    days_back = FRESH_DAYS if days_back is None else days_back
    max_repos = MAX_REPOS if max_repos is None else max_repos
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days_back)).strftime("%Y-%m-%d")
    queries = [
        f"vless reality russia pushed:>={since}",
        f"vless sni whitelist pushed:>={since}",
        f"v2rayng sub vless pushed:>={since}",
        f"xhttp vless pushed:>={since}",
        f"обход блокировок vless pushed:>={since}",
    ]
    found: Set[str] = set()
    repos: List[Tuple[str, str, str]] = []
    seen: Set[str] = set()
    for q in queries:
        api_url = ("https://api.github.com/search/repositories?q=%s&sort=updated"
                   "&order=desc&per_page=8" % urllib.parse.quote(q))
        body, _ = github_get(api_url)
        if not body:
            continue
        try:
            for item in json.loads(body).get("items", []):
                full = item.get("full_name", "")
                if not full or full in seen or item.get("archived"):
                    continue
                seen.add(full)
                owner, repo = full.split("/", 1)
                repos.append((owner, repo, item.get("default_branch") or "main"))
                if len(repos) >= max_repos:
                    break
        except (ValueError, AttributeError):
            continue
        if len(repos) >= max_repos:
            break

    for owner, repo, branch in repos:
        tree_url = "https://api.github.com/repos/%s/%s/git/trees/%s?recursive=1" % (owner, repo, branch)
        body, _ = github_get(tree_url)
        if body:
            try:
                for node in json.loads(body).get("tree", []):
                    if node.get("type") != "blob":
                        continue
                    path = str(node.get("path", ""))
                    size = int(node.get("size") or 0)
                    if 150 <= size <= 4_500_000 and CANDIDATE_FILE_NAME_RE.search(path):
                        raw = "https://raw.githubusercontent.com/%s/%s/%s/%s" % (owner, repo, branch, path)
                        if safe_discovery_url(raw):
                            found.add(raw)
            except (ValueError, AttributeError, TypeError):
                pass
        readme = "https://raw.githubusercontent.com/%s/%s/%s/README.md" % (owner, repo, branch)
        text, _ = http_get_text(readme, timeout=12)
        if text:
            for m in SUB_URL_IN_TEXT_RE.finditer(text):
                u = norm_url(m.group(0))
                if safe_discovery_url(u):
                    found.add(u)
    return found


def hunt_alternative_git_forges() -> Set[str]:
    """Codeberg / GitLab / GitFlic / GitVerse public repositories."""
    found: Set[str] = set()

    def readme_urls(text: Optional[str]) -> None:
        if not text:
            return
        for m in SUB_URL_IN_TEXT_RE.finditer(text):
            u = norm_url(m.group(0))
            if safe_discovery_url(u):
                found.add(u)

    cb, _ = http_get_text("https://codeberg.org/api/v1/repos/search?q=vless&limit=10&sort=updated", 15)
    if cb:
        try:
            for repo in json.loads(cb).get("data", []):
                full = repo.get("full_name")
                branch = repo.get("default_branch") or "main"
                if full:
                    text, _ = http_get_text(
                        "https://codeberg.org/%s/raw/branch/%s/README.md" % (full, branch), 12)
                    readme_urls(text)
        except (ValueError, AttributeError):
            pass

    gl, _ = http_get_text(
        "https://gitlab.com/api/v4/projects?search=vless+sub&order_by=last_activity_at&per_page=8", 15)
    if gl:
        try:
            for proj in json.loads(gl):
                readme = proj.get("readme_url") or ""
                if "/-/blob/" in readme:
                    text, _ = http_get_text(readme.replace("/-/blob/", "/-/raw/"), 12)
                    readme_urls(text)
        except (ValueError, AttributeError):
            pass

    # GitVerse HTML search (its curated raw endpoints are already in CORE).
    gv, _ = http_get_text("https://gitverse.ru/search?q=vless%20reality", 12)
    if gv:
        for u in re.findall(r"https://gitverse\.ru/api/repos/[^\s\"'<>`)]+", gv):
            u = u.rstrip(".,;)]}'\"")
            if safe_discovery_url(u):
                found.add(u)

    # GitFlic public project search API.
    gf, _ = http_get_text("https://gitflic.ru/api/v3/project/search?search=vless&page=0&size=10", 12)
    if gf:
        try:
            payload = json.loads(gf)
            items = payload.get("content", payload) if isinstance(payload, dict) else payload
            for proj in items if isinstance(items, list) else []:
                name = proj.get("name") or ""
                user = (proj.get("user") or {}).get("nickname") if isinstance(proj.get("user"), dict) else ""
                if name and user:
                    text, _ = http_get_text(
                        "https://gitflic.ru/api/v3/project/%s/%s/files/raw/master/README.md" % (user, name), 12)
                    readme_urls(text)
        except (ValueError, AttributeError, TypeError):
            pass
    return found


def hunt_public_telegram_web(
        channels: Iterable[str] = PUBLIC_TG_CHANNELS_RU) -> Tuple[Set[str], List[str]]:
    """Public t.me/s/<channel> web pages: subscription URLs + direct RU links."""
    subs: Set[str] = set()
    direct: List[str] = []
    seen: Set[str] = set()
    for ch in channels:
        clean = ch.strip().lstrip("@")
        if not clean:
            continue
        page, _ = http_get_text("https://t.me/s/%s" % clean, timeout=15)
        if not page:
            continue
        for m in SUB_URL_IN_TEXT_RE.finditer(page):
            u = norm_url(html.unescape(m.group(0)).rstrip(".,;)]}'\""))
            if safe_discovery_url(u):
                subs.add(u)
        for link in extract_share_links(page):
            if link not in seen and inspect_link_for_russia(link)["is_russia_ready"]:
                seen.add(link)
                direct.append(link)
    return subs, direct


# ---------------------------------------------------------------------------
# 5. Orchestration: refresh, discovery, compatibility helpers, CLI
# ---------------------------------------------------------------------------

def _gather_sieved(results: Iterable[Dict[str, Any]], pool: List[str], seen: Set[str]) -> None:
    for res in results:
        for link in res.get("sieved_links", []):
            if link not in seen and len(pool) < MAX_SIEVED:
                seen.add(link)
                pool.append(link)


def live_discover(force: bool = True, quiet: bool = False,
                  candidates: Optional[Iterable[str]] = None) -> Tuple[List[str], List[str], List[Dict[str, Any]]]:
    """Run all hunters, score candidates and return (subscriptions, sieved links, report)."""
    ttl = 0 if force else PASSIVE_TTL
    if not force and is_fresh(DISCOVERED, ttl):
        if not quiet:
            print("[DISCOVER] cache within TTL; use --force to hunt live right now.", flush=True)
        return read_urls(DISCOVERED), read_urls(SIEVED), []

    if not quiet:
        print("[DISCOVER] live hunt: GitHub + GitLab + Codeberg + GitFlic/GitVerse + Telegram web…", flush=True)
    urls: Set[str] = set(candidates or [])
    urls.update(read_urls(DISCOVERED))
    urls -= set(u for _n, u in CORE) | set(u for _n, u in DEEP)

    urls.update(hunt_github_live())
    urls.update(hunt_alternative_git_forges())
    tg_subs, tg_direct = hunt_public_telegram_web()
    urls.update(tg_subs)
    urls = {u for u in urls if safe_discovery_url(u)}

    sieved_pool: List[str] = []
    seen_sieved: Set[str] = set()
    for link in tg_direct:
        if link not in seen_sieved and len(sieved_pool) < MAX_SIEVED:
            seen_sieved.add(link)
            sieved_pool.append(link)

    results = probe_many(sorted(urls))
    admitted: List[Dict[str, Any]] = []
    for res in results:
        if not res.get("ok"):
            continue
        if res.get("admitted_full"):
            admitted.append(res)
        elif res.get("admitted_sieve"):
            _gather_sieved([res], sieved_pool, seen_sieved)

    admitted.sort(key=_score, reverse=True)
    bounded: List[str] = []
    running = 0
    for res in admitted:
        cnt = res.get("links", 0)
        if running + cnt > LINK_BUDGET and bounded:
            continue
        bounded.append(res["url"])
        running += cnt
    return bounded, sieved_pool, results


def github_discover(force: bool = False, quiet: bool = False,
                    days: Optional[int] = None, max_repos: Optional[int] = None) -> List[str]:
    """v2-compatible entry point, now backed by the v3 multi-vector hunter."""
    accepted, sieved, _ = live_discover(force=force, quiet=quiet)
    merged = list(dict.fromkeys(accepted))[:30]
    atomic_write_lines(
        DISCOVERED, merged,
        "vpn-list v3 — auto-discovered Russia sources (live multi-vector hunt)\n"
        "discovered: %s · accepted: %d · ttl: %d seconds" % (
            dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            len(merged), 0 if force else PASSIVE_TTL))
    if sieved:
        atomic_write_lines(SIEVED, sieved[:MAX_SIEVED],
                           "vpn-list v3 — Russia-ready direct links sieved from large feeds & Telegram")
    if not quiet:
        print("  اكتشاف حيّ: +%d اشتراكًا و%d رابطًا مباشرًا جاهزًا لروسيا" % (
            len(merged), len(sieved)), flush=True)
    return merged


def refresh(discover: bool = False, deep: bool = False, force: bool = False,
            quiet: bool = False) -> List[str]:
    """Probe curated sources, admit/sieve them, optionally run live discovery."""
    os.makedirs(DATA, exist_ok=True)
    sources = list(CORE) + (list(DEEP) if deep else [])
    extras = read_urls(common.EXTRA)
    previous = read_urls(VERIFIED)
    discovered = read_urls(DISCOVERED)
    urls: List[str] = []
    for _name, url in sources:
        if url not in urls:
            urls.append(url)
    for u in previous + discovered + extras:
        if u not in urls:
            urls.append(u)

    if not force and is_fresh(VERIFIED, 0 if discover else PASSIVE_TTL):
        if not quiet:
            print("  المصادر الموثّقة حديثة — يُستخدم المخزّن (مرّر --force لحياة فورية)", flush=True)
        if discover:
            github_discover(force=True, quiet=quiet)
        return read_urls(VERIFIED)

    if not quiet:
        print("  فحص %d مصدرًا (Russia-Suitability)…" % len(urls), flush=True)
    results = probe_many(urls)
    alive = [r for r in results if r.get("ok", False)]
    alive.sort(key=_score, reverse=True)

    full_urls: List[str] = []
    sieved_pool: List[str] = []
    seen_sieved: Set[str] = set()
    for res in alive:
        if res.get("admitted_full"):
            full_urls.append(res["url"])
        elif res.get("admitted_sieve"):
            _gather_sieved([res], sieved_pool, seen_sieved)

    atomic_write_lines(
        VERIFIED, full_urls,
        "vpn-list v3 — verified Russia sources\n"
        "checked: %s\nalive: %d of %d\n"
        "regenerate: python3 sources_ru.py --refresh --force" % (
            dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            len(alive), len(results)))
    if sieved_pool:
        atomic_write_lines(SIEVED, sieved_pool[:MAX_SIEVED],
                           "vpn-list v3 — Russia-ready direct links sieved from oversized feeds")

    report = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "schema_version": "3.0",
        "mode": "russia-first",
        "scoring": "ru_sni_share*65 + anti_tspu_share*35",
        "probed": len(results),
        "alive": len(alive),
        "admitted_full": len(full_urls),
        "sieved_direct_links_count": len(sieved_pool),
        "sources": sorted(results, key=_score, reverse=True),
    }
    atomic_write_text(REPORT, json.dumps(report, ensure_ascii=False, indent=2) + "\n")

    if not quiet:
        for r in sorted(results, key=_score, reverse=True):
            mark = "✔" if r.get("ok") else "✘"
            info = (("%d روابط، روسي %d، نقاط %d" % (
                r.get("links", 0), r.get("ru_sni_count", 0),
                r.get("ru_suitability_score", 0))) if r.get("ok") else r.get("error", ""))
            print("   %s %-62s %s" % (mark, _short(r.get("url", "")), info), flush=True)
        print("  صالح: %d/%d — الملف: %s" % (len(alive), len(results), VERIFIED), flush=True)

    if discover:
        github_discover(force=True, quiet=quiet)
    return full_urls


def curated_urls(deep: bool = False) -> List[str]:
    urls = [u for _n, u in CORE]
    if deep:
        urls += [u for _n, u in DEEP]
    return urls


def cached_urls(deep: bool = False, discover_if_stale: bool = True) -> List[str]:
    urls = curated_urls(deep)
    if discover_if_stale and os.environ.get("VPN_AUTO_DISCOVER", "1") not in ("0", "false", "no"):
        if not is_fresh(DISCOVERED, PASSIVE_TTL):
            try:
                github_discover(force=True, quiet=True)
            except Exception:
                pass
    for path in (VERIFIED, DISCOVERED, common.EXTRA):
        urls += read_urls(path)
    out: List[str] = []
    for u in urls:
        if u and u not in out and safe_discovery_url(u):
            out.append(u)
    return out


def sieved_links() -> List[str]:
    """Direct Russia-ready links produced by the Smart Russia-Sieve (run.py uses this)."""
    return read_urls(SIEVED)


def main(argv: Optional[List[str]] = None) -> int:
    global PROBE_TIMEOUT
    parser = argparse.ArgumentParser(description="Russia-First Live Subscription Registry & Hunter v3.0")
    parser.add_argument("--list", action="store_true", help="list curated/deep/discovered/sieved sources")
    parser.add_argument("--refresh", action="store_true", help="health-check and score all sources")
    parser.add_argument("--discover", action="store_true", help="live hunt across GitHub/Web/Telegram")
    parser.add_argument("--force", action="store_true", help="bypass TTL: live hunt on every call")
    parser.add_argument("--deep", action="store_true", help="include the massive global feeds")
    parser.add_argument("--json", action="store_true", help="print a JSON summary")
    parser.add_argument("--timeout", type=float, default=PROBE_TIMEOUT)
    args = parser.parse_args(argv)
    PROBE_TIMEOUT = args.timeout

    if args.list and not (args.refresh or args.discover):
        print("=== CORE CURATED RUSSIA SOURCES ===")
        for name, url in CORE:
            print("  %-24s %s" % (name, url))
        print("\n=== DEEP SOURCES ===")
        for name, url in DEEP:
            print("  %-24s %s" % (name, url))
        if os.path.exists(DISCOVERED):
            print("\n=== DISCOVERED LIVE SOURCES ===")
            for u in read_urls(DISCOVERED):
                print("  ", u)
        if os.path.exists(SIEVED):
            links = read_urls(SIEVED)
            print("\n=== SIEVED DIRECT RUSSIA LINKS: %d ===" % len(links))
        return 0

    if not (args.refresh or args.discover):
        args.refresh = True
    if args.refresh:
        refresh(discover=args.discover, deep=args.deep, force=args.force)
    elif args.discover:
        github_discover(force=args.force)
    if args.json:
        print(json.dumps({"verified": read_urls(VERIFIED), "discovered": read_urls(DISCOVERED),
                          "sieved_count": len(read_urls(SIEVED)), "report": REPORT},
                         ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
