# Анализатор учится (Yukogram 2.2.0) — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** анализатор файлов запоминает и узнаёт виденное, переделки и почерк злоумышленника, раз в день сверяется со свежими базами abuse.ch, пересверяет старые файлы задним числом, учится на отметках «Это вирус» / «Ложная тревога» и учитывает ±реп отправителей.

**Architecture:** четыре новых модуля без внешних зависимостей. `fuzzy.py` — TLSH (формат T1) и imphash. `threatdb.py` — sqlite-хранилище баз и выученного. `feeds.py` — загрузка и разбор abuse.ch. `learning.py` — сверка файла с базами и выученным, решение «учиться ли», обучение, откат. `filecheck.verdict()` получает постоянные имена примет, понимание PUA, отметку пользователя, ±реп и поправки весов. `engine.py` склеивает всё это в проверку файлов, пересверку, ежедневное обновление и API. Интерфейс: разбор файла, раздел «Чему научился», настройки, значок ±реп.

**Tech Stack:** Python 3.10+ (в программе — встроенный 3.12), stdlib: sqlite3, urllib, csv, hashlib, zipfile, gzip. Starlette (уже есть). Vanilla JS/CSS в `app/yukogram/web`.

**Spec:** `docs/superpowers/specs/2026-11-25-analyzer-learning-design.md`

## Global Constraints

- Только стандартная библиотека Python, новых зависимостей и двоичных модулей нет.
- Файлы и их хэши никуда не отправляются. В сеть уходят только запросы на скачивание списков abuse.ch с личным ключом.
- Образцы вирусов (datalake и подобные) не скачиваются никогда.
- Ключ `abuse_key` — секрет: добавлен в `config.SECRET_KEYS`, не попадает в журнал, логи и тексты ошибок.
- Данные баз не попадают в репозиторий и в `download/Yukogram.zip`.
- abuse.ch: обновление раз в сутки, первое — через 180 с после запуска; ручное «Обновить сейчас» — не чаще раза в 3600 с.
- Эндпоинты:
  - `https://mb-api.abuse.ch/v2/files/exports/{key}/recent.csv`;
  - POST `https://threatfox-api.abuse.ch/api/v1/` с заголовком `Auth-Key`, тело `{"query": "get_iocs", "days": N}` (7 в первый раз, потом 2);
  - `https://urlhaus-api.abuse.ch/v2/files/exports/{key}/recent.csv`.
- Срок хранения:
  - MalwareBazaar — 180 дней;
  - ThreatFox — пока `last_seen` моложе 183 дней;
  - URLhaus — 30 дней;
  - не больше 400 000 образцов.
- Веса:

  | Что | Уровень | Вес |
  |---|---|---|
  | точный хэш в базе или в своей памяти | danger | 90 |
  | TLSH ≤ 30 | danger | 50 |
  | TLSH 31–60 | warn | 20 |
  | imphash | warn | 18 |
  | бот, вебхук, адрес, как у пойманного | danger | 60 |
  | ThreatFox | danger | 60 |
  | URLhaus | danger | 45 |
  | имя и размер | danger | 60 |
  | отправитель уже присылал вирус | warn | 20 |
  | волна (≥ 3 отправителя за 24 ч) | warn | 22 |
  | −реп | warn | 20 |

  Слабое выученное: вес × 0,6 и уровень warn. Поправка примет: (1 + верных) / (1 + верных + ложных), только при ложных ≥ 2, не ниже 0,5.
- Тесты не трогают настоящие данные, Telegram и сеть (`YUKOGRAM_DATA` — временная папка, сеть подменяется).
- Тексты интерфейса — по-русски, простыми словами, в стиле существующих.
- Версия 2.2.0.
- Эталоны TLSH лежат только в scratchpad и в репозиторий не коммитятся.

## Review Focus

1. **Огромный файл** (50–200 МБ) не подвешивает проверку: TLSH для данных больше `TLSH_MAX` = 16 МБ не считается, ответ мгновенный — тест в задаче 1.
2. **Испорченный ответ abuse.ch** (страница входа HTML, пустой CSV, другие колонки, zip) → `FeedError("format")`, уже накопленные данные не стираются — тест в задаче 4.
3. **Повторная пересверка** не шлёт уведомление второй раз, повторное обучение не плодит дубли — тест в задаче 6.
4. **Параллельные проверки** (два потока пишут в sqlite) не падают с «database is locked» — тест в задаче 3.
5. **Скрытый отправитель пересылки** (без id) и смена имени: ±реп хранится по id, у скрытого кнопок нет, ничего не падает — тест в задаче 5.

