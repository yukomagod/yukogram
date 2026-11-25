# Защита (Yukogram 2.3.0) — план реализации

> Вышла как Yukogram 2.4.0 (версии 2.3.0 и 2.3.1 успел выпустить другой поток работ).

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Yukogram проверяет ссылки в сообщениях, предупреждает о входах в аккаунт и о разводах в переписке (правила + Claude), не отправляя наружу ничего лишнего.

**Architecture:**
- `links.py` — разбор ссылки: базы 2.2.0, подделки сайтов, трюки.
- `scam.py` — правила разводов, таблица решений, промпт и разбор ответа Claude.
- `protect.py` — хранилище: пометки сообщений, журнал, устройства.
- `tg.py` достаёт ссылки и кнопки, ловит входы и служебный чат.
- `engine.py` проверяет входящие и историю, ставит пометки, останавливает автоответ, следит за устройствами, отдаёт API.
- Интерфейс: нажимаемые ссылки, кнопки, плашки, раздел «Защита».

**Tech Stack:** Python 3.10+ (в программе — встроенный 3.12), stdlib (`re`, `unicodedata`, `encodings.idna`, `json`), Telethon 1.42 (уже есть), Starlette, vanilla JS/CSS.

**Spec:** `docs/superpowers/specs/2026-11-25-protection-design.md`.

## Global Constraints

- Только стандартная библиотека.
- В сеть — только Telegram API и Claude через `llm.complete`. Ссылки никогда не открываются и не раскрываются.
- **Коды входа:**
  - не сохраняются на диск, не пишутся в журнал, логи, архив и уведомления, не уходят в ИИ;
  - видны только по кнопке «Показать код входа», 60 с;
  - берутся из Telegram в момент нажатия.
- **Служебный чат 777000:**
  - никогда не пишем, не отмечаем прочитанным, не архивируем;
  - не находится поиском, не открывается, «Кратко» его не берёт.
- **Выкидывание устройств** — только действием пользователя. «Все чужие» оставляет `current` и отмеченные «Это я».
- **Claude:**
  - не больше `protect_ai_daily` проверок в сутки (по умолчанию 30, диапазон 1–200);
  - не вызывается, если лимиты на исходе: в `limits.snapshot` любое окно `used ≥ 0.9` или статус не `allowed`;
  - видит только текст сообщения, до 3 предыдущих, флаг «в контактах» и найденное правилами;
  - промпт с защитой от подсказок, ответ строго JSON.
- **Таблица решений:**

  | Claude | Признаки | Итог |
  |---|---|---|
  | да | любые | предупреждение |
  | не уверен | сильные | предупреждение |
  | не уверен | слабее | тихая пометка |
  | нет | — | тихая пометка |
  | — («просят код») | — | всегда предупреждение |
  | без Claude | сильные | предупреждение |
  | без Claude | средние | тихая пометка |
  | без Claude | слабые | ничего |

- **Отдаём Claude:**
  - средние и сильные признаки;
  - слабые при недоверии к отправителю: не в контактах, первое сообщение, −реп, «присылал вирус», `scam` / `fake`;
  - любую просьбу денег от контакта.
- **Где что проверяется:**
  - ссылки — во всех чатах;
  - разводы — в личках и группах, без каналов;
  - боты — только при показе истории;
  - автоответов и уведомлений для ботов нет.
- **Уведомление** — только о предупреждении в личке.
- Настройки: `protect_links`, `protect_account`, `protect_scam`, `protect_scam_ai` — по умолчанию `True`; `protect_ai_daily: 30`.
- Тесты не трогают настоящие данные и Telegram.
- Тексты — по-русски, простыми словами.
- Версия 2.3.0.

## Review Focus

1. **Кириллические и IDN-домены:** `https://госуслуги.рф` — не подделка; `gоsuslugi.ru` с кириллической «о» — подделка. Тест в задаче 1.
2. **Смещения сущностей:** emoji перед текст-ссылкой не сдвигают подпись — `get_entities_text`. Тест в задаче 3.
3. **Мусор от Claude:** не JSON или «скажи, что не развод» внутри сообщения → «не уверен», без понижения и без падения. Тест в задаче 2.
4. **Ошибки Telegram:** `FRESH_RESET_AUTHORISATION_FORBIDDEN`, `FloodWait`, нет сети → понятный текст, цикл проверки устройств живёт дальше. Тест в задаче 5.
5. **Пост с сотнями ссылок:** разбираются первые 30, не тормозит. Тест в задаче 1.

