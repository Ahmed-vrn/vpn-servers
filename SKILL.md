---
name: VPN Working List
version: 3.0.0
description: Ask the user for a subscription list or server links, actively hunt for fresh Russia-ready subscriptions across GitHub and the broader Internet on every refresh, test which servers genuinely route traffic without TSPU/DPI throttling, and merge the working ones into a single file on the Desktop (~/Desktop/vpn-servers.txt), deleting the previous result first. App-agnostic. Includes the Russia Mobile & TSPU Edition: carrier profiles (MTS, Megafon, Beeline, Tele2/T2), Russian whitelist SNI validation, Smart Russia-Sieve for massive feeds, TSPU silent-throttling detection, and Clash split routing.
---
# VPN Working List (v3.0 — Live Russia Hunter & Anti-TSPU Edition)

Builds **one clean, verified list of VPN servers that actually work** from a subscription list the user supplies—augmented by a **live multi-vector discovery engine** that hunts across **GitHub, GitLab, Codeberg, GitVerse, aggregator READMEs, and public Telegram web feeds** for fresh Russia-compatible configurations on every update.

It is **app-agnostic**: the output is a universal subscription/links file you can import into any VPN client (`v2rayNG`, `Hiddify`, `NekoBox`, `Throne`, `Streisand`, `Amnezia`, `Clash/Mihomo`, …). It never touches any installed application unless explicitly asked.

---

## 1. Source Handling — Fully Automatic by Default

The pipeline **never blocks waiting for input**. If the user supplies nothing, it
automatically uses the daily `sources.txt` plus live GitHub/Internet discovery
(`--refresh-sources`), hunts fresh sources, extracts the links, tests them and
writes the result. No question is asked and no manual step is required.

If the user *does* provide a source, accept any of:
- One or more **subscription URLs** (or a URL to a sources list),
- A **local file** containing subscriptions or share-links,
- **Pasted share-links** (`vless://…`, `vmess://…`, `ss://…`, `trojan://…`, `hy2://…`, `tuic://…`, `wg://…`).

Pass it via `--source URL_OR_FILE` or `--links-file FILE`. Otherwise just run
`python3 scripts/run.py --single --refresh-sources --extra-sources` and everything
else is automatic.

---

## 2. What It Leaves Behind

Exactly **one file on the Desktop**: `~/Desktop/vpn-servers.txt` — the merged working servers.
- The previous result is **deleted before every run** (`--single` implies immediate Desktop cleanup). Nothing else is written to the Desktop.
- Before deletion, a silent safety backup is saved to `~/.local/share/vpn-list/last_desktop_backup.txt` so an unexpected network outage never causes permanent data loss.

---

## 3. When to Use

- The user wants to refresh, rebuild, or re-test VPN subscriptions.
- The user wants *"only the servers that actually work, all merged into one file on the Desktop"*.
- The user wants fresh subscriptions discovered automatically from **GitHub and the wider Internet** that work in **Russia**.
- The user is on a **Russian mobile or residential network** (`MTS`, `Megafon`, `Beeline`, `Tele2/T2`, `Rostelecom`) and needs servers that survive **TSPU (ТСПУ)** active DPI, SNI whitelisting, and silent byte-counter throttling.

---

## 4. Workflow & Commands