---

### Task 1: TLSH и imphash (`fuzzy.py`)

**Files:**
- Create: `app/yukogram/fuzzy.py`
- Create: `tests/test_learning.py`
- Scratch only: `<scratchpad>/tlsh-ref/` (эталоны) и `<scratchpad>/tlsh_vectors.py`

**Interfaces:**
- Produces:
  - `TLSH_MAX: int = 16 << 20`
  - `tlsh(data: bytes) -> str` — `"T1"` + 70 hex заглавными; `""`, если: меньше 50 байт; `q3 == 0`; ненулевых корзин ≤ 64; данных больше `TLSH_MAX`.
  - `tlsh_parts(h: str) -> tuple[int, int, int, int, bytes] | None` — (checksum, lvalue, q1ratio, q2ratio, body32).
  - `tlsh_diff(a: str, b: str) -> int` — дистанция с учётом длины; 9999, если хэш негоден.
  - `similarity(dist: int) -> int` — `round(max(0, 1 - dist / 120) * 100)`.
  - `imphash(data: bytes) -> str` — как у pefile: `dll` в нижнем регистре без `.dll/.ocx/.sys` + `"."` + функция в нижнем регистре; импорт по номеру — `ordN`; через запятую; md5. `""`, если это не PE или импортов нет.

Алгоритм TLSH — дословно по `trendmicro/tlsh` (`tlsh_impl.cpp`):
- окно 5 байт, Pearson `v_table`;
- тройки с солями 49, 12, 178, 166, 84, 230;
- checksum = `v[v[v[1^c]^p1]^chk]`;
- квартили — `sorted(buckets[:128])[31/63/95]`;
- `lvalue` — по таблице `topval` или log-формуле (проверить по эталонам);
- `q1ratio = q1*100//q3 % 16`, `q2ratio = q2*100//q3 % 16`;
- код 2 бита на корзину;
- дайджест: `swap_byte(checksum)`, `swap_byte(lvalue)`, `swap_byte(q1|q2<<4)`, затем тело в обратном порядке.

Дистанция:
- `ldiff`: 0 → 0, 1 → 1, иначе × 12;
- `q`-разницы: ≤ 1 как есть, иначе (d − 1) × 12;
- checksum: +1;
- пары бит: |a − b|, а 3 → 6.

Скорость: `bytes.translate` и XOR больших чисел по всей длине, `Counter` для корзин, цикл только для checksum.

- [ ] **Step 1:** скачать эталоны в пустую папку `<scratchpad>/tlsh-ref/`, чтобы проверить ими реализацию:
  - `Testing/exp/example_data.128.1.len.out_EXP`;
  - перечисленные в нём `Testing/example_data/*.txt` с `raw.githubusercontent.com/trendmicro/tlsh/master/`;
  - доложить общий размер.
- [ ] **Step 2: Write failing tests** в `tests/test_learning.py`. Импорт: `import test_safety as T` — пути и временная папка данных уже настроены.
  - `test_tlsh_needs_enough_varied_data`: `tlsh(b"a" * 49) == ""`, `tlsh(bytes(1000)) == ""`, `tlsh(os.urandom(2000)).startswith("T1")` и длина 72.
  - `test_tlsh_distance`: `tlsh_diff(h, h) == 0`; симметрия; правка 1 % байт → < 30; два разных случайных блока → > 100; `similarity(0) == 100`, `similarity(120) == 0`.
  - `test_tlsh_parts_roundtrip`: `tlsh_parts` → собрать обратно → та же строка.
  - `test_tlsh_skips_huge`: `tlsh(bytes(TLSH_MAX + 1)) == ""` быстрее 0,5 с.
  - `test_tlsh_regression_vectors`: 3 детерминированных входа (`random.Random(seed).randbytes(n)` для n = 300, 5000, 70000) → зафиксированные хэши. Значения записываются после шага 4.
  - `test_imphash`: PE, собранный хелпером `_pe_with_imports({"KERNEL32.dll": ["CreateFileA"], "USER32.dll": ["MessageBoxA"], "WS2_32.dll": [23]})` → `md5("kernel32.createfilea,user32.messageboxa,ws2_32.ord23")`; `imphash(b"hello") == ""`.