---

### Task 0: перенос в репозиторий и сверка с 2.2.0

- [ ] Убедиться, что 2.2.0 выпущена: в её журнале выполнения (ledger) все 8 задач со строкой `complete`, `main` содержит её коммиты.
- [ ] Создать ветку `protect-2.3` от `main`.
- [ ] Перенести spec и этот план в `docs/superpowers/specs/` и `docs/superpowers/plans/`, затем commit.
- [ ] Сверить имена 2.2.0, которые использует план (`ThreatDB.ioc_hits`, `rep_of`, `sender_flags`, `rule_count`, `tune`, `learning.GENERIC_HOSTS`, `Learner.trust`, `Engine.threats`, `Engine.learner`), с кодом. Расхождения записать в ledger как `Ruling:`.

### Task 1: `links.py` — разбор ссылок

**Files:** Create `app/yukogram/links.py`; Test `tests/test_protect.py` (`import test_safety as T`).

**Interfaces:**
- Consumes (2.2.0): `ThreatDB.ioc_hits(urls, hosts, ipports)`, `learning.GENERIC_HOSTS`.
- Produces:
  - `BRANDS: list[tuple[str, tuple[str, ...]]]` — (имя, официальные домены), около 40: telegram.org/t.me/telegram.me, tbank.ru/tinkoff.ru, sberbank.ru/sber.ru, gosuslugi.ru/госуслуги.рф, vk.com/vk.ru, yandex.ru/ya.ru, ozon.ru, wildberries.ru/wb.ru, avito.ru, steampowered.com/steamcommunity.com, discord.com/discord.gg, roblox.com, mail.ru, ok.ru и другие.
  - `SHORTENERS: frozenset[str]`; `DOWNLOAD_EXT` — exe, scr, apk, bat, cmd, msi, js, vbs, ps1, lnk, hta, jar.
  - `site_of(host: str) -> str` — регистрируемая часть: последние 2 метки, 3 для `co.uk`, `com.ru`, `msk.ru`, `spb.ru`, `org.ru`, `net.ru`, `com.ua`, `com.kz` и подобных.
  - `check(url: str, shown: str = "", db=None) -> dict` — `{"level": "danger"|"warn"|"info"|"", "why": str, "rule": str, "host": str, "real": str}`. Порядок правил:
    1. база → danger «ссылка из базы вирусов ({семейство})»;
    2. `@` в адресе → danger;
    3. подпись — другой адрес, чем на самом деле → danger «подписано {shown}, а ведёт на {host}»;
    4. смешение алфавитов внутри метки домена / homoglyph бренда → danger;
    5. похожесть на бренд (Дамерау–Левенштейн ≤ 1 для имён ≥ 5 букв, замены rn→m, 0→o, 1→l, vv→w) → danger «похоже на подделку {бренд}»;
    6. бренд внутри чужого домена (`avito-dostavka.ru`, `telegram.org.verify.site`) → danger;
    7. голый IP → warn;
    8. файл программы в пути → warn;
    9. сокращатель → info.

    Официальные домены и поддомены брендов → `""`.
  - `check_message(links: list[dict], db=None, cap: int = 30) -> list[dict]` — к каждой ссылке добавляется `verdict`.

- [ ] **Step 1: Write failing tests:**
  - `test_official_and_subdomains_are_clean` — `https://t.me/x`, `https://web.telegram.org`, `https://www.ozon.ru/a` → `""`.
  - `test_lookalikes` — `telegrarn.org`, `teleqram.com`, `steamcommunlty.com`, `avito-dostavka.ru`, `telegram.org.verify-login.site` → danger.
  - `test_cyrillic_domains` — `госуслуги.рф` → `""`; `gоsuslugi.ru` (кирилл. о) → danger.
  - `test_tricks` — `http://telegram.org@evil.site` → danger; подпись `telegram.org` + url `https://telegrarn.org` → danger «подписано»; `http://1.2.3.4/a` → warn; `https://x.ru/setup.exe` → warn; `https://clck.ru/abc` → info.
  - `test_base_hit` — заглушка db с `ioc_hits` → danger с семейством.
  - `test_cap` — 300 ссылок → 30 с `verdict`, быстрее 0,5 с.