```bash
# Normal run with live source refresh & discovery: one file on Desktop, old deleted first
python3 scripts/run.py --single --refresh-sources

# User pasted share-links or gave a file of links
python3 scripts/run.py --links-file /tmp/links.txt --single

# User gave a subscription URL or a local file of subscription URLs
python3 scripts/run.py --source 'URL_OR_FILE' --single

# User wants their source PLUS live GitHub/Internet discovery for Russia
python3 scripts/run.py --source 'URL_OR_FILE' --single --extra-sources --refresh-sources

# Quick trial on the top 400 prioritized links (RU-whitelist SNI & Reality tested first)
python3 scripts/run.py --source 'URL_OR_FILE' --single --limit 400

# Russia Mobile Edition (Carrier SNI + Live Discovery + TSPU Throttling Detection)
python3 scripts/run.py --source 'URL_OR_FILE' --single --extra-sources --refresh-sources --carrier megafon
python3 scripts/run.py --source 'URL_OR_FILE' --single --extra-sources --refresh-sources --carrier mts --throttle

# Standalone Live Discovery: hunt across GitHub, GitLab, Codeberg, Telegram Web & READMEs right now
python3 scripts/sources_ru.py --refresh --discover --force
python3 scripts/run.py --single --refresh-sources --deep-sources   # + sieve massive global feeds for RU links

# Fast salvage / re-confirmation of previous run (no subscription fetch)
python3 scripts/run.py --skip-fetch --single
python3 scripts/run.py --only-kept --single                        # confirm last survivors only

# Optional: push the stable list into Throne/Nekoray DB (app must be closed)
python3 scripts/throne_sync.py --dry-run                           # preview only
python3 scripts/throne_sync.py                                     # atomic DB backup + import
```

### Pipeline Stages (`scripts/run.py`):
1. **Fresh Extraction & SSRF Sanitization:** Reads the user-supplied source fresh on every run, decodes Markdown / JSON / HTML / Base64 / Clash YAML, blocks bogon/private LAN IPs, and performs **Pre-Test Semantic Deduplication** (ignoring `#remark` differences to cut testing time by up to 60%).
1b. **Every-Run Live Internet & GitHub Discovery (`sources_ru.py`):**
   - Queries **GitHub API** (`pushed:>7d` freshness filter, Repo Trees, Gists, and 1-hop `README.md` link extraction), **Codeberg/Forgejo**, **GitLab**, **GitVerse/GitFlic**, and **Public Telegram Web Channels (`t.me/s/…`)**.
   - Evaluates candidates using the **Russia-Suitability Score (0–100)** based on `VLESS-Reality`, `XHTTP/SplitHTTP`, `Hysteria2`, `SS-2022`, and **Russian Whitelist SNI** ratio.
   - Runs the **Smart Russia-Sieve**: when it encounters a massive (>800 links) fresh global feed, instead of discarding it, it extracts *only* the Russia-compatible links into `sources_ru_sieved_links.txt`.
   - Automatically falls back to `jsDelivr` CDN mirrors if `raw.githubusercontent.com` is throttled by the ISP.
2. **Carrier SNI & Transport Profiling (Russia):** Optionally filters and ranks links according to `MTS`, `Megafon`, `Beeline`, or `Tele2/T2` DPI rules.
3. **Real Core Multi-Pass Routing (`sing-box` & `Xray`):** Routes real traffic through each candidate (`sing-box` for standard protocols, `Xray` for `xhttp`), `--passes` rounds each, keeping those that pass ≥ `--keep` times with genuine HTTP `204` + Exit-IP verification.
4. **Low-Load Confirmation Pass:** Re-tests survivors in small batches under low concurrency to eliminate congestion false negatives.
5. **TSPU Silent-Throttling & Byte-Counter Freeze Detection:** Measures sustained throughput and catches connections that freeze after 16–64 KB, isolating slow or stalling servers into `working_throttled.txt` / `working_unstable.txt`.
6. **Smart Merge & Output:** Selects the fastest server per host, writes `~/Desktop/vpn-servers.txt` atomically, geolocates exit IPs, and builds Clash split-routing configs in the data dir.

---

## 5. Output Files (`~/.local/share/vpn-list/`)

**On the Desktop (`--single`):** only `~/Desktop/vpn-servers.txt`.
**In the Data Directory (`~/.local/share/vpn-list/`):**