- [ ] **Step 3:** `python -m unittest tests.test_learning -v` → FAIL (нет модуля).
- [ ] **Step 4:** реализовать `fuzzy.py`. Прогнать `<scratchpad>/tlsh_vectors.py` по всем эталонам → совпадают 100 %. Записать регрессионные значения в тест.
- [ ] **Step 5:** тесты PASS.
- [ ] **Step 6:** commit `fuzzy: TLSH (T1) и imphash без зависимостей`.

### Task 2: приметы, PUA, отметка, ±реп в `filecheck.py`

**Files:**
- Modify: `app/yukogram/filecheck.py` — `_f`, `scan_strings`, `pe_inspect`, `inspect`, `verdict`, `AV_KINDS`, `KIND_*`
- Modify: `app/yukogram/engine.py` — `_fc_origin`: правила `origin:stranger`, `origin:first`
- Test: `tests/test_learning.py`

**Interfaces:**
- Consumes: `fuzzy.tlsh`, `fuzzy.imphash`.
- Produces:
  - `_f(level, text, w=0, kind="", rule="", **extra) -> dict`. Ключ `rule` = `rule` или `rule_of(text)`; extra-поля: `src`, `ev`, `hard`, `inside`.
  - `rule_of(text: str) -> str` — `"t:" + md5(шаблон)[:10]`. Шаблон — текст без `«…»`, `(…)`, цифр и всего после `": "`.
  - `SOFT_RULES = frozenset({"type:program", "type:script", "type:runs-code", "type:android", "sig:none", "origin:stranger", "origin:first"})` — у этих находок явные `rule`.
  - `PUA_KINDS = frozenset({"hacktool", "adware"})`, `is_pua(name: str) -> bool`.
  - `AV_KINDS` дополняется семействами MalwareBazaar:
    - stealer: stealc, risepro, meduza, rhadamanthys, snake;
    - downloader: amadey, smokeloader, guloader, privateloader;
    - backdoor: cobaltstrike;
    - ransomware: lockbit, djvu, stop.
  - `iocs(text: str) -> dict` с ключами `urls`, `hosts`, `ipports`, `bots`, `webhooks` (списки, до 40 каждого):
    - `bots` — токены из `api.telegram.org/bot<токен>`;
    - `webhooks` — `<id>/<token>` из `discord(app)?.com/api/webhooks/`;
    - `hosts` — хосты из URL и голые домены с TLD из короткого списка;
    - у URL хост в нижнем регистре, без `#…` и `/` в конце.
  - `inspect()` добавляет в facts:
    - `tlsh`, если не partial;
    - `imphash` для PE;
    - `iocs` — из строк PE, текста скриптов, HTML и PDF; во вложениях zip — объединение.
  - `verdict(rep, engines=None, origin=None, tune=None, mark="", trust=0) -> dict`. К прежним ключам добавляются:
    - `hard: bool`, `hard_by: str` (например «Защитник Windows», «база abuse.ch»);
    - `rules: list[str]` — правила находок с w > 0;
    - `evidence: list[str]` — `ev` найденных;
    - в `reasons` — `src` каждой причины.

  Правила `verdict`:
  - находка антивируса с `is_pua` → warn, вес 30, kind из `kind_from_name`, без `hard`. Заголовок «Осторожно: средство взлома или нежелательная программа»;
  - остальные detected/removed → `hard`;
  - находки с `hard=True` из origin (точный хэш в базе) → `hard`;
  - `tune` умножает w > 0 у находок без `hard` и не от антивирусов;
  - `mark == "bad"` → находка danger, вес 90, «ты отметил: это вирус»;
  - `mark == "safe"`:
    - без `hard` → `status = "ok"`, заголовок «Безопасно — ты отметил»;
    - с `hard` → статус прежний + причина «ты отметил «Ложная тревога», но файл знает {hard_by} — щит остаётся»;
  - `trust == 1`:
    - выкинуть находки из `SOFT_RULES`;
    - если не осталось warn/danger с w > 0, статус `ok`, заголовок «Безопасно: от своего», причина «у тебя он +реп — запускай, только если ждал этот файл от него»;
    - при danger — причина «у тебя он +реп, но файл опасен: возможно, его аккаунт взломан»;
  - `trust == -1` и категория рискованная (`RISKY_CATEGORIES | {"archive", "other-risky"}`) → находка warn, вес 20, «ты пометил его −реп», `src="rep"`; статус не ниже warn.