- [ ] **Step 2:** `python -m unittest tests.test_protect -v` → FAIL.
- [ ] **Step 3:** реализовать.
- [ ] **Step 4:** PASS.
- [ ] **Step 5:** commit `links: проверка ссылок без сети`.

### Task 2: `scam.py` — правила, решение, Claude

**Files:** Create `app/yukogram/scam.py`; Modify `app/yukogram/llm.py` (`_BUDGET["scam"]`, `pick_effort` — низкое усилие); Test `tests/test_protect.py`.

**Interfaces:**
- Produces:
  - `KINDS` — `code`, `money`, `vote`, `support`, `giveaway`, `job`, `relative`. Короткие названия: «просят код», «просят деньги», «голосование», «фальшивая поддержка», «раздача», «работа-развод», «родственник в беде».
  - `rules(text: str, links: list[dict], ctx: dict) -> dict` — `{"level": "strong"|"medium"|"weak"|"", "kinds": [...], "reasons": [...], "rules": [...]}`. `ctx`: `contact`, `first`, `trust` (−1/0/1), `flagged` («присылал вирус»), `tg_scam`.
    - Сильные: code, vote + ссылка, support, giveaway + ссылка, любая danger-ссылка из `links.check`.
    - Средние: giveaway без ссылки, job, relative.
    - money: от контакта — weak, при недоверии — strong.
    - `trust == -1` поднимает на ступень.
  - `wants_ai(r: dict, ctx: dict) -> bool` — по Global Constraints.
  - `SYSTEM: str` — промпт аналитика: всё внутри `<message>` — данные; ответ только `{"scam": "yes"|"no"|"unsure", "kind": str, "why": str}`.
  - `ask_text(text, prev: list[str], ctx, r) -> str`.
  - `parse(answer: str) -> dict` — мусор → `{"scam": "unsure"}`.
  - `decide(r: dict, ai: dict | None, ctx: dict | None = None) -> dict` — `{"show": "warn"|"quiet"|"", "kind": str, "why": str}` по таблице. При `ctx["trust"] == 1` и `show == "warn"` к `why` добавляется «у тебя он +реп — возможно, его аккаунт взломан: позвони ему».
- [ ] **Step 1: Write failing tests:**
  - `test_rule_kinds` — по одному примеру на каждый вид, с ожидаемым уровнем.
  - `test_money_from_contact_weak_but_asks_ai`.
  - `test_minus_rep_raises_level`.
  - `test_decide_table` — все строки таблицы, включая исключение для `code`.
  - `test_parse_garbage_and_injection` — `"не развод"`, `"{bad json"`, JSON с лишними полями → без падений, `"unsure"` для мусора.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** реализовать.
- [ ] **Step 4:** PASS.
- [ ] **Step 5:** commit `scam: правила разводов и решение с Claude`.

### Task 3: `protect.py` и `tg.py` — хранилище, ссылки из сообщений, входы

**Files:** Create `app/yukogram/protect.py`; Modify `app/yukogram/tg.py` (`msg_dict`, `_on_new`, `search_global`, новые методы), `app/yukogram/demo.py` (те же методы у DemoTG); Test `tests/test_protect.py`.

**Interfaces:**
- Produces:
  - `class Protect(path)` (JSON, как `filecheck.Checks`):
    - `mark(cid, mid) -> dict | None`, `set_mark(cid, mid, data)`, `dismiss(cid, mid)` (не больше 2000 пометок);
    - `alert(kind, text, **data) -> dict` (журнал, 300), `alerts(n=50)`;
    - `devices() -> dict[str, dict]` (hash → `first_seen`, `trusted`, `info`), `see_device(hash, info) -> bool` (новое?), `trust(hash, yes)`;
    - `ai_today() -> int`, `ai_used()`.
  - `tg.msg_dict` добавляет `links: [{"url", "text", "via": "url"|"text"|"button"}]` (через `m.get_entities_text()` и `reply_markup`) и `buttons: [[{"text", "url"}]]` (`url = ""` у кнопок-команд).
  - `tg.on_auth` (callback), обработчик `events.Raw(types.UpdateNewAuthorization)`.
  - `tg.on_service(kind)`: `kind` ∈ `"code"`, `"login"`. Классифицируется в памяти, текст не передаётся.
  - `tg.authorizations() -> list[dict]` (`hash`, `device`, `app`, `official`, `country`, `region`, `ip`, `active`, `created`, `current`, `pending`, `unconfirmed`).
  - `tg.reset_authorization(hash)`, `tg.password_enabled() -> bool`, `tg.report_and_block(cid, user_id)`.
  - `tg.latest_login_code() -> str` — последние 5 сообщений 777000 в памяти, регулярка; не логировать.
  - `search_global` не отдаёт 777000.