| File | Meaning |
| --- | --- |
| `working_stable_unique.txt` | **Merged working list** (best server per host) — mirrored to `~/Desktop/vpn-servers.txt` |
| `working_stable_base64.txt` | Same list encoded as a Base64 subscription |
| `working_stable.txt` | All links that passed every round and confirmation |
| `working_all.txt` / `working_unique.txt` | Links that passed ≥ `--keep` rounds |
| `working_unique_base64.txt` | The ≥ `--keep` list as Base64 |
| `working_by_country.txt` + `countries.json` | Stable list sorted and annotated by country |
| `working_throttled.txt` | Connected but throttled below KB/s threshold |
| `working_unstable.txt` | Failed sustained stability or hit a TSPU byte-counter stall |
| `last_desktop_backup.txt` | Safety copy of the previous `~/Desktop/vpn-servers.txt` before deletion |
| `carrier_report.json` | Per-run stats, latency, and measured throughput |
| `source_health.json` | Per-subscription fetch status (links / new / errors) |
| `sources_ru_verified.txt` | Curated + previously discovered Russia sources that passed live health check |
| `sources_ru_discovered.txt` | Fresh subscriptions discovered from GitHub, GitLab, Codeberg & READMEs |
| `sources_ru_sieved_links.txt` | Direct Russia-compatible share-links extracted from oversized feeds & Telegram web channels |
| `sources_ru_report.json` | Full discovery & suitability report: RU-Suitability Score, Reality %, RU-SNI %, errors |
| `clash.yaml` | Clash/Mihomo config of stable servers with Russia split routing |
| `clash_simple.yaml` | Same proxies with plain global routing |

---

## 6. Live Russia-First Discovery Engine (`scripts/sources_ru.py`)

`sources_ru.py` is the intelligence hub that hunts for fresh, working Russian subscriptions on every update:

| Tier | Discovery Vector | Admission & Filtering Rule |
| --- | --- | --- |
| `core` | ~30 curated GitHub/GitVerse/CDN lists (whitelist SNI, mobile carriers, RU CIDR) | Health-checked on every refresh |
| `github_live` | GitHub Search API (`pushed:>=7d`), Repo Git Trees, Gists, and 1-hop `README.md` URL crawler | Must respond, score ≥ `35/100` on Russia-Suitability, and have ≥15%–35% RU-whitelist SNI or anti-TSPU Reality/XHTTP |
| `web_forges` | Codeberg (`codeberg.org`), GitLab (`gitlab.com`), GitVerse and GitFlic public repositories | Same strict Russia-Suitability & SNI validation |
| `telegram_web` | Public web views (`https://t.me/s/…`) of Russian VPN aggregator channels | Extracts both new subscription URLs and direct `vless`/`hy2`/`xhttp` links posted recently |
| `sieved_deep` | Massive global feeds (>800 links, including `whoahaow/rjsxrd` hourly feeds) | **Smart Russia-Sieve:** strips out generic links and keeps *only* links with Russian Whitelist SNI or `Reality`/`XHTTP`/`Hysteria2` |

```bash
python3 scripts/sources_ru.py --list                        # show curated + discovered + sieved stats
python3 scripts/sources_ru.py --refresh                     # health-check existing sources -> verified file
python3 scripts/sources_ru.py --discover --force            # hunt across GitHub + Web + Telegram right now
python3 scripts/sources_ru.py --refresh --discover --force  # full live refresh & hunt (used on updates)
```

---

## 7. Configuration (Environment Variables)