- [ ] **Step 1: Write failing tests:**
  - `test_rule_ids_are_stable`: два текста «программа упакована (UPX) …» и «… (MPRESS) …» → один `rule_of`; у findings `inspect` есть `rule`.
  - `test_iocs_extraction`: строка с ботом, вебхуком, `http://1.2.3.4:8080/x`, `evil-c2.top` → нужные списки.
  - `test_pua_is_caution`: defender detected `HackTool:Win32/AutoKMS` → `("warn", "hacktool")`, `hard is False`.
  - `test_malware_is_hard`: `Trojan:Win32/Wacatac` → `"danger"`, `hard is True`.
  - `test_safe_mark_vs_hard`:
    - `setup.exe` + `mark="safe"` → `ok`, «ты отметил» в title;
    - то же + defender malware → `danger` и причина с «Ложная тревога».
  - `test_plus_rep`:
    - `setup.exe` + `trust=1` → `ok` «от своего»;
    - стиллер из `test_safety` + `trust=1` → `danger` + «аккаунт взломан».
  - `test_minus_rep`: `notes.js` с безобидным текстом + `trust=-1` → не ниже `warn`, причина «−реп».
  - `test_tune_halves_but_spares_engines`: `tune={rule: 0.5}` → `score` меньше; находка Защитника прежняя.
  - `test_inspect_adds_fingerprints`: PE на 8 КБ с разными строками → `facts["tlsh"]` начинается с `T1`, `"iocs" in facts`.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** реализовать. Все 151 старый тест должны остаться зелёными: прежние вызовы `verdict(rep, engines, found)` работают как раньше.
- [ ] **Step 4:** `python -m unittest discover -s tests` → всё PASS.
- [ ] **Step 5:** commit `filecheck: постоянные имена примет, PUA, отметки, ±реп`.

### Task 3: хранилище `threatdb.py`

**Files:**
- Create: `app/yukogram/threatdb.py`
- Test: `tests/test_learning.py`

**Interfaces:**
- Consumes: `fuzzy.tlsh_parts`, `fuzzy.tlsh_diff`.
- Produces: `class ThreatDB(path: Path)` — одно соединение с `check_same_thread=False` под `threading.Lock`, WAL.

  Таблицы:
  - `samples(sha256 PK, family, ftype, fname, first_seen, imphash, tlsh, tl, source)`, индексы по `tl` и `imphash`;
  - `iocs(value PK, kind, family, source, first_seen, last_seen)`;
  - `meta(source PK, json)`;
  - `learned(id PK, report_key, kind, value, strength, info_json, t)`, индекс `(kind, value)`;
  - `senders(id PK, entity, name, contact, report_key, t)`;
  - `marks(sha256 PK, mark, report_key, t)`;
  - `rep(entity PK, kind, name, value, t)`;
  - `rules(rule PK, good, bad)`.

  Методы:
  - **Базы:**
    - `add_samples(rows: list[dict], source: str) -> int` (`tl` = lvalue из `tlsh_parts`);
    - `add_iocs(rows: list[dict], source: str) -> int`;
    - `prune(now: int) -> None`;
    - `sample(sha256) -> dict | None`;
    - `similar(tlsh: str, max_dist=60, since=0) -> list[tuple[int, dict]]` — кандидаты по `tl ± 4`, до 5 лучших;
    - `imphash_families(imp) -> list[str]`;
    - `ioc_hits(urls, hosts, ipports) -> list[dict]`.
  - **Служебное:** `set_meta(source, **fields)`, `meta() -> dict`, `counts() -> dict` (`samples`, `servers`, `links`, `learned`, `marks`, `rep`).
  - **Выученное:**
    - `learn(report_key, items: list[tuple[str, str]], strength: str, info: dict) -> list[str]` — kind: `sha`, `tlsh`, `imphash`, `bot`, `webhook`, `url`, `host`, `name_size`; возвращает `"L<id>"`;
    - `learned_matches(kind, values, exclude_key="") -> list[dict]`;
    - `learned_tlsh(exclude_key="") -> list[dict]`;
    - `learned_list(limit=30) -> list[dict]` — по отчётам: key, name, kind, strength, t;
    - `forget(report_key) -> list[str]` — `L…` и `S…`;
    - `reset_learned() -> list[str]` — learned, senders, marks, rules; rep не трогает.
  - **Отправители:** `flag_sender(entity, name, contact, report_key, t) -> str` (`"S<id>"`), `sender_flags(entity, exclude_key="", since=0) -> list[dict]`.
  - **Отметки:** `set_mark(sha256, mark, report_key)` (`""` — снять), `mark_of(sha256) -> dict | None`.
  - **±реп:** `set_rep(entity, kind, name, value)` (0 — удалить), `rep_of(entity) -> int`, `rep_list() -> list[dict]`.
  - **Счёт по приметам:** `rule_count(rules, good=0, bad=0)`, `tune() -> dict[str, float]`.