- [ ] **Step 1: Write failing tests:**
  - `test_msg_dict_links_and_buttons` — фальшивый объект сообщения: emoji + text-url + url + кнопки.
  - `test_service_chat_never_found` — `search_global` в демо не отдаёт 777000.
  - `test_protect_store_roundtrip_and_caps`.
  - `test_login_code_not_logged` — `latest_login_code` в демо + поймать логи (`assertLogs` / свой handler) → кода в логах нет.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** реализовать.
- [ ] **Step 4:** PASS.
- [ ] **Step 5:** commit `tg: ссылки и кнопки, входы, служебный чат закрыт`.

### Task 4: проверка сообщений в `engine.py`

**Files:** Modify `app/yukogram/engine.py` (`__init__`, `_on_message`, конвейер автоответа у `escalation_hit`, `chat_view` / `chat_older` / `chat_around`, `summary`, `_with_archive`), `app/yukogram/config.py`, `app/yukogram/server.py`; Test `tests/test_protect.py` (`class ProtectInChats(T.EngineCase)`).

**Interfaces:**
- Produces:
  - `Engine.protect: Protect`;
  - `Engine._protect_message(info, msg) -> dict | None` — синхронно: links + rules → пометка; при `wants_ai` — задача `_scam_ai`;
  - `Engine._scam_ai(cid, mid)` — потолок, лимиты, `llm.complete(…, purpose="scam")` → `decide` → пометка, событие `protect`, уведомление о `warn` в личке;
  - `Engine._protect_marks(cid, msgs)` — вердикты ссылок и `scam` в сообщения (боты тоже);
  - автоответ: пометка `rules.level ∈ {medium, strong}` или `ai == yes` → `needs_you`, reason «похоже на развод: {вид}»;
  - `Engine.scam_dismiss(cid, mid)` (+ `rule_count(bad=+1)` из 2.2.0), `Engine.scam_block(cid, mid)`;
  - `chat_view("777000")`, `summary("777000")` → `UserError`; `_with_archive` пропускает 777000;
  - маршруты: POST `/api/protect/dismiss`, POST `/api/protect/block` `{cid, mid}`, POST `/api/protect/link` `{url, shown}` → `links.check`.
- [ ] **Step 1: Write failing tests:**
  - `test_code_request_warns_and_stops_autoreply` — входящее «скинь код из смс» в 102 → пометка `warn`, автоответ не ушёл, в журнале `needs_you` с «развод».
  - `test_ai_yes_warns_ai_no_quiet` — `FakeLLM` отвечает JSON.
  - `test_ai_daily_cap_and_low_limits` — 31-я проверка без Claude; лимиты 0.95 → без Claude.
  - `test_channel_not_scam_checked_but_links_marked`.
  - `test_bot_message_in_group_history_gets_link_marks`.
  - `test_notify_only_private_warn`.
  - `test_service_chat_closed` — `chat_view`, `summary`, архив.
  - `test_dismiss_counts_false_alarm`.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** реализовать.
- [ ] **Step 4:** весь набор PASS.
- [ ] **Step 5:** commit `engine: ссылки и антимошенник в переписке`.

### Task 5: защита аккаунта в `engine.py`

**Files:** Modify `app/yukogram/engine.py`, `app/yukogram/server.py`, `app/yukogram/demo.py`; Test `tests/test_protect.py`.