| Variable | Default | Meaning |
| --- | --- | --- |
| `VPN_SOURCE` | daily GitHub `sources.txt` | Default source-list URL or local file |
| `VPN_SINGLE_OUT` | `~/Desktop/vpn-servers.txt` | Target of `--single` |
| `VPN_DATA` | `~/.local/share/vpn-list` | Data / output directory |
| `VPN_EXTRA` | `<data>/extra_sources.txt` | Extra subscription URLs (one per line) |
| `VPN_AUTO_DISCOVER` | `1` (on during updates) | Run live GitHub + Internet discovery on every refresh/update |
| `VPN_SOURCES_TTL` | `0` on `--refresh-sources` (`14400` passive) | Cache lifetime in seconds (`0` forces live hunt every time) |
| `VPN_GITHUB_TOKEN` / `GITHUB_TOKEN` | unset (optional) | Raises GitHub API discovery rate limit from 10 to 30 req/min |
| `VPN_RU_SIEVE_MAX` | `600` | Max Russia-compatible links sieved from oversized feeds & Telegram |
| `VPN_DEEP` | `0` (off) | Also test unsieved massive general lists |
| `VPN_SOURCE_TIMEOUT` | `20` | Seconds per source during a discovery health probe |
| `VPN_FETCH_TIMEOUT` | `25` | Seconds per subscription download |
| `VPN_FETCH_RETRIES` | `1` | Retries per subscription (auto-switches to jsDelivr mirror on GitHub raw failure) |
| `VPN_FETCH_WORKERS` | `12` | Subscriptions fetched in parallel |
| `VPN_PASSES` / `VPN_KEEP` | `3` / `2` | Test rounds / rounds needed to keep |
| `VPN_CARRIER` | `auto` | `mts`, `megafon`, `beeline`, `tele2`, or `auto` |
| `VPN_THROTTLE` | `0` (auto-on with carrier) | Force silent-throttling & byte-counter stall detection |
| `VPN_THROTTLE_KBPS` | `50` | Throttled below this KB/s (Megafon profile: `80`) |
| `VPN_THROTTLE_TEST_SIZE` | `100` | Throughput test payload size in KB |
| `VPN_SUSTAINED_SECONDS` | `30` | Sustained stability test duration (seconds) |
| `VPN_GEO_CACHE` | `1` (on) | Cache IP geolocation in `geo_cache.json` |
| `VPN_MIN_STABLE` | `1` | Min stable servers for `daily_update.sh` to accept a run |
| `VPN_THRONE_SYNC` | `0` (off) | Set `1` to import the fresh list into Throne after a run |
| `VPN_THRONE_GROUP` | `شغّال ✅` | Target group name in the client DB |
| `VPN_THRONE_DB` | auto-detected | Explicit path to `throne.db` |
| `VPN_THRONE_BACKUP_DIR` | `<data>/throne-backups` | Where DB backups are kept (last 14) |

---

## 8. Safe Daily Refresh, Client Sync & GitHub Publishing

- **Daily Update (`scripts/daily_update.sh`):** Runs `sources_ru.py --refresh --discover --force` before every scheduled test so every update pulls freshly discovered GitHub and Internet sources. Backs up current outputs first and restores them if fewer than `VPN_MIN_STABLE` servers pass.
- **Throne / Nekoray Sync (`scripts/throne_sync.py`):** Refuses to run while the client is open, backs up `throne.db` + `-wal`/`-shm`, and updates only the `شغّال ✅` group.
- **GitHub Sync (`scripts/github_sync.py`):** Uploads `~/Desktop/vpn-servers.txt` to your repository only when content changes and stays above `VPN_MIN_STABLE`.

---

## 9. Reference Files

- `references/how-it-works.md` — Pipeline architecture, multi-vector discovery, and testing method.
- `references/carrier-profiles.md` — Per-carrier `Reality`, `XHTTP`, and SNI behaviour (`MTS`, `Megafon`, `Beeline`, `Tele2/T2`).
- `references/whitelist-sni.md` — Russian whitelist SNI domains and suitability scoring weights.
- `references/throttling-detection.md` — How TSPU byte-counter stalls and silent throttling are detected.

---

## Implementation notes (this installation)

- The curated `CORE` registry keeps all historical whitelist/mobile/CIDR/GitVerse lists and adds the five fresh feeds from the v3 specification; `DEEP` keeps the large general lists plus the `rjsxrd` mirrors that the sieve targets.
- `sources_ru.py` keeps the v2 API (`curated_urls`, `cached_urls`, `refresh`, `github_discover`) so `run.py`, `fetch.py` and `daily_update.sh` stay compatible.
- Direct links from `sources_ru_sieved_links.txt` are injected into the test set by `run.py` (with `VPN_AUTO_DISCOVER=1`) because they are already share-links, not subscription URLs.
- Every registry/report file is written with `tmp + fsync + os.replace`. A GitHub token is never written to the skill or config; it is read from the environment only.
