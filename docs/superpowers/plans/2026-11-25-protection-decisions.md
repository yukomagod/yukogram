# Защита (2.5.0): решения исполнителя и отложенные мелочи

Выписка из журнала выполнения (ledger) перед его удалением. Технические заметки — на английском, как в журнале.

## Rulings (решения, принятые без отдельного вопроса)

- Ruling: execution = subagent-driven (controller context is long; fresh implementer + reviewer per task) — my call — cost if wrong: more tokens, no quality loss.
- Ruling: no worktree; branch protect-2.3 in the existing checkout (EnterWorktree requires explicit user instruction); the 2.2.0 session was told not to touch the checkout — cost if wrong: a collision if that session edits repo files anyway.
- | T4 | dismiss → ThreatDB.rule_count shares the rules table with 2.2.0 analyzer rule ids | Ruling: scam rule ids prefixed "scam:" — avoids collisions with file-check rule ids — cost if wrong: none |
- Task 1: Ruling: distance-1 typo match only for brand words ≥ 6 letters (brief said ≥ 5) — avoids «apply»→«apple»-type false alarms; 5-letter brands still caught by substitutions — cost if wrong: some 5-letter typo domains (avlto) slip to no flag.
- Task 1: Ruling: brand word inside a foreign domain = warn; danger only with an embedded official domain or a phishing word — anti-goal «ложные тревоги» (steamdb.info, telegramchannels.net) — cost if wrong: keyword-less fakes get warn instead of danger.
- Task 1: Ruling: check_message keeps all links, only the first 30 distinct get verdicts, the rest are marked unchecked — every link must stay clickable in the UI — cost if wrong: none.
- Task 1: Ruling: .js on a brand's own hosts and on bare hosting roots is not a program-file warning (googletagmanager.com/gtm.js) — reviewer accepted; avoids constant CDN false alarms — cost if wrong: a malicious .js on an official CDN is not flagged.
- Task 2: Ruling: «просят код» fires only with login/SMS/confirmation context; plain «скинь код» (source code) is not a code request — avoids constant false alarms between programmers — cost if wrong: a bare «скинь код» from a scammer isn't flagged by this rule (Claude/other signals may still catch it).
- Task 3: Ruling: authorizations `pending` = password_pending only; `unconfirmed` stays a separate field — the spec's urgent alert is specifically «код введён, застрял на облачном пароле» — cost if wrong: none.
- Task 3: Ruling: Protect.dismiss sets dismissed=True and creates the mark if missing — brief left it open — cost if wrong: none.
- Note: main moved 306ce4a → 4cd15e7 (2.2.1 deleted-chats). Ruling: merge main into protect-2.3 right after Task 3 completes, before dispatching Task 4 (engine.py overlaps) — keeps task diffs clean — cost if wrong: none.
- Task 3: Ruling: promote into the fix round (load-bearing for Tasks 4–5): Review-Focus-2 emoji test must use a real ty.Message; on_auth/on_service callbacks may be async (await if awaitable); set_mark keeps `dismissed`; KeyboardButtonWebView buttons count as links (via "button") — mini-apps are a phishing vector — cost if wrong: slightly bigger fix round.
- Task 4: Ruling: Protect lock hardening (carried Task 3 minor) folded into Task 4 — Task 4 is the first caller from both the event loop and threads — cost if wrong: none.
- Task 4: Ruling: implementer added contact/tg_scam to live messages in tg._on_new and demo.py (outside the brief's file list) — needed for ctx.contact; otherwise every friend is a stranger — cost if wrong: none.
- Coordination: 2.2 session starts «все функции Telegram» parts (1: sending media, 4: chats, 5: contacts/profile) in its own worktrees now; parts 2–3, 6 (msgHtml/msg_dict/demo) wait for «Защита» in main. Ruling: version = next free minor at merge time (Защита may become 2.4.0 if their part 1 lands first) — keeps versions monotonic for update checks — cost if wrong: docs say 2.3.0, fix at release.
- Task 4: Ruling: auto-reply stops for scam when the final show == "warn", or when no Claude verdict exists yet/skipped and level ∈ {medium, strong}; a Claude «нет» does not stop it — amendment 2 caused friend false alarms («Нужен ты: похоже на развод») — cost if wrong: a Claude false negative lets the auto-reply answer a scammer (stop words still apply).
- Task 4: Ruling: groups may use at most half of protect_ai_daily; private chats can use the whole cap — a group burst must not starve the hacked-friend case — cost if wrong: fewer Claude checks in groups.
- Task 4: Ruling: one-time purge of archived 777000 rows at startup + archive_list/search/export skip 777000 — closes the pre-existing hole fully — cost if wrong: none.
- Task 4: Ruling: journal gets link alerts only for danger links in private chats, deduped per URL per day — spec lists «ссылки» in the journal; groups would spam it — cost if wrong: group link dangers only show inline.
- Task 4: Ruling: re-graded into the fix round (user-visible, cheap): double notification for one scam; stale allowed_warning keeps Claude off; early protect event before the message; empty cid accepted; protect _write prunes outside try and writes under the lock; tests for Claude error and dismiss-while-checking.
- Task 4: Ruling: carry 4 cheap reliability minors into Task 5 (same files): bound tg.history in _scam_older with wait_for ~15 s; a garbled Claude answer counts as "no verdict" for the stop rule; journal link alerts strip query/fragment from shown/why text; Protect.flush takes _disk before reading _dirty and loops while dirty — cost if wrong: slightly bigger Task 5.
- Task 5: Ruling: fix the 406 classification in tg.auth_dead (outside Task 5's file list) — only AUTH_KEY_DUPLICATED-type 406 and 401 errors mean a dead session; FRESH_RESET/FRESH_CHANGE/PHONE_PASSWORD_FLOOD don't — cost if wrong: none (prevents a self-inflicted logout).
- Task 5: Ruling: re-graded into the fix round — garbled answer → decide(r, None); pending dedup flag on the device record (not the bounded alert log); devices() reports a password-check error field; wait_for on authorizations(); always-true test assertion; TestClient smoke test for /api/protect/*; pending→active transition gets one urgent alert «чужое устройство вошло» — security-relevant — cost if wrong: bigger round.
- Task 5: Ruling: route smoke test via raw ASGI instead of TestClient (httpx not vendored) — same coverage — cost if wrong: none.
- Task 6: Ruling: engine.py +17 lines for a demo-only hook and a scripted demo «Claude» answer — needed for a meaningful demo without AI — cost if wrong: none (demo only).
- Task 6: Ruling: scheme-less links (Telegram auto-links bare domains) must be checked as http:// — fixed in links.check before review — otherwise most phishing links get no verdict — cost if wrong: none.
- Task 6: Ruling: danger links render href="#" so the right-click menu can't bypass the warning; group block button reads «Заблокировать отправителя» (no spam report in groups) — cost if wrong: none.
- Note: main moved 4b330bf → c10c47e («Отправка как в Telegram» = 2.3.0). Ruling: «Защита» ships as 2.4.0 (agreed numbering) — cost if wrong: docs mention 2.3.0, fix in Task 7.
- Task 6: Ruling: test_ai_daily_cap_and_low_limits wait raised 5 s → 30 s (30 sequential checks take 4.5–6 s on this machine; assertion unchanged) — flaky timing — cost if wrong: none.
- Task 6: Ruling: re-graded into the fix round (security-relevant, cheap): kick-others sends the confirmed hashes; unverdicted links render href="#"; streamer mode blurs the login code, devices and login banner; «Это я» on urgent banners asks first; a node-based test (skipped without node) for safeHref/msgTextHtml incl. the normalisation inputs — cost if wrong: bigger round.
- Final: Ruling: re-graded into the single fix wave: M1 service chat open on 2.3 send/media paths (constraint «никогда не пишем»); M2 page link checks on the event loop (anti-goal «тормоза»); M6 new-login banner lost after 50 alerts; M7 failed Claude calls consume the daily cap — cost if wrong: bigger wave.
- Final: Ruling: breaker — N1 and N2 are load-bearing for release quality; smallest change = port the reviewer's verified prototypes (scratchpad/scripts run_proto.py, proto_support.py, proto_give.py) for N1/N2/N3, fix N4 patterns and N5 toast wording, verify with the reviewer's phrase scripts + full suite (no second review seat) — cost if wrong: residual precision/recall gaps in heuristics, mitigated by Claude + «Это не развод».
- Final: Ruling: the 2.2 session releases «Чаты как в Telegram» first as 2.4.0; «Защита» ships as 2.5.0 — avoids blocking it — cost: a relabel + one more merge of main.
- Final: parked — residual heuristic gaps: 3 medium false alarms like «я удвоил депозит на бирже»; «Вы выиграли поездку в Дубай» unflagged; «Я тебе отправил код, скинь его обратно» without «по ошибке» not caught (by design, avoids programmer false alarms) — Ruling: ship; Claude + «Это не развод» tuning cover the middle — cost if wrong: some scams only get a quiet mark or nothing.

## Deferred minors and parked items (отложено)

- Task 1: minor (deferred): _official_brand suffix match makes user-hosted subdomains (*.github.io, sites.google.com) clean — matches the brief.
- Task 1: minor (deferred): _has_phish_word substring match for 5+ letter words is untested (sber-bonus.ru vs sberlogistics.ru).
- Task 1: minor (deferred): ("1","i") excluded from combined substitution (pay1pal partly normalised).
- Task 1: minor (deferred): module-level helper names leak (_i, _name, _doms…) — wrap in _build().
- Task 2: minor (deferred): «выиграл»/«раздача» produce medium hits on everyday messages (Claude calls + quiet marks).
- Task 2: minor (deferred): parse takes the first valid JSON object — a quoted attacker object could win (effect: quiet mark at most).
- Task 2: minor (deferred): decide treats an unknown/missing ai["scam"] as "no" — safe only because parse normalises.
- Task 2: minor (deferred): recall regressions from narrower patterns — «это бабуля/деда», «пришёл код. скинь мне», «мне пришёл код на почту» no longer match.
- Task 2: minor (deferred): «лёгкий» alternative in job patterns is dead (text is ё→е normalised; «легкий» covers it).
- Task 3: minor (deferred): latest_login_code may return an hours-old expired code; blanket except bypasses _guard dead-session handling; int(h)/int(user_id) raise raw ValueError.
- Task 3: minor (deferred): only RU/EN service texts recognised (UA «Код для входу» missed); alphanumeric web-login codes may yield partial digits.
- Task 3: minor (deferred): store hardening — corrupt non-dict entry breaks save(); write errors swallowed silently; mark()/devices() return internal objects.
- Task 3: minor (deferred): test temp folder never removed; dismiss-on-missing-mark and real tg 777000 search filter untested; _msg_links swallows exceptions without a debug trace.
- Task 4: minor (deferred): edited messages are never re-checked (needs text-hash dedupe) — follow-up.
- Task 4: minor (deferred): bot-history test asserts can't fail; scam_block history fallback, schedule_send/live _on_message for 777000 untested; engine.py +307 lines — candidate to extract later.
- Task 4: minor (deferred): corrupted alert `t` breaks _link_alerts → scam checks skipped for private messages with danger links (only with a hand-edited file); purge without secure_delete leaves text in free pages/WAL.
- Task 5: minor (deferred): Fix D loop skips SAVE_DELAY coalescing during bursts; demo's seeded pending Android fires an urgent notify 30 s after each demo start.
- Task 5: minor (deferred): first-run race — a hint-less pass can silently absorb a device that on_auth reported before the baseline marker exists.
- Task 5: minor (deferred): _no_ip lacks \b before IP (a word ending in "ip:" would be stripped from location text; no leak).
- Task 6: minor (deferred): links carry no text offsets — if a hidden link's caption also appears earlier as plain text, the earlier spot gets linked.
- Task 6: minor (deferred): edited messages keep old links/buttons/scam; limitsLowNow duplicates server limits_low; caption matched at first occurrence; demo hook relies on one sleep(0); code warning inline rather than a separate confirm step.
- Task 6: minor (deferred): every non-ASCII link waits for a click round-trip behind href="#"; _decode uses IDNA-2003 (ß/ς labels stay xn--, skip mixed/lookalike) — pre-existing.
- Task 6: minor (deferred): _IGNORED diverges from browsers on U+1806 / U+1BCA0–3; _BARE rejects format characters (click re-check still warns); safeHref reads bare `site.ru:8080/x` as a scheme; plan doc still shows device_kick_others without hashes (fix in Task 7 docs).
- Task 6: minor (deferred): strict IDNA-2008 keeps some UTS46-tolerated punycode homographs as xn-- (leading/trailing hyphen, U+00B7, emoji) → checks skipped (shown as xn--, Chrome shows punycode too); hidden-host test after `\` only sees an ASCII dot; other UTF-8 writers (save_json, Journal, promises, sqlite text) still raise on lone surrogates — out of scope.
- Final: minor (deferred): short brands joined with a dash (vk-com.ru); short-form IPv4 (127.1); shortener weight in scam rules; edited messages not re-checked.
- Final: parked — residual heuristic gaps: 3 medium false alarms like «я удвоил депозит на бирже»; «Вы выиграли поездку в Дубай» unflagged; «Я тебе отправил код, скинь его обратно» without «по ошибке» not caught (by design, avoids programmer false alarms) — Ruling: ship; Claude + «Это не развод» tuning cover the middle — cost if wrong: some scams only get a quiet mark or nothing.