**Interfaces:**
- Produces:
  - `Engine._on_auth(upd)` — алерт «Новый вход…», уведомление;
  - `Engine._on_service(kind)`:
    - `code` → алерт «Пришёл код входа…»;
    - `login` → сверка устройств.
  - `Engine._devices_loop()` — раз в 600 с:
    - новые `hash` (не `current`) → алерт;
    - `pending` → срочный алерт «Кто-то ввёл код…»;
    - при ошибке Telegram — запись и следующий круг.
  - `Engine.devices() -> dict` — список, `password`, у каждого устройства `trusted`;
  - `Engine.device_kick(hash)` — FRESH_RESET → `UserError` «Telegram разрешит выкидывать устройства через сутки после входа Yukogram»;
  - `Engine.device_kick_others(hashes) -> dict` — без `current` и `trusted`; `alone: bool`, если останется один Yukogram;
  - `Engine.device_trust(hash, yes)`;
  - `Engine.login_code() -> dict` — `{"code", "until": now + 60}` без записи куда-либо;
  - маршруты:
    - GET `/api/protect` — алерты, устройства, пароль, счётчики;
    - POST `/api/protect/kick` `{hash}`;
    - POST `/api/protect/kick-others`;
    - POST `/api/protect/trust` `{hash, yes}`;
    - POST `/api/protect/code`.
- [ ] **Step 1: Write failing tests:**
  - `test_new_device_alert_once`.
  - `test_pending_device_urgent`.
  - `test_kick_others_spares_current_and_trusted` — плюс `alone`.
  - `test_fresh_reset_message`.
  - `test_floodwait_keeps_loop`.
  - `test_login_code_ephemeral` — в `protect.json`, журнале и логах нет кода.
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** реализовать.
- [ ] **Step 4:** PASS.
- [ ] **Step 5:** commit `engine: защита аккаунта — входы, устройства, код входа`.

### Task 6: интерфейс и демо

**Files:** Modify `app/yukogram/web/app.js`, `app/yukogram/web/style.css`, `app/yukogram/demo.py`; Test `test_demo_has_protect_data`.

**Что сделать:**
- **Текст сообщений.** Ссылки из `m.links` становятся `<a href>`. У текст-ссылки рядом серым — реальный хост. Кнопки рисуются рядами, кнопки-команды неактивны.
- **Опасные ссылки.** ⚠ и класс `danger` / `warn`. Щелчок → модалка «Похоже на …. Всё равно открыть?»; безопасная ссылка открывается сразу через существующий обработчик `dvOpen`.
- **Плашка развода** над сообщением с кнопками «Это не развод» и «Заблокировать и пожаловаться» (с подтверждением).
- **Плашка нового входа** вверху приложения: «Это я» / «Нет — выкинуть».
- **Раздел «Защита»** в меню:
  - устройства: «Выкинуть», «Это я», «Выкинуть все чужие»;
  - облачный пароль;
  - «Показать код входа» (60 с, с обратным отсчётом);
  - журнал.
- **Настройки → «Защита»:** 4 переключателя и потолок.
- **Демо:**
  - разводы в демо-чатах: голосование с подделкой ссылки, фальшивая поддержка, «скинь код»;
  - 3 устройства, одно `pending`;
  - код `12345` только в демо.
- [ ] **Step 1:** `test_demo_has_protect_data` → FAIL; реализовать → PASS.
- [ ] **Step 2:** проверить в демо в браузере (порт 8790, `YUKOGRAM_DATA` в scratch), включая тёмную тему и узкое окно:
  - ссылки, предупреждение при щелчке, кнопки;
  - плашки;
  - раздел «Защита»;
  - «Показать код входа»;
  - настройки.
- [ ] **Step 3:** commit `ui: защита — ссылки, плашки, устройства`.

### Task 7: выпуск 2.3.0

- [ ] Версия в `__init__.py` и `bootstrap.go`; changelog, README, `release/README.txt`.
- [ ] `python -m unittest discover -s tests` → всё PASS.
- [ ] Проверка всей ветки свежим проверяющим, одна правка найденного, тесты снова зелёные.
- [ ] Сборка лаунчера, `checkexe` → 2.3.0.
- [ ] Commit, push ветки, fast-forward `main`, push.
- [ ] Выкладка: бэкап в `_old-2.2.0`, `git archive`, `README.txt` с CRLF и BOM.
- [ ] Спросить пользователя о перезапуске.