- [ ] **Step 1: Write failing tests:**
  - `test_db_samples_and_similar`: образец с TLSH случайного блока; вариант с правкой 1 % → `similar` даёт dist ≤ 30 первым; `sample(sha)["family"]`.
  - `test_db_learn_forget`: `learn` → `learned_matches` находит, `exclude_key` исключает; `forget` → `["L1", …]` и пусто.
  - `test_db_marks_rep_rules`: `set_rep(…, 1)`/`rep_of`/`set_rep(…, 0)`. `rule_count(["r"], bad=2)` → `tune()["r"] == 0.5`; `bad=1` → нет в `tune`; `good=1, bad=2` → 0.5; `good=3, bad=2` → 0.667.
  - `test_db_prune`: строки старше сроков удаляются, свежие остаются.
  - `test_db_threads`: 4 потока × 50 `learn` + `learned_matches` без исключений; `counts()["learned"] == 200`.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** реализовать.
- [ ] **Step 4:** PASS.
- [ ] **Step 5:** commit `threatdb: базы угроз и выученное в sqlite`.

### Task 4: загрузка abuse.ch (`feeds.py`)

**Files:**
- Create: `app/yukogram/feeds.py`
- Test: `tests/test_learning.py`

**Interfaces:**
- Produces:
  - `class FeedError(Exception)`, атрибут `kind`: `"auth"`, `"net"`, `"limit"` или `"format"`.
  - `parse_csv(text: str) -> list[dict]` — заголовок в последней строке-комментарии `# "a","b"` перед данными или в первой строке.
  - `malwarebazaar(key: str, fetch=None) -> list[dict]` — строки для `add_samples`. Колонки берутся по именам `sha256_hash|sha256`, `signature`, `file_type_guess|file_type`, `file_name`, `first_seen_utc|first_seen`, `imphash`, `tlsh`; значение `n/a` → `""`.
  - `threatfox(key: str, days: int, fetch=None) -> tuple[list[dict], list[dict]]` — iocs (`url`, `domain` → `host`, `ip:port` → `ipport`) и образцы из `sha256_hash`.
  - `urlhaus(key: str, fetch=None) -> list[dict]` — iocs `url`; семейство — из `tags`, если `kind_from_name` его знает.
  - `fetch(url, data=None, headers=None, limit=60 << 20) -> bytes` — по умолчанию urllib с `llm._CTX`. Распаковывает zip и gzip. HTTP 401/403 → `auth`, 429 → `limit`, сеть → `net`. Ответ HTML или без нужных колонок → `format`. Ключ в тексте ошибки заменяется на `***`.

- [ ] **Step 1: Write failing tests** (fetch подменяется лямбдой):
  - `test_parse_abusech_csv`;
  - `test_mb_rows`;
  - `test_threatfox_rows` — JSON с 4 типами IOC;
  - `test_urlhaus_rows`;
  - `test_feed_errors`: 401 → `auth`, 429 → `limit`, HTML → `format`, ключ не в тексте.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** реализовать.
- [ ] **Step 4:** PASS.
- [ ] **Step 5:** commit `feeds: свежие базы abuse.ch`.

### Task 5: сверка и обучение (`learning.py`)

**Files:**
- Create: `app/yukogram/learning.py`
- Test: `tests/test_learning.py`

**Interfaces:**
- Consumes: `ThreatDB`, `filecheck.finding`, `filecheck.verdict`, `filecheck.is_pua`, `fuzzy.*`.
- Produces:
  - `GENERIC_HOSTS: frozenset[str]` — api.telegram.org, t.me, telegram.org, discord.com, discordapp.com, cdn.discordapp.com, github.com, raw.githubusercontent.com, gitlab.com, pastebin.com, google.com, drive.google.com, dropbox.com, microsoft.com, windows.net, mediafire.com, mega.nz.
  - `entity_of(who: dict) -> str` — `"u:<id>"` или `"c:<id>"`; `""` без id.
  - `class Learner(db: ThreatDB)`:
    - `match(facts: dict, caption: dict, sender: dict, fwd: dict, key: str, recent: list[dict]) -> list[dict]` — находки с `src`/`ev`/`hard`/`inside` по весам из Global Constraints. Тексты:
      - «есть в базе abuse.ch: {семейство}, найден {N дн.} назад»;
      - «тот же Telegram-бот, что у {вид} «{имя}» от {дата}»;
      - «похож на «{имя}» ({вид}) на {N}%»;
      - «{кто} уже присылал опасный файл {дата}» + «возможно, его аккаунт взломан — спроси другим способом» для контакта;
      - «этот же файл за сутки прислали {n} разных человека — так рассылают вирусы».

      Ограничения:
      - imphash пропускается для .NET, NSIS/Inno/7-Zip SFX и при 3+ семействах;
      - URLhaus — только целый URL;
      - хосты из `GENERIC_HOSTS` не сверяются;
      - `name_size` — для partial и полных.
    - `trust(sender, fwd) -> int` — минимальная из ненулевых ±реп; 0, если обеих нет.
    - `teach_level(content, engines, found, tune, mark) -> str` — `"full"`, `"weak"` или `""`:
      - если есть PUA-находка антивируса без `mark == "bad"` → `""`;
      - `full`, если подтверждено: антивирус hard; VirusTotal detected (не PUA); находка `src="base-exact"`; находка `src="base-ioc"` с `inside`; `mark == "bad"`;
      - иначе `weak`, если `verdict` без находок `src` ∈ {`learned`, `base-fuzzy`, `rep`} даёт `danger`.
    - `teach(report: dict, facts: dict, level: str, sender: dict, fwd: dict) -> list[str]`. Сначала `db.forget(report["key"])`. Затем `learn` — sha, tlsh, imphash (если «неродовой»), bots, webhooks, urls, hosts вне `GENERIC_HOSTS`, `name_size`. И `flag_sender` для отправителя (не свой) и канала-источника.

- [ ] **Step 1: Write failing tests:**
  - `test_exact_base_hit` → `hard`, `danger`, kind `stealer` для «Lumma Stealer».
  - `test_similar_base_sample` → ≤ 30 даёт danger 50; 31–60 даёт warn 20.
  - `test_generic_imphash_ignored`.
  - `test_same_bot_full_and_weak` → вес 60 danger / 36 warn.
  - `test_no_transitive_learning` → `teach_level` для файла, опасного только из-за выученного, равен `""`.
  - `test_ioc_inside_confirms_caption_does_not`.
  - `test_pua_never_teaches`.
  - `test_sender_flag_and_hacked_hint`.
  - `test_wave_three_senders`.
  - `test_partial_name_size`.
  - `test_trust_resolution_and_hidden_forward` → fwd без id: `entity_of == ""`, `trust == 0`.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** реализовать.
- [ ] **Step 4:** PASS.
- [ ] **Step 5:** commit `learning: сверка, обучение и откат`.

### Task 6: проверка файлов, пересверка, обновление, API

**Files:**
- Modify: `app/yukogram/engine.py`:
  - `__init__`, `start`, `stop`;
  - `_file_check`, `_fc_store_local`, `_fc_origin`, `_fc_auto`, `_fc_public`, `state`;
  - новые методы ниже.
- Modify: `app/yukogram/server.py` — маршруты.
- Modify: `app/yukogram/config.py`:
  - `learn_feeds: True`, `abuse_key: ""`;
  - `SECRET_KEYS += ("abuse_key",)`.
- Test: `tests/test_learning.py` (`class LearningInChats(T.EngineCase)`).

**Interfaces:**
- Consumes: всё из задач 1–5.
- Produces:
  - `Engine.threats: ThreatDB` (`data_path("threats.db")`), `Engine.learner: Learner`.
  - `Engine._fc_judge(key, content, engines, ofound, sender, fwd, caption) -> dict` — один путь для Telegram и локальных файлов:
    1. `match`;
    2. `verdict` с `tune` / `mark` / `trust`;
    3. `teach_level` → `teach`; TP по `rules` при `full` от антивируса.

    Отчёт хранит `ofound`, `sender`, `fwd`, `caption`, `evidence`, `rules`, `hard`, `hard_by`, `trust`, `learned` (уровень). В `origin` у строк «Прислал» / «Переслано из» есть `entity` и `rep`; если тот же SHA-256 уже проверяли, добавляется строка «Уже присылали»: до 3 записей «кто · чат · дата» с прежним итогом.
  - `Engine.file_check_mark(key: str, mark: str) -> dict`:
    - `"bad"`, `"safe"` или `""` (отмена);
    - `safe` при `hard` → `UserError`;
    - `safe`: `forget`, `set_mark`, `rule_count(bad=+1)`;
    - `bad`: `set_mark`, `teach(full)`, `rule_count(good=+1)`;
    - отмена откатывает счёт;
    - затем пересверка.
  - `Engine.rep_set(entity: str, kind: str, name: str, value: int) -> dict` — пересверка его отчётов в обе стороны.
  - `Engine.learn_summary() -> dict` — `counts`, `meta`, `has_key`, `feeds_on`, `learned` (список), `rep` (список), `next_sync`.
  - `Engine.learn_sync(manual: bool = True) -> dict`:
    - ручной чаще 3600 с → `{"skipped": "…"}`;
    - нет ключа → `UserError`;
    - ошибки источников → в `meta`;
    - после — пересверка только вверх с `since`.
  - `Engine.learn_forget(key: str) -> dict`, `Engine.learn_reset() -> dict` — пересверка вниз затронутых.
  - `Engine._fc_recheck(keys: set[str] | None, lower: bool, since: int = 0) -> list[str]`:
    - отчёты за 30 дней с `content`;
    - вверх — всегда, вниз — только при `lower`;
    - событие `filecheck` с новым badge, запись в журнал;
    - уведомление «Файл от {кто}, присланный {когда}, оказался вирусом: {что}» — только при переходе в `danger` из не-`danger` и `filecheck_notify`.
  - `Engine._learn_loop()` — задача из `start()`: ждёт 180 с, затем раз в сутки при `learn_feeds` и ключе; событие `learn` с `counts`.
  - `_fc_auto`: если `trust(sender, fwd) == -1` — проверять при любом `filecheck_where` и целиком. При `warn` от −реп — уведомление.
  - Маршруты:
    - POST `/api/filecheck/mark` `{key, mark}`;
    - POST `/api/rep` `{entity, kind, name, value}`;
    - GET `/api/learn`;
    - POST `/api/learn/sync`;
    - POST `/api/learn/forget` `{key}`;
    - POST `/api/learn/reset`.

- [ ] **Step 1: Write failing tests:**
  - `test_second_copy_is_recognised` — демо `.scr` в 102, тот же файл в другом чате → причина про виденное, `evidence` с `L`.
  - `test_false_alarm_rolls_back_dependents`.
  - `test_hard_blocks_false_alarm`.
  - `test_sync_then_retro_alert_once` — подменённые `feeds.*`; второй `_fc_recheck` уведомления не шлёт.
  - `test_sync_idle_without_key_and_rate_limit`.
  - `test_minus_rep_checks_everywhere_and_notifies_warn`.
  - `test_plus_rep_softens_plain_program`.
  - `test_summary_and_reset`.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** реализовать.
- [ ] **Step 4:** весь набор PASS.
- [ ] **Step 5:** commit `engine: анализатор учится — сверка, пересверка, обновление баз, отметки, ±реп`.

### Task 7: интерфейс и демо

**Files:**
- Modify: `app/yukogram/web/app.js`:
  - `fcReportHtml`, `openFcTool`, раздел `sec-files` настроек;
  - `renderChatHead`, `openProfile`;
  - ACT, события `learn`.
- Modify: `app/yukogram/web/style.css`.
- Modify: `app/yukogram/demo.py` — `seed_threats(db)`, подставные `feeds`.
- Test: `tests/test_learning.py` — `test_demo_seeds_learning`.

**Interfaces:**
- Consumes: API задачи 6, поля отчёта (`origin[].entity`, `origin[].rep`, `hard`, `hard_by`, `learned`, `reasons[].src`).
- Produces (ACT):
  - `fc-mark` (`data-mark`);
  - `rep-set` (`data-entity`, `data-kind`, `data-name`, `data-v`);
  - `learn-sync`, `learn-forget`, `learn-reset`.

**Что сделать:**
- **Разбор файла:**
  - у причин значок источника: база, своё, отметка, ±реп;
  - в «Откуда файл» — кнопки ±реп;
  - внизу «Это вирус» / «Ложная тревога» (нажатая подсвечена, повторное нажатие отменяет); при `hard` — строка «Это не ложная тревога: файл знает {hard_by}».
- **«Чему научился»** в окне «Проверка файлов»:
  - счётчики с анимацией подсчёта и кольцом, как у лимитов;
  - «обновлено N назад», ошибки источников, «Обновить сейчас»;
  - выученное с «Забыть», «Сбросить обучение»;
  - «Репутация» с «Снять»;
  - без ключа — карточка с шагами получения ключа на auth.abuse.ch.
- **Настройки → «Проверка файлов»:** переключатель `learn_feeds`, поле `abuse_key` (password) с подсказкой.
- **Шапка чата и профиль:** значок «+реп» / «−реп» и кнопки.
- **Демо:** в базе ~48 тыс. образцов показываются числами из `meta`, без реальных строк; 2 выученных файла; один −реп.
- Проверить в демо-режиме в браузере (порт 8790, `YUKOGRAM_DATA` во временной папке):
  - разбор `фото_с_дачи.scr`;
  - ±реп;
  - отметки;
  - панель;
  - настройки;
  - тёмная тема и узкое окно.

- [ ] **Step 1:** тест `test_demo_seeds_learning` (`learn_summary` в демо: `counts["samples"] > 0`, есть `learned` и `rep`) → FAIL.
- [ ] **Step 2:** реализовать демо и интерфейс → тест PASS.
- [ ] **Step 3:** проверить в браузере по списку выше, поправить найденное.
- [ ] **Step 4:** commit `ui: чему научился, ±реп, отметки в разборе файла`.

### Task 8: выпуск 2.2.0

**Files:**
- Modify: `app/yukogram/__init__.py` (2.2.0), `launcher/bootstrap.go` (`appVersion`).
- Modify: `app/yukogram/changelog.py`, `README.md`, `release/README.txt`.
- Rebuild: `download/Yukogram.zip`, `dist/` (лаунчер через `build.sh`).

- [ ] **Step 1:** версия, changelog, README — по-русски, как в 2.1.0.
- [ ] **Step 2:** `python -m unittest discover -s tests` → всё PASS (вывод в отчёт).
- [ ] **Step 3:** проверка всей ветки свежим проверяющим, поправить найденное, повторить шаг 2.
- [ ] **Step 4:** сборка лаунчера, `checkexe.py` → версия 2.2.0.
- [ ] **Step 5:** commit `Yukogram 2.2.0: анализатор учится`.
- [ ] **Step 6:** push ветки, fast-forward main, push.
- [ ] **Step 7:** выкладка:
  - бэкап в `C:\Vibecodes\Yukogram\_old-2.1.0\`;
  - файлы из `git archive`;
  - `README.txt` с CRLF и BOM.
- [ ] **Step 8:** спросить пользователя о перезапуске. Перезапуск — только с согласия.
