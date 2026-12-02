'use strict';
/* Yukogram — интерфейс. Чистый JavaScript без сборки и внешних библиотек. */

const TOKEN = window.DV_TOKEN;
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const enc = encodeURIComponent;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// Окно Yukogram (Yukogram.exe): ссылки на сайты — в обычный браузер, уведомления — через значок у часов
const NATIVE = () => !!window.dvNative && typeof window.dvNotify === 'function';
const windowFocused = () => window.dvShown !== false && document.visibilityState === 'visible' && document.hasFocus();
const store = {
  get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* хранилище недоступно — не страшно */ } },
};

const S = {
  state: null,
  page: 'chats', sub: '',
  chats: [], chatsLoaded: false, tgFolders: [], filter: 'all', q: '',
  cur: null, view: null, lastDay: '', editing: null, sending: false,
  style: null, learnPick: null, learnSel: new Set(), learnLimit: 0, ask: null, replyTo: {},
  journal: null, jfilter: 'all', prompts: {}, promptOpen: null,
  sb: { who: 'Аня', note: '', lines: '', hint: '', tone: 'me', n: 3, res: null, busy: false, history: [], person: '' },
  person: null, people: null, restore: null,
  arch: null, archKind: 'all', archQ: '', openEdits: new Set(),
  drawer: false, typing: {}, skipLogin: false, wallV: 0,
  tr: {}, sum: {}, unfiltered: new Set(), msgHits: null,
  digest: null, digestDay: 'today', promisesList: null, remindOpen: null, exporting: false,
  shot: null, schedOpen: false, sched: {}, schedShow: false, stats: null, statSel: null, statData: null,
  globHits: null, loadingOlder: false, csearch: null,
  fc: {}, fcOpen: null, fcReport: null, fcExplain: false,
  // «Защита»: обзор (устройства, журнал, счётчики), открыто ли окно, скрытые плашки входа, кого заблокировал
  protect: null, protOpen: false, loginHidden: new Set(), blocked: new Set(), askDone: null,
  // Панель «Собеседник»: на широком экране помним, открыта ли она; на узком открываем только по кнопке
  personOpen: store.get('dv-person') !== '0', personTemp: false,
};
const wideScreen = () => window.matchMedia('(min-width: 1361px)').matches;
const personShown = () => (wideScreen() ? S.personOpen : S.personTemp);

// ------------------------------------------------------------------ значки

const ICON = {
  chat: '<svg viewBox="0 0 24 24"><path d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H10l-5 4v-4.2A2.5 2.5 0 0 1 4 13.5z"/></svg>',
  check: '<svg viewBox="0 0 24 24"><path d="M9 3h6M10 3v6.5L4.8 18.2A2 2 0 0 0 6.5 21h11a2 2 0 0 0 1.7-2.8L14 9.5V3"/><path d="M7.5 15h9"/></svg>',
  style: '<svg viewBox="0 0 24 24"><path d="M3 16c2.5 0 3.5-7 6-7s1.5 7 4 7 2.5-4 4.5-4S21 14 21 14"/><path d="M3 20.5h18"/></svg>',
  modes: '<svg viewBox="0 0 24 24"><path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/></svg>',
  journal: '<svg viewBox="0 0 24 24"><path d="M9 6h11M9 12h11M9 18h11"/><path d="M4.5 6h.01M4.5 12h.01M4.5 18h.01"/></svg>',
  gear: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="3"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M5.3 18.7l2.1-2.1M16.6 7.4l2.1-2.1"/></svg>',
  help: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M9.6 9.3a2.5 2.5 0 0 1 4.8.9c0 1.7-2.4 2.2-2.4 3.8"/><path d="M12 17.2h.01"/></svg>',
  back: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 5l-7 7 7 7"/></svg>',
  person: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8" r="3.6"/><path d="M4.8 20c.8-3.8 3.6-5.9 7.2-5.9s6.4 2.1 7.2 5.9"/></svg>',
  close: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/></svg>',
  more: '<svg viewBox="0 0 24 24"><path d="M12 5.5h.01M12 12h.01M12 18.5h.01"/></svg>',
  menu: '<svg viewBox="0 0 24 24"><path d="M4 6.5h16M4 12h16M4 17.5h16"/></svg>',
  user: '<svg viewBox="0 0 24 24"><circle cx="12" cy="8" r="3.6"/><path d="M4.8 20c.8-3.8 3.6-5.9 7.2-5.9s6.4 2.1 7.2 5.9"/></svg>',
  plus: '<svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>',
  group: '<svg viewBox="0 0 24 24"><circle cx="9" cy="8.5" r="3.2"/><path d="M3 19.5c.6-3.3 3-5.2 6-5.2s5.4 1.9 6 5.2"/><circle cx="16.8" cy="9.5" r="2.5"/><path d="M16.5 14.4c2.3.2 4 1.8 4.5 4.6"/></svg>',
  spark: '<svg viewBox="0 0 24 24"><path d="M12 3.5l1.9 5.1 5.1 1.9-5.1 1.9-1.9 5.1-1.9-5.1-5.1-1.9 5.1-1.9z"/><path d="M18.5 15.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z"/></svg>',
  bell: '<svg viewBox="0 0 24 24"><path d="M6.5 16.5V11a5.5 5.5 0 0 1 11 0v5.5l1.5 2h-14z"/><path d="M10 20.5a2 2 0 0 0 4 0"/></svg>',
  send: '<svg viewBox="0 0 24 24"><path d="M4 11.6L20 4.5l-5.8 15.5-2.9-6.3z"/><path d="M11.3 13.7L20 4.5"/></svg>',
  search: '<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/></svg>',
  moon: '<svg viewBox="0 0 24 24"><path d="M19.5 14.5A8 8 0 0 1 9.5 4.5a8 8 0 1 0 10 10z"/></svg>',
  ghost: '<svg viewBox="0 0 24 24"><path d="M5.5 20.5V11a6.5 6.5 0 0 1 13 0v9.5l-2.2-1.6-2.1 1.6-2.2-1.6-2.2 1.6-2.1-1.6z"/><path d="M9.5 11h.01M14.5 11h.01"/></svg>',
  eye: '<svg viewBox="0 0 24 24"><path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/></svg>',
  streamer: '<svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="12" rx="2"/><path d="M8 21h8M12 17v4"/><path d="M7.5 9.5l3 2-3 2"/></svg>',
  readall: '<svg viewBox="0 0 24 24"><path d="M2.5 12.5l4 4 8-9"/><path d="M11.5 16.5l1 1 9-10"/></svg>',
  digest: '<svg viewBox="0 0 24 24"><rect x="4" y="4.5" width="16" height="16" rx="3"/><path d="M8 2.5v4M16 2.5v4M4 9.5h16M8.5 14l2 2 4-4.5"/></svg>',
  alarm: '<svg viewBox="0 0 24 24"><circle cx="12" cy="13" r="7.5"/><path d="M12 9v4.2l2.6 1.6M4.5 4.5l-2 2M19.5 4.5l2 2"/></svg>',
  download: '<svg viewBox="0 0 24 24"><path d="M12 4v11M7.5 10.5L12 15l4.5-4.5M5 19.5h14"/></svg>',
  megaphone: '<svg viewBox="0 0 24 24"><path d="M4 10v4a1.5 1.5 0 0 0 1.5 1.5H7l9 4.5V4L7 8.5H5.5A1.5 1.5 0 0 0 4 10z"/><path d="M8.5 15.5l1.2 4.5"/><path d="M19 9.5a3.5 3.5 0 0 1 0 5"/></svg>',
  lock: '<svg viewBox="0 0 24 24"><rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5"/></svg>',
  zoom: '<svg viewBox="0 0 24 24"><path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/></svg>',
  star: '<svg viewBox="0 0 24 24"><path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8L3.5 9.7l5.9-.9z"/></svg>',
  camera: '<svg viewBox="0 0 24 24"><path d="M4 8.5A2.5 2.5 0 0 1 6.5 6h1.8l1.5-2h4.4l1.5 2h1.8A2.5 2.5 0 0 1 20 8.5v8a2.5 2.5 0 0 1-2.5 2.5h-11A2.5 2.5 0 0 1 4 16.5z"/><circle cx="12" cy="12.5" r="3.5"/></svg>',
  clock: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/></svg>',
  gauge: '<svg viewBox="0 0 24 24"><path d="M4.2 17a8.5 8.5 0 1 1 15.6 0"/><path d="M12 13.6l3.6-4.4"/><circle cx="12" cy="14" r="1.4"/><path d="M7 17h10"/></svg>',
  file: '<svg viewBox="0 0 24 24"><path d="M6.5 3h7l4 4v13.5a.5.5 0 0 1-.5.5h-10.5a.5.5 0 0 1-.5-.5V3.5a.5.5 0 0 1 .5-.5z"/><path d="M13.5 3v4h4"/></svg>',
  shield: '<svg viewBox="0 0 24 24"><path d="M12 2.8l7.6 3v5.7c0 4.7-3.2 8.4-7.6 9.7-4.4-1.3-7.6-5-7.6-9.7V5.8z"/><path d="M8.6 12.2l2.4 2.4 4.5-4.7"/></svg>',
  chart: '<svg viewBox="0 0 24 24"><path d="M4 20V4M4 20h16"/><path d="M8 16v-4M12 16V8M16 16v-6"/></svg>',
  brief: '<svg viewBox="0 0 24 24"><path d="M5 6h14M5 10h14M5 14h9M5 18h6"/></svg>',
  pin: '<svg viewBox="0 0 24 24"><path d="M14.5 3.5l6 6-3 1.5-3.5 3.5.5 4-2 1-3.5-3.5L5 20.5 3.5 19l4.5-4L4.5 11.5l1-2 4 .5L13 6.5z"/></svg>',
  folder: '<svg viewBox="0 0 24 24"><path d="M3.5 7.5a2 2 0 012-2h4l2 2.5h7a2 2 0 012 2v7.5a2 2 0 01-2 2h-13a2 2 0 01-2-2z"/></svg>',
  archive: '<svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="4.5" rx="1"/><path d="M5 8.5V18a2 2 0 002 2h10a2 2 0 002-2V8.5M9.5 12.5h5"/></svg>',
  trash: '<svg viewBox="0 0 24 24"><path d="M4 7h16M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13"/><path d="M10 11v5.5M14 11v5.5"/></svg>',
  swords: '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M14.5 17.5L3 6V3h3l11.5 11.5"/><path d="M13 19l6-6M16 16l4 4M19 21l2-2"/><path d="M14.5 6.5L18 3h3v3l-3.5 3.5M5 14l4 4M7 17l-3 3M3 19l2 2"/></svg>',
  guard: '<svg viewBox="0 0 24 24"><path d="M12 2.8l7.6 3v5.7c0 4.7-3.2 8.4-7.6 9.7-4.4-1.3-7.6-5-7.6-9.7V5.8z"/><rect x="9" y="11" width="6" height="4.8" rx="1.2"/><path d="M10.3 11V9.7a1.7 1.7 0 0 1 3.4 0V11"/></svg>',
  phone: '<svg viewBox="0 0 24 24"><rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18.5h2"/></svg>',
  laptop: '<svg viewBox="0 0 24 24"><rect x="4" y="5" width="16" height="10.5" rx="1.8"/><path d="M2.5 19h19"/></svg>',
};
const isArgue = (toneId) => !!(S.state?.tones || []).find((t) => t.id === toneId && t.argue);
const LOGO = '<img class="logo" src="/static/logo.svg" alt="" draggable="false">';

const PAGES = [
  ['chats', 'Чаты', ICON.chat], ['sandbox', 'Проверка', ICON.check], ['style', 'Мой стиль', ICON.style],
  ['modes', 'Режимы ответа', ICON.modes], ['journal', 'Журнал', ICON.journal], ['deleted', 'Удалённые', ICON.trash],
  ['digest', 'Сводка', ICON.digest], ['stats', 'Статистика', ICON.chart], ['settings', 'Настройки', ICON.gear],
  ['help', 'Справка', ICON.help],
];
const EFFORTS = [
  ['auto', 'Как у модели', 'модель решает сама'], ['low', 'Низкий', 'быстро и экономно'], ['medium', 'Средний', 'золотая середина'],
  ['high', 'Высокий', 'думает дольше'], ['xhigh', 'Очень высокий', 'ещё дольше'], ['max', 'Максимальный', 'медленно и затратно'],
];
const effortName = (id) => (EFFORTS.find((e) => e[0] === id) || [id, id])[1];
const MODES = [{ id: 'off', name: 'Выкл' }, { id: 'suggest', name: 'Подсказки' }, { id: 'auto', name: 'Авто' }];
const MEDIA = { sticker: 'стикер', photo: 'фото', voice: 'голосовое', videonote: 'кружок', video: 'видео', gif: 'гифка',
  audio: 'аудио', file: 'файл', poll: 'опрос', geo: 'геолокация', contact: 'контакт', dice: 'кубик', other: 'вложение' };
const AVA = ['#6d5df5', '#df6c4b', '#2a9a91', '#c4920c', '#4a82e6', '#c0518d', '#4b9a52', '#8a7461'];
const FLAG_TITLE = { busy: 'Yukogram думает', job: 'Скоро ответит сам', needs: 'Нужен ты', suggest: 'Есть варианты ответа' };

// ------------------------------------------------------------------ мелочи

const mediaLabel = (k, e) => `[${MEDIA[k] || 'вложение'}${e ? ' ' + e : ''}]`;
const fmtNum = (n) => new Intl.NumberFormat('ru-RU').format(n || 0);
const money = (v) => (v > 0 && v < 0.01 ? 'меньше $0,01' : '$' + (v || 0).toFixed(2).replace('.', ','));
function plural(n, one, few, many) {
  const a = Math.abs(n) % 100, b = a % 10;
  if (a > 10 && a < 20) return many;
  if (b > 1 && b < 5) return few;
  return b === 1 ? one : many;
}
const hhmm = (ts) => new Date(ts * 1000).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' });
function dayLabel(ts) {
  const d = new Date(ts * 1000), now = new Date();
  const same = (a, b) => a.toDateString() === b.toDateString();
  if (same(d, now)) return 'Сегодня';
  const y = new Date(now); y.setDate(now.getDate() - 1);
  if (same(d, y)) return 'Вчера';
  return d.toLocaleDateString('ru-RU', { day: 'numeric', month: 'long', year: d.getFullYear() === now.getFullYear() ? undefined : 'numeric' });
}
function listTime(ts) {
  if (!ts) return '';
  const d = new Date(ts * 1000), now = new Date();
  if (d.toDateString() === now.toDateString()) return hhmm(ts);
  if (now - d < 6 * 864e5) return d.toLocaleDateString('ru-RU', { weekday: 'short' });
  return d.toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit' });
}
const fullTime = (ts) => new Date(ts * 1000).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
const fmtLeft = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
function avatar(name, id, mode) {
  const words = String(name || '?').trim().split(/\s+/);
  const first = (w) => (w ? Array.from(w)[0] : '') || '';
  const ini = (first(words[0]) + first(words[1])).toUpperCase() || '?';
  let h = 0;
  for (const ch of String(name)) h = (h * 31 + ch.codePointAt(0)) >>> 0;
  // Настоящее фото профиля поверх букв: не скачалось — картинка убирается, видно буквы
  const img = id && S.state?.settings?.ui_avatars && !S.state?.demo
    ? `<img alt="" data-ava loading="lazy" src="/api/avatar/${enc(id)}?token=${enc(TOKEN || '')}${S.avaV?.[id] ? `&v=${S.avaV[id]}` : ''}">` : '';
  const badge = mode === 'auto' ? '<i class="ava-mode auto" title="Yukogram отвечает сам">A</i>'
    : mode === 'suggest' ? '<i class="ava-mode suggest" title="Yukogram подсказывает">✦</i>' : '';
  return `<span class="ava" style="background:${AVA[h % AVA.length]}" aria-hidden="true">${esc(ini)}${img}${badge}</span>`;
}
// Цвет имени участника группы — как в Telegram, у каждого свой
const NAME_COLORS = ['#e17076', '#7bc862', '#e5ca77', '#65aadd', '#a695e7', '#ee7aae', '#6ec9cb', '#faa774'];
function nameColor(key) {
  let h = 0;
  for (const ch of String(key || '')) h = (h * 31 + ch.codePointAt(0)) >>> 0;
  return NAME_COLORS[h % NAME_COLORS.length];
}
const tfmt = (ts) => new Date(ts * 1000).toLocaleTimeString('ru-RU', S.state?.settings?.ui_seconds
  ? { hour: '2-digit', minute: '2-digit', second: '2-digit' } : { hour: '2-digit', minute: '2-digit' });
const isTyping = (cid) => (S.typing[cid] || 0) > Date.now();
function autoGrow(ta) { if (!ta) return; ta.style.height = 'auto'; ta.style.height = Math.min(160, ta.scrollHeight + 2) + 'px'; }
const chatName = (id) => S.chats.find((c) => c.id === id)?.name || (S.view?.chat.id === id ? S.view.chat.name : 'чат');

// ------------------------------------------------------------------ сервер

async function api(path, body, opt = {}) {
  const init = { method: 'GET', headers: { 'X-Token': TOKEN } };
  if (opt.raw) {
    init.method = 'POST';
    init.body = opt.raw;
    init.headers['Content-Type'] = 'application/octet-stream';
    init.headers['X-Filename'] = enc(opt.filename || 'file');
    if (opt.mime) init.headers['X-Mime'] = opt.mime;
  } else if (body !== undefined) {
    init.method = 'POST';
    init.body = JSON.stringify(body);
    init.headers['Content-Type'] = 'application/json';
  }
  if (opt.signal) init.signal = opt.signal; // запрос можно оборвать (AbortController) — тогда AbortError, как есть
  let res;
  try { res = await fetch(path, init); } catch (e) {
    if (e && e.name === 'AbortError') throw e;
    throw new Error('Yukogram не отвечает — проверь, что окно программы открыто');
  }
  let data = {};
  try { data = await res.json(); } catch (e) { /* пустой ответ */ }
  if (!res.ok) throw new Error(data.error || `Ошибка ${res.status}`);
  return data;
}

function toast(text, kind = '', ms = 0) {
  const el = document.createElement('div');
  el.className = 'toast ' + kind;
  el.textContent = text;
  $('#toasts').append(el);
  const life = ms || (kind === 'err' ? 6500 : 3800);
  el.style.setProperty('--life', life + 'ms');
  setTimeout(() => el.classList.add('out'), life);
  setTimeout(() => el.remove(), life + 450);
}
let savedTimer = 0;
function flashSaved() {
  if (Date.now() - savedTimer < 2500) return;
  savedTimer = Date.now();
  toast('Сохранено');
}
async function run(fn, okText) {
  try {
    const r = await fn();
    if (okText) toast(okText);
    return r ?? true;
  } catch (e) {
    toast(e.message, 'err');
    return null;
  }
}

let es = null, offlineTimer = 0;
function connect() {
  es = new EventSource('/api/events?token=' + enc(TOKEN));
  es.onmessage = (e) => { try { onEvent(JSON.parse(e.data)); } catch (err) { console.error(err); } };
  es.onopen = () => { clearTimeout(offlineTimer); $('#offline').hidden = true; };
  es.onerror = () => {
    clearTimeout(offlineTimer);
    offlineTimer = setTimeout(() => { $('#offline').hidden = false; }, S.quitting ? 0 : 3000);
    if (es.readyState === EventSource.CLOSED) waitAndReload();
  };
}
async function waitAndReload() {
  for (;;) {
    await sleep(2000);
    try { const r = await fetch('/ping', { cache: 'no-store' }); if (r.ok) { location.reload(); return; } } catch (e) { /* ждём */ }
  }
}

function onEvent(ev) {
  switch (ev.type) {
    case 'state': setState(ev.state); break;
    case 'tg': onTg(ev.status); break;
    case 'message': onMessage(ev); break;
    case 'bot_keyboard': botOnKeyboard(ev); break;
    case 'chat_flags': onChatFlags(ev); break;
    case 'chats_changed': scheduleReloadChats(); break;
    case 'upload': onUpload(ev); break;
    case 'upload_done': onUploadDone(ev); break;
    case 'live': onLive(ev); break;
    case 'job_done': onJobDone(ev); break;
    case 'notify': onNotify(ev); break;
    case 'heard': onHeard(ev); break;
    case 'edited': onEdited(ev); break;
    case 'msg_patch': onMsgPatch(ev); break;
    case 'removed': onRemoved(ev); break;
    case 'pins': onPins(ev); break;
    case 'download': onDownload(ev); break;
    case 'typing': onTyping(ev); break;
    case 'promises':
      if (S.state) S.state.promises = ev.summary;
      renderNav();
      if (S.drawer) renderDrawer();
      if (S.page === 'digest') loadDigest();
      break;
    case 'deleted': onDeleted(ev); break;
    case 'stt':
      if (S.state) S.state.stt = ev.status;
      if (S.page === 'settings') { const el = $('#stt-box'); if (el) el.innerHTML = sttHtml(); }
      break;
    case 'journal':
      if (S.journal) { S.journal.unshift(ev.entry); if (S.page === 'journal') renderJournalList(); }
      break;
    case 'usage': if (S.state) { S.state.usage = ev.usage; renderTop(); } break;
    case 'filecheck': onFilecheck(ev); break;
    case 'protect': setScam(ev.chat_id, ev.msg_id, ev.mark || null); break;
    case 'learn': onLearn(ev); break;
    case 'rep': onRep(ev); break;
    case 'limits':
      if (!S.state) break;
      S.state.limits = ev.limits;
      renderNav();
      renderTop();
      if (S.limOpen) renderLimits();
      break;
    case 'style':
      if (S.page === 'sandbox') readSandboxForm(); // пока список людей ещё не обнулён: выбранный собеседник запоминается
      S.style = ev.summary;
      S.people = null;
      if (S.page === 'style') renderStyle();
      if (S.page === 'chats' && S.person && S.person.key === S.cur && !S.view?.chat?.bot) loadPerson(S.cur, S.person.later ?? false);
      else if (S.person?.loading) S.person.redo = true; // «Стиль загружается…» обновится, когда вернёшься к чату
      if (S.page === 'stats') loadStats();
      if (S.page === 'sandbox') renderSandbox();
      break;
    case 'learn':
      if (S.state) S.state.learning = ev.learning;
      if (S.page === 'style') renderLearn();
      if (S.page === 'chats') renderPerson();
      break;
    default: break;
  }
}

function setState(st) {
  const first = !S.state;
  const tgBefore = S.state?.tg?.state;
  S.state = st;
  applyTheme();
  renderTop();
  if (first) {
    route();
    loadProtect();  // плашка нового входа — сразу, если о каком-то устройстве Yukogram уже тревожил
    if (st.migrated) {
      const m = st.migrated;
      toast(`Перенёс твой стиль, настройки и вход в Telegram из прошлой версии${m.from_version ? ' ' + m.from_version : ''} — всё на месте.`, '', 9000);
      api('/api/migrated/ack', {}).catch(() => { /* покажем ещё раз — не страшно */ });
    }
    if (st.settings.seen_version !== st.version && S.page !== 'help') toast(`Это Yukogram ${st.version}. Что нового — в разделе «Справка».`);
    return;
  }
  renderNav();
  if (S.style?.loading && !st.style?.loading) { // событие style могло потеряться — «Стиль загружается…» не должно залипнуть
    S.style = null;
    S.people = null;
    if (S.page === 'style') renderStylePage();
    else if (S.page === 'sandbox') renderSandbox();
  }
  if (S.page === 'chats') {
    if (tgBefore !== st.tg.state) { S.chatsLoaded = false; loadChats(); }
    if (S.view) renderChatHead(); else renderChat();
    if (tgBefore !== 'ready' && st.tg.state === 'ready') freshChatAfterTg();
  }
  if (S.page === 'settings') { renderTgBlock(); renderAiBlock(); }
}

function onTg(status) {
  if (!S.state) return;
  const before = S.state.tg.state;
  S.state.tg = status;
  renderTop();
  if (status.state === 'ready' && before !== 'ready') loadProtect();  // устройства и тревоги — для плашки нового входа
  if (status.state !== 'ready' && before === 'ready') { S.protect = null; renderLoginBar(); }
  if (S.loginShown !== needsLogin()) { renderMain(); return; }
  if (S.loginShown) { renderTgBlock(); return; }
  if (S.page === 'settings') renderTgBlock();
  if (S.page === 'style') renderLearn();
  if (before !== status.state && S.page === 'contacts') loadContacts();
  if (before !== status.state && S.page === 'chats') {
    S.chatsLoaded = false;
    loadChats();
    if (!S.view) renderChat();
    if (status.state === 'ready') freshChatAfterTg();
  }
  if (status.state === 'ready' && before && before !== 'ready') toast(`Telegram подключён: ${status.me?.name || ''}`);
}

function applyTheme() {
  const s = S.state?.settings || {};
  const root = document.documentElement, st = root.style;
  if (['light', 'dark', 'night'].includes(s.theme)) root.dataset.theme = s.theme;
  else delete root.dataset.theme;
  if (s.ui_accent) st.setProperty('--double', s.ui_accent); else st.removeProperty('--double');
  st.setProperty('--fs', (s.ui_font || 15) + 'px');
  st.setProperty('--br', (s.ui_radius || 16) + 'px');
  root.dataset.wall = s.ui_wall || 'doodle';
  root.dataset.bubble = s.ui_bubble || 'tint';
  st.setProperty('--wall-color', s.ui_wall_color || '#c8d7c2');
  st.setProperty('--wall-img', s.ui_wall === 'image' ? `url("/api/ui/wall?token=${enc(TOKEN || '')}&v=${S.wallV}")` : 'none');
  root.classList.toggle('compact', !!s.ui_compact);
  root.dataset.motion = s.ui_motion || 'full';
  const zoom = (s.ui_scale || 100) / 100;
  root.style.setProperty('--zoom', zoom);
  document.body.style.zoom = zoom === 1 ? '' : zoom;
  root.classList.toggle('streamer', !!s.streamer);
  $('#app')?.classList.toggle('with-rail', s.ui_rail !== false);
}
const darkNow = () => {
  const t = S.state?.settings?.theme;
  return t === 'dark' || t === 'night' || (t !== 'light' && window.matchMedia('(prefers-color-scheme: dark)').matches);
};

// Экран входа в Telegram — при запуске, пока не вошёл (как в обычном Telegram)
const needsLogin = () => !!S.state && !S.state.demo && !S.skipLogin
  && ['no_creds', 'need_phone', 'need_code', 'need_password'].includes(S.state.tg.state);

function renderLogin() {
  S.loginShown = true;
  renderLoginBar();
  $('#app')?.classList.add('login-mode');
  $('#main').innerHTML = `<div class="login"><div class="login-card">
    ${LOGO}
    <h1>Вход в Telegram</h1>
    <p class="muted">Yukogram входит в твой аккаунт как ещё одно устройство — так же, как Telegram на компьютере. Переписка остаётся на этом компьютере.</p>
    <div id="tg-block" class="login-form"></div>
    <button class="linkbtn" data-act="skip-login">Пока без Telegram — посмотреть, как он отвечает</button>
  </div></div>`;
  renderTgBlock();
  setTimeout(() => $('#tg-phone, #tg-code, #tg-pass, #f-tg_api_id')?.focus(), 50);
}

// ------------------------------------------------------------------ каркас

function route() {
  const prevPage = S.page;
  const [page, sub] = (location.hash || '#chats').slice(1).split('/');
  if (page === 'limits') {  // ссылка «Лимиты» из строки состояния — окно поверх того, что открыто
    history.replaceState(null, '', S.behindHash || '#chats');
    openLimits();
    if (S.state && $('#main').firstElementChild) return;
  }
  S.page = PAGES.some((p) => p[0] === page) ? page : 'chats';
  S.sub = sub || '';
  if (S.page !== 'chats' && S.page !== 'settings') playerStop();
  S.fresh = true;  // перешли по ссылке — страница открывается сначала (или на нужном разделе)
  if (S.renderedPage && prevPage !== S.page && S.page !== 'settings' && prevPage !== 'settings') pageTransition(renderMain);
  else renderMain();
}

// Страницу перерисовали без перехода (нажал переключатель, тему, цвет, пришло событие) — остаёмся на том же месте
const scrollBox = (name) => (name === 'settings' ? $('#sm-body') : $('#main > .page'));
function scrollBefore(name) {
  const old = S.renderedPage === name && !S.fresh ? scrollBox(name) : null;
  return old ? old.scrollTop : null;
}
function scrollAfter(name, top) {
  const page = scrollBox(name);
  const kept = top !== null && !!page;
  if (kept) {
    page.scrollTop = top;
    // часть страницы может догрузиться чуть позже (и тогда браузер прижал прокрутку) — ставим место ещё раз
    setTimeout(() => { if (page.isConnected && Math.abs(page.scrollTop - top) > 2) page.scrollTop = top; }, 250);
  }
  S.renderedPage = name;
  S.fresh = false;
  return kept;
}
window.addEventListener('hashchange', route);
let lastWide = wideScreen();
window.addEventListener('resize', () => {
  const w = wideScreen();
  if (w === lastWide) return;
  lastWide = w;
  if (S.page === 'chats' && S.cur) {
    const P = S.person;
    if (personShown() && !S.view?.chat?.bot && (!P || P.key !== S.cur || (!P.loading && !P.fetched))) loadPerson(S.cur, true);
    else renderPerson();
  }
});

function attention() {
  return S.chats.filter((c) => c.id !== S.cur && (c.flag === 'needs' || c.flag === 'suggest')).length;
}


// Что не так прямо сейчас — одной строкой над списком чатов (как «Соединение…» в Telegram)
function statusPills() {
  const st = S.state;
  const tg = st.tg.state;
  // Подключается — тихая строка «Соединение…» над списком, как в Telegram (чаты в это время — из снимка)
  const tgPill = tg === 'ready' ? ['ok', 'Telegram подключён', '#settings/telegram'] : tg === 'connecting' ? ['conn', 'Соединение…', '#settings/telegram']
    : tg === 'error' ? ['err', 'Telegram: нет связи', '#settings/telegram'] : ['', 'Telegram не подключён', '#settings/telegram'];
  const cc = st.ai.cc || {};
  const down = st.ai.down && st.ai.down.until * 1000 > Date.now() ? st.ai.down : null;
  const aiPill = down && down.kind === 'auth'
    ? ['err', st.ai.provider === 'claude_code' ? 'Claude: войди в аккаунт' : 'Ключ ИИ не подходит']
    : down ? ['err', `ИИ не отвечает — авто ждёт до ${hhmm(down.until)}`]
    : st.demo ? ['ok', 'ИИ: демо']
    : st.ai.provider === 'claude_code'
      ? (cc.found === false ? ['', 'Claude Code не установлен'] : cc.logged_in === false ? ['warn', 'Claude: войди в аккаунт']
        : cc.found ? ['ok', 'Claude по подписке'] : ['', 'Проверяю Claude…'])
      : st.ai.ready ? ['ok', 'ИИ готов'] : ['', 'Нет ключа ИИ'];
  aiPill.push('#settings/ai');
  const stylePill = st.style.error ? ['err', 'Стиль не прочитался — перезапусти Yukogram', '#journal']
    : st.style.loading ? ['quiet', 'Стиль загружается…', '#style']
    : st.style.messages ? ['ok', `Стиль: ${fmtNum(st.style.messages)} ${plural(st.style.messages, 'сообщение', 'сообщения', 'сообщений')}`, '#style']
    : ['', 'Стиль не загружен', '#style'];
  const L = st.limits, LM = limitsMain(L);
  const limPill = L?.status === 'rejected' ? ['err', `Лимит Claude исчерпан — авто ждёт ${atWhen(L.resets || 0)}`, '#limits']
    : LM && !LM.local && LM.left <= 0.1 ? ['warn', `Лимит ИИ: осталось ${pct(LM.left)}%`, '#limits'] : null;
  return limPill ? [tgPill, aiPill, stylePill, limPill] : [tgPill, aiPill, stylePill];
}

function renderTop() {
  if (!S.state) return;
  const el = $('#clist-status');
  if (el) {
    const bad = statusPills().filter((p) => p[0] !== 'ok' && p[0] !== 'quiet');
    const paused = S.state.settings.paused;
    el.innerHTML = bad.map((p) => `<a class="cstatus ${p[0]}" href="${p[2]}">${p[0] === 'conn' ? '<span class="spin"></span>' : '<i></i>'}${esc(p[1])}</a>`).join('')
      + (paused ? `<button class="cstatus warn" data-act="toggle-pause"><i></i>Авто-ответы на паузе — включить</button>` : '')
      + (S.state.settings.ghost ? `<a class="cstatus ghostline" href="#settings/premium">${ICON.ghost}Призрак: ${esc(ghostText())}</a>` : '');
  }
  if (S.drawer) renderDrawer();
}

function renderDrawer() {
  const el = $('#drawer');
  if (!el || !S.state) return;
  el.hidden = !S.drawer;
  if (!S.drawer) { el.innerHTML = ''; return; }
  const st = S.state, me = st.tg.me || {};
  const paused = st.settings.paused;
  const fresh = st.settings.seen_version !== st.version;
  const items = [['contacts', 'Контакты', ICON.contacts], ['digest', 'Сводка и обещания', ICON.digest], ['stats', 'Статистика переписки', ICON.chart], ['sandbox', 'Проверка', ICON.check], ['style', 'Мой стиль', ICON.style], ['modes', 'Режимы ответа', ICON.modes],
    ['journal', 'Журнал', ICON.journal], ['deleted', 'Удалённые', ICON.trash], ['settings', 'Настройки', ICON.gear], ['help', 'Справка', ICON.help]];
  el.innerHTML = `<div class="drawer-back" data-act="drawer"></div>
    <aside class="drawer-panel" aria-label="Меню">
      <div class="dr-head">${st.demo ? LOGO : avatar(me.name || 'Я', me.id)}
        <b>${esc(st.demo ? 'Демо-режим' : (me.name || 'Telegram не подключён'))}</b>
        <span>${esc(me.username ? '@' + me.username : st.tg.phone || '')}</span></div>
      <div class="dr-pills">${statusPills().map((p) => `<a class="pill ${p[0]}" href="${p[2]}"><i></i>${esc(p[1])}</a>`).join('')}</div>
      <button class="dr-item" data-act="me-open">${ICON.me}<span>Мой профиль</span></button>
      <button class="dr-item" data-act="toggle-pause">${ICON.spark}<span>Авто-ответы</span><span class="mini-sw ${paused ? '' : 'on'}"></span></button>
      <button class="dr-item" data-act="night">${ICON.moon}<span>Ночной режим</span><span class="mini-sw ${darkNow() ? 'on' : ''}"></span></button>
      <button class="dr-item" data-act="toggle-set" data-k="ghost">${ICON.ghost}<span>Режим призрака</span><span class="mini-sw ${st.settings.ghost ? 'on' : ''}"></span></button>
      <button class="dr-item" data-act="toggle-set" data-k="streamer">${ICON.streamer}<span>Режим стримера</span><span class="mini-sw ${st.settings.streamer ? 'on' : ''}"></span></button>
      <button class="dr-item" data-act="read-all">${ICON.readall}<span>Прочитать все чаты</span></button>
      <button class="dr-item" data-act="fc-tool">${ICON.shield}<span>Проверка файлов</span></button>
      <button class="dr-item" data-act="protect">${ICON.guard}<span>Защита</span>${(() => { const L = loginAlerts(S.protect, true); return L.length ? `<b class="nbadge ${L.some((a) => a.kind !== 'device') ? 'danger' : 'warn'}">${L.length}</b>` : ''; })()}</button>
      <button class="dr-item" data-act="limits">${ICON.gauge}<span>Лимиты ИИ</span>${(() => { const M = limitsMain(st.limits); return M ? `<span class="dr-lim ${M.local ? 'ok' : limLevel(M.left)}">${M.local ? '∞' : pct(M.left) + '%'}</span>` : ''; })()}</button>
      <nav class="dr-menu">${items.map(([id, n, ic]) => `<a class="dr-item" href="#${id}" data-act="drawer-go">${ic}<span>${n}</span>${id === 'help' && fresh ? '<b class="nbadge new">новое</b>' : ''}${id === 'digest' && dueCount() ? `<b class="nbadge warn">${dueCount()}</b>` : ''}</a>`).join('')}</nav>
      <div class="dr-foot">Yukogram ${esc(st.version)}${st.ai.provider === 'claude_code' ? ' · по подписке Claude' : ' · ' + money(st.usage.today) + ' сегодня'}</div>
    </aside>`;
}

// ------------------------------------------------------------------ лимиты ИИ

const LIM_OVERAGE = {
  out_of_credits: 'кредиты на доплату закончились', overage_not_provisioned: 'доплата не подключена',
  org_level_disabled: 'доплата выключена в организации', org_level_disabled_until: 'доплата выключена до сброса',
  member_level_disabled: 'доплата выключена для тебя', seat_tier_level_disabled: 'на этом тарифе доплаты нет',
  no_limits_configured: 'лимит доплаты не задан',
};
const LIM_PROV = { claude_code: 'Claude по подписке', anthropic: 'Claude API, по ключу', openai: 'Свой сервис ИИ' };
const WAVE = 'M-120 0 Q-105 -7 -90 0 T-60 0 T-30 0 T0 0 T30 0 T60 0 T90 0 T120 0 T150 0 T180 0 T210 0 T240 0 V140 H-120 Z';
let svgN = 0;
const pct = (x) => Math.round(Math.max(0, Math.min(1, x)) * 100);
const calm = () => document.documentElement.dataset.motion === 'off' || matchMedia('(prefers-reduced-motion: reduce)').matches;

function fmtUntil(ts) {
  let s = Math.max(0, Math.round(ts - Date.now() / 1000));
  if (s < 60) return `${s} с`;
  const d = Math.floor(s / 86400); s %= 86400;
  const h = Math.floor(s / 3600); s %= 3600;
  const m = Math.floor(s / 60);
  if (d) return `${d} д ${h} ч`;
  if (h) return `${h} ч ${m} мин`;
  return `${m} мин`;
}
function atWhen(ts) {
  const d = new Date(ts * 1000), now = new Date();
  if (d.toDateString() === now.toDateString()) return 'в ' + hhmm(ts);
  return d.toLocaleString('ru-RU', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
}
function ago(ts) {
  const s = Date.now() / 1000 - ts;
  if (s < 60) return 'только что';
  if (s < 3600) return `${Math.floor(s / 60)} мин назад`;
  if (s < 86400) return `${Math.floor(s / 3600)} ч назад`;
  return fullTime(ts);
}
const curMoney = (v, cur) => {
  try { return new Intl.NumberFormat('ru-RU', { style: 'currency', currency: cur || 'USD', maximumFractionDigits: 2 }).format(v); } catch (e) { return `${v.toFixed(2)} ${cur}`; }
};

// Главное: сколько осталось (доля) там, где сейчас тесней всего
function limitsMain(L) {
  if (!L) return null;
  if (L.kind === 'local') return { local: true, left: 1 };
  if (L.kind === 'subscription') {
    const wk = L.live && L.live.source === 'anthropic' && (L.live.windows || []).find((x) => x.key === 'seven_day');
    if (wk) return { left: 1 - Math.min(1, Math.max(0, wk.percent / 100)), w: { name: wk.label, resets: wk.resets_at } };  // значок — неделя «все модели» от Anthropic
    const w = (L.windows || []).find((x) => x.id === L.main) || (L.windows || [])[0];
    return w ? { left: 1 - Math.min(1, w.used), w } : null;
  }
  const cs = (L.counters || []).filter((c) => c.limit);
  if (!cs.length) return null;
  const c = cs.reduce((a, b) => (b.left / b.limit < a.left / a.limit ? b : a));
  return { left: c.left / c.limit, counter: c };
}
const limLevel = (left) => (left <= 0.1 ? 'low' : left <= 0.3 ? 'mid' : 'ok');
function limitsTip(L, M) {
  if (!M) return 'Лимиты ИИ появятся после первого ответа';
  if (M.local) return 'Модель на этом компьютере — без лимитов';
  if (M.w) {
    return `Claude: осталось ${pct(M.left)}% (${M.w.name.toLowerCase()})${M.w.resets ? ` · обнулится через ${fmtUntil(M.w.resets)}` : ''}`;
  }
  return `${M.counter.name}: осталось ${fmtNum(Math.round(M.counter.left))} из ${fmtNum(Math.round(M.counter.limit))}`;
}

function ringHtml(left, from, text) {
  const id = 'lrg' + (++svgN);
  return `<span class="lring ${limLevel(left)}" data-p="${left.toFixed(4)}" style="--p:${from.toFixed(4)}">
    <svg viewBox="0 0 36 36" aria-hidden="true"><defs><linearGradient id="${id}" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" class="lr-a"/><stop offset="1" class="lr-b"/></linearGradient></defs>
      <circle class="lr-track" cx="18" cy="18" r="15"/>
      <circle class="lr-fill" cx="18" cy="18" r="15" pathLength="100" stroke="url(#${id})"/></svg>
    <b ${text ? '' : `data-count="${pct(left)}"`}>${text || pct(from)}</b></span>`;
}

function liquidHtml(left, from) {
  const n = ++svgN;
  return `<div class="liquid ${limLevel(left)}" data-lv="${left.toFixed(4)}" style="--lv:${from.toFixed(4)}">
    <svg viewBox="0 0 120 120" aria-hidden="true">
      <defs><clipPath id="lqc${n}"><circle cx="60" cy="60" r="52"/></clipPath>
        <linearGradient id="lqg${n}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="lq-a"/><stop offset="1" class="lq-b"/></linearGradient></defs>
      <circle class="lq-ring" cx="60" cy="60" r="57" pathLength="100"/>
      <circle class="lq-glass" cx="60" cy="60" r="52"/>
      <g clip-path="url(#lqc${n})"><g class="lq-level">
        <path class="lq-wave w2" d="${WAVE}"/>
        <path class="lq-wave w1" d="${WAVE}" fill="url(#lqg${n})"/>
        <circle class="lq-bub" cx="36" cy="64" r="2.4"/><circle class="lq-bub" cx="58" cy="82" r="1.7"/>
        <circle class="lq-bub" cx="80" cy="70" r="2.9"/><circle class="lq-bub" cx="92" cy="92" r="1.5"/>
      </g></g>
      <ellipse class="lq-shine" cx="42" cy="30" rx="16" ry="7" transform="rotate(-28 42 30)"/>
    </svg></div>`;
}
const INFINITY = `<svg class="lim-infsvg" viewBox="0 0 120 60" aria-hidden="true">
  <path class="inf-track" d="M60 30 C75 6 106 6 106 30 C106 54 75 54 60 30 C45 6 14 6 14 30 C14 54 45 54 60 30 Z"/>
  <path class="inf-run" pathLength="300" d="M60 30 C75 6 106 6 106 30 C106 54 75 54 60 30 C45 6 14 6 14 30 C14 54 45 54 60 30 Z"/></svg>`;

function countUp(el, from, to, fmt = (v) => String(Math.round(v)), ms = 1200) {
  if (calm() || from === to) { el.textContent = fmt(to); return; }
  const t0 = performance.now();
  const step = (t) => {
    const k = Math.min(1, (t - t0) / ms), e = 1 - Math.pow(1 - k, 4);
    el.textContent = fmt(from + (to - from) * e);
    if (k < 1 && el.isConnected) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}
// Кольца и «жидкость» рисуются со старым значением, а через кадр плавно перетекают к новому
function animateLimits(root) {
  requestAnimationFrame(() => requestAnimationFrame(() => {
    $$('.lring[data-p]', root).forEach((el) => {
      const to = +el.dataset.p, from = parseFloat(el.style.getPropertyValue('--p')) || 0;
      el.removeAttribute('data-p');
      el.style.setProperty('--p', to);
      if (Math.abs(to - from) > 0.004) { el.classList.remove('bump'); void el.offsetWidth; el.classList.add('bump'); }
      const b = el.querySelector('b[data-count]');
      if (b) countUp(b, Math.round(from * 100), +b.dataset.count);
    });
    $$('.liquid[data-lv]', root).forEach((el) => {
      const to = +el.dataset.lv;
      el.removeAttribute('data-lv');
      el.style.setProperty('--lv', to);
    });
    $$('[data-count-from]', root).forEach((el) => {
      const from = +el.dataset.countFrom, to = +el.dataset.countTo;
      el.removeAttribute('data-count-from');
      countUp(el, from, to);
    });
  }));
}

// Лимиты от Anthropic: тариф и по строке на окно — полоса, проценты, когда сбросится
const LIM_MONTHS = ['янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];
const limPctLevel = (p) => (p >= 95 ? 'crit' : p >= 80 ? 'warn' : 'ok');
function limResetText(ts, now = Date.now() / 1000) {
  if (!ts) return '';
  const d = new Date(ts * 1000), n = new Date(now * 1000);
  if (d.toDateString() === n.toDateString()) return `сброс в ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  return `сброс ${d.getDate()} ${LIM_MONTHS[d.getMonth()]}`;
}
function limLiveHtml(L, now = Date.now() / 1000) {
  if (!L || (!L.plan && !(L.windows || []).length && !L.note)) return '';
  const rows = (L.windows || []).map((w) => {
    const p = Math.max(0, Math.min(100, +w.percent || 0)), reset = limResetText(w.resets_at, now);
    return `<div class="ll-row ${limPctLevel(p)}"><div class="ll-top"><span>${esc(w.label)}</span><b>${Math.floor(p)}%</b></div>`
      + `<div class="ll-track"><i style="width:${p}%"></i></div>${reset ? `<span class="ll-reset muted">${esc(reset)}</span>` : ''}</div>`;
  }).join('');
  const plan = L.plan ? `<div class="ll-plan"><span class="muted">Подписка Claude</span><b>${esc(L.plan)}</b></div>` : '';
  const note = L.note ? `<p class="lim-note muted">${esc(L.note)}</p>` : '';
  return `<div class="lim-live">${plan}${rows}${note}</div>`;
}

let limPoll = 0;
async function limReload(force) {
  try {
    if (force) await api('/api/claude/usage', { force: true });
    const L = await api('/api/limits');
    if (S.state) S.state.limits = L;
  } catch (e) { /* покажем то, что уже знаем */ }
  if (S.limOpen) { renderLimits(); renderNav(); }
}

function limitsRail() {
  const L = S.state?.limits, M = limitsMain(L);
  const cls = L?.status === 'rejected' ? 'rejected' : (L?.status === 'allowed_warning' || (M && !M.local && M.left <= 0.1)) ? 'warning' : '';
  let ring;
  if (M?.local) ring = '<span class="lring local"><b>∞</b></span>';
  else if (M) {
    ring = ringHtml(M.left, S.limPrev ?? 0);
    S.limPrev = M.left;
  } else ring = '<span class="lring none"><b>—</b></span>';
  return `<button class="rail-btn limits ${cls}" data-act="limits" title="${esc(limitsTip(L, M))}">${ring}<span>Лимиты</span></button>`;
}

async function openLimits() {
  S.limOpen = true;
  renderLimits();
  clearInterval(limPoll);
  limPoll = setInterval(() => { if (S.limOpen) limReload(false); else { clearInterval(limPoll); limPoll = 0; } }, 300000);  // пока окно открыто — раз в 5 минут
  await limReload(false);
}

function limProvName(L, ai) {
  const plan = L.provider === 'claude_code' && ((L.live && L.live.plan) || (ai.cc && ai.cc.plan));
  return plan ? `Claude ${plan} по подписке` : (LIM_PROV[L.provider] || 'ИИ');
}

function limSubHtml(L) {
  const wins = L.windows || [];
  const live = limLiveHtml(L.live);
  const why = L.guard && L.guard.reason ? L.guard.reason.replace(/^беречь лимит:\s*/i, '') : '';
  const guard = why ? `<div class="lim-banner warn">${ICON.alarm}<div><b>Беречь лимит</b><span>${esc(why[0].toUpperCase() + why.slice(1))}</span></div></div>` : '';
  if (!wins.length) {
    return live + guard + `<div class="lim-empty"><div class="lim-orbit"><i></i><i></i><i></i>${LOGO}</div><b>Лимиты появятся после первого ответа</b>
      <p class="muted">Claude Code сообщает их вместе с каждым ответом — отдельно ничего не тратится. Узнать прямо сейчас — кнопкой «Проверить».</p></div>`;
  }
  const banner = L.status === 'rejected'
    ? `<div class="lim-banner err">${ICON.alarm}<div><b>Лимит исчерпан</b><span>Авто-ответы ждут — Claude снова ответит сам ${esc(atWhen(L.resets || 0))}.</span></div></div>`
    : L.status === 'allowed_warning'
      ? `<div class="lim-banner warn">${ICON.alarm}<div><b>Лимит скоро закончится</b><span>Yukogram отвечает, пока хватает. Важным людям лучше ответить самому.</span></div></div>` : '';
  S.limPrevW = S.limPrevW || {};
  const cards = wins.map((w, i) => {
    const left = 1 - Math.min(1, w.used), from = S.limPrevW[w.id] ?? 0;
    S.limPrevW[w.id] = left;
    const n = w.requests || 0;
    const est = `Yukogram за это окно: ${fmtNum(n)} ${plural(n, 'запрос', 'запроса', 'запросов')}`;
    return `<div class="lim-card ${limLevel(left)} ${w.id === L.main ? 'main' : ''}" style="--i:${i}">
      ${liquidHtml(left, from)}
      <div class="lim-info"><span class="lim-name">${esc(w.name)}${w.id === L.main ? '<em>сейчас главное</em>' : ''}</span>
        <span class="lim-left"><b data-count-from="${pct(from)}" data-count-to="${pct(left)}">${pct(from)}</b>% осталось</span>
        ${w.resets ? `<span class="muted">обнулится через <span class="lcount" data-ts="${w.resets}">${fmtUntil(w.resets)}</span>, ${esc(atWhen(w.resets))}</span>` : ''}
        ${est ? `<span class="lim-est">${ICON.spark}${esc(est)}</span>` : ''}</div></div>`;
  }).join('');
  const ov = L.overage || {};
  const ovText = ov.using ? 'Сейчас идёт доплата за сверхлимит.' : ov.status === 'rejected' && ov.reason
    ? `Доплата за сверхлимит: ${LIM_OVERAGE[ov.reason] || 'недоступна'}. Когда лимит кончится — авто-ответы подождут сброса.` : '';
  return live + guard + banner + `<div class="lim-cards">${cards}</div><p class="lim-note muted">Лимит общий: Claude Code, claude.ai и Yukogram</p>` + (ovText ? `<p class="lim-note muted">${esc(ovText)}</p>` : '');
}

function limApiHtml(L) {
  const cs = L.counters || [];
  const bars = cs.map((c, i) => {
    const f = c.limit ? Math.max(0, Math.min(1, c.left / c.limit)) : 1;
    return `<div class="lim-bar ${limLevel(f)}" style="--i:${i}"><div class="lb-top"><b>${esc(c.name)}</b>
      <span>${fmtNum(Math.round(c.left))} из ${fmtNum(Math.round(c.limit))}</span></div>
      <div class="lb-track"><i style="--w:${f.toFixed(4)}"></i></div>
      ${c.resets ? `<span class="muted">снова полный запас через <span class="lcount" data-ts="${c.resets}">${fmtUntil(c.resets)}</span></span>` : ''}</div>`;
  }).join('');
  const b = L.balance;
  const bal = b ? `<div class="lim-balance"><span class="muted">На счету сервиса</span><b>${esc(curMoney(b.left, b.currency))}</b>
      ${b.total ? `<div class="lb-track big"><i style="--w:${Math.max(0, Math.min(1, b.left / b.total)).toFixed(4)}"></i></div><span class="muted">из ${esc(curMoney(b.total, b.currency))}</span>` : ''}</div>` : '';
  const sp = L.spent ? `<div class="lim-spent"><div><b>${money(L.spent.today)}</b><span>сегодня</span></div>
      <div><b>${money(L.spent.month)}</b><span>за месяц</span></div><div><b>${fmtNum(L.spent.calls_today)}</b><span>запросов сегодня</span></div></div>` : '';
  const empty = !cs.length && !b
    ? `<div class="lim-empty"><div class="lim-orbit"><i></i><i></i><i></i>${LOGO}</div><b>Сервис пока не сообщил остаток</b>
      <p class="muted">Остаток приходит вместе с ответами ИИ — но не все сервисы его присылают.</p></div>` : '';
  return bal + (cs.length ? `<div class="lim-bars"><p class="muted">Сколько ещё можно, пока лимит сервиса не обнулится</p>${bars}</div>` : '') + sp + empty;
}

function renderLimits() {
  if (!S.limOpen || !S.state) { clearInterval(limPoll); limPoll = 0; closeModal($('#limmodal')); return; }
  const m = modalHost('limmodal', 'limmodal');
  const L = S.state.limits || {}, ai = S.state.ai || {};
  const body = L.kind === 'local'
    ? `<div class="lim-inf">${INFINITY}<b>Без лимитов</b><p class="muted">Модель работает на этом компьютере — отвечай сколько угодно, ничего не кончится.</p></div>`
    : L.kind === 'subscription' ? limSubHtml(L) : limApiHtml(L);
  const daily = L.daily_max ? ` из ${fmtNum(L.daily_max)} в день` : '';
  m.innerHTML = `<div class="sm-back" data-act="limits-close"></div>
    <div class="sm-panel lim-panel" role="dialog" aria-label="Лимиты ИИ">
      <header class="sm-head"><div class="lim-title"><b>Лимиты ИИ</b><span class="muted">${esc(limProvName(L, ai))}${ai.model ? ' · ' + esc(ai.model) : ''}</span></div>
        <span class="spacer"></span><button class="iconbtn" data-act="limits-close" aria-label="Закрыть">${ICON.close}</button></header>
      <div class="sm-body lim-body">${body}</div>
      <footer class="lim-foot"><span class="muted">${L.updated ? 'Обновлено ' + esc(ago(L.updated)) : 'Ещё не обновлялось'} · сегодня ${fmtNum(L.calls_today || 0)} ${plural(L.calls_today || 0, 'запрос', 'запроса', 'запросов')} к ИИ${daily}</span>
        <span class="spacer"></span>
        ${L.kind === 'subscription' ? `<button class="btn" data-act="limits-refresh" ${S.limLive ? 'disabled' : ''} title="Спросить у Anthropic прямо сейчас">${S.limLive ? '<span class="spin"></span> Обновляю…' : 'Обновить'}</button>` : ''}
        ${L.kind === 'local' ? '' : `<button class="btn ${S.limBusy ? '' : 'primary'}" data-act="limits-probe" ${S.limBusy ? 'disabled' : ''} title="Один крошечный запрос${L.kind === 'subscription' ? ' к самой лёгкой модели' : ''} — с ним приходят свежие лимиты">${S.limBusy ? '<span class="spin"></span> Проверяю…' : 'Проверить сейчас'}</button>`}</footer>
    </div>`;
  animateLimits(m);
}

let lastLimTick = 0;
function tickLimits() {
  const now = Date.now();
  if (now - lastLimTick < 1000) return;
  lastLimTick = now;
  $$('.lcount[data-ts]').forEach((el) => { el.textContent = fmtUntil(+el.dataset.ts); });
}

// ------------------------------------------------------------------ анимации

const motion = () => (calm() ? 'off' : document.documentElement.dataset.motion || 'full');
const EASE_OUT = 'cubic-bezier(.22, 1, .36, 1)', SPRING = 'cubic-bezier(.34, 1.4, .64, 1)';

// Список чатов: чат, где новое сообщение, плавно уезжает наверх, остальные — сдвигаются (FLIP)
function flipRender(container, sel, render) {
  if (!container || motion() === 'off') { render(); return; }
  const before = new Map($$(sel, container).map((el) => [el.dataset.id, el.getBoundingClientRect().top]));
  render();
  if (!before.size) return;
  const items = $$(sel, container);
  if (items.length > 400) return;
  items.forEach((el) => {
    const was = before.get(el.dataset.id);
    if (was === undefined) {
      el.animate([{ opacity: 0, transform: 'translateX(-14px) scale(.98)' }, { opacity: 1, transform: 'none' }],
        { duration: 360, easing: EASE_OUT });
      return;
    }
    const dy = was - el.getBoundingClientRect().top;
    if (Math.abs(dy) > 1 && Math.abs(dy) < 2400) {
      el.animate([{ transform: `translateY(${dy}px)` }, { transform: 'none' }], { duration: 460, easing: EASE_OUT });
      if (dy > 0) el.animate([{ boxShadow: '0 0 0 2px color-mix(in srgb, var(--double) 45%, transparent)' }, { boxShadow: '0 0 0 0 transparent' }], { duration: 900 });
    }
  });
}

// Плашка выбранной папки в левой панели переезжает к новой папке
function railIndicator() {
  const nav = $('#nav');
  if (!nav || !nav.classList.contains('rail')) return;
  const on = $('.rail-btn.on', nav);
  nav.classList.toggle('has-ind', !!on);
  if (!on) { S.railInd = null; return; }
  const ind = document.createElement('i');
  ind.className = 'rail-ind';
  const to = { top: on.offsetTop, height: on.offsetHeight };
  ind.style.top = to.top + 'px';
  ind.style.height = to.height + 'px';
  nav.prepend(ind);
  const from = S.railInd;
  S.railInd = to;
  if (from && (from.top !== to.top || from.height !== to.height) && motion() !== 'off') {
    ind.animate([{ top: from.top + 'px', height: from.height + 'px' }, { top: to.top + 'px', height: to.height + 'px' }],
      { duration: 420, easing: SPRING });
    on.classList.add('popnow');
  }
}

// Волна от нажатия — на кнопках, пунктах меню и чатах
const RIPPLE = '.btn, .rail-btn, .dr-item, .citem, .sm-item, .iconbtn, .seg button, .ftabs button, .wall-tile, .swatch';
document.addEventListener('pointerdown', (e) => {
  if (e.button !== 0 || motion() !== 'full') return;
  const host = e.target.closest?.(RIPPLE);
  if (!host || host.disabled) return;
  const r = host.getBoundingClientRect();
  if (r.width < 8 || r.height < 8) return;
  let wrap = host.querySelector(':scope > .ripples');
  if (!wrap) {
    wrap = document.createElement('span');
    wrap.className = 'ripples';
    host.appendChild(wrap);
  }
  const size = Math.hypot(r.width, r.height) * 2;
  const dot = document.createElement('i');
  const zoom = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--zoom')) || 1;
  dot.style.cssText = `width:${size}px;height:${size}px;left:${(e.clientX / zoom - r.left / zoom) - size / 2}px;top:${(e.clientY / zoom - r.top / zoom) - size / 2}px`;
  wrap.appendChild(dot);
  setTimeout(() => { dot.remove(); if (!wrap.children.length) wrap.remove(); }, 700);
}, { passive: true });

// Смена темы — кругом из того места, где нажал (как в Telegram)
let lastPoint = { x: innerWidth - 60, y: 60 };
document.addEventListener('pointerdown', (e) => { lastPoint = { x: e.clientX, y: e.clientY }; }, { passive: true, capture: true });
function themeSwitch(apply) {
  if (!document.startViewTransition || motion() === 'off') { apply(); return; }
  const { x, y } = lastPoint;
  const r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  document.documentElement.classList.add('vt-theme');
  const vt = document.startViewTransition(apply);
  vt.ready.then(() => {
    document.documentElement.animate({ clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${r}px at ${x}px ${y}px)`] },
      { duration: 700, easing: 'cubic-bezier(.65, 0, .35, 1)', pseudoElement: '::view-transition-new(root)' });
  }).catch(() => {});
  vt.finished.finally(() => document.documentElement.classList.remove('vt-theme'));
}
function setThemeAnimated(theme) {
  themeSwitch(() => {
    S.state.settings.theme = theme;
    applyTheme();
    if (S.drawer) renderDrawer();
  });
  return saveSetting('theme', theme, true);
}

// Переход между разделами — мягкая смена кадра
function pageTransition(render) {
  if (!document.startViewTransition || motion() !== 'full' || !S.state) { render(); return; }
  document.documentElement.classList.add('vt-page');
  const vt = document.startViewTransition(render);
  vt.finished.finally(() => document.documentElement.classList.remove('vt-page'));
}

// Открыли чат — последние сообщения выплывают снизу лесенкой
function enterMessages() {
  const box = $('#msgs');
  if (!box || motion() === 'off') return;
  box.classList.remove('enter');
  void box.offsetWidth;
  box.classList.add('enter');
  setTimeout(() => box.classList.remove('enter'), 900);
}

// Счётчик непрочитанных: подпрыгивает, когда вырос
function popBadges(container) {
  if (!container || motion() === 'off') return;
  S.unreadSeen = S.unreadSeen || {};
  $$('.citem[data-id]', container).forEach((el) => {
    const b = el.querySelector('.unread');
    const n = b ? parseInt(b.textContent, 10) || 0 : 0;
    const was = S.unreadSeen[el.dataset.id] || 0;
    if (b && n > was) b.classList.add('pop');
    S.unreadSeen[el.dataset.id] = n;
  });
}

// ------------------------------------------------------------------ проверка файлов

const SHIELD_PATH = 'M12 2.8l7.6 3v5.7c0 4.7-3.2 8.4-7.6 9.7-4.4-1.3-7.6-5-7.6-9.7V5.8z';
const SHIELD_MARK = {
  ok: '<path d="M8.4 12.3l2.5 2.5 4.8-5"/>', warn: '<path d="M12 7.8v5.2"/><path d="M12 16.2h.01"/>',
  danger: '<path d="M9.3 9.3l5.4 5.4M14.7 9.3l-5.4 5.4"/>', unknown: '<path d="M10.2 9.6a1.9 1.9 0 0 1 3.7.6c0 1.3-1.9 1.6-1.9 2.9"/><path d="M12 16h.01"/>',
  checking: '', none: '<path d="M12 8v4.5M9.8 10.3h4.4"/>',
};
const shield = (st) => `<svg class="shd" viewBox="0 0 24 24" aria-hidden="true"><path d="${SHIELD_PATH}"/>${SHIELD_MARK[st] ?? ''}</svg>`;
const FC_LABEL = { ok: 'безопасно', warn: 'осторожно', danger: 'опасно', unknown: 'не проверить', checking: 'проверяю…', none: 'проверить' };
function fmtSize(n) {
  n = +n || 0;
  if (n < 1024) return `${n} Б`;
  if (n < 1048576) return `${(n / 1024).toFixed(n < 10240 ? 1 : 0).replace('.', ',')} КБ`;
  if (n < 1073741824) return `${(n / 1048576).toFixed(n < 10485760 ? 1 : 0).replace('.', ',')} МБ`;
  return `${(n / 1073741824).toFixed(1).replace('.', ',')} ГБ`;
}
const fileExt = (name) => ((String(name || '').match(/\.([^.\s]{1,8})$/) || [])[1] || '').toLowerCase();
const fcBadge = (m) => S.fc[S.cur + ':' + m.id] || m.fc || null;

function fileCard(m) {
  const f = m.file || { name: 'файл', size: 0 };
  const b = fcBadge(m);
  const st = b?.status || 'none';
  const label = st === 'danger' && b.kind ? 'опасно: ' + (KIND_SHORT[b.kind] || 'вирус') : st === 'warn' && b.kind ? 'подозрительно' : FC_LABEL[st];
  const ext = fileExt(f.name);
  return `<div class="fcard ${st}" data-act="fc-open" data-id="${esc(m.id)}" role="button" tabindex="0" title="${esc(b?.title || 'Проверить файл на вирусы')}">
    <span class="fico">${ext ? `<b>${esc(ext.slice(0, 4))}</b>` : ICON.file}<i class="scan"></i></span>
    <span class="fmeta"><span class="fname">${esc(f.name)}</span><span class="fsub">${fmtSize(f.size)}<span class="fbadge ${st}">${shield(st)}${esc(label)}</span></span></span>${dlBtn(m)}</div>`;
}
const KIND_SHORT = {
  stealer: 'стиллер', rat: 'троян RAT', trojan: 'троян', downloader: 'загрузчик', ransomware: 'шифровальщик', miner: 'майнер',
  banker: 'банковский троян', spyware: 'шпион', keylogger: 'кейлоггер', virus: 'вирус', worm: 'червь', backdoor: 'бэкдор',
  phishing: 'фишинг', adware: 'нежелательная', hacktool: 'хактул', exploit: 'эксплойт',
};

function fcAdvice(r) {
  if (r.status === 'danger') {
    if (r.kind === 'banker') return ['Не устанавливай это приложение. Если уже установил — удали его, позвони в банк по номеру с карты и смени пароли от банка и почты.'];
    return ['Не открывай и не распаковывай файл, удали сообщение. Не отключай антивирус — об этом просят как раз мошенники.',
      'Если уже открывал: с другого устройства смени пароли (почта, банки, Steam, Discord), в Telegram — Настройки → Устройства → «Завершить все другие сеансы» и включи облачный пароль.',
      'Проверь компьютер Защитником Windows: «Безопасность Windows» → «Защита от вирусов и угроз» → «Параметры сканирования» → «Полное сканирование».'];
  }
  if (r.status === 'warn') return ['Открывай, только если ждал этот файл и уверен, что его прислал сам человек, — уточни у него голосом или в другом мессенджере. Аккаунты друзей угоняют и рассылают с них вирусы.',
    'Если файл просит включить макросы, отключить антивирус или ввести пароль — не делай этого.'];
  if (r.status === 'unknown') return ['Файл не удалось проверить целиком. Не открывай его, пока не убедишься, что всё в порядке: сохрани файл и проверь его кнопкой «Выбрать файл» в «Проверке файлов».'];
  return ['Признаков опасности нет. Но если файл после открытия просит включить макросы, ввести пароль или отключить антивирус — закрой его.'];
}

function fcReportHtml(r) {
  const f = r.facts || {};
  const rows = (list) => list.map((x) => `<div class="fc-row ${esc(x.level || '')}"><span>${esc(x.label)}</span><b>${esc(x.value)}${x.entity ? repBtns(x.entity, x.ekind, x.ename, x.rep || 0) : ''}</b></div>`).join('');
  const reasons = (r.reasons || []).map((x) => `<li class="${esc(x.level)}">${shield(x.level === 'info' ? 'none' : x.level)}<span>${esc(x.text)}${SRC_TAG[x.src] ? ` <em class="fc-src ${String(x.src).startsWith('base') ? 'base' : esc(x.src)}">${SRC_TAG[x.src]}</em>` : ''}</span></li>`).join('');
  const learnedNote = r.learned === 'full' ? 'Анализатор запомнил приметы этого файла — узнает его копии и переделки.'
    : r.learned === 'weak' ? 'Анализатор запомнил приметы этого файла, но осторожно — пока это не подтвердится.' : '';
  const marks = r.key && r.status !== 'unknown' && !r.error ? `<section class="fc-sec fc-marks"><h3>Твоя отметка</h3>
    ${r.hard ? `<p class="fc-hardnote">${shield('danger')}<span>Это не ложная тревога: файл знает ${esc(r.hard_by || 'антивирус')}.</span></p>`
      : `<div class="fc-markbtns"><button class="btn ${r.mark === 'bad' ? 'on bad' : ''}" data-act="fc-mark" data-key="${esc(r.key)}" data-mark="${r.mark === 'bad' ? '' : 'bad'}" aria-pressed="${r.mark === 'bad'}">${shield('danger')} Это вирус</button><button class="btn ${r.mark === 'safe' ? 'on good' : ''}" data-act="fc-mark" data-key="${esc(r.key)}" data-mark="${r.mark === 'safe' ? '' : 'safe'}" aria-pressed="${r.mark === 'safe'}">${shield('ok')} Ложная тревога</button></div>
        <p class="muted small">Анализатор учится на твоих отметках. Нажми ещё раз, чтобы снять.</p>`}
    ${learnedNote ? `<p class="muted small fc-learned">${ICON.spark}<span>${learnedNote}</span></p>` : ''}</section>` : '';
  const engines = (r.engines || []).map((e) => {
    const txt = e.engine === 'signature'
      ? ({ valid: `подписана: ${e.signer || 'подпись действительна'}`, none: 'подписи разработчика нет', broken: 'подпись повреждена', untrusted: `подпись недоверенная${e.signer ? ' (' + e.signer + ')' : ''}` }[e.status] || 'не удалось проверить')
      : ({ clean: e.detail || 'угроз не найдено', detected: `угроза: ${e.name || 'найдена'}`, removed: 'удалил файл сразу — это угроза', suspicious: e.detail || 'подозрительный', unknown: e.detail || 'не знает этот файл', unavailable: e.detail ? `недоступен (${e.detail})` : 'недоступен', error: e.detail || 'ошибка проверки' }[e.status] || e.status);
    const lvl = { detected: 'danger', removed: 'danger', suspicious: 'warn', broken: 'danger', clean: 'ok', valid: 'ok', none: '', untrusted: 'warn' }[e.status] || '';
    return `<div class="fc-row ${lvl}"><span>${esc(e.title)}</span><b>${esc(txt)}${e.link ? ` <a href="${esc(e.link)}" target="_blank" rel="noopener">отчёт</a>` : ''}</b></div>`;
  }).join('');
  const inner = (f.inner || []).length ? `<section class="fc-sec"><h3>Что внутри${f.inner_count > f.inner.length ? ` (${f.inner_count})` : ''}</h3><div class="fc-inner">${f.inner.map((x) => `<span class="fc-file ${esc(x.flag || '')}">${x.enc ? ICON.lock : ''}${esc(x.name)}${x.size ? `<em>${fmtSize(x.size)}</em>` : ''}</span>`).join('')}</div></section>` : '';
  const urls = (f.urls || []).length ? `<section class="fc-sec"><h3>Адреса внутри файла</h3><div class="fc-urls">${f.urls.slice(0, 10).map((u) => `<code>${esc(u)}</code>`).join('')}</div></section>` : '';
  const about = [f.type, f.built, f.packer ? 'упаковщик ' + f.packer : '', f.company ? 'выдаёт себя за: ' + f.company : '', f.original && f.original !== r.name ? 'исходное имя: ' + f.original : '', f.lnk_target ? 'ведёт на: ' + f.lnk_target : ''].filter(Boolean);
  const ai = r.ai ? `<div class="fc-ai">${ICON.spark}<p>${esc(r.ai)}</p></div>`
    : `<button class="btn fc-aibtn" data-act="fc-explain" data-key="${esc(r.key)}" ${S.fcExplain ? 'disabled' : ''}>${S.fcExplain ? '<span class="spin"></span> ИИ разбирает файл…' : ICON.spark + ' Разобрать с ИИ'}</button>`;
  return `<div class="fc-hero ${esc(r.status)}">
      <div class="fc-big">${shield(r.status)}<i></i><i></i></div>
      <div class="fc-head"><b>${esc(r.title || 'Проверка файла')}</b><span>${esc(r.name || '')}${r.size ? ' · ' + fmtSize(r.size) : ''}</span>
        ${r.kind_about ? `<p>Это ${esc(KIND_SHORT[r.kind] || '')}: ${esc(r.kind_about)}.</p>` : ''}</div>
    </div>
    <div class="fc-meter ${esc(r.status)}" title="Насколько опасно: ${r.score || 0} из 100"><i style="--w:${((r.score || 0) / 100).toFixed(3)}"></i></div>
    ${about.length ? `<p class="fc-about muted">${about.map(esc).join(' · ')}</p>` : ''}
    ${reasons ? `<section class="fc-sec"><h3>Почему так</h3><ul class="fc-reasons">${reasons}</ul></section>` : ''}
    ${marks}
    ${engines ? `<section class="fc-sec"><h3>Антивирусы и подпись</h3>${engines}</section>` : ''}
    ${(r.origin || []).length ? `<section class="fc-sec"><h3>Откуда файл</h3>${rows(r.origin)}</section>` : ''}
    ${inner}${urls}
    <section class="fc-sec fc-advice ${esc(r.status)}"><h3>Что делать</h3>${fcAdvice(r).map((t) => `<p>${esc(t)}</p>`).join('')}</section>
    <section class="fc-sec">${ai}</section>
    ${f.sha256 ? `<div class="fc-hash"><span class="muted">SHA-256</span><code>${esc(f.sha256)}</code><button class="linkbtn" data-act="fc-copy" data-v="${esc(f.sha256)}">копировать</button>
      <a class="linkbtn" href="https://www.virustotal.com/gui/file/${esc(f.sha256)}" target="_blank" rel="noopener" title="Откроется в браузере; туда уйдёт только хэш, не файл">открыть в VirusTotal</a></div>` : ''}`;
}

function fcModal(body, foot = '') {
  const m = modalHost('fcmodal', 'fcmodal');
  m.innerHTML = `<div class="sm-back" data-act="fc-close"></div>
    <div class="sm-panel fc-panel" role="dialog" aria-label="Проверка файла">
      <header class="sm-head"><b>Проверка файла</b><span class="spacer"></span><button class="iconbtn" data-act="fc-close" aria-label="Закрыть">${ICON.close}</button></header>
      <div class="sm-body fc-body">${body}</div>${foot ? `<footer class="lim-foot">${foot}</footer>` : ''}
    </div>`;
  return m;
}
const fcChecking = (name) => `<div class="fc-checking"><div class="fc-big checking">${shield('checking')}<i></i><i></i><span class="beam"></span></div>
  <b>Проверяю файл…</b><p class="muted">${esc(name || '')}</p><p class="muted">Скачиваю в память, разбираю содержимое, спрашиваю Защитник Windows${S.state?.settings?.vt_key ? ' и VirusTotal' : ''}.</p></div>`;

function showFcReport(r) {
  S.fcOpen = r.key;
  S.fcReport = r;
  const when = r.t ? new Date(r.t * 1000).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : '';
  const again = r.cid ? `<button class="btn" data-act="fc-again" data-cid="${esc(r.cid)}" data-id="${esc(r.mid)}">Проверить заново</button>` : '';
  fcModal(fcReportHtml(r), `<span class="muted">${when ? 'Проверено ' + when : ''}</span><span class="spacer"></span>${again}`);
}

async function openFileCheck(cid, mid, force = false) {
  const m = S.view?.messages.find((x) => String(x.id) === String(mid));
  S.fcOpen = 'tg:' + cid + ':' + mid;
  fcModal(fcChecking(m?.file?.name));
  try {
    const r = await api('/api/filecheck', { cid, mid: +mid, force });
    if (S.fcOpen === 'tg:' + cid + ':' + mid) showFcReport(r);
  } catch (e) {
    if (S.fcOpen === 'tg:' + cid + ':' + mid) fcModal(`<div class="fc-checking"><div class="fc-big unknown">${shield('unknown')}</div><b>Проверить не вышло</b><p class="muted">${esc(e.message)}</p></div>`);
  }
}

function onFilecheck(ev) {
  const k = ev.chat_id + ':' + ev.msg_id;
  if (ev.badge) S.fc[k] = ev.badge; else delete S.fc[k];
  if (S.cur === ev.chat_id && S.view) {
    const m = S.view.messages.find((x) => String(x.id) === String(ev.msg_id));
    const card = $(`#msgs .fcard[data-id="${CSS.escape(String(ev.msg_id))}"]`);
    if (m && card) {
      card.outerHTML = fileCard(m);
      if (ev.badge?.status === 'danger') $(`#msgs .fcard[data-id="${CSS.escape(String(ev.msg_id))}"]`)?.classList.add('alarm');
    }
  }
  if (ev.badge?.status === 'danger' && S.cur !== ev.chat_id && windowFocused()) toast(`⚠ Опасный файл в чате «${chatName(ev.chat_id)}»: ${ev.badge.title}`, 'err', 9000);
}

// Анализатор учится: откуда причина, ±реп, «Чему научился»
const SRC_TAG = { 'base-exact': 'база abuse.ch', 'base-fuzzy': 'база abuse.ch', 'base-ioc': 'база abuse.ch', learned: 'опыт', mark: 'твоя отметка', rep: '±реп' };
function entityOfChat(c) {
  if (!c) return '';
  const id = String(c.id || '');
  if (c.kind === 'private') return /^\d+$/.test(id) ? 'u:' + id : '';
  if (c.kind === 'channel') return 'c:' + id.replace(/^-100/, '').replace(/^-/, '');
  return '';
}
const repOf = (e) => (e && S.state?.learn?.rep?.[e]) || 0;
const repChip = (v) => (v ? `<span class="repchip ${v > 0 ? 'plus' : 'minus'}" title="${v > 0 ? 'Ты пометил: свой, доверяю' : 'Ты пометил: не доверяю'}">${v > 0 ? '+реп' : '−реп'}</span>` : '');
function repBtns(entity, kind, name, v) {
  const b = (val, cls, label, tip) => `<button class="repbtn ${cls} ${v === val ? 'on' : ''}" data-act="rep-set" data-entity="${esc(entity)}" data-kind="${esc(kind || '')}" data-name="${esc(name || '')}" data-v="${v === val ? 0 : val}" data-val="${val}" aria-pressed="${v === val}" title="${tip}">${label}</button>`;
  return `<span class="repbtns" data-entity="${esc(entity)}">${b(1, 'plus', '+реп', 'Свой: его файлы проверяются мягче (настоящую опасность это не прячет)')}${b(-1, 'minus', '−реп', 'Не доверяю: его файлы проверяются всегда и строже')}</span>`;
}
function syncRepButtons(entity, v) {
  $$(`.repbtns[data-entity="${CSS.escape(entity)}"] .repbtn`).forEach((btn) => {
    const val = +btn.dataset.val;
    btn.classList.toggle('on', v === val);
    btn.setAttribute('aria-pressed', String(v === val));
    btn.dataset.v = v === val ? 0 : val;
  });
}
function applyRepList(list) {
  if (!S.state) return;
  S.state.learn = { ...(S.state.learn || {}), rep: Object.fromEntries((list || []).map((x) => [x.entity, x.value])) };
}
function agoText(t) {
  const s = Math.max(0, Date.now() / 1000 - t);
  if (s < 90) return 'только что';
  if (s < 3600) { const m = Math.round(s / 60); return `${m} ${plural(m, 'минуту', 'минуты', 'минут')} назад`; }
  if (s < 86400 * 2) { const h = Math.round(s / 3600); return `${h} ${plural(h, 'час', 'часа', 'часов')} назад`; }
  const d = Math.round(s / 86400);
  return `${d} ${plural(d, 'день', 'дня', 'дней')} назад`;
}
function learnHtml(L) {
  if (!L) return '<h3>Чему научился</h3><p class="muted"><span class="spin"></span></p>';
  const c = L.counts || {}, prev = S.learnPrev || {};
  const tile = (k, label, cls = '') => `<div class="ltile ${cls}"><b data-lc-from="${prev[k] ?? 0}" data-lc-to="${c[k] || 0}">${fmtNum(prev[k] ?? 0)}</b><span>${label}</span></div>`;
  S.learnPrev = { ...c };
  const errs = [...new Set(Object.values(L.sources || {}).filter((x) => x && x.ok === false).map((x) => x.error))];
  const soon = L.manual_after && L.manual_after > Date.now() / 1000;
  const status = L.busy ? '<span class="spin"></span> обновляю базы…' : L.last_sync ? 'базы обновлены ' + agoText(L.last_sync) : 'базы ещё не обновлялись';
  const head = `<div class="lhead"><h3>Чему научился</h3><span class="spacer"></span>${L.has_key ? `<span class="muted small">${status}</span><button class="linkbtn" data-act="learn-sync" ${L.busy || soon ? 'disabled' : ''} title="${soon ? 'Обновлять можно не чаще раза в час' : 'Скачать свежие базы abuse.ch сейчас'}">Обновить</button>` : ''}</div>`;
  const nokey = L.has_key ? '' : `<div class="lnokey">${ICON.shield}<div><b>Добавь бесплатный ключ abuse.ch</b>
    <ol><li>Открой <a href="https://auth.abuse.ch/" target="_blank" rel="noopener">auth.abuse.ch</a> и войди — через Google, GitHub, X, LinkedIn или по ссылке из письма.</li>
    <li>В профиле, в разделе «Optional», создай Auth-Key и скопируй его.</li>
    <li>Вставь его в Настройки → Проверка файлов → «Ключ abuse.ch».</li></ol>
    <p class="muted small">Тогда анализатор раз в день будет брать свежие базы вирусов и адреса их серверов. Сверка идёт у тебя на компьютере: файлы и их хэши никуда не уходят. Без ключа он учится только на твоих файлах.</p>
    <button class="btn" data-act="learn-settings">Открыть настройки</button></div></div>`;
  const tiles = `<div class="ltiles">${L.has_key ? tile('samples', 'свежих вирусов в базе', 'base') + tile('servers', 'адресов их серверов', 'base') + tile('links', 'вредоносных ссылок', 'base') : ''}${tile('learned', 'выучено на твоих файлах', 'own')}${tile('marks', 'твоих отметок', 'own')}${tile('rep', 'с ±реп', 'own')}</div>`;
  const learned = (L.learned || []).length ? `<div class="llist">${L.learned.map((x) => `<div class="lli"><span class="fico sm"><b>${esc(fileExt(x.name || '').slice(0, 4))}</b></span><span class="fmeta"><span class="fname">${esc(x.name || 'файл')}</span><span class="fsub">${esc(KIND_SHORT[x.kind] || 'опасный файл')}${x.sender ? ' · от ' + esc(x.sender) : x.chat ? ' · ' + esc(x.chat) : ''} · ${esc(listTime(x.t))}${x.strength === 'weak' ? ' · пока не подтверждён' : ''}</span></span><button class="linkbtn" data-act="learn-forget" data-key="${esc(x.key)}">Забыть</button></div>`).join('')}</div>`
    : '<p class="muted small">Пока ничего: анализатор учится на опасных файлах, которые тебе присылают, и на твоих отметках.</p>';
  const rep = (L.rep || []).length ? `<h4>Репутация</h4><div class="llist">${L.rep.map((x) => `<div class="lli">${repChip(x.value)}<span class="fmeta"><span class="fname">${esc(x.name || x.entity)}</span><span class="fsub">${x.kind === 'channel' ? 'канал' : 'человек'} · ${esc(listTime(x.t))}</span></span><button class="linkbtn" data-act="rep-set" data-entity="${esc(x.entity)}" data-kind="${esc(x.kind || '')}" data-name="${esc(x.name || '')}" data-v="0">Снять</button></div>`).join('')}</div>` : '';
  const reset = (L.learned || []).length || c.marks ? '<div class="lfoot"><button class="linkbtn danger" data-act="learn-reset">Сбросить обучение</button></div>' : '';
  return head + nokey + (errs.length ? `<p class="lerr">${esc(errs.join('; '))}</p>` : '') + tiles + '<h4>Выучено</h4>' + learned + rep + reset;
}
function animateCounts(root) {
  requestAnimationFrame(() => $$('[data-lc-to]', root).forEach((el) => {
    const from = +el.dataset.lcFrom, to = +el.dataset.lcTo;
    el.removeAttribute('data-lc-to');
    countUp(el, from, to, (v) => fmtNum(Math.round(v)), 1400);
  }));
}
function drawLearn() {
  const box = $('#learn-box');
  if (!box || !S.learn) return;
  box.innerHTML = learnHtml(S.learn);
  animateCounts(box);
}
function onLearn(ev) {
  if (ev.summary) S.learn = ev.summary;
  if (S.learn) S.learn.busy = !!ev.busy;
  if (ev.summary && S.state) S.state.learn = { ...(S.state.learn || {}), counts: ev.summary.counts, busy: !!ev.busy };
  drawLearn();
}
function onRep(ev) {
  if (!S.state) return;
  const rep = { ...(S.state.learn?.rep || {}) };
  if (ev.value) rep[ev.entity] = ev.value; else delete rep[ev.entity];
  S.state.learn = { ...(S.state.learn || {}), rep };
  syncRepButtons(ev.entity, ev.value || 0);
  if (S.view) renderChatHead();
}

// Окно «Проверка файлов»: перетащить, выбрать на компьютере, недавние загрузки, история
async function openFcTool() {
  S.fcOpen = 'tool';
  const m = modalHost('fcmodal', 'fcmodal');
  const draw = (dl, hist) => {
    if (S.fcOpen !== 'tool') return;
    const st = (x) => `<span class="fbadge ${esc(x.status)}">${shield(x.status)}${esc(x.kind ? (KIND_SHORT[x.kind] || x.title) : FC_LABEL[x.status] || x.status)}</span>`;
    m.innerHTML = `<div class="sm-back" data-act="fc-close"></div>
      <div class="sm-panel fc-panel" role="dialog" aria-label="Проверка файлов">
        <header class="sm-head"><b>Проверка файлов</b><span class="spacer"></span><button class="iconbtn" data-act="fc-close" aria-label="Закрыть">${ICON.close}</button></header>
        <div class="sm-body fc-body">
          <div class="fc-drop" id="fc-drop">${shield('none')}<b>Перетащи файл сюда</b><span class="muted">или</span>
            <button class="btn primary" data-act="fc-pick">Выбрать файл…</button>
            <span class="muted small">Выбранный кнопкой файл проверится вместе с тем, с какого сайта он скачан. Сам файл никуда не отправляется.</span></div>
          <section class="fc-sec learn" id="learn-box">${learnHtml(S.learn)}</section>
          ${S.state?.demo ? '' : `<section class="fc-sec"><h3>Недавние загрузки</h3>${dl === null ? '<p class="muted"><span class="spin"></span> смотрю папку «Загрузки»…</p>'
            : dl.items.length ? `<div class="fc-list">${dl.items.map((x) => `<button class="fc-li ${x.risky ? 'risky' : ''}" data-act="fc-path" data-path="${esc(x.path)}"><span class="fico sm"><b>${esc(fileExt(x.name).slice(0, 4))}</b></span><span class="fmeta"><span class="fname">${esc(x.name)}</span><span class="fsub">${fmtSize(x.size)}${x.host ? ' · с ' + esc(x.host) : ''} · ${esc(listTime(x.t))}</span></span></button>`).join('')}</div>` : '<p class="muted">В папке «Загрузки» пусто.</p>'}</section>`}
          <section class="fc-sec"><h3>Уже проверено</h3>${hist === null ? '<p class="muted"><span class="spin"></span></p>' : hist.items.length
            ? `<div class="fc-list">${hist.items.map((x) => `<button class="fc-li" data-act="fc-show" data-key="${esc(x.key)}"><span class="fmeta"><span class="fname">${esc(x.name || 'файл')}</span><span class="fsub">${x.chat ? esc(x.chat) + ' · ' : ''}${esc(listTime(x.t))}</span></span>${st(x)}</button>`).join('')}</div>`
            : '<p class="muted">Пока ничего. Присланные файлы проверяются сами — значок-щит у файла в переписке.</p>'}</section>
        </div>
      </div>`;
  };
  draw(null, null);
  animateCounts(m);
  api('/api/learn').then((L) => { S.learn = L; drawLearn(); }).catch(() => {});
  const [dl, hist] = await Promise.all([S.state?.demo ? { items: [] } : api('/api/filecheck/downloads').catch(() => ({ items: [] })), api('/api/filecheck/history').catch(() => ({ items: [] }))]);
  draw(dl, hist);
  animateCounts(m);
}

async function fcRun(promise, name) {
  S.fcOpen = 'local';
  fcModal(fcChecking(name));
  try {
    const r = await promise;
    if (r.cancelled) { openFcTool(); return; }
    showFcReport(r);
  } catch (e) {
    fcModal(`<div class="fc-checking"><div class="fc-big unknown">${shield('unknown')}</div><b>Проверить не вышло</b><p class="muted">${esc(e.message)}</p></div>`);
  }
}
function fcCheckFiles(files) {
  const f = files && files[0];
  if (!f) return;
  if (f.size > 200 * 1048576) { toast('Файл больше 200 МБ — выбери его кнопкой «Выбрать файл», так он проверится на месте', 'err'); return; }
  fcRun(f.arrayBuffer().then((buf) => api('/api/filecheck/upload', undefined, { raw: buf, filename: f.name })), f.name);
}

// ------------------------------------------------------------------ защита (2.3): ссылки, разводы, входы в аккаунт

const firstUpper = (s) => { const t = String(s ?? ''); return t ? t[0].toUpperCase() + t.slice(1) : ''; };
const sentence = (s) => { const t = firstUpper(String(s ?? '').trim()); return t && !/[.!?…]$/.test(t) ? t + '.' : t; };

// Адрес для ссылки — только http(s). Без схемы («example.com») — как в Telegram, через http://.
// tg:, mailto:, javascript: и всё прочее ссылкой не становится
function safeHref(url) {
  let s = String(url ?? '').trim();
  if (!s) return '';
  if (!/^https?:\/\//i.test(s)) {
    if (/^[a-z][a-z0-9+.-]*:/i.test(s) || s.startsWith('/')) return '';
    s = 'http://' + s;
  }
  try {
    const u = new URL(s);
    return (u.protocol === 'http:' || u.protocol === 'https:') && u.hostname ? u.href : '';
  } catch (e) { return ''; }
}
const hostOf = (href) => { try { return new URL(href).hostname; } catch (e) { return ''; } };
const WARN_ICON = '<i class="mlink-warn" aria-hidden="true">⚠</i>\u2060';  // «⚠» не отрывается от текста ссылки
const LINK_LEVELS = new Set(['danger', 'warn', 'info']);
const linkLevel = (v) => (v && LINK_LEVELS.has(v.level) ? v.level : '');
const risky = (lv) => lv === 'danger' || lv === 'warn';
const LEVEL_RANK = { danger: 3, warn: 2, info: 1 };
// Из двух вердиктов — строже (danger > warn > info > «»): перепроверка не снимает предупреждение, которое уже было
function stricter(a, b) {
  const ra = LEVEL_RANK[linkLevel(a)] || 0, rb = LEVEL_RANK[linkLevel(b)] || 0;
  return ra > rb ? a : (b || a);
}
// Подпись скрытой ссылки — это и есть её сайт: тогда серый адрес рядом не нужен
function captionIsHost(caption, host) {
  const bare = String(caption || '').trim().toLowerCase().replace(/^[a-z][a-z0-9+.-]*:\/\//, '').replace(/^www\./, '');
  const h = String(host || '').toLowerCase().replace(/^www\./, '');
  return !!h && (bare === h || bare.startsWith(h + '/'));
}

// Ссылку надо проверить ещё раз при щелчке (и настоящий href ей не давать): вердикта нет (сверх лимита, адрес не узнан)
// или браузер откроет не тот адрес, который проверял Yukogram («\» вместо «/», полноширинные буквы, «。»…)
function needsCheck(ln, href) {
  if (S.state?.settings?.protect_links === false) return false;
  if (ln.checkedHref === href) return false;
  const v = ln.verdict;
  if (!v || v.unchecked || (!v.level && !v.host)) return true;
  const raw = String(ln.url ?? '').trim();
  const asChecked = /^https?:\/\//i.test(raw) ? raw : 'http://' + raw;  // «голый» адрес Yukogram проверяет как http://
  return href.replace(/\/$/, '') !== asChecked.replace(/\/$/, '');
}

// Ссылка в тексте. Опасная — с ⚠; у неё, как и у непроверенной, нет настоящего адреса в href: открыть её можно
// только через щелчок — с проверкой и предупреждением
function mlinkHtml(ln, i, shown) {
  const href = safeHref(ln.url);
  if (!href) return esc(shown);
  const v = ln.verdict || {}, lv = linkLevel(v), bad = risky(lv), hold = bad || needsCheck(ln, href);
  const host = v.host || hostOf(href);
  const hidden = ln.via === 'text';
  const tip = v.why ? sentence(v.why) : hidden && host ? `Ведёт на ${host}` : '';
  const real = hidden && host && !captionIsHost(shown, host) ? `<span class="mlink-host${lv ? ' ' + lv : ''}" title="Куда ведёт ссылка на самом деле">${esc(host)}</span>` : '';
  return `<a class="mlink${lv ? ' ' + lv : ''}" href="${hold ? '#' : esc(href)}" data-li="${i}" target="_blank" rel="noopener noreferrer"${tip ? ` title="${esc(tip)}"` : ''}>${bad ? WARN_ICON : ''}${esc(shown)}</a>${real}`;
}

// Текст сообщения: ссылки из m.links по порядку находятся в тексте, каждый кусок между ними экранируется отдельно.
// Без ссылок — ровно esc(m.text), как раньше
function msgTextHtml(m) {
  const text = String(m.text ?? '');
  const list = Array.isArray(m.links) ? m.links : [];
  if (!text || !list.length) return esc(text);
  let out = '', pos = 0;
  list.forEach((ln, i) => {
    if (!ln || (ln.via !== 'url' && ln.via !== 'text')) return;
    const shown = String(ln.text ?? '');
    const at = shown ? text.indexOf(shown, pos) : -1;
    if (at < 0) return;
    out += esc(text.slice(pos, at)) + mlinkHtml(ln, i, shown);
    pos = at + shown.length;
  });
  return out + esc(text.slice(pos));
}

// Кнопки под сообщением (боты, каналы) — рядами, как в Telegram. Кнопка, которая шлёт команду боту, неактивна
function btnLink(m, r, c) {
  const b = ((Array.isArray(m.buttons) ? m.buttons : [])[r] || [])[c];
  if (!b || !b.url) return null;
  const list = Array.isArray(m.links) ? m.links : [];
  const hit = list.find((x) => x && x.via === 'button' && x.url === b.url && String(x.text ?? '') === String(b.text ?? ''))
    || list.find((x) => x && x.via === 'button' && x.url === b.url);
  return hit || { url: b.url, text: String(b.text ?? ''), via: 'button' };
}
function kbtnHtml(m, b, r, c) {
  const own = botBtnHtml(m, b, r, c); if (own) return own;
  const text = String(b?.text ?? '') || '…';
  const href = b?.url ? safeHref(b.url) : '';
  if (!href) {
    const why = b?.url ? 'Это не ссылка на сайт — Yukogram её не открывает' : 'Кнопка отправляет команду боту — из Yukogram её не нажать';
    return `<button class="kbtn cmd" type="button" disabled title="${why}">${esc(text)}</button>`;
  }
  const ln = btnLink(m, r, c), v = ln?.verdict || {}, lv = linkLevel(v), bad = risky(lv), hold = bad || !ln || needsCheck(ln, href);
  const tip = (v.why ? sentence(v.why) + ' ' : '') + `Ведёт на ${v.host || hostOf(href)}`;
  return `<a class="kbtn url${lv ? ' ' + lv : ''}" href="${hold ? '#' : esc(href)}" data-br="${r}" data-bc="${c}" target="_blank" rel="noopener noreferrer" title="${esc(tip)}">${bad ? WARN_ICON : ''}${esc(text)}</a>`;
}
function kbdHtml(m) {
  if (!Array.isArray(m.buttons) || !m.buttons.length || m.deleted) return '';
  const rows = m.buttons.map((row, r) => (Array.isArray(row) ? row.map((b, c) => kbtnHtml(m, b, r, c)).join('') : '')).filter(Boolean);
  return rows.length ? `<div class="kbd">${rows.map((x) => `<div class="kbd-row">${x}</div>`).join('')}</div>` : '';
}

// Открыть ссылку из окна: в Yukogram.exe — в обычном браузере (как все ссылки), во вкладке — в новой вкладке
function openExternal(href) {
  if (NATIVE() && typeof window.dvOpen === 'function') { window.dvOpen(href); return; }
  window.open(href, '_blank', 'noopener,noreferrer');
}

// Щелчок по ссылке или кнопке из переписки. Опасная — только через предупреждение. Ссылку без вердикта или такую,
// которую браузер прочтёт иначе, чем Yukogram, сначала проверяет Yukogram — ровно тот адрес, который откроется,
// на месте, сам сайт не открывается
async function openMsgLink(el) {
  const mid = el.closest('[data-mid]')?.dataset.mid;
  const m = S.view?.messages.find((x) => String(x.id) === String(mid));
  if (!m) return;
  const ln = el.dataset.li !== undefined ? (Array.isArray(m.links) ? m.links[+el.dataset.li] : null)
    : btnLink(m, +el.dataset.br, +el.dataset.bc);
  const href = ln ? safeHref(ln.url) : '';
  if (!href) return;
  let v = ln.verdict;
  if (needsCheck(ln, href)) {
    try {
      // строже из двух: если в сообщении ссылка была опасной, свежая проверка этого не отменяет
      v = stricter(ln.verdict, await api('/api/protect/link', { url: href, shown: String(ln.text ?? '') }));
      ln.verdict = v;
      ln.checkedHref = href;
      if (S.view?.messages.includes(m)) renderMsgs();  // пометка и адрес ссылки — по итоговому вердикту
    } catch (e) {
      v = stricter(ln.verdict, { level: 'warn', why: 'не получилось проверить ссылку', host: hostOf(href) });
    }
  }
  if (risky(linkLevel(v))) { linkWarn(href, v); return; }
  openExternal(href);
}

function linkWarn(href, v) {
  const why = sentence(v.why || 'ссылка выглядит опасной').replace(/[.!…]+$/, '');
  const host = v.host || hostOf(href);
  const title = `${why}. Всё равно открыть?`;
  ask({
    level: linkLevel(v) || 'warn', safe: true, title, ok: 'Всё равно открыть', cancel: 'Не открывать',
    titleCls: host && title.toLowerCase().includes(host.toLowerCase()) ? 'names-host' : '',  // стример: сайт в заголовке размыт
    body: `<div class="lw-where"><span class="muted">Ссылка ведёт на</span><b>${esc(host)}</b><code>${esc(href)}</code></div>
      <p class="muted">Yukogram её не открывал. Если откроешь — не вводи там номер телефона, код, пароль и данные карты.</p>`,
  }).then((yes) => { if (yes) openExternal(href); });
}

// Окно-вопрос поверх всего. safe — безопасный ответ («Не открывать») главный; danger — подтверждение красное
function ask({ title, body = '', ok = 'Да', cancel = 'Отмена', level = '', safe = false, danger = false, titleCls = '' }) {
  if (S.askDone) S.askDone(false);
  return new Promise((resolve) => {
    const m = modalHost('askmodal', 'askmodal');
    S.askDone = (yes) => { S.askDone = null; closeModal(m); resolve(!!yes); };
    const okCls = safe ? 'danger' : danger ? 'danger-solid' : 'primary';
    m.innerHTML = `<div class="sm-back" data-act="ask-no"></div>
      <div class="sm-panel ask-panel ${esc(level)}" role="alertdialog" aria-modal="true" aria-labelledby="ask-title">
        <div class="ask-body">${level ? `<div class="ask-ico">${shield(level === 'info' ? 'none' : level)}</div>` : ''}<b id="ask-title"${titleCls ? ` class="${esc(titleCls)}"` : ''}>${esc(title)}</b>${body}</div>
        <footer class="ask-foot"><button class="btn${safe ? ' primary' : ''}" data-act="ask-no">${esc(cancel)}</button><button class="btn ${okCls}" data-act="ask-yes">${esc(ok)}</button></footer>
      </div>`;
    setTimeout(() => m.querySelector(safe || danger ? '.ask-foot [data-act="ask-no"]' : '.ask-foot [data-act="ask-yes"]')?.focus(), 40);
  });
}

// Плашка развода над сообщением: предупреждение — заметное, тихая пометка — маленький значок, раскрывается по щелчку
const SCAM_OPEN = new Set();
function scamText(s) {
  const label = String(s.label || 'подозрительное сообщение');
  const why = String(s.why || '').trim();
  let t = why.toLowerCase().startsWith(label.toLowerCase()) ? label + why.slice(label.length) : label + (why ? '. ' + firstUpper(why) : '');
  if (s.kind === 'code' && !/никому/i.test(t)) t = t.replace(/[.\s]*$/, '.') + ' Никому его не говори.';
  return t;
}
function scamHtml(m) {
  const s = m.scam;
  if (!s || m.out || m.deleted || !m.id || (s.show !== 'warn' && s.show !== 'quiet')) return '';
  const id = esc(m.id), key = S.cur + ':' + m.id, group = S.view?.chat?.kind === 'group';
  const block = S.blocked.has(key) ? '<button class="btn small" disabled>Заблокирован</button>'
    : `<button class="btn small danger" data-act="scam-block" data-id="${id}">${group ? 'Заблокировать отправителя' : 'Заблокировать и пожаловаться'}</button>`;
  const acts = `<div class="scam-acts"><button class="btn small" data-act="scam-ok" data-id="${id}">Это не развод</button>${block}</div>`;
  if (s.show === 'warn') return `<div class="scam warn" data-scam="${id}" role="note"><p><b>⚠ Похоже на развод:</b> ${esc(scamText(s))}</p>${acts}</div>`;
  const open = SCAM_OPEN.has(key);
  return `<div class="scam quiet${open ? ' open' : ''}" data-scam="${id}"><button class="scam-chip" data-act="scam-more" data-id="${id}" aria-expanded="${open}" title="${esc(sentence(scamText(s)))}">${shield('warn')}<span>Осторожно: ${esc(s.label || 'подозрительное сообщение')}</span></button>${open ? `<p>${esc(sentence(scamText(s)))}</p>${acts}` : ''}</div>`;
}
// Пометка сообщения изменилась (Claude дочитал, «Это не развод», раскрыли значок) — перерисовать только плашку
function setScam(cid, mid, mark) {
  if (S.cur !== String(cid) || !S.view) return;
  const m = S.view.messages.find((x) => String(x.id) === String(mid));
  if (!m) return;
  if (mark !== undefined) { if (mark) m.scam = mark; else delete m.scam; }
  const box = $('#msgs');
  if (!box) return;
  const old = box.querySelector(`[data-scam="${CSS.escape(String(mid))}"]`);
  const html = scamHtml(m);
  if (old) { if (html) old.outerHTML = html; else old.remove(); return; }
  if (!html) return;
  const b = box.querySelector(`.b[data-mid="${CSS.escape(String(mid))}"]`);
  if (!b) return;
  b.insertAdjacentHTML('beforebegin', html);
  b.previousElementSibling?.classList.add('fresh');
}
// «Это не развод»: «тревожить реже» обещаем, только когда сервер сказал, что вид развода и правда ослаб (tuned —
// две и больше ложных тревог, не «просят код»); иначе — просто «Запомнил», как у файлов в 2.2.0
function scamOkText(r) {
  return r && r.tuned ? 'Запомнил: это не развод. На похожее Yukogram будет тревожить реже' : 'Запомнил: это не развод';
}

// Обзор «Защиты» (устройства, тревоги, счётчики). Каждый раз — запрос к Telegram, поэтому только по делу:
// при запуске, при срочном уведомлении, после кнопок и когда открыто окно «Защита»
let protFetch = null;
function loadProtect() {
  if (!S.state || S.state.tg?.state !== 'ready') return Promise.resolve(null);
  if (protFetch) return protFetch;
  protFetch = api('/api/protect')
    .then((P) => { S.protect = P; S.protErr = ''; return P; })
    .catch((e) => { S.protErr = e.message; return null; })
    .finally(() => { protFetch = null; renderLoginBar(); if (S.drawer) renderDrawer(); if (S.protOpen) drawProtect(); });
  return protFetch;
}

// Входы, о которых Yukogram тревожил, а ты ещё не ответил: устройство на месте, не «Это я». Срочные — первыми.
// Тревоги о входах приходят и отдельным списком (P.login): волна тревог о ссылках не вытесняет их из общего хвоста
const LOGIN_RANK = new Map([['device', 1], ['pending', 2], ['intruder', 3]]);
function loginAlerts(P, all = false) {
  if (!P || P.account === false || !Array.isArray(P.devices) || !P.devices.length) return [];
  const open = new Set(P.devices.filter((d) => !d.current && !d.trusted).map((d) => String(d.hash)));
  const best = new Map();
  for (const a of [...(Array.isArray(P.login) ? P.login : []), ...(Array.isArray(P.alerts) ? P.alerts : [])]) {
    const h = String(a?.hash ?? ''), rank = LOGIN_RANK.get(a?.kind);
    if (!rank || !open.has(h)) continue;
    const prev = best.get(h);
    if (!prev || rank > LOGIN_RANK.get(prev.kind)) best.set(h, a);
  }
  return [...best.values()].filter((a) => all || !S.loginHidden.has(a.hash + ':' + a.kind))
    .sort((x, y) => LOGIN_RANK.get(y.kind) - LOGIN_RANK.get(x.kind) || (y.t || 0) - (x.t || 0));
}
const devName = (d) => [d.device, d.app].filter(Boolean).join(' · ') || 'Устройство';
const devPlace = (d) => [d.country, d.region].filter(Boolean).join(', ');
// После выкидывания этого устройства в аккаунте не останется других, кроме Yukogram: код входа придёт только сюда
function aloneAfterKick(devices, h) {
  const list = Array.isArray(devices) ? devices : [];
  return list.some((d) => String(d.hash) === String(h)) && !list.some((d) => !d.current && String(d.hash) !== String(h));
}
// Об устройстве была срочная тревога (на нём ввели код и ждут облачный пароль, чужой вход) — «Это я» только с подтверждением
function urgentDevice(P, h) {
  if (!P) return false;
  return (P.devices || []).some((d) => String(d.hash) === String(h) && d.pending)
    || loginAlerts(P, true).some((a) => String(a.hash) === String(h) && a.kind !== 'device');
}

// Плашка нового входа — полосой во всю ширину над окном (окно сдвигается вниз, ничего не закрывает)
let loginBarSize = null;
function loginBarSpace() {
  const el = $('#loginbar');
  document.body.classList.toggle('has-loginbar', !!el);
  if (el) document.documentElement.style.setProperty('--lb-h', el.offsetHeight + 'px');
  else document.documentElement.style.removeProperty('--lb-h');
}
function renderLoginBar() {
  const list = S.state && !S.loginShown ? loginAlerts(S.protect) : [];
  let el = $('#loginbar');
  if (!list.length) {
    if (el) { loginBarSize?.disconnect(); loginBarSize = null; el.remove(); loginBarSpace(); }
    return;
  }
  const a = list[0], urgent = a.kind !== 'device', h = esc(a.hash);
  const fresh = !el;
  if (!el) {
    el = document.createElement('div');
    el.id = 'loginbar';
    document.body.appendChild(el);
    if (window.ResizeObserver) { loginBarSize = new ResizeObserver(loginBarSpace); loginBarSize.observe(el); }
  }
  el.className = 'loginbar' + (urgent ? ' urgent' : '') + (fresh ? ' fresh' : '');
  el.setAttribute('role', 'alert');
  const title = a.kind === 'pending' ? 'Срочно: чужой вход в аккаунт' : a.kind === 'intruder' ? 'Срочно: чужое устройство в аккаунте' : '';
  const me = `<button class="${urgent ? 'linkbtn' : 'btn small'}" data-act="dev-trust" data-hash="${h}" data-yes="1">Это я</button>`;
  const kick = `<button class="btn small ${urgent ? 'danger-solid' : 'danger'}" data-act="dev-kick" data-hash="${h}">${urgent ? 'Выкинуть' : 'Нет — выкинуть'}</button>`;
  el.innerHTML = `<div class="lb-in"><span class="lb-ico">${shield(urgent ? 'danger' : 'warn')}</span>
    <div class="lb-text">${title ? `<b>${esc(title)}</b>` : ''}<span>${esc(a.text || '')}</span></div>
    <div class="lb-acts">${urgent ? kick + me : me + kick}${list.length > 1 ? `<button class="linkbtn" data-act="protect">ещё ${list.length - 1}</button>` : ''}</div>
    <button class="iconbtn lb-x" data-act="login-hide" data-key="${esc(a.hash + ':' + a.kind)}" title="Скрыть до перезапуска — тревога останется в «Защите»" aria-label="Скрыть">${ICON.close}</button></div>`;
  loginBarSpace();
  if (fresh) setTimeout(() => el.classList.remove('fresh'), 900);
}

// Окно «Защита»: устройства, облачный пароль, код входа, журнал тревог
async function openProtect() {
  if (S.drawer) { S.drawer = false; renderDrawer(); }
  S.protOpen = true;
  drawProtect();
  await loadProtect();
}
function closeProtect() {
  S.protOpen = false;
  wipeLoginCode();
  closeModal($('#protmodal'));
}

const PA_KIND = new Map([['device', ['Новый вход', 'warn']], ['pending', ['Чужой вход', 'danger']], ['intruder', ['Чужое устройство', 'danger']],
  ['code', ['Код входа', 'warn']], ['scam', ['Развод', 'danger']], ['link', ['Опасная ссылка', 'warn']]]);
const shortWhen = (t) => {
  if (!t) return '';
  const d = new Date(t * 1000);
  return d.toDateString() === new Date().toDateString() ? hhmm(t) : `${d.toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit' })} ${hhmm(t)}`;
};
// Лимиты ИИ на исходе — тогда «Защита» работает только правилами (как limits_low у Yukogram)
function limitsLowNow() {
  const L = S.state?.limits;
  if (!L || L.kind === 'local') return false;
  const M = limitsMain(L);
  return (!!L.status && L.status !== 'allowed') || (!!M && !M.local && M.left <= 0.1);
}

function deviceHtml(d) {
  const tags = [];
  if (d.current) tags.push('<span class="dv-tag me">это Yukogram на этом компьютере</span>');
  if (d.pending) tags.push('<span class="dv-tag danger">ввёл код и ждёт облачный пароль</span>');
  else if (d.unconfirmed && !d.current) tags.push('<span class="dv-tag warn">новый вход</span>');
  if (!d.current) tags.push(d.official ? '<span class="dv-tag">официальное приложение</span>' : '<span class="dv-tag warn">неофициальное приложение</span>');
  if (d.trusted && !d.current) tags.push('<span class="dv-tag ok">ты отметил: это я</span>');
  const h = esc(d.hash);
  const acts = d.current ? '' : `<div class="dv-acts">${d.trusted
    ? `<button class="linkbtn" data-act="dev-trust" data-hash="${h}" data-yes="0">Снять «Это я»</button>`
    : `<button class="btn small" data-act="dev-trust" data-hash="${h}" data-yes="1">Это я</button>`}<button class="btn small danger" data-act="dev-kick" data-hash="${h}">Выкинуть</button></div>`;
  const when = d.current ? 'сейчас' : d.active ? agoText(d.active) : '';
  const meta = [devPlace(d), when ? 'активно ' + when : ''].filter(Boolean).join(' · ');
  const phone = /iphone|ipad|android|pixel|galaxy|samsung|xiaomi|redmi|huawei|honor|phone|\bios\b/i.test(`${d.device} ${d.app}`);
  return `<div class="dv${d.pending ? ' danger' : d.current ? ' me' : d.trusted ? ' ok' : ''}"><span class="dv-ico">${phone ? ICON.phone : ICON.laptop}</span>
    <div class="dv-main"><b>${esc(devName(d))}</b>${meta ? `<span class="muted">${esc(meta)}</span>` : ''}<div class="dv-tags">${tags.join('')}</div></div>${acts}</div>`;
}

function protectBodyHtml() {
  const P = S.protect, s = S.state?.settings || {};
  if (S.state?.tg?.state !== 'ready') {
    return `<div class="fc-checking"><div class="fc-big unknown">${shield('unknown')}</div><b>Telegram не подключён</b><p class="muted">Подключи его в настройках — тогда здесь будут устройства аккаунта, код входа и тревоги.</p></div>`;
  }
  if (!P) {
    return S.protErr ? `<div class="fc-checking"><div class="fc-big unknown">${shield('unknown')}</div><b>Не получилось открыть «Защиту»</b><p class="muted">${esc(S.protErr)}</p></div>`
      : `<div class="fc-checking"><div class="fc-big checking">${shield('checking')}<i></i><i></i><span class="beam"></span></div><b>Смотрю устройства…</b><p class="muted">Спрашиваю у Telegram, где открыт твой аккаунт.</p></div>`;
  }
  const devices = Array.isArray(P.devices) ? P.devices : [];
  const alerts = Array.isArray(P.alerts) ? P.alerts : [];
  const open = loginAlerts(P, true), urgent = open.some((a) => a.kind !== 'device');
  const noPass = !P.password && !P.password_error && !P.devices_error;
  const st = P.devices_error ? 'unknown' : urgent ? 'danger' : open.length || noPass ? 'warn' : 'ok';
  const title = P.devices_error ? 'Устройства не видно' : urgent ? 'Срочно: чужой вход' : open.length ? 'Новый вход — это ты?' : noPass ? 'Включи облачный пароль' : 'Всё спокойно';
  const sub = P.account === false ? 'Слежка за входами выключена в настройках' : urgent ? 'Выкинь чужое устройство и никому не говори код'
    : open.length ? 'Ответь «Это я» или выкинь устройство' : noPass ? 'Одного кода из СМС не должно хватать для входа' : 'Чужих входов нет, тревог от входов нет';
  const week = alerts.filter((a) => (a.t || 0) > Date.now() / 1000 - 7 * 86400).length;
  const prev = S.protPrev || {};
  const counts = { dev: devices.length, week, ai: Number(P.ai_today) || 0 };
  S.protPrev = counts;
  const tile = (k, label, cls = '') => `<div class="ltile ${cls}"><b data-lc-from="${prev[k] ?? 0}" data-lc-to="${counts[k]}">${fmtNum(prev[k] ?? 0)}</b><span>${label}</span></div>`;
  const pass = P.password_error ? `<div class="pp muted">${ICON.lock}<span>Облачный пароль: не удалось проверить</span></div>`
    : !P.password && !P.devices_error ? `<div class="pp warn">${ICON.lock}<div><b>Облачный пароль выключен</b>
        <p>С ним одного кода из СМС мало, чтобы войти в твой аккаунт. Включи его в Telegram:</p>
        <p class="pp-path">Telegram → Настройки → Конфиденциальность → Облачный пароль</p>
        <p class="muted small">Yukogram сам пароль не ставит и не видит.</p></div></div>`
      : P.password ? `<div class="pp ok">${ICON.lock}<span>Облачный пароль включён</span></div>` : '';
  const others = devices.filter((d) => !d.current && !d.trusted);
  const devs = P.devices_error ? `<p class="lerr">${esc(P.devices_error)}</p>`
    : `<div class="dv-list">${devices.map(deviceHtml).join('')}</div>${others.length ? `<div class="dv-foot"><button class="btn danger" data-act="dev-kick-others">Выкинуть все чужие</button><span class="muted small">Останутся Yukogram и устройства «Это я»</span></div>` : ''}`;
  const journal = alerts.length ? `<div class="pa-list">${alerts.map((a) => {
    const [label, lv] = PA_KIND.get(a.kind) || ['Защита', ''];
    const chat = a.cid && (a.kind === 'scam' || a.kind === 'link') ? `<button class="linkbtn" data-act="prot-chat" data-cid="${esc(a.cid)}">${esc(a.chat || 'открыть чат')}</button>` : '';
    return `<div class="pa ${lv}"><time>${esc(shortWhen(a.t))}</time><span class="pa-kind">${esc(label)}</span><span class="pa-text">${esc(a.text || '')}${chat ? ' ' + chat : ''}</span></div>`;
  }).join('')}</div>` : '<p class="muted">Пока тихо. Здесь будут входы в аккаунт, опасные ссылки и разводы.</p>';
  return `<div class="fc-hero ${st}"><div class="fc-big">${shield(st)}<i></i><i></i></div>
      <div class="fc-head"><b>${esc(title)}</b><span>${esc(sub)}</span></div></div>
    <div class="ltiles">${tile('dev', plural(counts.dev, 'устройство', 'устройства', 'устройств'), 'base')}${tile('week', 'тревог за неделю', week ? 'warnt' : '')}${tile('ai', `проверок Claude сегодня из ${fmtNum(P.ai_cap || s.protect_ai_daily || 0)}`)}</div>
    ${pass}
    <section class="fc-sec"><h3>Устройства</h3>${devs}</section>
    <section class="fc-sec pc" id="prot-code">${codeBoxHtml()}</section>
    <section class="fc-sec"><h3>Журнал</h3>${journal}</section>`;
}

function claudeLine() {
  const P = S.protect || {}, s = S.state?.settings || {};
  if (!s.protect_scam) return 'Антимошенник выключен в настройках';
  if (!s.protect_scam_ai) return 'Claude выключен — разводы ищут только правила';
  const line = `Claude проверил сегодня ${fmtNum(P.ai_today || 0)} из ${fmtNum(P.ai_cap || s.protect_ai_daily || 0)}`;
  return limitsLowNow() ? line + ' · лимиты ИИ на исходе — сейчас работают только правила' : line;
}

function drawProtect() {
  if (!S.protOpen) return;
  const m = modalHost('protmodal', 'protmodal');
  const body = m.querySelector('#prot-body');
  const top = body ? body.scrollTop : 0;
  const again = !!body && !body.querySelector('.fc-checking');  // перерисовка того же обзора — без анимации появления
  m.innerHTML = `<div class="sm-back" data-act="prot-close"></div>
    <div class="sm-panel fc-panel prot-panel${again ? ' still' : ''}" role="dialog" aria-label="Защита">
      <header class="sm-head"><b>Защита</b><span class="spacer"></span><button class="iconbtn" data-act="prot-close" aria-label="Закрыть">${ICON.close}</button></header>
      <div class="sm-body fc-body" id="prot-body">${protectBodyHtml()}</div>
      <footer class="lim-foot"><span class="muted">${esc(claudeLine())}</span><span class="spacer"></span><button class="btn" data-act="prot-settings">Настройки защиты</button></footer>
    </div>`;
  const nb = m.querySelector('#prot-body');
  if (nb && top) nb.scrollTop = top;
  animateCounts(m);
}

// «Показать код входа»: код берётся у Telegram в момент нажатия, виден минуту и стирается (из окна и из памяти)
let loginCode = null, loginCodeTimer = 0, loginCodeBusy = false;
const CODE_WARN = 'Вводи его только сам и только на своём устройстве. Никому не говори';
function codeBoxHtml() {
  const c = loginCode;
  if (!c) {
    return `<h3>Код входа</h3><p class="pc-warn">${ICON.lock}<span>${CODE_WARN}.</span></p>
      <div><button class="btn" data-act="prot-code" ${loginCodeBusy ? 'disabled' : ''}>${loginCodeBusy ? '<span class="spin"></span> Беру код у Telegram…' : 'Показать код входа'}</button></div>
      <p class="muted small">Последний код из чата «Telegram» — если войти на новом телефоне больше негде. Он нигде не сохраняется и через минуту спрячется.</p>`;
  }
  const left = Math.max(0, Math.ceil(c.until - Date.now() / 1000));
  return `<h3>Код входа</h3><p class="pc-warn danger">${ICON.lock}<span>${CODE_WARN}.</span></p>
    <div class="pc-code" aria-live="off">${[...c.code].map((ch, i) => `<span style="--i:${i}">${esc(ch)}</span>`).join('')}</div>
    <div class="pc-timer"><i style="--w:${(left / 60).toFixed(3)}"></i></div>
    <p class="muted small">Спрячу через <b class="pc-left">${left}</b> с · <button class="linkbtn" data-act="prot-code-hide">спрятать сейчас</button></p>`;
}
function drawCodeBox() { const el = $('#prot-code'); if (el) el.innerHTML = codeBoxHtml(); }
function showLoginCode(code, until) {
  wipeLoginCode();
  const now = Date.now() / 1000;
  loginCode = { code: String(code), until: until > now && until < now + 61 ? until : now + 60 };
  drawCodeBox();
  loginCodeTimer = setInterval(() => {
    if (!loginCode || Date.now() / 1000 >= loginCode.until) { wipeLoginCode(); return; }
    const left = Math.max(0, Math.ceil(loginCode.until - Date.now() / 1000));
    const n = $('#prot-code .pc-left'), bar = $('#prot-code .pc-timer i');
    if (n) n.textContent = String(left);
    if (bar) bar.style.setProperty('--w', (left / 60).toFixed(3));
  }, 250);
}
function wipeLoginCode() {
  clearInterval(loginCodeTimer);
  loginCodeTimer = 0;
  if (loginCode) loginCode.code = '';
  loginCode = null;
  drawCodeBox();
}

// Папки: как в Telegram, слева
const FOLDERS = [['all', 'Все чаты', 'chat'], ['private', 'Личные', 'user'], ['group', 'Группы', 'group'],
  ['channel', 'Каналы', 'megaphone'], ['on', 'Yukogram', 'spark'], ['needs', 'Нужен ты', 'bell']];
function inFolder(c, f) {
  if (f === 'archive') return !!c.archived;
  if (f.startsWith('tg:')) { const r = tgRule(f); return r ? inTgFolder(c, r) : false; }
  if (f === 'on') return c.mode !== 'off';
  if (f === 'needs') return c.flag === 'needs' || c.flag === 'suggest';
  if (c.archived) return false;
  if (f === 'private') return c.kind === 'private' && !c.bot;
  if (f === 'group') return c.kind === 'group';
  if (f === 'channel') return c.kind === 'channel';
  return true;
}
function folderCount(f) {
  if (f === 'needs') return S.chats.filter((c) => c.id !== S.cur && inFolder(c, f)).length;
  return S.chats.filter((c) => (c.unread || c.unread_mark) && !isMuted(c) && c.id !== S.cur && inFolder(c, f)).length;
}

// ------------------------------------------------------------------ список чатов: закреплённые, без звука, архив, папки Telegram

const chatOf = (cid) => S.chats.find((x) => x.id === cid) || null;
const isMuted = (c) => !!c && (c.muted_until || 0) * 1000 > Date.now();
const tgRule = (fid) => {
  const n = String(fid).startsWith('tg:') ? String(fid).slice(3) : null;
  return n === null ? null : (S.tgFolders.find((f) => String(f.id) === n) || null);
};
function inTgFolder(c, r) {
  if (r.exclude.includes(c.id)) return false;
  if (r.pinned.includes(c.id) || r.include.includes(c.id)) return true;
  const type = c.bot ? 'bots' : c.kind === 'private' ? (c.contact ? 'contacts' : 'non_contacts') : c.kind === 'group' ? 'groups' : 'broadcasts';
  if (!r[type]) return false;
  if (r.exclude_muted && isMuted(c)) return false;
  if (r.exclude_read && !(c.unread || c.unread_mark || c.id === S.cur)) return false; // открытый не уходит, пока открыт
  if (r.exclude_archived && c.archived) return false;
  return true;
}
function folderTabs() {
  const tabs = FOLDERS.map(([id, name, ic]) => ({ id, name, icon: ICON[ic] }));
  for (const f of S.tgFolders) {
    tabs.push({ id: 'tg:' + f.id, name: f.title, icon: f.emoticon ? `<span class="femo">${esc(f.emoticon)}</span>` : ICON.folder });
  }
  if (S.chats.some((c) => c.archived)) tabs.push({ id: 'archive', name: 'Архив', icon: ICON.archive });
  return tabs;
}
function fixFilter() {
  if (!folderTabs().some((t) => t.id === S.filter)) S.filter = 'all';
}
function pinnedHere(c, f) {
  const r = tgRule(f);
  return r ? r.pinned.includes(c.id) : !!c.pinned && !String(f).startsWith('tg:');
}
function sortForTab(items, f) {
  const r = tgRule(f);
  if (r) {
    const first = r.pinned.map((id) => items.find((c) => c.id === id)).filter(Boolean);
    return [...first, ...items.filter((c) => !r.pinned.includes(c.id))];
  }
  return [...items.filter((c) => c.pinned), ...items.filter((c) => !c.pinned)];
}
function renderFtabs() {
  const el = $('#chat-filter');
  if (el) el.innerHTML = folderTabs().map((t) => `<button data-act="folder" data-v="${esc(t.id)}" class="${S.filter === t.id ? 'on' : ''}">${esc(t.name)}</button>`).join('');
}
function onChatFlags(ev) {
  const c = chatOf(ev.chat_id);
  if (c) {
    const newlyPinned = ev.flags?.pinned === true && !c.pinned;
    Object.assign(c, ev.flags || {});
    if (newlyPinned) S.chats = [c, ...S.chats.filter((x) => x !== c)]; // закрепили на телефоне — наверх, как здесь
  }
  if (S.cur === ev.chat_id) chatFlagsHead = true;
  if (chatFlagsFrame) return; // пачка событий (папка с 30 чатами) — одна перерисовка на кадр
  chatFlagsFrame = requestAnimationFrame(() => {
    chatFlagsFrame = 0;
    fixFilter();
    renderFtabs();
    renderChatList();
    renderNav();
    if (chatFlagsHead && S.view) renderChatHead();
    chatFlagsHead = false;
  });
}
let chatFlagsFrame = 0;
let chatFlagsHead = false;

function renderNav() {
  if (!S.state) return;
  const n = attention();
  const onChats = S.page === 'chats' && !S.loginShown;
  $('#nav').innerHTML = `<button class="rail-btn menu" data-act="drawer" title="Меню" aria-label="Меню">${ICON.menu}</button>`
    + folderTabs().map(({ id, name, icon }) => {
      const k = folderCount(id);
      return `<a href="#chats" class="rail-btn ${onChats && S.filter === id ? 'on' : ''}" data-act="folder" data-v="${esc(id)}">${icon}<span>${esc(name)}</span>${k ? `<b class="nbadge ${id === 'needs' ? 'warn' : ''}">${k > 99 ? '99+' : k}</b>` : ''}</a>`;
    }).join('')
    + contactsRail()
    + '<span class="spacer"></span>'
    + limitsRail()
    + `<a href="#digest" class="rail-btn ${S.page === 'digest' ? 'on' : ''}">${ICON.digest}<span>Сводка</span>${dueCount() ? `<b class="nbadge warn">${dueCount()}</b>` : ''}</a>`
    + `<a href="#deleted" class="rail-btn ${S.page === 'deleted' ? 'on' : ''}">${ICON.trash}<span>Удалённые</span></a>`
    + `<a href="#settings" class="rail-btn ${S.page === 'settings' ? 'on' : ''}">${ICON.gear}<span>Настройки</span></a>`;
  animateLimits($('#nav'));
  railIndicator();
  document.title = n ? `(${n}) Yukogram` : 'Yukogram';
}


function renderMain() {
  S.editing = null;
  if (needsLogin()) { closeModal($('#setmodal')); renderNav(); renderLogin(); return; }
  S.loginShown = false;
  $('#app')?.classList.remove('login-mode');
  if (S.drawer) { S.drawer = false; renderDrawer(); }
  if (S.page === 'settings') {  // окно поверх: под ним остаётся то, что было (или чаты)
    if (!S.behind || !$('#main').firstElementChild) {
      S.page = 'chats';
      renderChatsPage();
      S.page = 'settings';
      S.behind = 'chats';
      S.behindHash = '#chats';
    }
    renderNav();
    renderSettings();
    return;
  }
  closeModal($('#setmodal'));
  S.behind = S.page;
  S.behindHash = location.hash || '#chats';
  renderNav();
  switch (S.page) {
    case 'contacts': return renderContactsPage();
    case 'sandbox': return renderSandbox();
    case 'style': return renderStylePage();
    case 'modes': return renderModes();
    case 'journal': return renderJournal();
    case 'deleted': return renderDeleted();
    case 'digest': return renderDigest();
    case 'stats': return renderStats();
    case 'settings': return renderSettings();
    case 'help': return renderHelp();
    default: return renderChatsPage();
  }
}

// ------------------------------------------------------------------ чаты

function renderChatsPage() {
  $('#main').innerHTML = `<div class="chats ${S.cur ? 'has-cur' : ''}" id="chats-root">
    <aside class="clist" aria-label="Чаты">
      <div class="clist-head">
        <button class="iconbtn menu-btn" data-act="drawer" aria-label="Меню" title="Меню">${ICON.menu}</button>
        <label class="search">${ICON.search}<input id="chat-q" type="search" placeholder="Поиск" value="${esc(S.q)}" autocomplete="off"></label>
        <button class="iconbtn" data-act="new-menu" title="Новая группа или канал" aria-label="Создать группу или канал">${ICON.plus}</button>
      </div>
      <div class="ftabs" id="chat-filter">${folderTabs().map((t) => `<button data-act="folder" data-v="${esc(t.id)}" class="${S.filter === t.id ? 'on' : ''}">${esc(t.name)}</button>`).join('')}</div>
      <div id="clist-status" class="clist-status"></div>
      <div class="clist-items" id="clist"></div>
    </aside>
    <section class="chat" id="chat"></section>
  </div>`;
  renderChatList();
  renderTop();
  if (S.cur && S.view) renderChat(); else if (S.cur) openChat(S.cur); else renderChat();
  if (S.person?.redo && S.person.key === S.cur && !S.view?.chat?.bot) loadPerson(S.cur, S.person.later ?? false); // стиль дозагрузился, пока была другая страница
  if (!S.chatsLoaded) loadChats();
}

// Telegram подключается или ждёт сети: список и недавние переписки сервер отдаёт из снимка прошлого запуска
function tgWaiting() { return ['connecting', 'error'].includes(S.state?.tg?.state); }

async function loadChats() {
  if (S.state?.tg?.state !== 'ready' && !tgWaiting()) { S.chats = []; S.chatsStale = false; renderChatList(); return; }
  const seq = S.chatsSeq = (S.chatsSeq || 0) + 1;
  try {
    const r = await api('/api/chats');
    if (seq !== S.chatsSeq) return; // пока шёл ответ, ушёл запрос свежее (Telegram подключился)
    S.chats = r.chats;
    S.tgFolders = r.folders || [];
    S.chatsStale = !!r.stale;
    S.chatsLoaded = true;
    fixFilter();
    renderFtabs();
    if (r.stale && S.state?.tg?.state === 'ready') scheduleReloadChats(); // Telegram успел подключиться
  } catch (e) { if (seq !== S.chatsSeq) return; toast(e.message, 'err'); }
  renderChatList();
  renderNav();
}
let reloadChatsTimer = 0;
let archReloadAt = 0;
function scheduleReloadChats() { clearTimeout(reloadChatsTimer); reloadChatsTimer = setTimeout(loadChats, 1500); }

function renderChatList() {
  const el = $('#clist');
  if (!el) return;
  const tg = S.state?.tg?.state;
  if (tg !== 'ready' && !(S.chatsStale && S.chats.length && tgWaiting())) {
    el.innerHTML = `<div class="empty-list">${tg === 'connecting' ? '<span class="spin"></span> Подключаюсь к Telegram…' : 'Здесь будут твои чаты, когда подключишь Telegram.'}</div>`;
    return;
  }
  if (!S.chatsLoaded && !S.chats.length) {
    el.innerHTML = Array.from({ length: 9 }, () => '<div class="citem skel"><span class="ava sk"></span><div class="cbody"><span class="sk w60"></span><span class="sk w90"></span></div></div>').join('');
    return;
  }
  const q = S.q.trim().toLowerCase();
  const items = sortForTab(S.chats.filter((c) => (!q || c.name.toLowerCase().includes(q)) && inFolder(c, S.filter)), S.filter);
  if (q.length >= 3) searchMessages(q);
  else S.msgHits = null;
  if (q.length >= 2) searchGlobal(q);
  else S.globHits = null;
  if (!items.length && !(q.length >= 3)) {
    const empty = { on: 'Yukogram пока не включён ни в одном чате. Открой чат и выбери «Подсказки» или «Авто».',
      needs: 'Сейчас Yukogram никого к тебе не зовёт.', archive: 'В архиве пусто.' };
    if (S.filter.startsWith('tg:')) empty[S.filter] = 'В этой папке сейчас пусто.';
    el.innerHTML = `<div class="empty-list">${!q && empty[S.filter] ? empty[S.filter] : 'Ничего не нашлось.'}</div>`;
    return;
  }
  const html = items.map((c) => {
    const flag = c.flag ? `<i class="flag ${c.flag}" title="${FLAG_TITLE[c.flag]}"></i>` : '';
    const muted = isMuted(c);
    const unread = S.cur === c.id ? ''
      : c.unread ? `<b class="unread${muted ? ' muted' : ''}">${c.unread > 99 ? '99+' : c.unread}</b>`
      : c.unread_mark ? '<b class="unread mark" title="Помечен непрочитанным"></b>'
      : pinnedHere(c, S.filter) ? `<span class="cpin" title="Закреплён">${ICON.pin}</span>` : '';
    const last = isTyping(c.id) ? '<span class="typing">печатает…</span>'
      : `${c.last_out ? '<span class="you">Ты: </span>' : ''}${esc(c.last || '')}`;
    return `<div class="citem ${S.cur === c.id ? 'on' : ''}" data-act="open-chat" data-id="${esc(c.id)}" role="button" tabindex="0">
      ${avatar(c.name, c.id, c.mode)}
      <div class="cbody"><div class="cline"><span class="cname">${c.bot ? '<span class="gicon bot" title="Бот">🤖</span>' : ''}${c.kind === 'channel' ? `<span class="gicon">${ICON.megaphone}</span>` : c.kind === 'group' ? `<span class="gicon">${ICON.group}</span>` : ''}<span class="cn">${esc(c.name)}</span>${c.star ? '<span class="cstar" title="Важный чат">★</span>' : ''}${muted ? '<span class="cmute" title="Без звука">🔕</span>' : ''}</span><span class="ctime">${listTime(c.t)}</span></div>
      <div class="cline"><span class="clast">${last}</span><span class="cflags">${flag}${unread}</span></div></div>
    </div>`;
  }).join('') + (q.length >= 2 ? `<div class="hits" id="glob-hits">${globHtml()}</div>` : '')
    + (q.length >= 3 ? `<div class="hits" id="msg-hits">${hitsHtml()}</div>` : '');
  const first = !S.listShown && items.length > 0 && !el.querySelector('.citem[data-id]');
  flipRender(first ? null : el, '.citem[data-id]', () => { el.innerHTML = html; });
  if (first && motion() !== 'off') {
    S.listShown = true;
    el.classList.add('first');
    setTimeout(() => el.classList.remove('first'), 900);
  }
  popBadges(el);
}

// Глобальный поиск: открытые каналы и группы, люди — как в Telegram
let globTimer = 0, globQ = '';
function searchGlobal(q) {
  if (q === globQ) return;
  globQ = q;
  S.globHits = null;
  clearTimeout(globTimer);
  globTimer = setTimeout(async () => {
    try { S.globHits = (await api(`/api/tg/search?q=${enc(q)}`)).items; } catch (e) { S.globHits = []; }
    if (globQ !== q) return;
    const el = $('#glob-hits');
    if (el) el.innerHTML = globHtml();
  }, 350);
}
const KIND_RU = { private: 'человек', group: 'группа', channel: 'канал' };
function globHtml() {
  if (S.globHits === null) return '<div class="hits-title">Глобальный поиск <span class="spin"></span></div>';
  const items = S.globHits.filter((x) => !S.chats.some((c) => c.id === x.id));
  if (!items.length) return '';
  return '<div class="hits-title">Глобальный поиск</div>' + items.map((x) => `<div class="citem hit" data-act="glob-open" data-id="${esc(x.id)}" data-kind="${esc(x.kind)}" role="button" tabindex="0">
      ${avatar(x.name, x.id)}
      <div class="cbody"><div class="cline"><span class="cname">${x.bot ? '<span class="gicon bot" title="Бот">🤖</span>' : ''}${x.kind === 'channel' ? `<span class="gicon">${ICON.megaphone}</span>` : x.kind === 'group' ? `<span class="gicon">${ICON.group}</span>` : ''}${esc(x.name)}${x.verified ? ' <span class="vbadge">✓</span>' : ''}</span></div>
      <div class="cline"><span class="clast">${x.username ? '@' + esc(x.username) + ' · ' : ''}${esc(x.bot ? 'бот' : KIND_RU[x.kind] || '')}${x.members ? ` · ${fmtNum(x.members)} ${plural(x.members, 'участник', 'участника', 'участников')}` : ''}</span></div></div>
    </div>`).join('');
}

// Поиск по всем сообщениям, которые сохранил Yukogram (и удалённым тоже)
let hitsTimer = 0, hitsQ = '';
function searchMessages(q) {
  if (q === hitsQ) return;
  hitsQ = q;
  S.msgHits = null;
  clearTimeout(hitsTimer);
  hitsTimer = setTimeout(async () => {
    try { S.msgHits = (await api(`/api/archive/search?q=${enc(q)}`)).items; } catch (e) { S.msgHits = []; }
    if (hitsQ !== q) return;
    const el = $('#msg-hits');
    if (el) el.innerHTML = hitsHtml();
  }, 250);
}
function hitsHtml() {
  if (!S.state.settings.archive_on) return '';
  if (S.msgHits === null) return '<div class="hits-title">Сообщения <span class="spin"></span></div>';
  if (!S.msgHits.length) return '<div class="hits-title">Сообщения</div><div class="empty-list">В сохранённых сообщениях не нашлось.</div>';
  return '<div class="hits-title">Сообщения</div>' + S.msgHits.slice(0, 60).map((m) => `<div class="citem hit" data-act="open-chat" data-id="${esc(m.chat)}" role="button" tabindex="0">
      ${avatar(m.chat_name, m.chat)}
      <div class="cbody"><div class="cline"><span class="cname">${esc(m.chat_name || 'чат')}</span><span class="ctime">${listTime(m.t)}</span></div>
      <div class="cline"><span class="clast">${m.deleted ? '<span class="tag del">удалено</span> ' : ''}${m.out ? '<span class="you">Ты: </span>' : (m.who && m.who !== m.chat_name ? `<span class="you">${esc(m.who)}: </span>` : '')}${esc(m.text)}</span></div></div>
    </div>`).join('');
}

const ghostText = () => {
  const s = S.state.settings, on = [];
  if (s.ghost_read) on.push('не читаю');
  if (s.ghost_typing) on.push('не печатаю');
  if (s.ghost_offline) on.push('не в сети');
  return on.join(', ') || 'ничего не скрывает';
};

async function openChat(id) {
  if (S.sendSheet && S.sendSheet.cid !== id) closeSendSheet();
  if (S.rec && S.rec.cid !== id) cancelRecording();
  S.panel = null;
  S.cur = id;
  S.view = null;
  S.editing = null;
  S.pick = null;
  playerStop();
  viewerClose();
  S.msgEdit = null;
  const c = S.chats.find((x) => x.id === id);
  if (c) c.unread = 0;
  if (S.page !== 'chats') { location.hash = '#chats'; return; }
  renderChatList();
  renderNav();
  $('#chats-root')?.classList.add('has-cur');
  const el = $('#chat');
  if (el) el.innerHTML = `<div class="loading"><span class="spin"></span> ${tgWaiting() ? 'Подключаюсь к Telegram…' : 'Загружаю переписку…'}</div>`;
  S.waitChat = null;
  try {
    const v = await api('/api/chats/' + enc(id));
    if (S.cur !== id) return;
    if (v.waiting) { // своей копии этого чата нет — ждём Telegram: откроется сам, когда подключится
      S.waitChat = id;
      if (S.state?.tg?.state === 'ready') setTimeout(() => { if (S.waitChat === id && S.cur === id) openChat(id); }, 300);
      return;
    }
    S.view = v;
    if (!S.person || S.person.key !== id) S.person = null;
    S.personTemp = false;
    S.shot = null;
    S.schedOpen = false;
    renderChat();
    enterMessages();
    $('#compose')?.focus();
    if (!v.chat.bot) loadPerson(id, personShown());
    else if (!v.stale) loadBot(id); // из снимка бота пока не спросить — команды придут вместе со свежим видом
    loadScheduled(id);
    loadPins(id);
    if (v.stale && S.state?.tg?.state === 'ready') refreshStaleChat(); // Telegram подключился, пока шёл ответ
  } catch (e) {
    toast(e.message, 'err');
    if (S.cur === id) { S.cur = null; renderChat(); }
  }
}

// Telegram подключился: открытый чат из снимка — свежей перепиской, а чат, который ждал Telegram, — открыть
function freshChatAfterTg() {
  if (S.view?.stale) refreshStaleChat();
  else if (S.waitChat && S.cur === S.waitChat) openChat(S.cur);
}

// Свежая переписка встаёт на место той, что из снимка: без «Загружаю…», набранный текст и фокус остаются
async function refreshStaleChat() {
  const cid = S.cur;
  if (!cid || !S.view?.stale || S.refreshing === cid) return;
  S.refreshing = cid;
  let v = null;
  try { v = await api('/api/chats/' + enc(cid)); } catch (e) { /* ниже — ещё попытка, потом — при следующем заходе */ }
  S.refreshing = null;
  if (!v && S.cur === cid && S.view?.stale && (S.view.tries = (S.view.tries || 0) + 1) < 3) {
    setTimeout(() => { if (S.cur === cid && S.state?.tg?.state === 'ready') refreshStaleChat(); }, 3000);
  }
  if (!v || v.stale || S.cur !== cid || !S.view?.stale) return;
  const was = S.view.chat;
  S.view = v;
  if (['kind', 'can_post', 'joined', 'bot'].every((k) => was[k] === v.chat[k])) {
    renderChatHead(); // тот же чат: заголовок и переписка — на месте, прокрутка, поле ввода и фокус не трогаются
    renderMsgs();
    renderCbar();
  } else {
    const ta = $('#compose');
    const draft = ta ? ta.value : '';
    const focused = !!ta && document.activeElement === ta;
    renderChat();
    const nt = $('#compose');
    if (nt && draft) { nt.value = draft; autoGrow(nt); syncSendMic(); }
    if (nt && focused) nt.focus();
  }
  if (v.chat.bot) { botChatAfterRender(); loadBot(cid); } else loadPerson(cid, personShown()); // клавиатура и «/» — теперь, когда сервер их отдаёт
  loadScheduled(cid);
  loadPins(cid);
}

function setupHtml() {
  const st = S.state;
  const steps = [
    { done: st.ai.ready, title: 'Claude', text: 'Ответы пишет Claude — по твоей подписке (через Claude Code) или по ключу API.', btn: 'Подключить', href: '#settings/ai' },
    { done: ['ready', 'connecting'].includes(st.tg.state) || (tgWaiting() && S.chatsStale && S.chats.length > 0), title: 'Telegram', text: 'Войди в свой аккаунт — Yukogram подключится как ещё одно устройство.', btn: 'Подключить', href: '#settings/telegram' },
    { done: st.style.messages > 0 || !!st.style.loading || !!st.style.error, title: 'Твой стиль', text: 'Дай Yukogram почитать твои переписки, чтобы он писал как ты.', btn: 'Выучить стиль', href: '#style' },
  ];
  if (steps.every((s) => s.done)) {
    return `<div class="empty-chat"><div>${LOGO}<p>Выбери чат слева.</p><p>В каждом чате можно включить подсказки или авто-ответы,<br>а варианты попросить в любой момент.</p></div></div>`;
  }
  const next = steps.findIndex((s) => !s.done);
  return `<div class="setup">
    <h1 class="ptitle">Настроим Yukogram</h1>
    <p class="psub">Три шага — и он начнёт отвечать твоими словами.</p>
    <ol class="steps">${steps.map((s, i) => `<li class="${s.done ? 'done' : ''}">
      <span class="num">${s.done ? '✓' : i + 1}</span>
      <div><b>${s.title}</b><p>${s.text}</p></div>
      ${s.done ? '<span class="ok">Готово</span>' : `<a class="btn ${i === next ? 'primary' : ''}" href="${s.href}">${s.btn}</a>`}
    </li>`).join('')}</ol>
    <p class="muted">Хочешь сначала посмотреть, как он отвечает? Открой <a href="#sandbox">Проверку</a> — там можно без Telegram.</p>
  </div>`;
}

function renderChat() {
  const el = $('#chat');
  if (!el) return;
  $('#chats-root')?.classList.toggle('has-cur', !!S.cur);
  el.classList.remove('with-person');
  if (!S.cur) { el.innerHTML = setupHtml(); return; }
  if (!S.view) return;
  const c = S.view.chat;
  el.innerHTML = `
    <div class="chead">
      <div class="chead-top" id="chead-top"></div>
      <div class="pinmsg" id="pinmsg" hidden></div>
      <label class="pinbar note-row">${ICON.pin}<input class="note" id="chat-note" maxlength="500" autocomplete="off"
        placeholder="Кто это для тебя? Например: лучший друг, общаемся с матом и подколами" value="${esc(c.note)}"></label>
    </div>
    <div class="msgs wall" id="msgs" aria-live="polite"></div>
    <div class="composer">
      <div class="cbar" id="cbar"></div>
      <div class="composer-main">
        <button class="cbtn" data-act="attach" title="Прикрепить фото, видео или файл (можно и перетащить в чат или вставить Ctrl+V)" aria-label="Прикрепить файл">${ICON.clip}</button>
        <input type="file" id="attach-in" multiple hidden>
        <textarea id="compose" rows="1" aria-label="Сообщение или смысл ответа" placeholder="${S.state.settings.ui_enter === 'send' ? 'Сообщение' : 'Сообщение — или смысл ответа для Yukogram'}"></textarea>
        <button class="cbtn" data-act="panel" title="Эмодзи, стикеры и гифки" aria-label="Эмодзи, стикеры и гифки">${ICON.smile}</button>
        <button class="cbtn" data-act="sched-open" title="Отправить позже: сообщение уйдёт в нужное время — его отправит сам Telegram" aria-label="Отправить позже">${ICON.clock}</button>
        <button class="cbtn dbl" data-act="suggest-hint" title="Yukogram предложит ответ твоими словами${S.state.settings.ui_enter === 'send' ? ' (Ctrl+Enter)' : ' (Enter)'}" aria-label="Предложить ответ">${ICON.spark}</button>
        <button class="cbtn send" data-act="send-raw" title="Отправить как есть${S.state.settings.ui_enter === 'send' ? ' (Enter)' : ' (Ctrl+Enter)'}" aria-label="Отправить как есть">${ICON.send}</button>
        <button class="cbtn mic" data-act="voice-start" title="Записать голосовое" aria-label="Записать голосовое" hidden>${ICON.mic}</button>
      </div>
      <div class="composer-row">
        ${c.kind === 'group' ? '<span class="to-pick" id="to-pick"></span>' : `<span class="kbd-hint">${S.state.settings.ui_enter === 'send' ? 'Enter — отправить как есть, Ctrl+Enter — Yukogram сформулирует' : 'Enter — Yukogram сформулирует твоими словами, Ctrl+Enter — отправить как есть'}</span>`}
        <span class="spacer"></span>
        ${S.state.tones.filter((t) => t.argue).slice(0, 3).map((t) => `<button class="chip argue-chip" data-act="quick-tone" data-tone="${esc(t.id)}" title="Разобрать спор и предложить ответы в режиме «${esc(t.name)}»">${esc(t.emoji)} ${esc(t.name)}</button>`).join('')}
        ${S.state.demo ? '<button class="btn small" data-act="demo-msg" title="Демо: текст из поля придёт от собеседника">Демо: написать за собеседника</button>' : ''}
        ${S.state.demo ? `<select class="inp demo-chaos" id="demo-chaos" aria-label="Демо: трудный случай" title="Проверить, как Yukogram ведёт себя в трудных случаях">
          <option value="">Демо: трудный случай…</option>
          <option value="photo">Прислали фото</option>
          <option value="voice">Прислали голосовое</option>
          <option value="video">Прислали видео</option>
          <option value="sticker">Прислали стикер</option>
          <option value="deleted">Изменили и удалили сообщение</option>
          <option value="reactions">Реакция и закреп с телефона</option>
          <option value="poll">Кто-то проголосовал в опросе</option>
          <option value="flood">10 сообщений за 3 секунды</option>
          <option value="injection">Попытка взломать промпт</option>
          <option value="money">Просят деньги</option>
          <option value="style">Ответ не в твоём стиле</option>
          <option value="limit_week">Неделя Claude 96% (беречь лимит)</option>
          <option value="ai_down">ИИ не отвечает</option>
          <option value="flood_wait">Telegram: «подожди»</option>
          <option value="session">Telegram отозвал вход</option>
        </select>` : ''}
      </div>
    </div>
    <aside class="person" id="person" aria-label="Собеседник" hidden></aside>`;
  renderChatHead();
  renderPins();
  if (!dvChat(c)) {
    $('#chats-root .pinbar')?.remove();
    const comp = $('#chat .composer');
    if (comp && (c.joined === false || !c.can_post)) {
      comp.innerHTML = c.joined === false
        ? `<div class="joinbar"><span>${c.kind === 'channel' ? 'Ты не подписан на этот канал' : 'Ты не в этой группе'} — читать можно и так.</span><button class="btn primary" data-act="join">${c.kind === 'channel' ? 'Подписаться' : 'Вступить'}</button></div>`
        : '<div class="joinbar"><span>Это канал: писать в него могут только админы.</span></div>';
    }
  }
  renderMsgs();
  renderPerson();
  renderCbar();
  syncSendMic();
  renderRecBar();
  renderPanel();
  botChatAfterRender();
}

// Группа: кому отвечать. Участники — по последним сообщениям; выбранный человек тот же, что и в личке.
function groupMembers() {
  const out = [], seen = new Set();
  for (const m of [...(S.view?.messages || [])].reverse()) {
    if (m.out || !m.id) continue;
    const key = m.sid || m.who;
    if (!key || seen.has(key)) continue;
    seen.add(key);
    out.push(m);
    if (out.length >= 10) break;
  }
  return out;
}

function renderReplyTo() {
  const el = $('#to-pick');
  if (!el || !S.view || S.view.chat.kind !== 'group') return;
  if (quoteFor(S.cur)) { el.innerHTML = ''; return; }
  const members = groupMembers();
  let cur = S.replyTo[S.cur] || '';
  if (cur && !members.some((m) => String(m.id) === String(cur))) {
    // человек написал ещё раз — отвечаем на его последнее сообщение
    const old = S.view.messages.find((m) => String(m.id) === String(cur));
    const again = old && members.find((m) => (m.sid || m.who) === (old.sid || old.who));
    cur = again ? String(again.id) : '';
    S.replyTo[S.cur] = cur;
  }
  const short = (m) => { const t = m.text || (m.media ? mediaLabel(m.media, m.emoji) : ''); return t.length > 40 ? t.slice(0, 40) + '…' : t; };
  el.innerHTML = `<label>Кому ответить <select class="inp" id="reply-to" aria-label="Кому ответить в группе">
    <option value="">тому, кто обратился последним</option>
    ${members.map((m) => `<option value="${esc(m.id)}" ${String(m.id) === String(cur) ? 'selected' : ''}>${esc(m.who || 'Участник')}: «${esc(short(m))}»</option>`).join('')}
  </select></label>`;
}

// Ручные отправки отвечают только на выбранное сообщение (список «Кому ответить» — для ИИ, см. suggestTo). Пока полосу
// ответа прячут выбор, скриншот или правка, отправка уходит без ответа: выбранное остаётся и вернётся вместе с полосой
const replyToNow = (cid = S.cur) => (S.pick || S.shot || S.msgEdit?.cid === cid ? null : quoteFor(cid));

// ------------------------------------------------------------------ отправка фото, видео и файлов

Object.assign(ICON, {
  clip: '<svg viewBox="0 0 24 24"><path d="M20 11.5l-7.8 7.8a5 5 0 0 1-7.1-7.1l8.5-8.5a3.3 3.3 0 0 1 4.7 4.7l-8.5 8.5a1.7 1.7 0 0 1-2.4-2.4l7.8-7.8"/></svg>',
});
// S.sending (вверху) — другое: идёт ли сейчас отправка текста
S.sendProgress = {}; // чат → ход отправки файлов {job, done, total, n, of, at — когда пришла последняя весть}
// окно «Отправить N файлов»: {cid, items: [{id, file, url, meta, up, thumb}], compress, caption, busy, ctl}
// up и thumb — id уже загруженного на сервер (файл и обложка видео): при повторной попытке второй раз не копируем
S.sendSheet = null;
const SHEET_MAX = 100; // файлов за раз

const isPic = (f) => /^image\/(jpeg|png|webp)$/i.test(f.type || '');
const isVid = (f) => /^video\//i.test(f.type || '') || /\.(mp4|m4v|mov|webm|mkv)$/i.test(f.name || '');
const isAud = (f) => /^audio\//i.test(f.type || '');
const isVisual = (f) => isPic(f) || isVid(f);

function compressPref() { try { return localStorage.getItem('yk-compress') !== '0'; } catch (e) { return true; } }
function saveCompressPref(v) { try { localStorage.setItem('yk-compress', v ? '1' : '0'); } catch (e) { /* без памяти окна — не страшно */ } }

function canSendHere() {
  const c = S.view?.chat;
  return !!(S.cur && c && c.joined !== false && c.can_post !== false);
}

// Окно уже открыто для этого чата — файлы добавляются в него (то же окно, та же подпись)
function openSendSheet(files) {
  files = [...(files || [])].filter((f) => f && f.size !== undefined);
  if (!files.length || !S.cur) return;
  if (!canSendHere()) { toast('В этот чат писать нельзя', 'err'); return; }
  let s = S.sendSheet && S.sendSheet.cid === S.cur ? S.sendSheet : null;
  if (s && s.busy) { toast('Подожди: эти файлы уже готовятся к отправке', 'err'); return; }
  if (!s) {
    if (S.sendSheet) closeSendSheet();
    s = { cid: S.cur, items: [], compress: compressPref(), caption: $('#compose')?.value || '', busy: '' };
  }
  const room = Math.max(0, SHEET_MAX - s.items.length);
  if (files.length > room) toast(`За раз — не больше ${SHEET_MAX} файлов`, 'err');
  // картинки и видео показываем по ссылке на файл — только для тех, что вошли, лишние память окна не держат
  s.items.push(...files.slice(0, room).map((f) => ({
    id: Math.random().toString(36).slice(2, 10), file: f, url: isVisual(f) ? URL.createObjectURL(f) : '' })));
  if (!s.items.length) return;
  S.sendSheet = s;
  renderSendSheet();
}

// Загрузки, которые уже не пригодятся (окно закрыли, файл убрали), — стереть на сервере сразу, а не через 6 часов
function dropUploads(s, items = s.items) {
  const ids = [];
  items.forEach((x) => { if (x.up) ids.push(x.up); if (x.thumb) ids.push(x.thumb); x.up = x.thumb = null; });
  if (ids.length) api(`/api/chats/${enc(s.cid)}/upload_drop`, { ids }).catch(() => { /* сервер сам сотрёт их позже */ });
}

function closeSendSheet() {
  const s = S.sendSheet;
  S.sendSheet = null;
  closeModal($('#sendmodal'));
  if (!s) return;
  s.closed = true;
  s.items.forEach((x) => x.url && URL.revokeObjectURL(x.url));
  s.ctl?.abort(); // загрузка, что идёт сейчас, обрывается — недогруженный кусок сервер стирает сам
  if (!s.handing) dropUploads(s); // «Отправить» уже на сервере — что делать с загрузками, решит его ответ
}

function sheetTitle(items) {
  const n = items.length;
  if (items.every((x) => isPic(x.file))) return `Отправить ${n} фото`;
  if (items.every((x) => isVid(x.file))) return `Отправить ${n} видео`;
  return `Отправить ${n} ${plural(n, 'файл', 'файла', 'файлов')}`;
}

function renderSendSheet() {
  const s = S.sendSheet;
  if (!s) return;
  const m = modalHost('sendmodal');
  const vis = s.items.filter((x) => isVisual(x.file));
  const rest = s.items.filter((x) => !isVisual(x.file));
  const tile = (x) => `<div class="sheet-tile">${isPic(x.file)
    ? `<img src="${x.url}" alt="">`
    : `<video src="${x.url}" muted preload="metadata"></video><span class="sheet-badge">видео</span>`}
    <button class="sheet-x" data-act="sheet-rm" data-id="${x.id}" title="Убрать" aria-label="Убрать">${ICON.close}</button></div>`;
  const row = (x) => `<div class="sheet-file">${ICON.file}<span class="sheet-fname">${esc(x.file.name || 'файл')}</span>
    <span class="muted">${esc(fmtSize(x.file.size))}</span>
    <button class="iconbtn" data-act="sheet-rm" data-id="${x.id}" title="Убрать" aria-label="Убрать">${ICON.close}</button></div>`;
  m.innerHTML = `<div class="sm-back" data-act="sheet-close"></div>
    <div class="sm-panel send-panel" role="dialog" aria-label="${esc(sheetTitle(s.items))}">
      <header class="sm-head"><b>${esc(sheetTitle(s.items))}</b><span class="spacer"></span>
        <button class="iconbtn" data-act="sheet-close" aria-label="Закрыть">${ICON.close}</button></header>
      <div class="sheet-body">
        ${vis.length ? `<div class="sheet-grid">${vis.map(tile).join('')}</div>` : ''}
        ${rest.length ? `<div class="sheet-files">${rest.map(row).join('')}</div>` : ''}
        ${vis.length ? `<label class="sheet-opt"><input type="checkbox" id="sheet-compress" ${s.compress ? 'checked' : ''}>
          <span>Сжать фото и видео<em>${s.compress ? 'уйдут как в галерее, альбомом' : 'уйдут файлами, без потери качества'}</em></span></label>` : ''}
        <textarea class="inp sheet-cap" id="sheet-cap" rows="2" placeholder="Подпись (необязательно)" aria-label="Подпись">${esc(s.caption)}</textarea>
      </div>
      <footer class="sheet-foot"><span class="muted" id="sheet-busy">${esc(s.busy)}</span><span class="spacer"></span>
        <button class="btn ghost" data-act="sheet-close">Отмена</button>
        <button class="btn primary" data-act="sheet-send" ${s.busy ? 'disabled' : ''}>${ICON.send}<span>Отправить</span></button></footer>
    </div>`;
  const cap = $('#sheet-cap');
  if (cap && !s.busy) { cap.focus(); cap.setSelectionRange(cap.value.length, cap.value.length); }
}

function sheetBusy(text) {
  if (!S.sendSheet) return;
  S.sendSheet.busy = text;
  const b = $('#sheet-busy');
  if (b) b.textContent = text;
  $$('#sendmodal [data-act="sheet-send"]').forEach((x) => { x.disabled = !!text; });
}

// Сведения о видео для Telegram: размер кадра, длительность и обложка (кадр на 10%, не дальше 1 с)
function videoMeta(file) {
  return new Promise((resolve) => {
    const v = document.createElement('video');
    const url = URL.createObjectURL(file);
    let done = false;
    const finish = (r) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      v.removeAttribute('src');
      v.load();
      URL.revokeObjectURL(url);
      resolve(r);
    };
    const timer = setTimeout(() => finish({}), 5000);
    v.muted = true;
    v.preload = 'auto';
    v.onloadedmetadata = () => {
      const d = Number.isFinite(v.duration) ? v.duration : 0;
      v.currentTime = Math.max(0.001, Math.min(1, d * 0.1));
    };
    v.onseeked = () => {
      const w = v.videoWidth, h = v.videoHeight, dur = Number.isFinite(v.duration) ? v.duration : 0;
      if (!w || !h) { finish({ dur }); return; }
      const k = Math.min(1, 320 / Math.max(w, h));
      const c = document.createElement('canvas');
      c.width = Math.max(1, Math.round(w * k));
      c.height = Math.max(1, Math.round(h * k));
      try { c.getContext('2d').drawImage(v, 0, 0, c.width, c.height); } catch (e) { finish({ w, h, dur }); return; }
      c.toBlob((b) => finish({ w, h, dur, thumb: b }), 'image/jpeg', 0.82);
    };
    v.onerror = () => finish({});
    v.src = url;
  });
}

function audioMeta(file) {
  return new Promise((resolve) => {
    const a = document.createElement('audio');
    const url = URL.createObjectURL(file);
    let done = false;
    const finish = (r) => { if (done) return; done = true; clearTimeout(timer); URL.revokeObjectURL(url); resolve(r); };
    const timer = setTimeout(() => finish({}), 5000);
    a.preload = 'metadata';
    a.onloadedmetadata = () => finish({ dur: Number.isFinite(a.duration) ? a.duration : 0 });
    a.onerror = () => finish({});
    a.src = url;
  });
}

// Файл (или запись) — на свой сервер, во временную папку: {id, name, mime, size}. signal — чтобы оборвать
function uploadBlob(cid, blob, name, mime, signal) {
  return api(`/api/chats/${enc(cid)}/upload`, undefined,
    { raw: blob, filename: name || 'файл', mime: mime || blob.type || '', signal });
}

const maxFileMb = () => (S.state?.tg?.me?.premium ? 4000 : 2000); // как у Telegram (с Premium — больше)

async function sheetSend() {
  const s = S.sendSheet;
  if (!s || s.busy || !s.items.length) return;
  const cid = s.cid, n = s.items.length;
  // До копирования: слишком большой или пустой файл и занятый чат видно сразу, а не после долгой загрузки
  const mb = maxFileMb();
  const big = s.items.find((x) => x.file.size > mb * 2 ** 20);
  if (big) { toast(`«${big.file.name || 'файл'}» больше ${mb} МБ — Telegram такой не примет. Убери его из списка`, 'err'); return; }
  const empty = s.items.find((x) => !x.file.size);
  if (empty) { toast(`«${empty.file.name || 'файл'}» пустой — убери его из списка`, 'err'); return; }
  if (S.sendProgress[cid]) { toast('Подожди: предыдущие файлы ещё отправляются', 'err'); return; }
  const compress = s.compress && s.items.some((x) => isVisual(x.file));
  const ctl = new AbortController();
  s.ctl = ctl;
  try {
    for (let i = 0; i < n; i++) {
      const x = s.items[i], f = x.file;
      sheetBusy(n > 1 ? `Готовлю ${i + 1} из ${n}…` : 'Готовлю…');
      if (!x.meta) x.meta = isVid(f) ? await videoMeta(f) : isAud(f) ? await audioMeta(f) : {};
      if (s.closed) return;
      // уже загруженное (прошлая попытка не удалась: чат был занят, нет связи) второй раз не копируем
      if (!x.up) x.up = (await uploadBlob(cid, f, f.name, f.type, ctl.signal)).id;
      if (x.meta.thumb && !x.thumb) x.thumb = (await uploadBlob(cid, x.meta.thumb, 'обложка.jpg', 'image/jpeg', ctl.signal)).id;
      if (s.closed) { dropUploads(s); return; } // окно закрыли, пока готовилось
    }
  } catch (e) {
    if (s.closed || e.name === 'AbortError') { dropUploads(s); return; }
    sheetBusy('');
    toast(e.message, 'err');
    return;
  } finally {
    if (s.ctl === ctl) s.ctl = null;
  }
  const items = s.items.map((x) => {
    const it = { id: x.up };
    if (x.meta.w && x.meta.h) { it.w = x.meta.w; it.h = x.meta.h; }
    if (x.meta.dur) it.dur = x.meta.dur;
    if (x.thumb) it.thumb = x.thumb;
    return it;
  });
  sheetBusy('Отправляю…');
  s.handing = true; // окно уже можно закрыть, но загрузки стираем, только если сервер откажет
  const reply = replyToNow(cid);
  try {
    await api(`/api/chats/${enc(cid)}/send_files`, { items, caption: s.caption.trim(), compress, reply_to: reply });
  } catch (e) {
    s.handing = false;
    if (s.closed) { dropUploads(s); return; }
    sheetBusy('');
    if (/не загрузился/.test(e.message)) dropUploads(s); // сервер этих загрузок уже не знает — в другой раз загрузим заново
    toast(e.message, 'err');
    return;
  }
  s.handing = false;
  quoteSent(cid, reply);
  s.items.forEach((x) => { x.up = x.thumb = null; }); // загрузки теперь у сервера: он сам сотрёт их, когда файлы уйдут
  if (s.items.some((x) => isVisual(x.file))) saveCompressPref(s.compress);
  if (S.sendSheet === s) closeSendSheet(); // пока шёл ответ, могли открыть новое окно — его не закрываем
  const ta = $('#compose');
  if (ta && S.cur === cid) { ta.value = ''; autoGrow(ta); syncSendMic(); cmdsSync(); }
}

const sendPct = (sd) => (sd.total ? Math.min(100, Math.round((sd.done / sd.total) * 100)) : 0);
const sendWhat = (sd) => `${sd.of > 1 ? `Отправляю ${Math.min(sd.n || 1, sd.of)} из ${sd.of}` : 'Отправляю'} · ${sendPct(sd)}%`;

function sendingHtml(sd) {
  if (!sd) return '';
  return `<div class="cbar-row sendrow">${ICON.clip}<span class="send-what">${esc(sendWhat(sd))}</span>
    <span class="sendbar" aria-hidden="true"><i style="width:${sendPct(sd)}%"></i></span>
    <button class="btn small ghost" data-act="send-cancel">Отменить</button></div>`;
}

// Ход меняется до 4 раз в секунду: строку правим на месте, а не пересобираем полосу над полем — иначе щелчок
// по «Отменить» теряется (кнопку подменили, пока её нажимали), а выбранное в «Отправить позже» стирается
function syncSendRow() {
  const el = $('#cbar');
  if (!el || !S.view || S.shot) return;
  const sd = S.sendProgress[S.cur], row = el.querySelector('.sendrow');
  if (!sd) { row?.remove(); return; }
  if (!row) { el.insertAdjacentHTML('afterbegin', sendingHtml(sd)); return; }
  const what = row.querySelector('.send-what'), bar = row.querySelector('.sendbar i');
  if (what) what.textContent = sendWhat(sd);
  if (bar) bar.style.width = sendPct(sd) + '%';
}

function onUpload(ev) {
  S.sendProgress[ev.chat_id] = { ...ev, at: Date.now() };
  if (ev.chat_id === S.cur) syncSendRow();
}

function onUploadDone(ev) {
  delete S.sendProgress[ev.chat_id];
  if (ev.chat_id === S.cur) syncSendRow();
  // итог из другого чата (или когда открыта не переписка) — с именем чата, иначе непонятно, о чём он
  const where = ev.chat_id === S.cur && S.page === 'chats' ? '' : `${chatName(ev.chat_id)}: `;
  if (ev.cancelled) toast(where + (ev.error || 'Отправка отменена'));
  else if (ev.error) toast(where + ev.error, 'err');
  else if (!ev.ok) toast(where + 'Не получилось отправить', 'err');
}

// Конец отправки мог не дойти (окно переподключалось к серверу) — строка без вестей 30 секунд убирается,
// а если отправка ещё идёт, следующая весть вернёт её
setInterval(() => {
  const stale = Object.keys(S.sendProgress).filter((cid) => Date.now() - (S.sendProgress[cid].at || 0) > 30000);
  stale.forEach((cid) => { delete S.sendProgress[cid]; });
  if (stale.includes(S.cur)) syncSendRow();
}, 5000);

// ------------------------------------------------------------------ голосовые

Object.assign(ICON, {
  mic: '<svg viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11.5" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3M9 21h6"/></svg>',
});
S.rec = null;            // запись: {cid, reply, stream, recorder, chunks, mime, t0, levels, ctx, analyser, buf, timer}
const REC_MAX = 30 * 60; // сек — дальше запись останавливается и ждёт «отправить» или «удалить»

// Пока поле пустое — на месте «отправить» микрофон (как в Telegram)
function syncSendMic() {
  const ta = $('#compose'), send = $('#chat .composer-main .cbtn.send'), mic = $('#chat .composer-main .cbtn.mic');
  if (!ta || !send || !mic) return;
  const empty = !ta.value.trim() && !S.msgEdit;
  if (send.hidden !== empty) send.hidden = empty;
  if (mic.hidden !== !empty) mic.hidden = !empty;
}

function micError(e) {
  const n = e && e.name;
  if (n === 'NotAllowedError' || n === 'SecurityError') return 'Нет доступа к микрофону: разреши его в окошке Yukogram или в Параметры Windows → Конфиденциальность → Микрофон';
  if (n === 'NotFoundError' || n === 'OverconstrainedError') return 'Не нашёл микрофон — подключи его и попробуй снова';
  if (n === 'NotReadableError') return 'Микрофон занят другой программой — закрой её и попробуй снова';
  return 'Не получилось начать запись: ' + ((e && e.message) || n || 'неизвестная ошибка');
}

async function startRecording() {
  if (S.rec || S.recStarting) return;
  if (!canSendHere()) { toast('В этот чат писать нельзя', 'err'); return; }
  if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') { toast('Это окно не умеет записывать звук', 'err'); return; }
  const cid = S.cur, reply = replyToNow(cid);
  S.recStarting = true;
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }); }
  catch (e) { S.recStarting = false; toast(micError(e), 'err'); return; }
  S.recStarting = false;
  // пока спрашивали микрофон, открыли другой чат или закрыли окно — записывать некуда
  if (S.cur !== cid || window.dvShown === false) { stream.getTracks().forEach((t) => t.stop()); return; }
  // Opus в WebM — то, что Chromium пишет всегда и что сервер перекладывает в Ogg; Ogg от окна — запасной путь
  const mime = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus'].find((m) => MediaRecorder.isTypeSupported(m)) || '';
  let ctx = null;
  try {
    const recorder = new MediaRecorder(stream, mime ? { mimeType: mime, audioBitsPerSecond: 48000 } : undefined);
    ctx = new AudioContext();
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    ctx.createMediaStreamSource(stream).connect(analyser);
    const rec = { cid, reply, stream, recorder, chunks: [], mime: recorder.mimeType || mime, t0: performance.now(), levels: [],
      ctx, analyser, buf: new Float32Array(analyser.fftSize), stopped: false, limit: false };
    recorder.ondataavailable = (ev) => { if (ev.data && ev.data.size) rec.chunks.push(ev.data); };
    recorder.start(1000);
    rec.timer = setInterval(() => recTick(rec), 50);
    S.rec = rec;
  } catch (e) { // не запустилось — микрофон не держим
    stream.getTracks().forEach((t) => t.stop());
    ctx?.close().catch(() => {});
    toast(micError(e), 'err');
    return;
  }
  renderRecBar();
}

const recSecs = (rec) => ((rec.stopAt || performance.now()) - rec.t0) / 1000;

function recTick(rec) {
  if (rec !== S.rec || rec.stopped) return;
  // Запись не видно: окно закрыли (оно лишь прячется у часов), ушли на другую страницу или закрыли чат —
  // микрофон выключаем, запись выбрасываем. Тот же чат перезагружается (S.view ещё нет) — это не «ушли»
  if (window.dvShown === false || S.cur !== rec.cid || (S.view && !$('#recbar'))) { cancelRecording(); return; }
  rec.analyser.getFloatTimeDomainData(rec.buf);
  let peak = 0;
  for (const v of rec.buf) { const a = Math.abs(v); if (a > peak) peak = a; }
  rec.levels.push(Math.min(1, peak));
  if (recSecs(rec) >= REC_MAX) { // предел: микрофон выключается сразу, записанное ждёт ➤ или 🗑
    rec.limit = true;
    stopRecorder(rec).then(() => releaseRec(rec));
  }
  updRecBar(rec);
}

function stopRecorder(rec) {
  if (rec.done) return rec.done;
  rec.stopped = true;
  rec.stopAt = performance.now();
  clearInterval(rec.timer);
  rec.done = new Promise((resolve) => {
    if (rec.recorder.state === 'inactive') { resolve(); return; }
    rec.recorder.onstop = () => resolve();
    try { rec.recorder.stop(); } catch (e) { resolve(); }
  });
  return rec.done;
}

function releaseRec(rec) {
  if (rec.released) return;
  rec.released = true;
  rec.stream.getTracks().forEach((t) => t.stop());
  rec.ctx.close().catch(() => {});
}

async function cancelRecording() {
  const rec = S.rec;
  if (!rec) return;
  S.rec = null;
  renderRecBar();
  await stopRecorder(rec);
  releaseRec(rec);
}

// Остаток записи в Telegram: прорежённая громкость (для волны) и длительность — серверу
const thinOut = (a, max) => (a.length <= max ? a : Array.from({ length: max }, (_, i) => a[Math.floor((i * a.length) / max)]));

async function sendRecording() {
  const rec = S.rec;
  if (!rec || rec.sending) return;
  rec.sending = true;
  await stopRecorder(rec);
  releaseRec(rec); // микрофон больше не нужен: записанное — в rec.chunks
  if (S.rec !== rec) return; // пока запись останавливалась, её удалили
  const secs = recSecs(rec);
  if (secs < 1 || !rec.chunks.length) { S.rec = null; renderRecBar(); toast('Слишком короткое голосовое', 'err'); return; }
  if (S.sendProgress[rec.cid]) { // в этот чат ещё уходят файлы — запись не выбрасываем, она ждёт ➤
    rec.sending = false;
    rec.note = 'Уйдут файлы — нажми ➤ ещё раз';
    updRecBar(rec);
    toast('Подожди: предыдущие файлы ещё отправляются. Голосовое сохранено — отправь его, когда они уйдут', 'err');
    return;
  }
  S.rec = null;
  renderRecBar();
  const type = rec.mime || rec.chunks[0].type || 'audio/webm';
  try {
    const up = await uploadBlob(rec.cid, new Blob(rec.chunks, { type }), /ogg/i.test(type) ? 'voice.ogg' : 'voice.webm', type.split(';')[0]);
    await api(`/api/chats/${enc(rec.cid)}/send_voice`, { id: up.id, levels: thinOut(rec.levels, 3000),
      dur: Math.round(secs * 100) / 100, reply_to: rec.reply });
    quoteSent(rec.cid, rec.reply);
  } catch (e) {
    rec.sending = false;
    // Не ушло (чат занят, нет связи с сервером…) — запись возвращается на место: ➤ отправит её снова, 🗑 удалит
    if (!S.rec && S.cur === rec.cid) {
      rec.note = 'Не ушло — ➤ отправит ещё раз';
      S.rec = rec;
      renderRecBar();
      toast(e.message, 'err');
    } else {
      toast(`Голосовое не ушло: ${e.message}`, 'err');
    }
  }
}

function renderRecBar() {
  const comp = $('#chat .composer');
  if (!comp) return;
  const rec = S.rec && S.rec.cid === S.cur ? S.rec : null;
  comp.classList.toggle('recording', !!rec);
  let bar = $('#recbar');
  if (!rec) { bar?.remove(); return; }
  if (!bar) {
    bar = document.createElement('div');
    bar.id = 'recbar';
    bar.className = 'recbar';
    comp.querySelector('.composer-main')?.before(bar);
  }
  bar.innerHTML = `<span class="rec-dot" aria-hidden="true"></span><b class="rec-time" id="rec-time">0:00</b>
    <span class="rec-wave" id="rec-wave" aria-hidden="true"></span><span class="rec-note" id="rec-note"></span>
    <button class="cbtn" data-act="voice-cancel" title="Удалить запись (Esc)" aria-label="Удалить запись">${ICON.trash}</button>
    <button class="cbtn send" data-act="voice-send" title="Отправить голосовое" aria-label="Отправить голосовое">${ICON.send}</button>`;
  updRecBar(rec);
}

// ------------------------------------------------------------------ эмодзи, стикеры, гифки

Object.assign(ICON, {
  smile: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><path d="M8.5 14a4.2 4.2 0 0 0 7 0"/><path d="M9.3 9.6h.01M14.7 9.6h.01"/></svg>',
});
S.panel = null;                                           // открытая панель: {tab, set}
// загруженное из Telegram (до перезагрузки окна): owner — чьё (id аккаунта), loading — что грузится сейчас
const emptyPanelData = (owner = '') => ({ stickers: null, sets: {}, gifs: null, err: '', loading: {}, owner });
S.panelData = emptyPanelData();

// Стикеры и гифки у каждого аккаунта Telegram свои: вошёл другой — загруженное для прежнего не показываем
function panelOwner() {
  const me = String(S.state?.tg?.me?.id || '');
  if (S.panelData.owner !== me) S.panelData = emptyPanelData(me);
}

function recentEmoji() { try { return JSON.parse(localStorage.getItem('yk-emoji-recent') || '[]').slice(0, 24); } catch (e) { return []; } }
function rememberEmoji(e) {
  try { localStorage.setItem('yk-emoji-recent', JSON.stringify([e, ...recentEmoji().filter((x) => x !== e)].slice(0, 24))); } catch (err) { /* без памяти окна */ }
}

const thumbUrl = (id) => `/api/thumb/${enc(id)}?token=${enc(window.DV_TOKEN || '')}`;

function putEmoji(e) {
  const ta = $('#compose');
  if (!ta || !e) return;
  const a = ta.selectionStart ?? ta.value.length, b = ta.selectionEnd ?? a;
  ta.value = ta.value.slice(0, a) + e + ta.value.slice(b);
  cmdsSync();
  ta.focus();
  ta.setSelectionRange(a + e.length, a + e.length);
  autoGrow(ta);
  syncSendMic();
  rememberEmoji(e);
}

async function panelLoad(what, setId) {
  panelOwner();
  const d = S.panelData, key = what + (setId || '');
  if (d.loading[key]) return; // у каждого своё «грузится»: пока грузятся стикеры, вкладка GIF грузит своё
  d.loading[key] = true;
  d.err = '';
  try {
    if (what === 'stickers') d.stickers = await api('/api/stickers');
    else if (what === 'set') d.sets[setId] = (await api(`/api/stickers/${enc(setId)}`)).items || [];
    else d.gifs = (await api('/api/gifs')).items || [];
  } catch (e) {
    d.err = e.message;
  } finally {
    delete d.loading[key];
  }
  renderPanel();
}

function panelBody(p) {
  const d = S.panelData;
  const loading = '<div class="ep-empty"><span class="spin"></span> Загружаю из Telegram…</div>';
  const failed = (what) => `<div class="ep-empty">${esc(d.err)}<br><button class="btn small" data-act="panel-retry" data-v="${what}">Ещё раз</button></div>`;
  if (p.tab === 'emoji') {
    const rec = recentEmoji();
    const grid = (s) => `<div class="ep-grid">${s.map((e) => `<button class="ep-e" data-act="emoji-put" data-e="${esc(e)}">${esc(e)}</button>`).join('')}</div>`;
    return (rec.length ? `<div class="ep-h">Недавние</div>${grid(rec)}` : '')
      + (window.EMOJI || []).map(([, name, list]) => `<div class="ep-h">${esc(name)}</div>${grid(list.split(' '))}`).join('');
  }
  if (p.tab === 'gif') {
    if (d.gifs === null) return d.err ? failed('gif') : loading;
    if (!d.gifs.length) return '<div class="ep-empty">Сохранённых гифок нет: в Telegram нажми на гифку → «Сохранить»</div>';
    return `<div class="ep-ggrid">${d.gifs.map((g) => `<button class="ep-g" data-act="gif-send" data-id="${esc(g.id)}" title="Отправить гифку"><img loading="lazy" alt="" src="${thumbUrl(g.id)}" onerror="this.replaceWith(Object.assign(document.createElement('span'),{className:'ep-gtext',textContent:'GIF'}))"></button>`).join('')}</div>`;
  }
  if (!d.stickers) return d.err ? failed('stickers') : loading;
  let items = p.set === 'recent' ? d.stickers.recent : p.set === 'faved' ? d.stickers.faved : d.sets[p.set];
  if (!items) return d.err ? failed('set') : loading;
  if (!items.length) {
    return `<div class="ep-empty">${p.set === 'faved' ? 'Избранных стикеров нет: в Telegram нажми на стикер → «В избранное»'
      : p.set === 'recent' ? 'Недавних стикеров пока нет — выбери набор выше' : 'В этом наборе пусто'}</div>`;
  }
  return `<div class="ep-sgrid">${items.map((s) => `<button class="ep-s" data-act="sticker-send" data-id="${esc(s.id)}" title="${esc(s.emoji || 'стикер')}">
    <img loading="lazy" alt="${esc(s.emoji || '🙂')}" src="${thumbUrl(s.id)}" onerror="this.replaceWith(this.alt)"></button>`).join('')}</div>`;
}

function renderPanel() {
  const comp = $('#chat .composer');
  let el = $('#epanel');
  const p = S.panel;
  if (!p || !comp || !canSendHere()) { el?.remove(); return; }
  panelOwner();
  const d = S.panelData;
  if (p.tab === 'stickers' && !d.stickers && !d.err) panelLoad('stickers');
  else if (p.tab === 'stickers' && d.stickers && !['recent', 'faved'].includes(p.set) && !d.sets[p.set] && !d.err) panelLoad('set', p.set);
  else if (p.tab === 'gif' && d.gifs === null && !d.err) panelLoad('gif');
  if (!el) {
    el = document.createElement('div');
    el.id = 'epanel';
    el.className = 'epanel';
    el.setAttribute('role', 'dialog');
    el.setAttribute('aria-label', 'Эмодзи, стикеры и гифки');
    comp.append(el);
  }
  const tab = (v, name) => `<button class="${p.tab === v ? 'on' : ''}" data-act="panel-tab" data-v="${v}">${name}</button>`;
  const sets = p.tab === 'stickers' && d.stickers ? `<div class="ep-sets">${[['recent', 'Недавние'], ['faved', 'Избранные'],
    ...(d.stickers.sets || []).map((s) => [s.id, s.title])].map(([id, name]) =>
    `<button class="${p.set === id ? 'on' : ''}" data-act="panel-set" data-v="${esc(id)}">${esc(name)}</button>`).join('')}</div>` : '';
  const keep = el.querySelector('.ep-body')?.scrollTop || 0;
  el.innerHTML = `<div class="ep-tabs">${tab('emoji', 'Эмодзи')}${tab('stickers', 'Стикеры')}${tab('gif', 'GIF')}</div>${sets}
    <div class="ep-body">${panelBody(p)}</div>`;
  if (el.dataset.view === `${p.tab}|${p.set}`) el.querySelector('.ep-body').scrollTop = keep;
  el.dataset.view = `${p.tab}|${p.set}`;
}

async function sendDoc(id, what) {
  const cid = S.cur;
  if (!cid || !id) return;
  const reply = replyToNow(cid);
  try {
    await api(`/api/chats/${enc(cid)}/send_doc`, { doc: id, reply_to: reply });
    quoteSent(cid, reply);
  } catch (e) {
    toast(e.message, 'err');
    if (what === 'sticker') { S.panelData.stickers = null; S.panelData.sets = {}; } else S.panelData.gifs = null;
    renderPanel();
  }
}

function updRecBar(rec) {
  const t = $('#rec-time');
  if (!t) return;
  const s = Math.floor(recSecs(rec));
  t.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
  const w = $('#rec-wave');
  if (w) w.innerHTML = rec.levels.slice(-60).map((v) => `<i style="height:${Math.max(10, Math.round(v * 100))}%"></i>`).join('');
  const n = $('#rec-note');
  if (n) n.textContent = rec.note || (rec.limit ? 'Не длиннее 30 минут — отправь или удали' : '');
  $('#recbar')?.classList.toggle('stopped', rec.stopped);
}

function modeHint(mode, tone) {
  const s = S.state.settings;
  if (mode === 'auto' && isArgue(tone)) return 'В споре Yukogram не отвечает сам: на каждое новое сообщение он разбирает слабые места собеседника и предлагает варианты, а выбираешь ты.';
  if (mode === 'off') return 'Yukogram ничего не делает сам. Варианты ответа — по кнопке «Предложить ответ».';
  if (mode === 'suggest') return s.auto_suggest ? 'На каждое новое сообщение Yukogram предлагает варианты. Отправляешь ты.'
    : 'Yukogram сообщит о новом сообщении, варианты — по кнопке.';
  let t = `Yukogram отвечает сам через ${s.auto_delay_min}–${s.auto_delay_max} сек — пока идёт отсчёт, можно отменить.`;
  if (s.auto_ask_if_unsure) t += ' Если не уверен, позовёт тебя.';
  if (s.paused) t += ' Сейчас авто-ответы на паузе.';
  return t;
}

function renderChatHead() {
  const el = $('#chead-top');
  if (!el || !S.view) return;
  const c = S.view.chat;
  const dv = dvChat(c);
  const tone = S.state.tones.find((t) => t.id === c.tone);
  el.innerHTML = `<div class="chead-row">
      <button class="iconbtn back" data-act="close-chat" aria-label="Назад к чатам">${ICON.back}</button>
      <button class="chead-who" data-act="profile" data-id="${esc(c.id)}" title="Профиль">${avatar(c.name, c.id)}
      <div class="ctitle-wrap"><div class="ctitle">${esc(c.name)}${isMuted(chatOf(c.id)) ? '<span class="cmute" title="Без звука">🔕</span>' : ''}${repChip(repOf(entityOfChat(c)))}</div><div class="csub" id="csub">${chatSub(c)}</div></div></button>
      <span class="spacer"></span>
      ${dv ? `<div class="seg seg-sm" role="group" aria-label="Что делает Yukogram в этом чате" title="${esc(modeHint(c.mode, c.tone))}">${MODES.map((m) => `<button data-act="set-mode" data-v="${m.id}" aria-pressed="${c.mode === m.id}" aria-label="${m.name}" title="${m.name}" class="${c.mode === m.id ? 'on ' + m.id : ''}"><span class="ml">${m.name}</span><span class="ms" aria-hidden="true">${m.name[0]}</span></button>`).join('')}</div>
      <span class="tone-wrap" title="Режим ответа: ${esc(tone ? tone.name : '')}"><span class="tone-em" aria-hidden="true">${esc(tone ? tone.emoji : '')}</span><select class="inp tone-sel" id="tone-sel" aria-label="Режим ответа в этом чате">${S.state.tones.map((t) => `<option value="${esc(t.id)}" ${t.id === c.tone ? 'selected' : ''}>${esc(t.emoji)} ${esc(t.name)}</option>`).join('')}</select></span>` : ''}
      <button class="iconbtn hx hx-star starbtn ${c.star ? 'on' : ''}" data-act="star" title="${c.star ? 'Важный чат: уведомления о сообщениях всегда, даже в тихие часы. Нажми, чтобы снять' : 'Сделать важным: уведомления о сообщениях всегда, даже в тихие часы'}" aria-label="Важный чат">${ICON.star}</button>
      <button class="iconbtn hx hx-shot" data-act="shot" title="Скриншот сообщений: выбери сообщения и сохрани картинку" aria-label="Скриншот">${ICON.camera}</button>
      ${c.bot ? '' : `<button class="iconbtn hx hx-summary" data-act="summary" title="Что я пропустил: Claude коротко перескажет последние сообщения" aria-label="Кратко">${ICON.brief}</button>`}
      ${S.state.settings.ghost ? `<button class="iconbtn hx hx-eye" data-act="mark-read" title="Отметить прочитанным (в режиме призрака Yukogram сам не отмечает)" aria-label="Прочитать">${ICON.eye}</button>` : ''}
      ${dv ? `<button class="iconbtn hx hx-person pbtn" id="pbtn" data-act="person-toggle" aria-controls="person" aria-expanded="false"
          title="Собеседник: какой это человек, его портрет и то, как он пишет">${ICON.person}</button>` : ''}
      <button class="iconbtn hx-search" data-act="chat-search" title="Поиск в этом чате" aria-label="Поиск в чате">${ICON.search}</button>
      <button class="iconbtn" data-act="chat-menu" title="Ещё" aria-label="Действия с чатом">${ICON.more}</button>
    </div>
    ${S.csearch ? `<div class="csearch"><span class="search">${ICON.search}<input id="csearch-q" placeholder="Поиск в этом чате" value="${esc(S.csearch.q)}" autocomplete="off"></span><button class="iconbtn" data-act="chat-search" aria-label="Закрыть поиск">${ICON.close}</button></div>
      <div class="csearch-list" id="csearch-list">${csearchHtml()}</div>` : ''}`;
  if (S.csearch) setTimeout(() => $('#csearch-q')?.focus(), 0);
}

// Yukogram работает только там, где ты участвуешь и можешь писать (в каналах он только показывает)
const dvChat = (c) => c.kind !== 'channel' && c.joined !== false && !c.bot;

function csearchHtml() {
  const s = S.csearch;
  if (!s || !s.q || s.q.length < 2) return '';
  if (!s.items) return '<div class="hits-title"><span class="spin"></span> Ищу…</div>';
  if (!s.items.length) return '<div class="empty-list">Ничего не нашлось.</div>';
  return s.items.map((m) => `<button class="cs-item" data-act="jump" data-id="${esc(m.id)}"><span class="muted">${esc(fullTime(m.t))}</span> <b>${esc(m.out ? 'Ты' : (m.who || ''))}</b> ${esc((m.text || mediaLabel(m.media, m.emoji)).slice(0, 140))}</button>`).join('');
}

function chatSub(c) {
  if (S.view?.stale && S.view.chat?.id === c.id) return '<span class="stale-note"><span class="spin"></span> Подключаюсь…</span>';
  if (isTyping(c.id)) return '<span class="typing">печатает…</span>';
  const mode = c.mode === 'auto' ? ' · Yukogram отвечает сам' : c.mode === 'suggest' ? ' · Yukogram подсказывает' : '';
  const kind = c.kind === 'channel' ? 'канал' : c.kind === 'group' ? 'группа' : c.bot ? 'бот' : 'личная переписка';
  return esc(kind + (c.username ? ` · @${c.username}` : '') + (c.joined === false ? ' · ты не подписан' : mode));
}

// Собеседник печатает — видно в заголовке и в списке чатов
function onTyping(ev) {
  S.typing[ev.chat_id] = ev.active ? Date.now() + 6000 : 0;
  const upd = () => {
    if (S.cur === ev.chat_id && S.view) { const el = $('#csub'); if (el) el.innerHTML = chatSub(S.view.chat); }
    if (S.page === 'chats') renderChatList();
  };
  upd();
  clearTimeout(S.typingTimers?.[ev.chat_id]);
  S.typingTimers = S.typingTimers || {};
  if (ev.active) S.typingTimers[ev.chat_id] = setTimeout(upd, 6100);
}

// Фото из сообщения — прямо в окне чата (Yukogram скачивает его из Telegram по запросу)
const photoUrl = (cid, id) => `/api/media/${enc(cid)}/${enc(id)}?token=${enc(window.DV_TOKEN || '')}`;

// В сообщении есть текст не на русском — можно перевести
const FOREIGN = /[A-Za-z\u00C0-\u024F\u0370-\u03FF\u0590-\u05FF\u0600-\u06FF\u0900-\u097F\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF]{3,}/;
const canTranslate = (m) => !m.out && !S.view?.chat?.bot && m.text && FOREIGN.test(m.text) && !/[а-яё]{4,}/i.test(m.text);

function msgHtml(m, fresh) {
  if (m.filtered && !S.unfiltered.has(String(m.id))) {
    const day = dayLabel(m.t);
    let pre = '';
    if (day !== S.lastDay) { pre = `<div class="day">${day}</div>`; S.lastDay = day; }
    return pre + `<div class="b in filtered" data-mid="${esc(m.id)}">Скрыто фильтром <button class="linkbtn" data-act="unfilter" data-id="${esc(m.id)}">показать</button><span class="t">${tfmt(m.t)}</span></div>`;
  }
  let out = '';
  const day = dayLabel(m.t);
  if (day !== S.lastDay) { out += `<div class="day">${day}</div>`; S.lastDay = day; }
  const PREV = { photo: 'ph', sticker: 'stk', video: 'vth', gif: 'vth', videonote: 'vth round' };
  const pv = PREV[m.media];
  const dur = m.dur ? ` ${Math.floor(m.dur / 60)}:${String(m.dur % 60).padStart(2, '0')}` : '';
  const photo = pv && m.id && S.cur && S.state.settings.ui_media !== false
    ? (m.media === 'photo' || m.media === 'sticker'
      ? `<img class="${pv}"${mediaAttrs(m)} loading="lazy" alt="${m.media === 'sticker' ? 'стикер ' + esc(m.emoji || '') : 'фото'}" data-photo src="${photoUrl(S.cur, m.id)}">${stickerVideo(m)}`
      : `<span class="vbox ${pv}"${mediaAttrs(m)}><img loading="lazy" alt="" data-photo src="${photoUrl(S.cur, m.id)}">${vboxExtra(m)}<i>▶${esc(dur)}</i></span>`)
    : '';
  const media = m.media === 'file' && m.id && !m.deleted ? fileCard(m)
    : m.media ? `<span class="media"${labelAct(m)}>${esc(mediaLabel(m.media, m.emoji))}</span>${m.text ? ' ' : ''}` : '';
  const heard = m.heard ? `<span class="heard" title="Расшифровка Telegram — её же видит ИИ">«${esc(m.heard)}»</span>` : '';
  const who = !m.out && S.view?.chat.kind === 'group' && m.who
    ? `<span class="who" style="color:${nameColor(m.sid || m.who)}"${m.sid ? ` data-act="profile" data-id="${esc(m.sid)}" role="button" title="Профиль"` : ''}>${esc(m.who)}</span>` : '';
  const trKey = S.cur + ':' + m.id;
  const tr = S.tr[trKey];
  const trHtml = tr === true ? '<span class="trans muted"><span class="spin"></span> перевожу…</span>'
    : tr ? `<span class="trans" title="Перевод Claude">${esc(tr)}</span>`
    : canTranslate(m) ? `<button class="trbtn" data-act="translate" data-id="${esc(m.id)}">Перевести</button>` : '';
  const remind = m.id && !m.deleted ? (S.remindOpen === String(m.id)
    ? `<span class="remind-opts">Напомнить: ${REMIND.map(([n, lbl]) => `<button class="chip" data-act="remind" data-id="${esc(m.id)}" data-m="${n}">${lbl}</button>`).join('')}<button class="linkbtn" data-act="remind-menu" data-id="">отмена</button></span>`
    : `<button class="rmbtn" data-act="remind-menu" data-id="${esc(m.id)}" title="Напомнить про это сообщение" aria-label="Напомнить">${ICON.alarm}</button>`) : '';
  const stickerOnly = m.media === 'sticker' && !m.text && !m.deleted ? ' sticker' : '';
  return out + scamHtml(m) + `<div class="b ${m.out ? 'out' : 'in'}${fresh ? ' fresh' : ''}${m.deleted ? ' del' : ''}${stickerOnly}" data-mid="${esc(m.id)}">${remind}${msgBtn(m)}${who}${fwdHtml(m)}${quoteHtml(m)}${photo}${playerHtml(m)}${media}${pollHtml(m)}${dlPill(m)}${msgTextHtml(m)}${heard}${trHtml}${editsHtml(m)}${reactsHtml(m)}<span class="t">${m.deleted ? `<span class="delmark" title="Удалено ${esc(fullTime(m.deleted))}">${ICON.trash}удалено</span> ` : ''}${m.edits && m.edits.length ? `<button class="editmark" data-act="edits-toggle" data-id="${esc(m.id)}" title="Показать, как было">изменено</button> ` : m.edit_t ? '<span class="editmark plain" title="Сообщение изменено">изменено</span> ' : ''}${m.ttl ? '<span class="ttlmark" title="Исчезающее">⏱</span> ' : ''}${tfmt(m.t)}${m.out && !m.deleted ? '<span class="tick">✓</span>' : ''}</span>${kbdHtml(m)}</div>`;
}

// Как было до правки — под сообщением, по кнопке «изменено»
function editsHtml(m) {
  if (!m.edits || !m.edits.length || !S.openEdits.has(String(m.id))) return '';
  return `<div class="edits">${m.edits.slice().reverse().map((e) => `<div class="edit"><span>было${e.t ? ' до ' + esc(hhmm(e.t)) : ''}:</span> ${esc(e.text) || '<i>пусто</i>'}</div>`).join('')}</div>`;
}

// Сообщение изменили — в открытом чате сразу видно, что было
function onEdited(ev) {
  if (S.arch && S.page === 'deleted') loadDeleted();
  patchMsg(ev.chat_id, ev.id, { text: ev.text, edits: ev.edits }); // только этот пузырь, не вся переписка
}

// Сообщения удалили — в открытом чате они остаются, с пометкой «удалено»
function onDeleted(ev) {
  if (S.page === 'deleted') loadDeleted();
  if (S.cur !== ev.chat_id || !S.view) return;
  let changed = false;
  for (const d of ev.msgs) {
    const m = S.view.messages.find((x) => x.id === d.id);
    if (m) { m.deleted = d.deleted; changed = true; } else { S.view.messages.push(d); changed = true; }
  }
  if (changed) { S.view.messages.sort((a, b) => (a.t - b.t) || (a.id - b.id)); renderMsgs(); }
}

// Голосовые, которые Yukogram только что расшифровал, — сразу в окно чата
function onHeard(ev) {
  if (S.cur !== ev.chat_id || !S.view) return;
  let changed = false;
  for (const m of S.view.messages) {
    const text = ev.items[String(m.id)];
    if (text && m.heard !== text) { m.heard = text; changed = true; }
  }
  if (changed) renderMsgs();
}

function renderMsgs(opts = {}) {
  const el = $('#msgs');
  if (!el || !S.view) return;
  const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
  const oldH = el.scrollHeight, oldTop = el.scrollTop;
  S.lastDay = '';
  const more = S.view.more !== false && S.view.messages.length >= 20;
  const top = S.loadingOlder ? '<div class="older"><span class="spin"></span> Загружаю более ранние…</div>'
    : more ? '<div class="older muted">Листай вверх — загружу более ранние</div>' : '';
  const body = S.view.messages.map((m) => msgHtml(m)).join('') || '<div class="day">Сообщений пока нет</div>';
  // Вариант ИИ, который сейчас правят, не пересобираем: блок под перепиской переносим как есть — текст правки,
  // курсор и выделение в нём остаются
  const dbl = S.editing ? $('#double') : null;
  const act = dbl && dbl.contains(document.activeElement) ? document.activeElement : null;
  const range = typeof act?.selectionStart === 'number' ? [act.selectionStart, act.selectionEnd, act.selectionDirection] : null;
  el.innerHTML = top + body + (dbl ? '' : '<div class="double" id="double"></div>');
  if (dbl) el.appendChild(dbl);
  el.classList.toggle('shotmode', !!S.shot);
  el.classList.toggle('pickmode', !!S.pick);
  const selSet = S.shot || S.pick;
  if (selSet) $$('#msgs .b[data-mid]').forEach((b) => b.classList.toggle('sel', selSet.has(b.dataset.mid)));
  if (!dbl) renderDouble();
  else if (act) { act.focus({ preventScroll: true }); if (range) act.setSelectionRange(...range); }
  renderReplyTo();
  if (opts.to) {
    const b = el.querySelector(`.b[data-mid="${CSS.escape(String(opts.to))}"]`);
    if (b) { b.scrollIntoView({ block: 'center' }); b.classList.add('flash'); }
  } else if (opts.prepend) el.scrollTop = el.scrollHeight - oldH + oldTop;
  else if (atBottom || opts.bottom || oldH <= el.clientHeight + 4) el.scrollTop = el.scrollHeight;
  else el.scrollTop = oldTop;
  renderJumpBack();
  mediaAfterRender();
}

// «К последним» — когда перешёл к старому сообщению из поиска
function renderJumpBack() {
  const chat = $('#chat');
  if (!chat) return;
  let b = $('#tolatest');
  if (S.view && S.view.jumped) {
    if (!b) chat.insertAdjacentHTML('beforeend', `<button class="tolatest" id="tolatest" data-act="to-latest">↓ К последним</button>`);
    b = $('#tolatest');
    const comp = $('#chat .composer');
    if (b && comp) b.style.bottom = (comp.offsetHeight + 14) + 'px';
  } else if (b) b.remove();
}

async function loadOlder() {
  if (!S.view || S.loadingOlder || S.view.more === false) return;
  const ids = S.view.messages.map((m) => Number(m.id)).filter((x) => x > 0);
  if (!ids.length) return;
  const cid = S.cur;
  S.loadingOlder = true;
  renderMsgs({ prepend: true });
  try {
    const r = await api(`/api/chats/${enc(cid)}/older?before=${Math.min(...ids)}`);
    if (S.cur !== cid || !S.view) return;
    const have = new Set(S.view.messages.map((m) => String(m.id)));
    const add = r.messages.filter((m) => !have.has(String(m.id)));
    S.view.messages = [...add, ...S.view.messages].sort((a, b) => (a.t - b.t) || (a.id - b.id));
    S.view.more = r.more && add.length > 0;
  } catch (e) { toast(e.message, 'err'); } finally {
    S.loadingOlder = false;
    if (S.cur === cid) renderMsgs({ prepend: true });
  }
}

let csearchTimer = 0;
function chatSearchInput(q) {
  S.csearch = { q, items: null };
  const list = $('#csearch-list');
  if (list) list.innerHTML = csearchHtml();
  clearTimeout(csearchTimer);
  if (q.trim().length < 2) return;
  const cid = S.cur;
  csearchTimer = setTimeout(async () => {
    try {
      const r = await api(`/api/chats/${enc(cid)}/search?q=${enc(q.trim())}`);
      if (S.csearch && S.csearch.q === q) S.csearch.items = r.items;
    } catch (e) { if (S.csearch) S.csearch.items = []; }
    const el = $('#csearch-list');
    if (el) el.innerHTML = csearchHtml();
  }, 350);
}

// Профиль человека, группы или канала — по щелчку на фото, имени или в поиске
// Удалённые и правки по чатам: "" — как везде (по общему правилу), "on" — да, "off" — нет
const ARCH_KEYS = [['keep_deleted', 'Удалённые и правки'], ['keep_photos', 'Фото, включая исчезающие'], ['notify_deleted', 'Уведомлять об удалении']];
function archChoice(cid) {
  return (S.state?.archive_chats || []).find((x) => x.id === String(cid)) || { id: String(cid), keep_deleted: '', keep_photos: '', notify_deleted: '' };
}
function archKeeps(c) {  // сохраняются ли сообщения этого чата (так же решает и Yukogram)
  const s = S.state?.settings || {};
  return !!s.archive_on && (c.keep_deleted ? c.keep_deleted === 'on' : s.archive_mode !== 'only');
}
function archDefault(key, c, kind) {  // что сейчас значит «как везде» в этом чате
  const s = S.state?.settings || {};
  if (key === 'keep_deleted') return !!s.archive_on && s.archive_mode !== 'only';
  if (!archKeeps(c)) return false;  // фото и уведомления — только пока сообщения чата сохраняются
  return key === 'notify_deleted' ? !!s.notify_deleted : !!s.archive_photos && kind === 'private';
}
function archBlock(cid, kind) {
  const c = archChoice(cid), s = S.state?.settings || {};
  const keep = archKeeps(c);
  const keys = ARCH_KEYS.filter(([k]) => !(k === 'keep_photos' && kind === 'channel'));  // в каналах фото не сохраняются
  const rows = keys.map(([k, label]) => {
    const v = c[k] || '';
    const off = k !== 'keep_deleted' && !keep;
    const b = (val, text) => `<button class="${v === val ? 'on' : ''}" data-act="arch-chat" data-id="${esc(cid)}" data-kind="${esc(kind || '')}" data-k="${k}" data-v="${val}" aria-pressed="${v === val}" ${off ? 'disabled' : ''}>${text}</button>`;
    return `<div class="arch-row ${off ? 'off' : ''}"><span>${label}</span><div class="seg seg-sm" role="group" aria-label="${esc(label)}">${b('', `Как везде · ${archDefault(k, c, kind) ? 'да' : 'нет'}`)}${b('on', 'Да')}${b('off', 'Нет')}</div></div>`;
  }).join('') + (s.archive_on && !keep ? '<div class="help">Фото и уведомления об удалении работают, только пока сообщения этого чата сохраняются.</div>' : '')
    + (kind === 'channel' ? '<div class="help">В каналах фото не сохраняются.</div>' : '');
  return `<div class="sm-group arch-chat" data-id="${esc(cid)}" data-kind="${esc(kind || '')}"><div class="arch-title">Удалённые и правки в этом чате</div>
    ${s.archive_on ? '' : '<div class="help">Сохранение выключено в Настройках → «Удалённые и изменённые» — пока оно выключено, здесь ничего не сохраняется.</div>'}
    ${rows}<button class="linkbtn danger" data-act="arch-clear-chat" data-id="${esc(cid)}">Стереть сохранённое из этого чата</button></div>`;
}
function updArchChats(cid, cfg) {
  if (!S.state) return;
  const rest = (S.state.archive_chats || []).filter((x) => x.id !== String(cid));
  const row = { id: String(cid), name: cfg.name || String(cid) };
  ARCH_KEYS.forEach(([k]) => { row[k] = cfg[k] || ''; });
  if (ARCH_KEYS.some(([k]) => row[k])) rest.push(row);
  S.state.archive_chats = rest.sort((a, b) => a.name.localeCompare(b.name, 'ru'));
}
function archListHtml() {
  const rows = S.state?.archive_chats || [];
  if (!rows.length) return '<div class="help">Пока нигде — везде по общему правилу.</div>';
  const word = (v) => (v === 'on' ? 'да' : 'нет');
  return `<div class="arch-list">${rows.map((r) => `<div class="arch-li"><span class="fmeta"><span class="fname">${esc(r.name)}</span><span class="fsub">${esc(ARCH_KEYS.filter(([k]) => r[k]).map(([k, label]) => `${label.toLowerCase()}: ${word(r[k])}`).join(' · '))}</span></span><button class="linkbtn" data-act="arch-reset-chat" data-id="${esc(r.id)}">Как везде</button></div>`).join('')}</div>`;
}
// «Только в выбранных», а ни один чат не включён (в списке «Чаты, где иначе» нет «да») — Yukogram ничего не сохраняет
function archNothingSaved() {
  const s = S.state?.settings || {};
  return !!s.archive_on && s.archive_mode === 'only' && !(S.state?.archive_chats || []).some((r) => r.keep_deleted === 'on');
}
function archWarnHtml() {
  return archNothingSaved() ? '<div class="dnote warn">Сейчас ничего не сохраняется: выбрано «Только в выбранных», а ни один чат не включён. Выбери «Во всех чатах» или включи сохранение в нужных чатах.</div>' : '';
}
const renderArchList = () => {
  const el = $('#arch-list'), w = $('#arch-warn');
  if (el) el.innerHTML = archListHtml();
  if (w) w.innerHTML = archWarnHtml();
};
function renderArchBlocks(cid) {  // открытый профиль этого чата — с новыми переключателями
  document.querySelectorAll(`.arch-chat[data-id="${CSS.escape(String(cid))}"]`).forEach((box) => { box.outerHTML = archBlock(cid, box.dataset.kind); });
}

async function openProfile(pid) {
  const m = modalHost('profmodal');
  m.innerHTML = `<div class="sm-back" data-act="profile-close"></div><div class="sm-panel prof-panel"><div class="loading"><span class="spin"></span> Загружаю профиль…</div></div>`;
  let p;
  try { p = await api(`/api/profile/${enc(pid)}`); } catch (e) { m.remove(); toast(e.message, 'err'); return; }
  const rows = [];
  if (p.username) rows.push(['@' + p.username, p.kind === 'private' ? 'имя пользователя' : 'ссылка: t.me/' + p.username]);
  if (p.phone) rows.push([p.phone, 'телефон']);
  if (p.bio) rows.push([p.bio, p.kind === 'private' ? 'о себе' : 'описание']);
  rows.push([String(p.id), 'ID']);
  if (p.kind === 'private' && p.common) rows.push([String(p.common), plural(p.common, 'общий чат', 'общих чата', 'общих чатов')]);
  const sub = p.kind === 'private' ? (p.bot ? 'бот' : (p.status || ''))
    : `${p.kind === 'channel' ? 'канал' : 'группа'}${p.members ? ` · ${fmtNum(p.members)} ${plural(p.members, p.kind === 'channel' ? 'подписчик' : 'участник', p.kind === 'channel' ? 'подписчика' : 'участника', p.kind === 'channel' ? 'подписчиков' : 'участников')}` : ''}${p.online ? ` · ${fmtNum(p.online)} в сети` : ''}`;
  const isChat = S.chats.some((c) => c.id === p.id);
  const acts = [];
  if (p.kind === 'private') acts.push(`<button class="btn primary" data-act="prof-open" data-id="${esc(p.id)}">Написать</button>`);
  else acts.push(`<button class="btn primary" data-act="prof-open" data-id="${esc(p.id)}">Открыть</button>`);
  if (p.kind === 'private' && !p.bot) acts.push(contactBtn(p));
  if (p.kind !== 'private' && !p.joined && !isChat) acts.push(`<button class="btn" data-act="join" data-id="${esc(p.id)}">${p.kind === 'channel' ? 'Подписаться' : 'Вступить'}</button>`);
  const ent = p.kind === 'private' ? (p.bot ? '' : entityOfChat({ id: p.id, kind: 'private' })) : p.kind === 'channel' ? entityOfChat({ id: p.id, kind: 'channel' }) : '';
  if (ent) acts.push(repBtns(ent, p.kind === 'private' ? 'user' : 'channel', p.name, repOf(ent)));
  const chatKind = (S.chats.find((c) => c.id === p.id) || {}).kind || p.kind;
  m.innerHTML = `<div class="sm-back" data-act="profile-close"></div>
    <div class="sm-panel prof-panel" role="dialog" aria-label="Профиль">
      <header class="sm-head"><b>${p.kind === 'private' ? 'Профиль' : p.kind === 'channel' ? 'Канал' : 'Группа'}</b><span class="spacer"></span><button class="iconbtn" data-act="profile-close" aria-label="Закрыть">${ICON.close}</button></header>
      <div class="sm-body">
        <div class="prof-top">${avatar(p.name, p.id)}<div><b>${esc(p.name)}${p.verified ? ' <span class="vbadge">✓</span>' : ''}${p.premium ? ' <span class="prem">★</span>' : ''}</b><span class="muted">${esc(sub)}</span></div></div>
        <div class="sm-group prof-rows">${rows.map(([v, l]) => `<div class="prow2"><div class="pv">${esc(v)}</div><div class="pl muted">${esc(l)}</div></div>`).join('')}</div>
        ${isChat ? archBlock(p.id, chatKind) : ''}
        <div class="prof-acts">${acts.join('')}</div>
      </div>
    </div>`;
}

function appendMsg(m) {
  const el = $('#msgs'), dbl = $('#double');
  if (!el || !dbl) return;
  if (S.view.messages.length === 1) { renderMsgs(); return; }
  const near = el.scrollHeight - el.scrollTop - el.clientHeight < 200;
  dbl.insertAdjacentHTML('beforebegin', msgHtml(m, true));
  if (near || m.out) el.scrollTop = el.scrollHeight;
  if (!m.out) renderReplyTo();
  mediaAfterRender();
}

function renderDouble() {
  const el = $('#double');
  if (!el || !S.view) return;
  const lv = S.view.live || {};
  const box = $('#msgs');
  const near = box && box.scrollHeight - box.scrollTop - box.clientHeight < 200;
  let h = '';
  const sm = S.sum[S.cur];
  if (sm) {
    h += sm === true ? '<div class="dnote sum"><span class="spin"></span> Claude читает переписку…</div>'
      : `<div class="dnote sum">${ICON.brief}<div><b>Кратко</b><div class="sumtext">${esc(sm)}</div></div><button class="iconbtn" data-act="summary-close" aria-label="Закрыть">${ICON.close}</button></div>`;
  }
  if (lv.error && !lv.busy) h += `<div class="dnote err"><span>${esc(lv.error)}</span><button class="btn small" data-act="suggest">Ещё раз</button></div>`;
  if (lv.paused_until && S.view.chat.mode === 'auto') {
    h += `<div class="dnote"><span>Ты писал сам — авто-ответы в этом чате молчат до ${hhmm(lv.paused_until)}.</span><button class="btn small" data-act="unpause-chat">Включить сейчас</button></div>`;
  }
  if (lv.waiting && !lv.busy && !lv.suggest) {
    h += `<div class="dnote"><span>${esc(lv.waiting.note || 'Новое сообщение.')}</span><button class="btn small primary" data-act="suggest">Предложить ответ</button></div>`;
  }
  if (lv.job) h += jobHtml(lv.job);
  if (lv.busy) h += '<div class="thinking"><span class="dots"><i></i><i></i><i></i></span><span class="tx">Yukogram подбирает ответ</span></div>';
  else if (lv.suggest) h += suggestHtml(lv.suggest);
  el.innerHTML = h;
  tick();
  if (near && box) box.scrollTop = box.scrollHeight;
}

function jobHtml(j) {
  const sending = j.status === 'sending';
  return `<div class="variant job">
    <div class="vlabel">${sending ? (j.manual ? 'Печатаю и отправляю…' : 'Отправляю…') : `${j.manual ? 'Отправлю через' : 'Отвечу сам через'} <span data-countdown="${j.send_at}">…</span>`}</div>
    ${j.reaction ? reactionHtml(j.reaction, j.react_to) : ''}
    ${j.messages.map(ghostMsg).join('')}
    <div class="timer"><i data-from="${j.created}" data-to="${j.send_at}"></i></div>
    ${j.why ? `<div class="vwhy">${esc(j.why)}</div>` : ''}
    ${sending ? '' : `<div class="vacts">
      <button class="btn small" data-act="job-cancel" data-id="${esc(j.id)}">Отменить</button>
      <button class="btn small" data-act="job-edit" data-id="${esc(j.id)}">Изменить</button>
      <button class="btn small primary" data-act="job-now" data-id="${esc(j.id)}">Отправить сейчас</button></div>`}
  </div>`;
}

const consideredHtml = (s) => (s && s.considered
  ? `<div class="considered">${ICON.person}<span><b>Учёл:</b> ${esc(s.considered)}</span></div>` : '');
const weakHtml = (s) => (s && s.weak_points && s.weak_points.length
  ? `<div class="argue-box"><div class="ab-title">${ICON.swords}<b>Разбор спора</b><span>— где собеседник уязвим</span></div>
      <ul>${s.weak_points.map((w) => `<li>${esc(w)}</li>`).join('')}</ul></div>` : '');

// «[стикер 😂]» — черновик-стикер; реакция — что Yukogram поставит на сообщение собеседника
const STICKER_RE = /^\[\s*(?:стикер|sticker)\s*([^\]]*?)\s*\]$/i;
function ghostMsg(t) {
  const m = STICKER_RE.exec(String(t).trim());
  return m ? `<div class="b out ghost stk-ghost" title="Твой стикер с этим эмодзи">${esc(m[1] || '🙂')}<span>стикер</span></div>`
    : `<div class="b out ghost">${esc(t)}</div>`;
}
function reactionHtml(emoji, mid) {
  const m = mid && S.view ? S.view.messages.find((x) => x.id === mid) : null;
  const what = m ? (m.text || mediaLabel(m.media, m.emoji)) : '';
  return `<div class="vreact"><b>${esc(emoji)}</b><span>реакция${what ? ` на «${esc(what.length > 40 ? what.slice(0, 40) + '…' : what)}»` : ' на последнее сообщение'}</span></div>`;
}

function suggestHtml(s) {
  let h = '';
  if (s.needs_you) h += `<div class="dnote warn"><span><b>Лучше ответь сам.</b> ${esc(s.reason || 'Тут нужно твоё решение.')}</span></div>`;
  else if (s.note) h += `<div class="dnote"><span>${esc(s.note)}</span></div>`;
  if (s.to) h += `<div class="considered">${ICON.person}<span><b>Ответ для ${esc(s.to.name || 'участника')}</b> — на «${esc(s.to.text || '…')}»</span></div>`;
  h += seenHtml(s);
  h += consideredHtml(s) + weakHtml(s);
  h += '<div class="variants">' + s.variants.map((v, i) => {
    const editing = S.editing && S.editing.id === s.id && S.editing.i === i;
    const body = editing
      ? `<textarea class="inp vedit" id="vedit-${i}" rows="${Math.min(6, v.messages.length + 1)}" aria-label="Текст ответа">${esc(v.messages.join('\n'))}</textarea><div class="help">Каждая строка уйдёт отдельным сообщением</div>`
      : v.messages.map(ghostMsg).join('');
    return `<div class="variant">
      ${v.label ? `<div class="vlabel">${esc(v.label)}</div>` : ''}
      ${v.reaction && !editing ? reactionHtml(v.reaction, s.react_to) : ''}
      ${body}
      ${v.why && !editing ? `<div class="vwhy">${esc(v.why)}</div>` : ''}
      <div class="vacts">${editing ? '<button class="btn small" data-act="edit-cancel">Отмена</button>' : `<button class="btn small" data-act="edit-variant" data-i="${i}">Изменить</button>`}
        <button class="btn small primary" data-act="send-variant" data-i="${i}">Отправить</button></div>
    </div>`;
  }).join('') + '</div>';
  h += `<div class="regen"><span class="muted">Ещё варианты:</span>${S.state.tones.map((t) => `<button class="chip ${t.id === s.tone ? 'on' : ''}" data-act="regen" data-tone="${esc(t.id)}">${esc(t.emoji)} ${esc(t.name)}</button>`).join('')}<button class="chip" data-act="dismiss">Скрыть</button></div>`;
  h += promptHtml(s);
  return h;
}

// Что Yukogram посмотрел и послушал перед ответом
function seenHtml(s) {
  const v = s && s.seen;
  if (!v) return '';
  const bits = [];
  if (v.photos) bits.push(`посмотрел ${v.photos} ${plural(v.photos, 'фото', 'фото', 'фото')}`);
  if (v.stickers) bits.push(`посмотрел ${v.stickers} ${plural(v.stickers, 'стикер', 'стикера', 'стикеров')}`);
  if (v.videos) bits.push(`посмотрел ${v.videos} видео`);
  if (v.voices) bits.push(`послушал ${v.voices} ${plural(v.voices, 'голосовое', 'голосовых', 'голосовых')}`);
  let h = bits.length ? `<div class="considered seen">👁<span><b>Перед ответом:</b> ${esc(bits.join(', '))}</span></div>` : '';
  if (v.voice_errors && v.voice_errors.length) {
    h += `<div class="dnote warn"><span><b>Голосовое не расшифровано:</b> ${esc(v.voice_errors[0])}. Yukogram отвечал, не зная, что там сказано.</span></div>`;
  }
  if (v.video_errors && v.video_errors.length) {
    h += `<div class="dnote warn"><span><b>Видео не посмотрел:</b> ${esc(v.video_errors[0])}.</span></div>`;
  }
  return h;
}

// «Что видел ИИ»: полный запрос (правила, стиль, переписка) — чтобы понять, почему он так ответил
function promptHtml(s) {
  if (!s || !s.prompt || !s.id) return '';
  const p = S.prompts[s.id];
  const meta = [s.model, s.effort ? `усилия: ${s.effort}` : '', s.tone ? `тон: ${toneName(s.tone)}` : ''].filter(Boolean).join(' · ');
  const body = !p ? '<div class="help">Загружаю…</div>'
    : p.error ? `<div class="help err">${esc(p.error)}</div>`
    : `<div class="help">${esc(meta)}</div>${(p.images || []).length ? `<h4>Фото в запросе</h4><pre class="prompt-pre">${esc(p.images.join('\n'))}</pre>` : ''}<h4>Задание и переписка</h4><pre class="prompt-pre">${esc(p.user)}</pre><h4>Правила и твой стиль</h4><pre class="prompt-pre">${esc(p.system)}</pre>`;
  return `<details class="prompt-box" data-prompt="${esc(s.id)}" ${S.promptOpen === s.id ? 'open' : ''}><summary>Что видел ИИ</summary>${S.promptOpen === s.id ? body : ''}</details>`;
}

const toneName = (id) => { const t = (S.state.tones || []).find((x) => x.id === id); return t ? `${t.emoji} ${t.name}` : id; };

async function togglePrompt(el) {
  const id = el.dataset.prompt;
  if (!el.open) { if (S.promptOpen === id) S.promptOpen = null; return; }
  if (S.promptOpen === id && S.prompts[id]) return; // уже открыт и загружен (это перерисовка)
  S.promptOpen = id;
  if (!S.prompts[id]) {
    try { S.prompts[id] = await api(`/api/prompts/${enc(id)}`); } catch (e) { S.prompts[id] = { error: e.message }; }
  }
  renderDouble();
}

function tick() {
  tickLimits();
  const now = Date.now() / 1000;
  $$('[data-countdown]').forEach((el) => { el.textContent = fmtLeft(Math.max(0, +el.dataset.countdown - now)); });
  $$('.timer i').forEach((el) => {
    const a = +el.dataset.from, b = +el.dataset.to;
    el.style.width = Math.min(100, Math.max(0, ((now - a) / Math.max(1, b - a)) * 100)) + '%';
  });
}

const flagOf = (lv) => (lv.busy ? 'busy' : lv.job ? 'job' : lv.suggest?.needs_you ? 'needs' : (lv.suggest || lv.waiting) ? 'suggest' : '');

function onMessage(ev) {
  const m = ev.msg;
  const c = S.chats.find((x) => x.id === ev.chat_id);
  if (c) {
    c.last = (m.media ? mediaLabel(m.media, m.emoji) + ' ' : '') + (m.text || '');
    c.last_out = m.out;
    c.t = m.t;
    if (!m.out && S.cur !== c.id) c.unread = (c.unread || 0) + 1;
    if (!c.pinned) S.chats = [c, ...S.chats.filter((x) => x !== c)];
    renderChatList();
    if (c.archived && !isMuted(c) && !m.out && Date.now() - archReloadAt > 30000) {
      archReloadAt = Date.now(); // в архиве шумят заглушённые — список не перегружаем чаще раза в 30 с
      scheduleReloadChats();
    }
  } else if (S.chatsLoaded) {
    scheduleReloadChats();
  }
  if (S.cur === ev.chat_id && S.view && !S.view.jumped && !S.view.messages.some((x) => x.id === m.id && x.out === m.out)) {
    S.view.messages.push(m);
    appendMsg(m);
  }
  botOnMessage(ev);
}

function onLive(ev) {
  const c = S.chats.find((x) => x.id === ev.chat_id);
  if (c) { c.flag = flagOf(ev.live); renderChatList(); renderNav(); }
  if (S.cur !== ev.chat_id || !S.view) return;
  const prev = S.view.live?.suggest?.id;
  S.view.live = ev.live;
  if (S.editing) {
    if (prev && prev === ev.live.suggest?.id) return; // не мешаем редактировать
    S.editing = null;
  }
  renderDouble();
}

function onJobDone(ev) {
  const j = ev.job, name = chatName(ev.chat_id);
  if (j.status === 'sent') toast(`Yukogram ответил в чате «${name}»`);
  else if (j.status === 'cancelled' && j.reason && j.reason !== 'отменил ты') toast(`Ответ в «${name}» не отправлен: ${j.reason}`);
}

let actx = null;
function beep(warn) {
  try {
    actx = actx || new (window.AudioContext || window.webkitAudioContext)();
    const t = actx.currentTime;
    [[warn ? 660 : 740, 0], [warn ? 520 : 988, 0.13]].forEach(([f, d]) => {
      const o = actx.createOscillator(), g = actx.createGain();
      o.type = 'sine';
      o.frequency.value = f;
      g.gain.setValueAtTime(0.0001, t + d);
      g.gain.exponentialRampToValueAtTime(0.1, t + d + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t + d + 0.2);
      o.connect(g).connect(actx.destination);
      o.start(t + d);
      o.stop(t + d + 0.22);
    });
  } catch (e) { /* звук не обязателен */ }
}

function onNotify(ev) {
  const st = S.state?.settings || {};
  if (!ev.chat_id && ev.important && (ev.level === 'warn' || ev.level === 'error')) {
    clearTimeout(S.protTimer);  // срочное от «Защиты» (вход, код) — обновить плашку нового входа
    S.protTimer = setTimeout(loadProtect, 1200);
  }
  if (NATIVE()) {
    const focused = windowFocused();
    if (focused && S.page === 'chats' && S.cur === ev.chat_id) return;
    if (st.sound) beep(ev.level === 'warn');
    if (!focused && st.notify) window.dvNotify(ev.title, ev.body, String(ev.chat_id || ''));
    else toast(`${ev.title}: ${ev.body}`);
    return;
  }
  const visible = document.visibilityState === 'visible';
  if (visible && S.page === 'chats' && S.cur === ev.chat_id) return;
  if (st.sound) beep(ev.level === 'warn');
  if (!visible && st.notify && 'Notification' in window && Notification.permission === 'granted') {
    const n = new Notification(ev.title, { body: ev.body, tag: 'dv-' + ev.chat_id });
    n.onclick = () => { window.focus(); S.cur = null; location.hash = '#chats'; openChat(ev.chat_id); n.close(); };
  } else {
    toast(`${ev.title}: ${ev.body}`);
  }
}

function askNotifyPermission() {
  if (NATIVE()) return; // в окне Yukogram уведомления идут через значок у часов
  if (S.state.settings.notify && 'Notification' in window && Notification.permission === 'default') {
    Notification.requestPermission().then(() => { const b = $('#perm-btn'); if (b) b.textContent = permText(); });
  }
}
const permText = () => (!('Notification' in window) ? 'Браузер не умеет'
  : Notification.permission === 'granted' ? 'Разрешено в браузере' : Notification.permission === 'denied' ? 'Запрещено в браузере' : 'Разрешить в браузере');

async function doSuggest(opts = {}) {
  const cid = S.cur;
  if (!cid || !S.view) return false;
  S.view.live = { ...(S.view.live || {}), busy: true, error: null };
  S.editing = null;
  renderDouble();
  try {
    const to = suggestTo();
    const r = await api(`/api/chats/${enc(cid)}/suggest`, to && opts.to === undefined ? { ...opts, to } : opts);
    if (S.cur === cid && S.view) { S.view.live = r.live; renderDouble(); }
    return true;
  } catch (e) {
    toast(e.message, 'err');
    if (S.cur === cid && S.view) { S.view.live.busy = false; renderDouble(); }
    return false;
  }
}

async function sendMessages(msgs, replyTo = null, extra = null) {
  if (S.sending) return false;
  S.sending = true;
  const body = { messages: msgs, ...(replyTo ? { reply_to: replyTo } : {}), ...(extra || {}) };
  const cid = S.cur;
  try {
    const r = await run(() => api(`/api/chats/${enc(cid)}/send`, body));
    if (r) quoteSent(cid, replyTo);
    return r;
  } finally { S.sending = false; }
}

async function setChatField(field, value) {
  const cid = S.cur;
  const r = await run(() => api(`/api/chats/${enc(cid)}/config`, { [field]: value }));
  if (!r || !S.view || S.cur !== cid) return;
  Object.assign(S.view.chat, { mode: r.chat.mode, tone: r.chat.tone, note: r.chat.note, star: !!r.chat.star });
  const c = S.chats.find((x) => x.id === cid);
  if (c) { c.mode = r.chat.mode; c.tone = r.chat.tone; c.star = !!r.chat.star; }
  renderChatHead();
  renderChatList();
  if (field === 'note') flashSaved();
  if (field === 'mode') {
    if (value !== 'off') askNotifyPermission();
    if (value === 'auto') toast('Авто включено: Yukogram будет отвечать в этом чате сам. Пока идёт отсчёт, ответ можно отменить.');
  }
}

// ------------------------------------------------------------------ меню чата и окно-вопрос

const MENU_MUTE = [[3600, 'На 1 час'], [28800, 'На 8 часов'], [172800, 'На 2 дня'], [0, 'Навсегда']];
const DANGER_DO = ['clear', 'delete', 'leave', 'block'];
let menuSeq = 0;

// Меню у точки (x, y); alignRight — x это правый край. Потом сдвигается внутрь окна, фокус — на первый пункт
function popMenu(x, y, html, alignRight = false) {
  closeMenu();
  const m = document.createElement('div');
  m.id = 'ctxmenu';
  m.className = 'ctxmenu';
  m.setAttribute('role', 'menu');
  m.innerHTML = html;
  document.body.appendChild(m);
  placeMenu(m, x, y, alignRight);
  m.querySelector('.ctx-item')?.focus();
  return m;
}
function placeMenu(m, x, y, alignRight) {
  const w = m.offsetWidth, h = m.offsetHeight, pad = 8;
  const left = Math.max(pad, Math.min(alignRight ? x - w : x, window.innerWidth - w - pad));
  const top = Math.max(pad, Math.min(y, window.innerHeight - h - pad));
  m.style.left = left + 'px';
  m.style.top = top + 'px';
}
function closeMenu() {
  menuSeq++;
  S.menu = null;
  $('#ctxmenu')?.remove();
}
document.addEventListener('click', (e) => {
  if (!$('#ctxmenu') || e.target.closest?.('#ctxmenu, [data-act="chat-menu"], [data-act="new-menu"], [data-act="attach"]')) return;
  closeMenu();
}, true);
document.addEventListener('scroll', (e) => { if (e.target?.id === 'clist' && $('#ctxmenu')) closeMenu(); }, true);
window.addEventListener('resize', () => { if ($('#ctxmenu')) closeMenu(); });
document.addEventListener('keydown', (e) => {
  const m = $('#ctxmenu');
  if (!m || (e.key !== 'ArrowDown' && e.key !== 'ArrowUp')) return;
  const items = [...m.querySelectorAll('.ctx-item')];
  if (!items.length) return;
  e.preventDefault();
  const i = items.indexOf(document.activeElement);
  const n = e.key === 'ArrowDown' ? (i + 1) % items.length : (i <= 0 ? items.length - 1 : i - 1);
  items[n].focus();
}, true);

async function openChatMenu(cid, x, y, from) {
  cid = String(cid);
  if (from === 'list' && !x && !y) { // вызвали клавишей — под строкой чата
    const el = $(`#clist .citem[data-id="${CSS.escape(cid)}"]`);
    if (el) { const r = el.getBoundingClientRect(); x = r.left + 24; y = r.bottom; }
  }
  popMenu(x, y, '<div class="ctx-load"><span class="spin"></span></div>', from === 'head');
  const seq = menuSeq;
  let r;
  try { r = await api(`/api/chats/${encodeURIComponent(cid)}/menu`); } catch (e) {
    if (seq === menuSeq) closeMenu();
    toast(e.message, 'err');
    return;
  }
  if (seq !== menuSeq || !$('#ctxmenu')) return;
  S.menu = { cid, from, can: r.can || [], blocked: !!r.blocked, contact: r.contact == null ? null : !!r.contact, muteOpen: false, x, y, right: from === 'head' };
  renderChatMenu();
}
function muteNote(c) {
  const t = c.muted_until || 0;
  if (t * 1000 - Date.now() > 365 * 86400000) return 'выключен навсегда';
  const same = new Date(t * 1000).toDateString() === new Date().toDateString();
  return 'выключен до ' + (same ? hhmm(t) : fullTime(t));
}
// Кнопки заголовка, которые сузившееся окно спрятало, переезжают в меню «⋮» — те же действия
function headMenuItems(s, c) {
  const gone = (cls) => { const b = document.querySelector('#chead-top .' + cls); return !!b && b.offsetParent === null; };
  const it = (ic, text, to) => `<button class="ctx-item ic" role="menuitem" data-act="head-act" data-to="${to}">${ICON[ic]}<span>${esc(text)}</span></button>`;
  let h = '';
  const sel = document.querySelector('#chead-top #tone-sel');
  if (sel && sel.offsetParent === null) {
    const cur = S.state.tones.find((t) => t.id === (S.view?.chat?.tone ?? c.tone));
    h += `<button class="ctx-item" role="menuitem" data-act="head-tone-open" aria-expanded="${!!s.toneOpen}">Режим ответа ▸${cur ? `<em>${esc(cur.emoji + ' ' + cur.name)}</em>` : ''}</button>`;
    if (s.toneOpen) h += `<div class="ctx-sub">${S.state.tones.map((t) => `<button class="ctx-item" role="menuitem" data-act="head-tone" data-v="${esc(t.id)}">${esc(t.emoji)} ${esc(t.name)}${t.id === cur?.id ? '<em>сейчас</em>' : ''}</button>`).join('')}</div>`;
  }
  if (gone('hx-star')) h += it('star', c.star ? 'Важный чат: снять' : 'Сделать важным', 'star');
  if (gone('hx-shot')) h += it('camera', 'Скриншот сообщений', 'shot');
  if (gone('hx-summary')) h += it('brief', 'Что я пропустил', 'summary');
  if (gone('hx-eye')) h += it('eye', 'Отметить прочитанным', 'mark-read');
  if (gone('hx-person')) h += it('person', 'Собеседник', 'person-toggle');
  return h;
}
function renderChatMenu(focusAct) {
  const s = S.menu, m = $('#ctxmenu');
  if (!s || !m) return;
  const c = chatOf(s.cid) || {};
  const item = (text, act, extra = '', note = '', cls = '') => `<button class="ctx-item ${cls}" role="menuitem" data-act="${act}" data-id="${esc(s.cid)}" ${extra}>${esc(text)}${note ? `<em>${esc(note)}</em>` : ''}</button>`;
  const doIt = (text, d, cls = '', note = '') => item(text, 'chat-do', `data-do="${d}"`, note, cls);
  const safe = [], danger = [];
  for (const k of s.can) {
    if (k === 'mute') {
      if (isMuted(c)) safe.push(doIt('Включить звук', 'unmute', '', muteNote(c)));
      else {
        safe.push(item('Выключить звук ▸', 'chat-mute-open', `aria-expanded="${s.muteOpen}"`));
        if (s.muteOpen) safe.push(`<div class="ctx-sub">${MENU_MUTE.map(([sec, name]) => item(name, 'chat-do', `data-do="mute" data-s="${sec}"`)).join('')}</div>`);
      }
    } else if (k === 'pin') {
      if (s.from === 'list' && String(S.filter).startsWith('tg:')) continue;
      safe.push(c.pinned ? doIt('Открепить', 'unpin') : doIt('Закрепить', 'pin'));
    } else if (k === 'archive') safe.push(c.archived ? doIt('Из архива', 'unarchive') : doIt('В архив', 'archive'));
    else if (k === 'readmark') safe.push(c.unread || c.unread_mark ? doIt('Прочитано', 'read') : doIt('Пометить непрочитанным', 'unread'));
    else if (k === 'clear') danger.push(doIt('Очистить историю', 'clear', 'danger'));
    else if (k === 'delete') danger.push(doIt('Удалить чат', 'delete', 'danger'));
    else if (k === 'leave') danger.push(doIt(c.kind === 'channel' ? 'Отписаться от канала' : 'Выйти из группы', 'leave', 'danger'));
    else if (k === 'block') {
      if (s.blocked) safe.push(doIt('Разблокировать', 'unblock'));
      else danger.push(doIt('Заблокировать', 'block', 'danger'));
    }
  }
  if (s.can.includes('block') && s.contact !== null) { // человек, не группа и не канал; себе, ботам и удалённым — нет
    if (s.contact) danger.push(item('Удалить из контактов', 'contact-del', `data-name="${esc(chatName(s.cid))}"`, '', 'danger'));
    else safe.push(item('Добавить в контакты', 'contact-add', `data-name="${esc(chatName(s.cid))}"`));
  }
  const head = s.from === 'head' ? headMenuItems(s, c) : '';
  m.innerHTML = head + (head && safe.length + danger.length ? '<hr class="ctx-sep">' : '')
    + (safe.length + danger.length
    ? safe.join('') + (safe.length && danger.length ? '<hr class="ctx-sep">' : '') + danger.join('')
    : (head ? '' : '<div class="ctx-empty">Здесь с этим чатом ничего не сделать</div>'));
  placeMenu(m, s.x, s.y, s.right);
  (focusAct && m.querySelector(`[data-act="${focusAct}"]`) || m.querySelector('.ctx-item'))?.focus();
}

const chatKind = (cid) => chatOf(cid)?.kind || S.view?.chat.kind;
function dangerText(act, cid) {
  const n = chatName(cid), dm = chatKind(cid) === 'private', ch = chatKind(cid) === 'channel';
  const both = 'Удалить и у собеседника';
  if (act === 'clear') return { title: `Очистить историю чата «${n}»?`, ok: 'Очистить', check: dm ? both : '',
    text: 'Все сообщения пропадут у тебя — и в Telegram, и в копии Yukogram. ' + (dm ? '' : 'У остальных участников они останутся. ') + 'Вернуть их будет нельзя.' };
  if (act === 'delete') return dm
    ? { title: `Удалить чат «${n}»?`, ok: 'Удалить', check: both, text: 'Чат пропадёт из списка вместе со всеми сообщениями — и в Telegram, и в копии Yukogram. Вернуть его будет нельзя.' }
    : { title: `Удалить чат «${n}»?`, ok: 'Удалить и выйти', check: '', text: 'Ты выйдешь из группы, и она пропадёт из списка вместе с сообщениями — и в Telegram, и в копии Yukogram. Вернуться можно, только если тебя снова добавят.' };
  if (act === 'leave') return ch
    ? { title: `Отписаться от канала «${n}»?`, ok: 'Отписаться', check: '', text: 'Канал пропадёт из списка. Подписаться снова можно через поиск, если канал открытый, или по ссылке.' }
    : { title: `Выйти из группы «${n}»?`, ok: 'Выйти', check: '', text: 'Группа пропадёт из списка. Вернуться можно, если тебя снова добавят, по ссылке-приглашению или через поиск, если группа открытая.' };
  return { title: `Заблокировать «${n}»?`, ok: 'Заблокировать', check: '', text: 'Этот человек не сможет писать тебе и звонить. Разблокировать можно здесь же — в меню чата.' };
}
function doneText(act, cid, seconds) {
  const n = chatName(cid);
  switch (act) {
    case 'mute': return { 3600: 'Звук выключен на 1 час', 28800: 'Звук выключен на 8 часов', 172800: 'Звук выключен на 2 дня' }[seconds] || 'Звук выключен';
    case 'unmute': return 'Звук включён';
    case 'pin': return 'Чат закреплён';
    case 'unpin': return 'Чат откреплён';
    case 'archive': return 'Чат в архиве';
    case 'unarchive': return 'Чат вернулся из архива';
    case 'unread': return 'Помечен непрочитанным';
    case 'read': return 'Отмечено прочитанным';
    case 'clear': return 'История очищена';
    case 'delete': return 'Чат удалён';
    case 'leave': return chatKind(cid) === 'channel' ? `Готово: канала «${n}» больше нет в списке` : `Готово: группы «${n}» больше нет в списке`;
    case 'block': return `Готово: «${n}» больше не сможет тебе писать`;
    default: return `Готово: «${n}» снова может тебе писать`;
  }
}
function applyChatResult(cid, act, r) {
  const open = S.cur === cid;
  if (r.gone) {
    S.chats = S.chats.filter((x) => x.id !== cid);
    if (open) { S.cur = null; S.view = null; renderChat(); }
  } else {
    const c = chatOf(cid);
    if (c) {
      Object.assign(c, r.chat || {});
      if (act === 'pin') S.chats = [c, ...S.chats.filter((x) => x !== c)];
      if (act === 'read') c.unread = 0;
    }
    if (act === 'clear' && open) openChat(cid);
  }
  fixFilter();
  renderFtabs();
  renderChatList();
  renderNav();
  if (open && S.view) renderChatHead();
}
async function chatDo(cid, act, seconds) {
  closeMenu();
  let both = false;
  if (DANGER_DO.includes(act)) {
    const a = await askDanger(dangerText(act, cid));
    if (!a) return;
    both = a.both;
  }
  const r = await run(() => api(`/api/chats/${encodeURIComponent(cid)}/do`, { do: act, seconds, both }));
  if (r == null) return;
  const said = doneText(act, cid, seconds); // имя берём до того, как чат уйдёт из списка
  applyChatResult(cid, act, r);
  toast(said);
  scheduleReloadChats();
}
function askDanger({ title, text, check, ok, checked = false, plain = false }) {
  if (S.danger) { S.danger.resolve(null); S.danger = null; }
  return new Promise((resolve) => {
    S.danger = { resolve };
    const m = modalHost('dgrmodal', 'dgrmodal');
    m.innerHTML = `<div class="sm-back" data-act="dgr-no"></div>
      <div class="sm-panel dgr-panel" role="alertdialog" aria-label="${esc(title)}">
        <header class="sm-head"><b>${esc(title)}</b><span class="spacer"></span>
          <button class="iconbtn" data-act="dgr-no" aria-label="Закрыть">${ICON.close}</button></header>
        <div class="sheet-body"><p class="dgr-text">${esc(text)}</p>
          ${check ? `<label class="sheet-opt"><input type="checkbox" id="dgr-both"${checked ? ' checked' : ''}><span>${esc(check)}</span></label>` : ''}</div>
        <footer class="sheet-foot"><span class="spacer"></span>
          <button class="btn ghost" data-act="dgr-no" id="dgr-cancel">Отмена</button>
          <button class="btn ${plain ? 'primary' : 'danger-fill'}" data-act="dgr-yes">${esc(ok)}</button></footer>
      </div>`;
    $('#dgr-cancel')?.focus();
  });
}
function answerDanger(v) {
  const d = S.danger;
  S.danger = null;
  closeModal($('#dgrmodal'));
  if (d) d.resolve(v);
}
document.addEventListener('contextmenu', (e) => {
  const el = e.target.closest?.('#clist .citem[data-act="open-chat"]:not(.hit)');
  if (!el) return;
  e.preventDefault();
  openChatMenu(el.dataset.id, e.clientX, e.clientY, 'list');
});

// ------------------------------------------------------------------ новая группа и канал

function newChatPeople() {
  const nc = S.newChat, q = nc.q.trim().toLowerCase();
  const all = newChatCandidates(S.chats);
  const list = q ? all.filter((c) => String(c.name || '').toLowerCase().includes(q)) : all;
  if (!list.length) return `<p class="new-empty muted">${all.length ? 'Никого не нашлось' : 'Личных чатов нет — звать некого'}</p>`;
  return list.map((c) => `<label class="new-person"><input type="checkbox" data-new-pick="${esc(c.id)}" ${nc.sel.has(c.id) ? 'checked' : ''}>${avatar(c.name, c.id)}<span>${esc(c.name)}</span></label>`).join('');
}
function newChatCanCreate() {
  const nc = S.newChat;
  return !!(nc && !nc.busy && nc.title.trim() && (nc.kind === 'channel' || nc.sel.size));
}
function newChatCount() {
  const nc = S.newChat;
  if (nc.busy) return 'Создаю…';
  if (nc.kind === 'channel') return '';
  return nc.sel.size ? `Выбрано: ${nc.sel.size}` : 'Выбери хотя бы одного';
}
function syncNewChat() {
  const nc = S.newChat;
  if (!nc) return;
  const b = $('#new-create'), c = $('#new-count');
  if (b) b.disabled = !newChatCanCreate();
  if (c) c.textContent = newChatCount();
}
function openNewChat(kind) {
  S.newChat = { kind, title: '', about: '', q: '', sel: new Set(), busy: false };
  renderNewChat();
}
function renderNewChat() {
  const nc = S.newChat;
  if (!nc) return;
  const g = nc.kind === 'group';
  const title = g ? 'Новая группа' : 'Новый канал';
  const m = modalHost('newmodal');
  m.innerHTML = `<div class="sm-back" data-act="new-close"></div>
    <div class="sm-panel new-panel" role="dialog" aria-label="${title}">
      <header class="sm-head"><b>${title}</b><span class="spacer"></span>
        <button class="iconbtn" data-act="new-close" aria-label="Закрыть">${ICON.close}</button></header>
      <div class="sheet-body">
        <input class="inp" id="new-title" maxlength="128" placeholder="${g ? 'Название группы' : 'Название канала'}" aria-label="${g ? 'Название группы' : 'Название канала'}" autocomplete="off" value="${esc(nc.title)}">
        ${g ? `<b class="new-sub">Участники</b>
          <label class="search">${ICON.search}<input id="new-q" type="search" placeholder="Найти по имени" autocomplete="off" value="${esc(nc.q)}"></label>
          <div class="new-people" id="new-people">${newChatPeople()}</div>`
        : `<textarea class="inp" id="new-about" rows="3" maxlength="255" placeholder="Описание (необязательно)" aria-label="Описание">${esc(nc.about)}</textarea>`}
      </div>
      <footer class="sheet-foot"><span class="new-count" id="new-count">${esc(newChatCount())}</span><span class="spacer"></span>
        <button class="btn ghost" data-act="new-close">Отмена</button>
        <button class="btn primary" id="new-create" data-act="new-create" ${newChatCanCreate() ? '' : 'disabled'}>Создать</button></footer>
    </div>`;
  $('#new-title')?.focus();
}
function closeNewChat() {
  S.newChat = null;
  closeModal($('#newmodal'));
}
async function newChatCreate() {
  const nc = S.newChat;
  if (!nc || !newChatCanCreate()) return;
  nc.busy = true;
  syncNewChat();
  try {
    const r = await api('/api/new_chat', { kind: nc.kind, title: nc.title.trim(), about: nc.about, members: [...nc.sel] });
    closeNewChat();
    await loadChats();
    openChat(r.chat.id);
    toast(nc.kind === 'group' ? `Группа «${r.chat.name}» создана` : `Канал «${r.chat.name}» создан`);
    if (r.missing?.length) toast(`Не добавились: ${r.missing.join(', ')} — у них в настройках запрещено приглашать их в группы, либо Telegram просит подождать`, '', 9000);
  } catch (e) {
    if (S.newChat === nc) { nc.busy = false; syncNewChat(); }
    toast(e.message, 'err');
  }
}
document.addEventListener('input', (e) => {
  const nc = S.newChat, t = e.target;
  if (!nc) return;
  if (t.id === 'new-title') { nc.title = t.value; syncNewChat(); }
  else if (t.id === 'new-about') nc.about = t.value;
  else if (t.id === 'new-q') { nc.q = t.value; const p = $('#new-people'); if (p) p.innerHTML = newChatPeople(); }
});
document.addEventListener('change', (e) => {
  const nc = S.newChat, id = e.target.dataset?.newPick;
  if (!nc || id === undefined) return;
  if (e.target.checked) nc.sel.add(id); else nc.sel.delete(id);
  syncNewChat();
});
document.addEventListener('keydown', (e) => {
  if (!S.newChat || !$('#newmodal:not(.closing)')) return;
  if (e.key === 'Escape' && !$('#ctxmenu') && !$('#fcmodal') && !S.askDone) { e.preventDefault(); e.stopImmediatePropagation(); closeNewChat(); }
  else if (e.key === 'Enter' && e.target.id === 'new-title' && !e.isComposing) { e.preventDefault(); newChatCreate(); }
});

// ------------------------------------------------------------------ контакты и свой профиль

Object.assign(ICON, {
  contacts: '<svg viewBox="0 0 24 24"><rect x="5" y="3.5" width="14" height="17" rx="2"/><circle cx="12" cy="10" r="2.3"/><path d="M8.3 16.2c.6-1.9 2-2.8 3.7-2.8s3.1.9 3.7 2.8"/><path d="M3 8h2M3 12h2M3 16h2"/></svg>',
  me: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="10" r="2.8"/><path d="M6.6 18.2c1.1-2.2 3-3.3 5.4-3.3s4.3 1.1 5.4 3.3"/></svg>',
});
PAGES.push(['contacts', 'Контакты', ICON.contacts]);
Object.assign(S, { contacts: null, contactsQ: '' });

const contactsRail = () => `<a href="#contacts" class="rail-btn ${S.page === 'contacts' ? 'on' : ''}">${ICON.contacts}<span>Контакты</span></a>`;

const ctNorm = (s) => String(s ?? '').toLowerCase().replace(/ё/g, 'е').trim();

function contactMatches(c, q) {
  q = ctNorm(q);
  if (!q) return true;
  if (q[0] === '@') {
    const u = q.slice(1).trim();
    return !!u && ctNorm(c.username).includes(u);
  }
  if (ctNorm(c.name).includes(q) || (c.username && ctNorm(c.username).includes(q))) return true;
  const d = q.replace(/\D/g, '');
  return d.length >= 3 && (c.phone || '').replace(/\D/g, '').includes(d);
}

function contactRow(c) {
  const st = c.status ? (c.online ? `<span class="ct-online">${esc(c.status)}</span>` : esc(c.status)) : '';
  const un = c.username ? `${st ? ' · ' : ''}@${esc(c.username)}` : '';
  return `<div class="citem ct-row" data-act="open-chat" data-id="${esc(c.id)}" role="button" tabindex="0">${avatar(c.name, c.id)}
    <div class="cbody"><div class="cline"><span class="cname">${esc(c.name)}</span></div>
    <div class="cline"><span class="clast">${st}${un}</span></div></div>
    <button class="iconbtn ct-more" data-act="contact-menu" data-id="${esc(c.id)}" title="Ещё" aria-label="Действия с контактом">${ICON.more}</button></div>`;
}

function renderContactList() {
  const el = $('#ct-list');
  if (!el) return;
  const cnt = $('#ct-count');
  if (S.state?.tg?.state !== 'ready') {
    if (cnt) cnt.textContent = '';
    el.innerHTML = '<div class="empty-list">Контакты появятся, когда подключишь Telegram.</div>';
    return;
  }
  const err = S.contactsErr ? `<div class="empty-list ct-load-err" role="alert">Не получилось загрузить контакты: ${esc(S.contactsErr)} <button class="btn small" data-act="contacts-retry">Ещё раз</button></div>` : '';
  if (!S.contacts) {
    if (cnt) cnt.textContent = '';
    el.innerHTML = err || '<div class="loading"><span class="spin"></span> Загружаю контакты…</div>';
    return;
  }
  const n = S.contacts.length;
  if (cnt) cnt.textContent = `${fmtNum(n)} ${plural(n, 'контакт', 'контакта', 'контактов')}`;
  if (!n) { el.innerHTML = err || '<div class="empty-list">Контактов пока нет. Добавь первого — по номеру телефона.</div>'; return; }
  const list = S.contacts.filter((c) => contactMatches(c, S.contactsQ));
  el.innerHTML = err + (list.length ? list.map(contactRow).join('') : '<div class="empty-list">Никого не нашлось.</div>');
}

async function loadContacts() {
  if (S.state?.tg?.state !== 'ready') { S.contacts = null; renderContactList(); return; }
  try {
    const r = await api('/api/contacts');
    S.contacts = r.contacts || [];
    S.contactsErr = '';
  } catch (e) {
    S.contactsErr = e.message;
    if (S.contacts === null) S.contacts = undefined;  // списка нет совсем: покажем ошибку, а не «пусто»
  }
  renderContactList();
}

function renderContactsPage() {
  $('#main').innerHTML = `<div class="page" id="ct-page"><div class="page-in contacts-page">
    <div class="ct-head"><a class="iconbtn ct-back" href="#chats" aria-label="К чатам">${ICON.back}</a>
      <h1 class="ptitle">Контакты</h1><span class="ct-count" id="ct-count"></span><span class="spacer"></span>
      <button class="btn primary" data-act="contact-new">${ICON.plus}<span>Добавить контакт</span></button></div>
    <p class="psub">Люди из твоих контактов Telegram. Нажми — откроется переписка, даже если вы ещё не писали друг другу.</p>
    <label class="search ct-search">${ICON.search}<input id="ct-q" type="search" placeholder="Поиск по имени, @имени или номеру" value="${esc(S.contactsQ)}" autocomplete="off"></label>
    <div class="ct-list" id="ct-list"></div></div></div>`;
  renderContactList();
  loadContacts();
}

document.addEventListener('input', (e) => {
  if (e.target.id !== 'ct-q') return;
  S.contactsQ = e.target.value;
  renderContactList();
});

// Действия с контактом: меню, окно «имя и фамилия», удаление
const splitName = (name) => {
  const t = String(name ?? '').trim(), i = t.search(/\s/);
  return i < 0 ? [t, ''] : [t.slice(0, i), t.slice(i).trim()];
};

function openContactMenu(id, x, y, alignRight = false) {
  id = String(id);
  if (!x && !y) { // вызвали клавишей — под строкой
    const el = $(`#ct-list .ct-row[data-id="${CSS.escape(id)}"]`);
    if (el) { const r = el.getBoundingClientRect(); x = r.left + 24; y = r.bottom; }
  }
  const c = (S.contacts || []).find((k) => k.id === id);
  const name = c ? c.name : chatName(id);
  const it = (text, act, cls = '') => `<button class="ctx-item ${cls}" role="menuitem" data-act="${act}" data-id="${esc(id)}" data-name="${esc(name)}">${esc(text)}</button>`;
  popMenu(x, y, it('Написать', 'contact-write') + it('Переименовать', 'contact-edit') + '<hr class="ctx-sep">' + it('Удалить из контактов', 'contact-del', 'danger'), alignRight);
}
document.addEventListener('contextmenu', (e) => {
  const el = e.target.closest?.('#ct-list .ct-row');
  if (!el) return;
  e.preventDefault();
  openContactMenu(el.dataset.id, e.clientX, e.clientY);
});
document.addEventListener('scroll', (e) => { if (e.target?.id === 'ct-page' && $('#ctxmenu')) closeMenu(); }, true);

const CT_MODES = {
  new: { title: 'Новый контакт', ok: 'Добавить', help: 'Человек появится в контактах, если у него есть Telegram и он не запретил находить себя по номеру.' },
  edit: { title: 'Переименовать контакт', ok: 'Сохранить', help: 'Это имя видишь только ты.' },
  add: { title: 'Добавить в контакты', ok: 'Добавить', help: 'Это имя видишь только ты. Свой номер этому человеку Yukogram не открывает.' },
};
function openContactForm(mode, data = {}) {
  let first = data.first, last = data.last;
  if (first == null && last == null) [first, last] = splitName(data.name);
  S.ctForm = { mode, id: data.id ? String(data.id) : '', name: data.name || '', phone: '', first: first || '', last: last || '', busy: false, err: '' };
  renderContactForm();
}
function renderContactForm() {
  const f = S.ctForm;
  if (!f) return;
  const t = CT_MODES[f.mode], m = modalHost('contactmodal', 'contactmodal');
  m.innerHTML = `<div class="sm-back" data-act="ct-close"></div>
    <div class="sm-panel ct-panel" role="dialog" aria-label="${esc(t.title)}">
      <header class="sm-head"><b>${esc(t.title)}</b><span class="spacer"></span>
        <button class="iconbtn" data-act="ct-close" aria-label="Закрыть">${ICON.close}</button></header>
      <div class="sheet-body ct-fields">
        ${f.mode === 'new' ? `<input class="inp" id="ct-phone" type="tel" placeholder="+972 50 123 4567" aria-label="Номер телефона, с кодом страны" autocomplete="off" value="${esc(f.phone)}">` : ''}
        <input class="inp" id="ct-first" maxlength="64" placeholder="Имя" aria-label="Имя" autocomplete="off" value="${esc(f.first)}">
        <input class="inp" id="ct-last" maxlength="64" placeholder="Фамилия (необязательно)" aria-label="Фамилия" autocomplete="off" value="${esc(f.last)}">
        <p class="help">${esc(t.help)}</p>
        <p class="ct-err" id="ct-err" role="alert">${esc(f.err)}</p>
      </div>
      <footer class="sheet-foot"><span class="spacer"></span>
        <button class="btn ghost" data-act="ct-close">Отмена</button>
        <button class="btn primary" id="ct-submit" data-act="ct-submit" disabled>${esc(t.ok)}</button></footer>
    </div>`;
  syncContactForm();
  (f.mode === 'new' ? $('#ct-phone') : $('#ct-first'))?.focus();
}
function contactFormReady() {
  const f = S.ctForm;
  return !!(f && !f.busy && f.first.trim() && (f.mode !== 'new' || f.phone.replace(/\D/g, '').length >= 7));
}
function syncContactForm() {
  const f = S.ctForm;
  if (!f) return;
  const b = $('#ct-submit'), e = $('#ct-err');
  if (b) { b.disabled = !contactFormReady(); b.textContent = f.busy ? 'Сохраняю…' : CT_MODES[f.mode].ok; }
  if (e) e.textContent = f.err;
}
function closeContactForm() {
  S.ctForm = null;
  closeModal($('#contactmodal'));
}
async function contactFormSubmit() {
  const f = S.ctForm;
  if (!f || !contactFormReady()) return;
  f.busy = true;
  f.err = '';
  syncContactForm();
  try {
    const body = { first_name: f.first.trim(), last_name: f.last.trim() };
    const r = f.mode === 'new'
      ? await api('/api/contacts/add', { ...body, phone: f.phone.trim() })
      : await api(`/api/contacts/${enc(f.id)}/save`, body);
    const c = r.contact;
    if (S.ctForm === f) closeContactForm();
    contactChanged(c.id, c, c.name);
    toast(f.mode === 'edit' ? 'Сохранено' : `${c.name} — в контактах`);
  } catch (e) {
    f.busy = false;
    f.err = e.message;
    if (S.ctForm === f) syncContactForm();
  }
}
document.addEventListener('input', (e) => {
  const f = S.ctForm, id = e.target.id;
  if (!f || !['ct-phone', 'ct-first', 'ct-last'].includes(id)) return;
  f[{ 'ct-phone': 'phone', 'ct-first': 'first', 'ct-last': 'last' }[id]] = e.target.value;
  f.err = '';
  syncContactForm();
});
document.addEventListener('keydown', (e) => {
  if (!S.ctForm || !$('#contactmodal:not(.closing)')) return;
  if (e.key === 'Escape') {
    if ($('#dgrmodal') || $('#ctxmenu') || $('#fcmodal') || S.askDone) return; // их закроет общий обработчик
    e.preventDefault(); e.stopImmediatePropagation(); closeContactForm();
  } else if (e.key === 'Enter' && !e.isComposing && ['ct-phone', 'ct-first', 'ct-last'].includes(e.target.id)) {
    e.preventDefault();
    if (contactFormReady()) contactFormSubmit();
  }
});

async function contactDelete(id, name) {
  id = String(id);
  const a = await askDanger({ title: `Удалить «${name}» из контактов?`, check: '', ok: 'Удалить',
    text: 'Переписка останется. В чатах будет видно имя, которое человек сам указал в Telegram, а его номер пропадёт, если он его скрывает.' });
  if (!a) return;
  const r = await run(() => api(`/api/contacts/${enc(id)}/delete`, {}));
  if (r == null) return;
  contactChanged(id, null, r.name);
  toast(`${r.name} больше не в контактах`);
}
// contact — объект из ответа или null (удалён); name — как человек теперь называется в чатах
function contactChanged(id, contact, name) {
  id = String(id);
  if (S.contacts) {
    const i = S.contacts.findIndex((k) => k.id === id);
    if (!contact) { if (i >= 0) S.contacts.splice(i, 1); }
    else if (i >= 0) S.contacts[i] = contact;
    else S.contacts.unshift(contact);
  }
  const c = chatOf(id);
  if (c) { c.contact = !!contact; if (name) c.name = name; }
  if (S.view && S.view.chat.id === id) {
    if (name) S.view.chat.name = name;
    renderChatHead();
  }
  renderContactList();
  renderChatList();
  renderNav();
  if ($('#profmodal [data-act="prof-open"]')?.dataset.id === id) openProfile(id);
  scheduleReloadChats();
  // человек из поиска стал контактом: чат открывали «только читать» — открываем заново, теперь можно писать
  if (contact && S.view && S.view.chat.id === id && S.view.chat.joined === false) openChat(id);
}
function contactBtn(p) {
  if (String(p.id) === '777000' || p.contact == null) return '';
  const at = `data-id="${esc(p.id)}" data-name="${esc(p.name)}"`;
  return p.contact
    ? `<button class="btn danger-text" data-act="contact-del" ${at}>Удалить из контактов</button>`
    : `<button class="btn" data-act="contact-add" ${at}>Добавить в контакты</button>`;
}

// «Мой профиль» и «Конфиденциальность»
const PRIV_NAMES = { all: 'Все', contacts: 'Мои контакты', nobody: 'Никто' };
const PRIV_ROWS = {
  last_seen: ['Кто видит, когда я был(а) в сети', 'Скроешь от кого-то — и сам не увидишь, когда он был в сети.'],
  phone: ['Кто видит мой номер телефона', 'Те, у кого твой номер записан в контактах, видят его всегда.'],
  photo: ['Кто видит моё фото профиля', ''],
  forwards: ['Кто может переслать моё сообщение со ссылкой на меня', 'У остальных в пересланном сообщении будет только имя, без ссылки на профиль.'],
  calls: ['Кто может мне звонить', ''],
  invites: ['Кто может добавлять меня в группы и каналы', 'Остальные смогут только прислать ссылку-приглашение.'],
};
Object.assign(S, { me: null, privacy: null });
let meUserTimer = 0;
const meNorm = (s) => String(s || '').split(/\s+/).filter(Boolean).join(' ');

function meApply(p, part) {
  const me = S.me;
  if (!me) return;
  me.p = p;
  if (part === 'all' || part === 'names') { me.first = p.first_name || ''; me.last = p.last_name || ''; me.about = p.about || ''; }
  if (part === 'all' || part === 'user') { me.user = p.username || ''; me.userSt = null; }
  renderMe();
}
async function openMe() {
  if (S.drawer) { S.drawer = false; renderDrawer(); }
  if (S.state?.tg?.state !== 'ready') { toast('Сначала подключи Telegram в настройках'); return; }
  clearTimeout(meUserTimer);
  const me = S.me = { p: null, view: 'main', v: Date.now(), first: '', last: '', about: '', user: '', userSt: null,
    busy: false, userBusy: false, photoBusy: false, privBusy: '' };
  S.privacy = null;
  renderMe();
  try {
    const p = await api('/api/me');
    if (S.me === me) meApply(p, 'all');
  } catch (e) {
    if (S.me !== me) return;
    closeMe();
    toast(e.message, 'err');
  }
}
function renderMe() {
  const me = S.me;
  if (!me) return;
  const priv = me.view === 'privacy', m = modalHost('memodal', 'memodal');
  m.innerHTML = `<div class="sm-back" data-act="me-close"></div>
    <div class="sm-panel me-panel" role="dialog" aria-label="${priv ? 'Конфиденциальность' : 'Мой профиль'}">
      <header class="sm-head">${priv ? `<button class="iconbtn" data-act="me-back" aria-label="Назад">${ICON.back}</button>` : ''}
        <b>${priv ? 'Конфиденциальность' : 'Мой профиль'}</b><span class="spacer"></span>
        <button class="iconbtn" data-act="me-close" aria-label="Закрыть">${ICON.close}</button></header>
      <div class="sm-body">${priv ? mePrivacyHtml() : me.p ? meMainHtml() : '<div class="loading"><span class="spin"></span> Загружаю профиль…</div>'}</div>
    </div>`;
  if (!priv && me.p) syncMe();
}
function meMainHtml() {
  const me = S.me, p = me.p, name = [me.first, me.last].filter(Boolean).join(' ') || p.first_name || '?';
  const photo = p.photo ? `<img alt="" data-ava src="/api/me/photo?token=${enc(TOKEN || '')}&v=${me.v}">` : '';
  const acts = me.photoBusy ? '<span class="help">Загружаю фото…</span>'
    : `<label class="btn small">${ICON.camera}<span>Поставить фото</span><input type="file" id="me-photo-in" accept="image/jpeg,image/png" hidden></label>`
      + (p.photo ? '<button class="btn small danger-text" data-act="me-photo-del">Удалить фото</button>' : '');
  return `<div class="me-top"><div class="me-photo">${avatar(name)}${photo}</div><div class="me-photo-acts">${acts}</div></div>
    <div class="me-fields">
      <div class="me-field"><label class="me-label" for="me-first">Имя</label>
        <input class="inp" id="me-first" maxlength="64" autocomplete="off" value="${esc(me.first)}"></div>
      <div class="me-field"><label class="me-label" for="me-last">Фамилия</label>
        <input class="inp" id="me-last" maxlength="64" autocomplete="off" value="${esc(me.last)}"></div>
      <div class="me-field"><label class="me-label" for="me-about"><span>О себе</span><em class="me-count" id="me-about-n"></em></label>
        <textarea class="inp" id="me-about" rows="2">${esc(me.about)}</textarea>
        <span class="help">Пара слов о себе — их видят в твоём профиле.</span></div>
      <div><button class="btn primary" id="me-save" data-act="me-save" disabled>Сохранить</button></div>
      <div class="me-field"><label class="me-label" for="me-user">Имя пользователя</label>
        <label class="me-user-in"><span class="me-at">@</span><input id="me-user" maxlength="32" autocomplete="off" spellcheck="false" value="${esc(me.user)}"></label>
        <span class="me-user-st" id="me-user-st"></span>
        <span class="help">Латинские буквы, цифры и _, от 5 до 32 знаков. По нему тебя найдут: t.me/имя.</span>
        <div><button class="btn" id="me-user-save" data-act="me-user-save" disabled>Сохранить имя пользователя</button></div></div>
      <div class="me-field"><span class="me-label">Номер телефона</span>
        <div class="me-phone">${esc(p.phone || '—')}</div>
        <span class="help">Номер меняют в Telegram на телефоне.</span></div>
    </div>
    <button class="sm-item me-priv" data-act="me-privacy">${ICON.lock}<span>Конфиденциальность</span><em>кто видит номер, фото и время в сети</em></button>`;
}
function meDirty() {
  const me = S.me, p = me?.p;
  return !!p && (meNorm(me.first) !== meNorm(p.first_name) || meNorm(me.last) !== meNorm(p.last_name) || meNorm(me.about) !== meNorm(p.about));
}
const meUserDirty = () => S.me.user.toLowerCase() !== String(S.me.p.username || '').toLowerCase();
function syncMe() {
  const me = S.me;
  if (!me || !me.p) return;
  const sv = $('#me-save'), n = $('#me-about-n'), st = $('#me-user-st'), us = $('#me-user-save');
  const aboutN = [...meNorm(me.about)].length, aboutMax = Number(me.p.about_max) || 70;  // Telegram считает знаки, а не половинки эмодзи
  if (sv) { sv.disabled = !(meDirty() && meNorm(me.first) && aboutN <= aboutMax && !me.busy); sv.textContent = me.busy ? 'Сохраняю…' : 'Сохранить'; }
  if (n) { n.textContent = `${aboutN} / ${aboutMax}`; n.classList.toggle('over', aboutN > aboutMax); }
  if (st) { st.textContent = me.userSt?.text || ''; st.className = 'me-user-st' + (me.userSt?.ok === true ? ' ok' : me.userSt?.ok === false ? ' bad' : ''); }
  if (us) { us.disabled = !(meUserDirty() && me.userSt?.ok === true && !me.userBusy); us.textContent = me.userBusy ? 'Сохраняю…' : 'Сохранить имя пользователя'; }
}
function meUserInput(v) {
  const me = S.me;
  if (!me || !me.p) return;
  v = String(v).replace(/^@+/, '');
  me.user = v;
  const el = $('#me-user');
  if (el && el.value !== v) el.value = v;
  clearTimeout(meUserTimer);
  if (!meUserDirty()) { me.userSt = null; syncMe(); return; }
  me.userSt = { ok: null, text: 'Проверяю…' };
  syncMe();
  meUserTimer = setTimeout(async () => {
    let st;
    try {
      const r = await api('/api/me/username/check', { username: v });
      st = { ok: !!r.ok, text: r.text || '' };
    } catch (e) { st = { ok: false, text: e.message }; }
    if (S.me === me && me.user === v) { me.userSt = st; syncMe(); }
  }, 600);
}
async function meSave() {
  const me = S.me;
  if (!me || me.busy || !meDirty() || !meNorm(me.first)) return;
  me.busy = true;
  syncMe();
  const r = await run(() => api('/api/me/save', { first_name: me.first.trim(), last_name: me.last.trim(), about: meNorm(me.about) }));
  me.busy = false;
  if (S.me !== me) return;
  if (r == null) { syncMe(); return; }
  meApply(r, 'names');
  toast('Профиль сохранён');
}
async function meUserSave() {
  const me = S.me;
  if (!me || me.userBusy || me.userSt?.ok !== true || !meUserDirty()) return;
  me.userBusy = true;
  syncMe();
  const empty = !me.user.trim();
  const r = await run(() => api('/api/me/username/save', { username: me.user.trim() }));
  me.userBusy = false;
  if (S.me !== me) return;
  if (r == null) { syncMe(); return; }
  meApply(r, 'user');
  toast(empty ? 'Имя пользователя убрано' : 'Имя пользователя сохранено');
}
// Своё фото сменилось: перекачать картинку для списков и перерисовать меню
async function meAvatarRefresh() {
  const id = S.me?.p?.id || S.state?.tg?.me?.id;
  if (id) {
    // у адреса картинки новая версия: Chromium не отдаст старое фото из кеша
    (S.avaV ||= {})[String(id)] = Date.now();
    try { await fetch(`/api/avatar/${enc(id)}?token=${enc(TOKEN || '')}`, { cache: 'reload' }); } catch (e) { /* не страшно: останутся прежние */ }
  }
  if (S.drawer) renderDrawer();
  renderChatList();
}
async function mePhotoApply(call, okText) {
  const me = S.me;
  if (!me || me.photoBusy) return;
  me.photoBusy = true;
  renderMe();
  const r = await run(call);
  me.photoBusy = false;
  if (r == null) { if (S.me === me) renderMe(); return; }
  me.v++;
  await meAvatarRefresh();
  if (S.me === me) meApply(r, 'photo');
  toast(okText);
}
function mePhotoUpload(file) {
  if (!S.me || S.me.photoBusy) return;
  if (!file || !['image/jpeg', 'image/png'].includes(file.type) || file.size > 10 * 1024 * 1024) { toast('Фото — картинка JPG или PNG до 10 МБ'); return; }
  mePhotoApply(() => api('/api/me/photo/set', undefined, { raw: file, filename: file.name, mime: file.type }), 'Фото профиля обновлено');
}
async function mePhotoDelete() {
  if (!S.me || S.me.photoBusy) return;
  const a = await askDanger({ title: 'Удалить фото профиля?', check: '', ok: 'Удалить',
    text: 'Фото пропадёт из профиля у всех. Если раньше у тебя было другое фото, станет видно оно — как в Telegram.' });
  if (!a) return;
  mePhotoApply(() => api('/api/me/photo/delete', {}), 'Фото удалено');
}
function mePrivacyHtml() {
  const me = S.me;
  if (!S.privacy) return '<div class="loading"><span class="spin"></span> Загружаю настройки…</div>';
  return `<div class="priv-list">${S.privacy.map((r) => {
    const t = PRIV_ROWS[r.key] || [r.key, ''];
    return `<div class="priv-row"><b class="priv-title">${esc(t[0])}</b>
      <div class="seg seg-sm">${r.choices.map((c) => `<button class="${c === r.value ? 'on' : ''}" data-act="priv-set" data-k="${esc(r.key)}" data-v="${esc(c)}"${me.privBusy === r.key ? ' disabled' : ''}>${esc(PRIV_NAMES[c] || c)}</button>`).join('')}</div>
      ${t[1] ? `<p class="help">${esc(t[1])}</p>` : ''}
      ${r.exceptions ? '<p class="help priv-exc">Есть исключения — их меняют в Telegram на телефоне. Здесь они сохраняются как есть.</p>' : ''}</div>`;
  }).join('')}</div>`;
}
async function loadPrivacy() {
  const me = S.me;
  try {
    const r = await api('/api/me/privacy');
    if (S.me !== me) return;
    S.privacy = r.rules || [];
    renderMe();
  } catch (e) {
    if (S.me !== me) return;
    me.view = 'main';
    renderMe();
    toast(e.message, 'err');
  }
}
async function privacySet(key, value) {
  const me = S.me, rule = S.privacy?.find((r) => r.key === key);
  if (!me || !rule || rule.value === value || me.privBusy) return;
  me.privBusy = key;
  renderMe();
  const r = await run(() => api('/api/me/privacy/set', { key, value }), 'Сохранено');
  me.privBusy = '';
  if (S.me !== me) return;
  if (r != null && r.rule && S.privacy) {
    const i = S.privacy.findIndex((x) => x.key === key);
    if (i >= 0) S.privacy[i] = r.rule;
  }
  renderMe();
}
function closeMe() {
  clearTimeout(meUserTimer);
  S.me = null;
  S.privacy = null;
  closeModal($('#memodal'));
}
document.addEventListener('input', (e) => {
  const me = S.me, id = e.target.id;
  if (!me || !me.p) return;
  if (id === 'me-user') { meUserInput(e.target.value); return; }
  const k = { 'me-first': 'first', 'me-last': 'last', 'me-about': 'about' }[id];
  if (!k) return;
  me[k] = e.target.value;
  syncMe();
});
document.addEventListener('change', (e) => {
  if (!S.me || e.target.id !== 'me-photo-in') return;
  const f = e.target.files && e.target.files[0];
  e.target.value = '';
  mePhotoUpload(f);
});
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape' || !S.me || !$('#memodal:not(.closing)')) return;
  if ($('#askmodal') || $('#dgrmodal') || $('#ctxmenu') || $('#contactmodal') || $('#fcmodal') || S.askDone) return; // их закроет общий обработчик
  e.preventDefault(); e.stopImmediatePropagation();
  if (S.me.view === 'privacy') { S.me.view = 'main'; renderMe(); } else closeMe();
});

// ------------------------------------------------------------------ действия с сообщениями

Object.assign(ICON, {
  reply: '<svg viewBox="0 0 24 24"><path d="M9.5 5L4 10.5 9.5 16"/><path d="M4 10.5h9a7 7 0 0 1 7 7V19"/></svg>',
  forward: '<svg viewBox="0 0 24 24"><path d="M14.5 5L20 10.5 14.5 16"/><path d="M20 10.5h-9a7 7 0 0 0-7 7V19"/></svg>',
  copy: '<svg viewBox="0 0 24 24"><rect x="9" y="9" width="11" height="11" rx="2.5"/><path d="M15 9V6.5A2.5 2.5 0 0 0 12.5 4h-6A2.5 2.5 0 0 0 4 6.5v6A2.5 2.5 0 0 0 6.5 15H9"/></svg>',
  edit: '<svg viewBox="0 0 24 24"><path d="M4 20l1-4L16.5 4.5a2.1 2.1 0 0 1 3 3L8 19z"/><path d="M14.5 6.5l3 3"/></svg>',
  select: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M8 12.3l2.8 2.8L16 9.5"/></svg>',
});
// S.quote — чат → цитата (ответ на сообщение); S.msgMenu — {mid, sel} открытого меню; остальное — для правки,
// пересылки, закрепа и выбора (их добавляют следующие части)
Object.assign(S, { quote: {}, msgMenu: null, msgEdit: null, fwd: null, pins: {}, pinHide: {}, pick: null });

const QUICK_REACTIONS = ['👍', '❤', '🔥', '🤣', '😱', '😢', '🙏', '👎']; // 😂 и 😮 Telegram без Premium не принимает
const EDITABLE = new Set(['', 'photo', 'video', 'gif', 'audio', 'file']);
const MSG_MENU = [['reply', 'Ответить', 'msg-reply', 'reply'], ['forward', 'Переслать', 'msg-forward', 'forward'],
  ['copy', 'Копировать текст', 'msg-copy', 'copy'], ['edit', 'Изменить', 'msg-edit', 'edit'],
  ['pin', 'Закрепить', 'msg-pin', 'pin'], ['retract', 'Отменить голос', 'msg-retract', 'undo'],
  ['select', 'Выбрать', 'msg-select', 'select'],
  ['save', 'Скачать', 'msg-save', 'download'], ['delete', 'Удалить', 'msg-delete', 'trash']];

const msgById = (id) => S.view?.messages.find((x) => String(x.id) === String(id)) || null;

// Цитата сообщения — того же вида, что quote_of в движке
function quoteOf(m) {
  if (!m) return null;
  const hidden = !!m.filtered && !S.unfiltered.has(String(m.id));
  return { id: Number(m.id) || 0, who: m.out ? '' : String(m.who || ''), out: !!m.out,
    text: hidden ? 'скрыто фильтром' : String(m.text || '').split(/\s+/).filter(Boolean).join(' ').slice(0, 100),
    media: hidden ? '' : String(m.media || ''), emoji: hidden ? '' : String(m.emoji || ''), deleted: !!m.deleted };
}
const qWho = (q) => (q.out ? 'Ты' : (q.who || 'Собеседник'));
const qText = (q) => [q.media ? mediaLabel(q.media, q.emoji) : '', q.text].filter(Boolean).join(' ') || 'Сообщение';
// ❤ без «вариантного» знака Telegram отдаёт как есть — для показа дописываем, чтобы был цветным
const emoShow = (e) => (/^\p{Extended_Pictographic}$/u.test(e) && !/^\p{Emoji_Presentation}$/u.test(e) ? e + '️' : e);

// Что можно сделать с сообщением (части 5–6 дописывают свои ключи)
function msgCan(m) {
  const rights = S.view?.chat?.rights || {};
  const real = !!(m && m.id && !m.deleted && !(m.filtered && !S.unfiltered.has(String(m.id))));
  return { reply: real && canSendHere(), forward: real && !rights.noforwards && !m.ttl,
    copy: !!String(m?.text || '').trim() && !rights.noforwards,
    edit: real && !!m.out && !m.fwd && !!String(m.text || '').trim() && EDITABLE.has(m.media || '')
      && (S.view.chat.kind === 'channel' || Date.now() / 1000 - m.t < EDIT_WINDOW) && canSendHere(),
    pin: real && !!rights.pin, retract: real && !!m.poll?.voted && !m.poll.closed && !m.poll.quiz && S.view.chat.joined !== false,
    select: real,
    save: real && SAVE_KINDS.has(m.media || '') && !rights.noforwards && !m.ttl,
    delete: real && (rights.type === 'private' || rights.type === 'basic' || !!m.out || !!rights.delete_any),
    react: real && S.view.chat.joined !== false };
}
function msgBtn(m) {
  if (!Object.values(msgCan(m)).some(Boolean)) return '';
  return `<button class="mmbtn" data-act="msg-menu" data-id="${esc(m.id)}" title="Действия с сообщением" aria-label="Действия с сообщением">${ICON.more}</button>`;
}
// Без пробелов и переводов строк между тегами: у пузыря white-space: pre-wrap
function fwdHtml(m) {
  return m.fwd ? `<span class="mfwd">${ICON.forward}Переслано${m.fwd_name ? ` от <b>${esc(m.fwd_name)}</b>` : ''}</span>` : '';
}
function quoteHtml(m) {
  if (!m.reply_to) return '';
  const q = m.reply || quoteOf(msgById(m.reply_to));
  return `<button class="mquote" type="button" data-act="quote-jump" data-id="${esc(m.reply_to)}"><b>${esc(q ? qWho(q) : 'Ответ')}</b><span>${esc(q ? qText(q) : 'Сообщение')}</span>${q && q.deleted ? '<em>удалено</em>' : ''}</button>`;
}

function jumpTo(mid) {
  const b = $(`#msgs .b[data-mid="${CSS.escape(String(mid))}"]`);
  if (!b) { ACT.jump({ dataset: { id: String(mid) } }); return; }
  b.scrollIntoView({ block: 'center' });
  b.classList.remove('flash');
  void b.offsetWidth;
  b.classList.add('flash');
}

function patchMsg(cid, id, patch) {
  if (S.cur !== cid || !S.view) return;
  const m = msgById(id);
  if (!m) return;
  const retext = patch.text !== undefined && patch.text !== m.text; // правки с одними реакциями текст не меняют
  Object.assign(m, patch);
  const pl = S.pins[cid]?.list;
  if (retext && pl && pl.some((q) => String(q.id) === String(id))) loadPins(cid);
  if (retext) { syncChatLast(cid, m); renderReplyTo(); }
  redrawMsg(m);
}
// Сообщение поменялось (правка, реакции) — перерисовать только его пузырь и плашку «Защиты» перед ним: остальная
// переписка, выделенный в ней текст и правка варианта ИИ под ней остаются как были
function redrawMsg(m) {
  const box = $('#msgs');
  const old = box?.querySelector(`.b[data-mid="${CSS.escape(String(m.id))}"]`);
  if (!old) return;
  const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
  const day = S.lastDay;
  S.lastDay = dayLabel(m.t); // черта дня перед сообщением уже стоит
  const tpl = document.createElement('template');
  tpl.innerHTML = msgHtml(m);
  S.lastDay = day;
  const b = tpl.content.querySelector('.b[data-mid]');
  if (!b) return;
  const sel = S.shot || S.pick;
  if (sel) b.classList.toggle('sel', sel.has(String(m.id)));
  old.replaceWith(b);
  setScam(S.cur, m.id);
  if (atBottom) box.scrollTop = box.scrollHeight;
  mediaAfterRender();
}
// Изменили самое новое сообщение чата — под чатом в списке его новый текст
function syncChatLast(cid, m) {
  const c = S.chats.find((x) => x.id === cid), list = S.view?.messages || [];
  if (!c || !S.view || S.view.jumped) return;
  let i = list.length - 1;
  while (i >= 0 && list[i].deleted) i--;
  if (list[i] !== m) return;
  c.last = (m.media ? mediaLabel(m.media, m.emoji) + ' ' : '') + (m.text || '');
  renderChatList();
}
function onMsgPatch(ev) {
  const patch = { ...(ev.patch || {}) };
  if (ev.min && Array.isArray(patch.reactions)) {
    // «минимальное» событие не знает, какая реакция твоя: своя отметка остаётся прежней (пока такая реакция есть)
    const had = (S.cur === ev.chat_id && msgById(ev.id)?.my_reaction) || '';
    const mine = had && patch.reactions.some((r) => r.e === had) ? had : '';
    patch.reactions = patch.reactions.map((r) => ({ ...r, my: r.e === mine }));
    patch.my_reaction = mine;
  }
  patchMsg(ev.chat_id, ev.id, patch);
}

// Меню сообщения у точки (x, y); false — в меню нечего показать
function openMsgMenu(mid, x, y, alignRight = false) {
  const m = msgById(mid);
  if (!m) return false;
  const can = msgCan(m);
  const b = $(`#msgs .b[data-mid="${CSS.escape(String(mid))}"]`);
  const s = getSelection();
  const sel = s && !s.isCollapsed && b && s.anchorNode && b.contains(s.anchorNode) ? s.toString().trim() : '';
  let h = '';
  if (can.react) {
    h += '<div class="ctx-reacts">' + QUICK_REACTIONS.map((e) => `<button class="ctx-react${m.my_reaction === e ? ' on' : ''}" data-act="msg-react" data-id="${esc(mid)}" data-e="${esc(e)}" aria-label="Реакция ${esc(e)}">${emoShow(e)}</button>`).join('') + '</div>';
  }
  for (const [k, text, act, ic] of MSG_MENU) {
    if (!can[k]) continue;
    const label = k === 'copy' && sel ? 'Копировать выделенное' : k === 'pin' && m.pinned ? 'Открепить' : text;
    if (k === 'delete' && h) h += '<hr class="ctx-sep">';
    h += `<button class="ctx-item ic${k === 'delete' ? ' danger' : ''}" role="menuitem" data-act="${act}" data-id="${esc(mid)}">${ICON[ic]}<span>${esc(label)}</span></button>`;
  }
  if (!h) return false;
  popMenu(x, y, h, alignRight);
  S.msgMenu = { mid: String(mid), sel };
  return true;
}
document.addEventListener('contextmenu', (e) => {
  const b = e.target.closest?.('#msgs .b[data-mid]');
  if (!b || b.classList.contains('filtered') || S.shot || S.pick || !b.dataset.mid) return;
  if (openMsgMenu(b.dataset.mid, e.clientX, e.clientY)) e.preventDefault();
});
document.addEventListener('scroll', (e) => { if (e.target?.id === 'msgs' && $('#ctxmenu')) closeMenu(); }, true);

// ---- ответ на сообщение: цитата над полем ввода
const quoteFor = (cid) => S.quote[cid]?.id ?? null;
function quoteSet(mid) {
  const q = quoteOf(msgById(mid));
  if (!q || !S.cur) return;
  S.quote[S.cur] = q;
  renderCbar();
  renderReplyTo();
  $('#compose')?.focus();
}
// Ответ ушёл (или его отменили) — полоса исчезает
function quoteDone(cid) {
  delete S.quote[cid];
  if (S.cur === cid) { renderCbar(); renderReplyTo(); }
}
function quoteBarHtml() {
  const q = S.quote[S.cur];
  if (!q) return '';
  return `<div class="cbar-row qbar">${ICON.reply}<button class="qb-body" data-act="quote-jump" data-id="${esc(q.id)}"><b>${esc(qWho(q))}</b><span class="qb-text">${esc(qText(q))}</span></button><button class="iconbtn" data-act="quote-cancel" title="Не отвечать (Esc)" aria-label="Отменить ответ">${ICON.close}</button></div>`;
}
// Кому предложить ответ (для ИИ): автор выбранного чужого сообщения в группе, иначе — список «Кому ответить»
function suggestTo() {
  const group = S.view?.chat?.kind === 'group', q = S.quote[S.cur];
  if (group && q && !q.out) return q.id;
  return group && S.replyTo[S.cur] ? +S.replyTo[S.cur] : null;
}
// После удачной отправки, которая ответила на выбранное сообщение, — убрать полосу
function quoteSent(cid, replyTo) {
  if (replyTo != null && quoteFor(cid) === replyTo) quoteDone(cid);
}

// ---- изменить своё сообщение (в основном поле ввода)
const EDIT_WINDOW = 172800; // сек: свои сообщения можно менять двое суток (в каналах — всегда)
const FORWARD_TO_MAX = 10;  // в скольких чатах за раз
// S.msgEdit = {cid, id, orig (цитата исходного), styled, text (что сейчас в поле), draft (что было в поле до правки), busy}
// Выбранный ответ правка не сбрасывает: пока она идёт, вместо его полосы — полоса «Изменение», после — снова ответ
function editStart(mid) {
  const m = msgById(mid);
  if (!m || !msgCan(m).edit) return;
  const ta = $('#compose');
  S.msgEdit = { cid: S.cur, id: String(m.id), orig: quoteOf(m), styled: !!m.styled, text: String(m.text || ''),
    draft: S.msgEdit && S.msgEdit.cid === S.cur ? S.msgEdit.draft : (ta ? ta.value : ''), busy: false };
  if (ta) {
    ta.value = S.msgEdit.text;
    autoGrow(ta);
    cmdsSync();
    ta.focus();
    ta.setSelectionRange(ta.value.length, ta.value.length);
  }
  renderCbar();
  syncSendMic();
}
// ↑ в пустом поле: правка последнего своего сообщения; false — править нечего
function editLast() {
  const list = S.view?.messages || [];
  for (let i = list.length - 1; i >= 0; i--) {
    const x = list[i];
    if (x.out && !x.deleted && msgCan(x).edit) { editStart(x.id); return true; }
  }
  return false;
}
async function editSave() {
  const ed = S.msgEdit;
  if (!ed || ed.busy) return;
  const ta = $('#compose');
  const text = (ta ? ta.value : ed.text).trim();
  const m = msgById(ed.id);
  if (m && text === String(m.text || '').trim()) { editEnd(); return; }
  ed.busy = true;
  try {
    const r = await api(`/api/chats/${enc(ed.cid)}/msgs/edit`, { mid: Number(ed.id), text });
    if (S.msgEdit === ed) editEnd();
    if (r.changed && r.msg) patchMsg(ed.cid, ed.id, r.msg);
  } catch (e) {
    ed.busy = false;
    toast(e.message, 'err');
  }
}
function editEnd() {
  const ed = S.msgEdit;
  S.msgEdit = null;
  const ta = $('#compose');
  if (ta && ed) { ta.value = ed.draft; autoGrow(ta); cmdsSync(); }
  renderCbar();
  syncSendMic();
}
function editBarHtml() {
  const ed = S.msgEdit;
  if (!ed || ed.cid !== S.cur) return '';
  return `<div class="cbar-row qbar ebar">${ICON.edit}<span class="qb-body"><b>Изменение</b><span class="qb-text">${esc(qText(ed.orig))}</span>${ed.styled ? '<em class="qb-note">Жирный, курсив и ссылки-слова при правке пропадут</em>' : ''}</span><button class="iconbtn" data-act="msg-edit-cancel" title="Не менять (Esc)" aria-label="Отменить правку">${ICON.close}</button></div>`;
}
// Окно чата перерисовали — поле ввода новое: вернуть в него текст правки
function syncEditComposer() {
  const ed = S.msgEdit, comp = $('#chat .composer');
  const on = !!ed && ed.cid === S.cur;
  if (comp) comp.classList.toggle('editing', on);
  const ta = $('#compose');
  if (on && ta && !ta.value && ed.text) { ta.value = ed.text; autoGrow(ta); syncSendMic(); cmdsSync(); }
}
document.addEventListener('input', (e) => {
  if (S.msgEdit && e.target.id === 'compose') S.msgEdit.text = e.target.value;
});

// ---- переслать в несколько чатов
// S.fwd = {src, ids, q, sel: Set, hide, comment, busy}
function openForward(ids) {
  S.fwd = { src: S.cur, ids: ids.map(String), q: '', sel: new Set(), hide: false, comment: '', busy: false };
  renderForward();
}
function fwdTargets() {
  const q = ctNorm(S.fwd?.q || '');
  const all = S.chats.filter((c) => c.can_post !== false && c.joined !== false);
  return q ? all.filter((c) => ctNorm(c.name).includes(q)) : all;
}
function fwdRows() {
  const f = S.fwd, list = fwdTargets();
  if (!list.length) return `<p class="new-empty muted">${f.q.trim() ? 'Никого не нашлось' : 'Писать пока некуда'}</p>`;
  const full = f.sel.size >= FORWARD_TO_MAX;
  return list.map((c) => `<label class="new-person fwd-row"><input type="checkbox" data-fwd-pick="${esc(c.id)}" ${f.sel.has(c.id) ? 'checked' : ''} ${full && !f.sel.has(c.id) ? 'disabled' : ''}>${avatar(c.name, c.id)}<span>${esc(c.name)}</span></label>`).join('');
}
function renderForward() {
  const f = S.fwd;
  if (!f) return;
  const n = f.ids.length;
  const title = n === 1 ? 'Переслать сообщение' : `Переслать ${n} ${plural(n, 'сообщение', 'сообщения', 'сообщений')}`;
  const m = modalHost('fwdmodal');
  m.innerHTML = `<div class="sm-back" data-act="fwd-close"></div>
    <div class="sm-panel new-panel fwd-panel" role="dialog" aria-label="${esc(title)}">
      <header class="sm-head"><b>${esc(title)}</b><span class="spacer"></span>
        <button class="iconbtn" data-act="fwd-close" aria-label="Закрыть">${ICON.close}</button></header>
      <div class="sheet-body">
        <label class="search">${ICON.search}<input id="fwd-q" type="search" placeholder="Найти чат" autocomplete="off" value="${esc(f.q)}"></label>
        <div class="new-people fwd-list" id="fwd-list">${fwdRows()}</div>
        <label class="sheet-opt"><input type="checkbox" id="fwd-hide" ${f.hide ? 'checked' : ''}><span>Скрыть автора<em>Получатели не увидят, от кого сообщение, — как будто его написал ты</em></span></label>
        <textarea class="inp" id="fwd-comment" rows="2" maxlength="4096" placeholder="Комментарий — уйдёт перед сообщениями (необязательно)">${esc(f.comment)}</textarea>
      </div>
      <footer class="sheet-foot"><span class="new-count" id="fwd-count"></span><span class="spacer"></span>
        <button class="btn ghost" data-act="fwd-close">Отмена</button>
        <button class="btn primary" id="fwd-go" data-act="fwd-go" disabled>Переслать</button></footer>
    </div>`;
  syncForward();
  $('#fwd-q')?.focus();
}
function syncForward() {
  const f = S.fwd;
  if (!f) return;
  const n = f.sel.size;
  const c = $('#fwd-count'), go = $('#fwd-go');
  if (c) c.textContent = !n ? 'Выбери чаты' : n >= FORWARD_TO_MAX ? `Выбрано: ${n} — больше за раз нельзя` : `Выбрано: ${n}`;
  if (go) { go.disabled = !n || f.busy; go.textContent = f.busy ? 'Пересылаю…' : 'Переслать'; }
}
function closeForward() {
  S.fwd = null;
  closeModal($('#fwdmodal'));
}
async function fwdSend() {
  const f = S.fwd;
  if (!f || f.busy || !f.sel.size) return;
  f.busy = true;
  syncForward();
  try {
    const r = await api(`/api/chats/${enc(f.src)}/msgs/forward`, { ids: f.ids.map(Number), to: [...f.sel], drop_author: f.hide, comment: f.comment });
    const sent = r.sent || [];
    if (S.fwd === f) { // никуда не ушло — окно остаётся с теми же чатами: выбирать заново не нужно
      if (sent.length) closeForward(); else { f.busy = false; syncForward(); }
    }
    if (sent.length) toast(`Переслано в ${sent.length} ${plural(sent.length, 'чат', 'чата', 'чатов')}`);
    for (const x of r.failed || []) toast(`Не переслалось в «${x.name}»: ${x.error}`, 'err');
    if (S.pick && sent.length) pickEnd();
  } catch (e) {
    if (S.fwd === f) { f.busy = false; syncForward(); }
    toast(e.message, 'err');
  }
}
document.addEventListener('input', (e) => {
  const f = S.fwd, t = e.target;
  if (!f) return;
  if (t.id === 'fwd-q') { f.q = t.value; const l = $('#fwd-list'); if (l) l.innerHTML = fwdRows(); }
  else if (t.id === 'fwd-comment') f.comment = t.value;
});
document.addEventListener('change', (e) => {
  const f = S.fwd, t = e.target;
  if (!f) return;
  if (t.id === 'fwd-hide') { f.hide = t.checked; return; }
  const id = t.dataset?.fwdPick;
  if (id === undefined) return;
  if (t.checked) f.sel.add(id); else f.sel.delete(id);
  syncForward();
  const l = $('#fwd-list');
  if (l) l.innerHTML = fwdRows();
});
document.addEventListener('keydown', (e) => {
  if (!S.fwd || !$('#fwdmodal:not(.closing)')) return;
  if (e.key === 'Escape' && !$('#ctxmenu') && !S.askDone && !S.danger) { e.preventDefault(); e.stopImmediatePropagation(); closeForward(); }
});

// В буфер обмена; окно не дало (нет доступа к буферу) — по-старому, через скрытое поле и «Копировать»
function copyText(text) {
  const done = () => toast('Скопировано');
  const old = () => {
    const back = document.activeElement;
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.readOnly = true;
    ta.setAttribute('aria-hidden', 'true');
    ta.style.cssText = 'position:fixed;left:0;top:0;width:1px;height:1px;opacity:0;pointer-events:none';
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
    ta.remove();
    if (back && back !== document.body && back.isConnected) back.focus({ preventScroll: true });
    if (ok) done(); else toast('Скопировать не вышло', 'err');
  };
  let asked = null;
  try { asked = navigator.clipboard?.writeText ? navigator.clipboard.writeText(text) : null; } catch (e) { asked = null; }
  if (asked) asked.then(done, old); else old();
}

// ---- удалить, закреплённое, реакции, выбрать несколько
const PICK_MAX = 100; // сколько сообщений можно выбрать за раз
const PIN_LIST = 20;  // сколько закреплённых сервер отдаёт для полосы сверху (самые новые)

// Удалить сообщения (номера); rights.type: private — галочка «Также удалить для <имя>»; basic — «Удалить для всех»
// (свои или ты админ); super / channel — без галочки
async function msgDelete(ids) {
  const cid = S.cur, rights = S.view?.chat?.rights || {};
  const list = ids.map(msgById).filter(Boolean);
  const n = list.length;
  if (!cid || !n) return null;
  const allMine = list.every((m) => m.out);
  const many = n > 1, nm = chatName(cid);
  const title = many ? `Удалить ${n} ${plural(n, 'сообщение', 'сообщения', 'сообщений')}?` : 'Удалить сообщение?';
  const mine = (many ? 'Сообщения пропадут' : 'Сообщение пропадёт') + ' у тебя — и в Telegram, и в копии Yukogram.';
  const all = (many ? 'Сообщения пропадут' : 'Сообщение пропадёт') + ' у всех в этом чате — и в Telegram, и в копии Yukogram.';
  const gone = many ? ' Вернуть их будет нельзя.' : ' Вернуть его будет нельзя.';
  let q;
  if (rights.type === 'private') q = { title, text: mine + gone, check: `Также удалить для ${nm}`, ok: 'Удалить' };
  else if (rights.type === 'basic') q = { title, text: mine + gone, check: allMine || rights.delete_any ? 'Удалить для всех' : '', ok: 'Удалить' };
  else q = { title, text: all + gone, check: '', ok: 'Удалить' };
  const a = await askDanger(q);
  if (!a) return null;
  const r = await run(() => api(`/api/chats/${enc(cid)}/msgs/delete`, { ids: list.map((m) => Number(m.id)), revoke: !!a.both }));
  if (!r) return null;
  const gotIds = r.ids || list.map((m) => Number(m.id));
  dropMsgs(cid, gotIds);
  if (S.pick && S.cur === cid) pickEnd();
  toast(gotIds.length > 1 ? `Удалено: ${gotIds.length}` : 'Сообщение удалено');
  return r;
}
// Сообщения пропали из чата насовсем (своё удаление или удалили с другого устройства)
function dropMsgs(cid, ids) {
  const gone = new Set(ids.map(String));
  if (S.quote[cid] && gone.has(String(S.quote[cid].id))) quoteDone(cid);
  if (S.msgEdit && S.msgEdit.cid === cid && gone.has(String(S.msgEdit.id))) editEnd();
  const pl = S.pins[cid]?.list;
  if (pl && pl.some((q) => gone.has(String(q.id)))) loadPins(cid);
  if (S.play && S.play.cid === cid && gone.has(S.play.mid)) playerStop();
  if (S.viewer && S.viewer.cid === cid && gone.has(S.viewer.id)) viewerClose();
  if (S.cur !== cid || !S.view) return;
  S.view.messages = S.view.messages.filter((m) => !gone.has(String(m.id)));
  if (S.pick) { for (const id of gone) S.pick.delete(id); if (!S.pick.size) S.pick = null; }
  renderMsgs();
  renderCbar();
  scheduleReloadChats();
}
function onRemoved(ev) { dropMsgs(ev.chat_id, ev.ids || []); }

// ---- закреплённые
async function pinAsk(mid) {
  const cid = S.cur;
  if (!cid) return null;
  const priv = S.view?.chat?.rights?.type === 'private';
  const a = await askDanger(priv
    ? { title: 'Закрепить сообщение?', text: 'Оно будет вверху чата.', check: 'Также закрепить для ' + chatName(cid), checked: true, ok: 'Закрепить', plain: true }
    : { title: 'Закрепить сообщение?', text: 'Оно будет вверху чата у всех участников.', check: 'Уведомить всех', ok: 'Закрепить', plain: true });
  if (!a) return null;
  const body = priv ? { mid: Number(mid), notify: false, both: !!a.both } : { mid: Number(mid), notify: !!a.both, both: true };
  const r = await run(() => api(`/api/chats/${enc(cid)}/msgs/pin`, body), 'Закреплено');
  if (r) { patchMsg(cid, mid, { pinned: true }); loadPins(cid); }
  return r;
}
async function unpinAsk(mid) {
  const cid = S.cur;
  if (!cid) return null;
  const N = S.pins[cid]?.list.length || 0;
  const a = await askDanger({ title: 'Открепить сообщение?', text: 'Оно останется в чате, но уйдёт из закреплённых.',
    check: N > 1 ? `Открепить все (${N >= PIN_LIST ? PIN_LIST + '+' : N})` : '', ok: 'Открепить', plain: true });
  if (!a) return null;
  const all = !!a.both;
  const r = await run(() => api(`/api/chats/${enc(cid)}/msgs/unpin`, { mid: all ? null : Number(mid) }), all ? 'Все сообщения откреплены' : 'Откреплено');
  if (r && S.cur === cid && S.view) {
    for (const m of S.view.messages) if (all || String(m.id) === String(mid)) m.pinned = false;
  }
  if (r) loadPins(cid);
  return r;
}
async function loadPins(cid) {
  let list = [];
  try { list = (await api(`/api/chats/${enc(cid)}/pins`)).pins || []; } catch (e) { list = []; }
  S.pins[cid] = { list, i: 0 };
  if (S.cur === cid) renderPins();
}
function renderPins() {
  const el = $('#pinmsg');
  if (!el) return;
  const cid = S.cur, p = S.pins[cid], list = p?.list || [];
  if (!list.length || S.pinHide[cid] === list[0].id) { el.hidden = true; el.innerHTML = ''; return; }
  const N = list.length, i = Math.min(p.i, N - 1), can = !!S.view?.chat?.rights?.pin;
  const head = N > 1 ? `Закреплённое сообщение #${N - i} из ${N}` : 'Закреплённое сообщение';
  const x = can ? 'Открепить' : 'Скрыть';
  el.innerHTML = `<button class="pm-main" data-act="pin-step" title="Перейти к сообщению">${ICON.pin}<span class="pm-body"><b>${esc(head)}</b><span class="pm-text">${esc(qText(list[i]))}</span></span></button><button class="iconbtn pm-x" data-act="pin-x" title="${x}" aria-label="${x}">${ICON.close}</button>`;
  el.hidden = false;
}
function onPins(ev) {
  if (S.cur !== ev.chat_id || !S.view) return;
  const ids = (ev.ids || []).map(String);
  for (const m of S.view.messages) if (!ids.length ? !ev.pinned : ids.includes(String(m.id))) m.pinned = !!ev.pinned;
  loadPins(ev.chat_id); // закреп виден только в полосе сверху — переписку не перерисовываем
}

// ---- реакции
// Плашки под сообщением: на чужих реакциях — тоже можно нажать, чтобы поставить такую же
function reactsHtml(m) {
  if (Array.isArray(m.reactions) && m.reactions.length) {
    const off = m.deleted || !msgCan(m).react;
    return '<div class="mreacts">' + m.reactions.map((r) => {
      const my = !!r.my, title = my ? 'Твоя реакция — нажми, чтобы убрать' : 'Поставить такую же';
      return `<button class="rchip${my ? ' my' : ''}" type="button" ${off ? 'disabled' : `data-act="react-chip" data-id="${esc(m.id)}" data-e="${esc(r.e)}"`} title="${title}">${esc(emoShow(r.e))} ${esc(r.n)}</button>`;
    }).join('') + '</div>';
  }
  return m.my_reaction ? `<span class="myreact" title="Твоя реакция">${esc(m.my_reaction)}</span>` : '';
}
async function msgReact(mid, emoji) {
  const cid = S.cur, m = msgById(mid);
  if (!cid || !m) return null;
  const e = emoji === m.my_reaction ? '' : emoji;
  const r = await run(() => api(`/api/chats/${enc(cid)}/msgs/react`, { mid: Number(mid), emoji: e }));
  if (r) patchMsg(cid, mid, { reactions: r.reactions, my_reaction: r.my_reaction });
  return r;
}

// ---- выбрать несколько
function pickStart(mid) {
  S.shot = null;
  if (S.msgEdit) editEnd();
  S.pick = new Set([String(mid)]);
  renderMsgs();
  renderCbar();
}
function pickEnd() {
  S.pick = null;
  renderMsgs();
  renderCbar();
}
const pickMsgs = () => (S.pick && S.view ? S.view.messages.filter((m) => S.pick.has(String(m.id))) : []);
function pickBarHtml() {
  const list = pickMsgs(), n = list.length, rights = S.view?.chat?.rights || {};
  const noFwd = list.some((x) => !msgCan(x).forward);
  const noCopy = !!rights.noforwards || !list.some((x) => String(x.text || '').trim());
  const noDel = list.some((x) => !msgCan(x).delete);
  return `<div class="cbar-row shotbar pickbar">${ICON.select}<span>Выбрано: ${n}</span><span class="spacer"></span>
    <button class="btn small" data-act="pick-forward" ${noFwd ? 'disabled title="Здесь запрещено пересылать"' : ''}>Переслать ${n}</button>
    <button class="btn small" data-act="pick-copy" ${noCopy ? 'disabled' : ''}>Копировать</button>
    <button class="btn small danger-text" data-act="pick-delete" ${noDel ? 'disabled title="Некоторые из выбранных удалить нельзя"' : ''}>Удалить ${n}</button>
    <button class="btn small ghost" data-act="pick-end">Отмена</button></div>`;
}

// ---- плеер: голосовые и музыка в пузыре, кружки, гифки и видеостикеры

Object.assign(ICON, {
  play: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M8 5.5v13a1 1 0 0 0 1.5.86l10.5-6.5a1 1 0 0 0 0-1.72L9.5 4.64A1 1 0 0 0 8 5.5z"/></svg>',
  pause: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="6" y="5" width="4.2" height="14" rx="1.2"/><rect x="13.8" y="5" width="4.2" height="14" rx="1.2"/></svg>',
});
const RATES = [1, 1.5, 2];
// Гифка и видеостикер до 8 МБ — целиком в память окна (fetch → blob:): соединение не висит, перерисовка переписки берёт
// тот же ролик. Загрузок сразу — не больше двух (у сервера для них тоже 2), помним 40 последних роликов
const GIF_MAX = 8 * 2 ** 20;
const GIF_LOADS = 2;
const GIF_KEEP = 40;
// gifBlob: "чат:номер" → blob: (порядок — давность: первым забывается самое давнее); gifWait — очередь видимых гифок
// без ролика; gifBusy — что качается сейчас; gifFail — когда не загрузилось (минуту не просим снова)
Object.assign(S, { play: null, rate: RATES.includes(Number(store.get('yk-rate'))) ? Number(store.get('yk-rate')) : 1, gifIO: null,
  gifBlob: new Map(), gifWait: [], gifBusy: new Set(), gifFail: new Map() });

const streamUrl = (cid, id) => `/api/stream/${enc(cid)}/${enc(id)}?token=${enc(window.DV_TOKEN || '')}`;
const rateLabel = () => String(S.rate).replace('.', ',') + '×';

// Проигрыватель голосового и музыки в пузыре
function playerHtml(m) {
  if (!m.id || (m.media !== 'voice' && m.media !== 'audio')) return '';
  const id = esc(m.id), music = m.media === 'audio';
  let main;
  if (music) {
    main = `<div class="vp-title">${esc(m.performer && m.title ? m.performer + ' — ' + m.title : m.title || m.name || 'Аудио')}</div><div class="vp-bar" data-act="vp-seek" data-id="${id}" title="Перемотать"></div>`;
  } else {
    const bars = [];
    for (let i = 0; i < 48; i++) {
      const v = Array.isArray(m.wave) && m.wave.length === 48 ? Number(m.wave[i]) || 0 : 6;
      bars.push(`<i style="height:${Math.max(12, Math.round(v / 31 * 100))}%"></i>`);
    }
    main = `<div class="vwave" data-act="vp-seek" data-id="${id}" title="Перемотать">${bars.join('')}</div>`;
  }
  return `<div class="vplayer${music ? ' music' : ''}" data-mid="${id}"><button class="vp-btn" type="button" data-act="vp-toggle" data-id="${id}" aria-label="Слушать">${ICON.play}</button><div class="vp-main">${main}<div class="vp-meta"><span class="vp-time">${fmtLeft(m.dur || 0)}</span>${m.unheard && !m.out ? '<i class="vdot" title="Не прослушано"></i>' : ''}<button class="vp-rate" type="button" data-act="vp-rate" title="Скорость">${rateLabel()}</button></div></div></div>`;
}
function mediaAttrs(m) {
  if (m.media === 'videonote' && m.id) return ` data-act="round-toggle" data-id="${esc(m.id)}" role="button" tabindex="0" aria-label="Смотреть кружок"`;
  return VW_KINDS.includes(m.media) && m.id ? ` data-act="view-open" data-id="${esc(m.id)}" role="button" tabindex="0" aria-label="Открыть"` : '';
}
function vboxExtra(m) {
  if (m.media === 'videonote') {
    return '<svg class="rring" viewBox="0 0 100 100" aria-hidden="true"><circle cx="50" cy="50" r="48" pathLength="100"/></svg>'
      + (m.unheard && !m.out ? '<b class="vdot" title="Не просмотрено"></b>' : '');
  }
  if (m.media === 'gif' && gifFits(m)) return `<video class="gifv" data-gif="${esc(m.id)}" muted loop playsinline preload="none" disablepictureinpicture aria-hidden="true"></video>`;
  return '';
}
function stickerVideo(m) {
  return m.media === 'sticker' && m.mime === 'video/webm' && gifFits(m)
    ? `<video class="stk gifv" data-gif="${esc(m.id)}" muted loop playsinline preload="none" disablepictureinpicture aria-hidden="true"></video>` : '';
}
// Двигается сама — только та, что целиком поместится в память окна; больше 8 МБ или размер неизвестен — обложка (гифку
// щелчок откроет в окне просмотра)
function gifFits(m) { return Number(m.size) > 0 && Number(m.size) <= GIF_MAX; }

let _pAudio = null, _pVideo = null;
function playerBind(el, kind) {
  const mine = () => S.play && S.play.el === el;
  el.addEventListener('timeupdate', () => { if (mine()) playerSync(); });
  el.addEventListener('play', () => { if (mine()) { S.play.on = true; playerSync(); } });
  el.addEventListener('pause', () => {
    // вынутое из страницы (перерисовали переписку) Chromium останавливает само — это не пауза: возобновит mediaAfterRender
    if (mine() && S.play.want === false) { S.play.on = false; playerSync(); }
  });
  el.addEventListener('ended', () => { if (mine()) playerNext(); });
  el.addEventListener('error', () => {
    if (!mine()) return;
    toast(kind === 'videonote' ? 'Кружок не загрузился — попробуй ещё раз' : 'Не получилось включить — нет связи с Telegram или сообщение удалили');
    playerStop();
  });
}
function playerAudio() {
  if (!_pAudio) {
    _pAudio = document.createElement('audio');
    _pAudio.preload = 'auto';
    document.body.appendChild(_pAudio);
    playerBind(_pAudio, 'audio');
  }
  return _pAudio;
}
function roundVideo() {
  if (!_pVideo) {
    _pVideo = document.createElement('video');
    _pVideo.className = 'rvid';
    _pVideo.playsInline = true;
    _pVideo.preload = 'auto';
    playerBind(_pVideo, 'videonote');
  }
  return _pVideo;
}
const playerDur = (m, el) => (Number.isFinite(el.duration) && el.duration > 0 ? el.duration : (m && m.dur) || 0);
function roundBox(mid) { return document.querySelector(`#msgs .vbox.round[data-id="${CSS.escape(String(mid))}"]`); }
function roundPlace(el, box) {
  const img = box.querySelector('img');
  if (img) img.after(el); else box.prepend(el);
}

function playerStart(mid, frac = 0) {
  const m = msgById(mid);
  if (!m || !S.cur || !['voice', 'audio', 'videonote'].includes(m.media) || !m.id) return;
  playerStop();
  const round = m.media === 'videonote';
  const el = round ? roundVideo() : playerAudio();
  if (round) {
    const box = roundBox(m.id);
    if (box) roundPlace(el, box);
  }
  el.src = streamUrl(S.cur, m.id);
  el.defaultPlaybackRate = el.playbackRate = S.rate; // новый src сбрасывает скорость
  S.play = { cid: S.cur, mid: String(m.id), kind: m.media, el, on: false, want: true };
  if (frac > 0) {
    S.play.onMeta = () => { if (S.play && S.play.el === el) el.currentTime = frac * playerDur(m, el); };
    el.addEventListener('loadedmetadata', S.play.onMeta, { once: true });
  }
  el.play().catch(() => {});
  markHeard(m);
  playerSync();
}
function playerToggle(mid) {
  const p = S.play;
  if (p && p.mid === String(mid)) {
    if (p.el.paused) { p.want = true; p.el.play().catch(() => {}); }
    else { p.want = false; p.el.pause(); }
    return;
  }
  playerStart(mid);
}
function playerSeek(mid, frac) {
  const p = S.play, f = Math.min(1, Math.max(0, Number(frac) || 0));
  if (p && p.mid === String(mid)) {
    const d = playerDur(msgById(mid), p.el);
    if (d) p.el.currentTime = f * d;
    playerSync();
    return;
  }
  playerStart(mid, f);
}
function playerStop() {
  const p = S.play;
  if (!p) return;
  S.play = null;
  if (p.onMeta) p.el.removeEventListener('loadedmetadata', p.onMeta);
  p.el.pause();
  p.el.removeAttribute('src');
  p.el.load(); // соединение закрывается, слот сервера свободен
  if (p.kind === 'videonote') p.el.remove();
  playerSync();
}
function playerNext() {
  const p = S.play;
  const list = S.view?.messages || [];
  if (!p || p.cid !== S.cur) { playerStop(); return; }
  const i = list.findIndex((x) => String(x.id) === p.mid);
  const media = S.state?.settings?.ui_media !== false;
  const nx = i < 0 ? null : list.slice(i + 1).find((x) => x.id && !x.deleted
    && !(x.filtered && !S.unfiltered.has(String(x.id)))
    && (x.media === 'voice' || (x.media === 'videonote' && media)));
  if (nx) playerStart(String(nx.id)); else playerStop();
}
function playerSync() {
  const p = S.play;
  const m = p ? msgById(p.mid) : null;
  const cur = p && m && p.kind !== 'videonote' ? p : null;
  const dur = p && m ? playerDur(m, p.el) : 0;
  const frac = dur ? Math.min(1, Math.max(0, p.el.currentTime / dur)) : 0;
  document.querySelectorAll('#msgs .vplayer[data-mid]').forEach((pl) => {
    const here = cur && pl.dataset.mid === cur.mid;
    const btn = pl.querySelector('.vp-btn');
    const time = pl.querySelector('.vp-time');
    const on = !!(here && cur.on);
    pl.classList.toggle('playing', on);
    if (here) {
      pl.style.setProperty('--p', String(frac));
      const k = Math.floor(frac * 48);
      pl.querySelectorAll('.vwave i').forEach((b, n) => b.classList.toggle('on', n < k));
      if (time) time.textContent = `${fmtLeft(p.el.currentTime || 0)} / ${fmtLeft(dur)}`;
    } else if (pl.style.getPropertyValue('--p') !== '0') {
      pl.style.setProperty('--p', '0');
      pl.querySelectorAll('.vwave i.on').forEach((b) => b.classList.remove('on'));
      const om = msgById(pl.dataset.mid);
      if (time) time.textContent = fmtLeft((om && om.dur) || 0);
    }
    if (btn && btn.dataset.s !== (on ? 'p' : 'l')) {
      btn.dataset.s = on ? 'p' : 'l';
      btn.innerHTML = on ? ICON.pause : ICON.play;
      btn.setAttribute('aria-label', on ? 'Пауза' : 'Слушать');
    }
  });
  document.querySelectorAll('#msgs .vbox.round[data-id]').forEach((box) => {
    const here = !!(p && p.kind === 'videonote' && box.dataset.id === p.mid);
    box.classList.toggle('playing', here);
    const ring = box.querySelector('.rring circle');
    if (ring) ring.style.strokeDashoffset = String(here ? 100 - frac * 100 : 100);
  });
}
function rateNext() {
  S.rate = RATES[(RATES.indexOf(S.rate) + 1) % RATES.length];
  store.set('yk-rate', String(S.rate));
  if (S.play) S.play.el.playbackRate = S.rate;
  document.querySelectorAll('.vp-rate').forEach((b) => { b.textContent = rateLabel(); });
}
function markHeard(m) {
  if (!m || m.out || !m.unheard || !S.cur) return;
  delete m.unheard;
  document.querySelectorAll(`#msgs .b[data-mid="${CSS.escape(String(m.id))}"] .vdot`).forEach((d) => d.remove());
  api(`/api/chats/${enc(S.cur)}/msgs/listened`, { mid: Number(m.id) }).catch(() => {});
}

// Переписку перерисовали: играющий кружок — обратно в новый пузырь, не прерывая звук
function mediaAfterRender() {
  const p = S.play;
  if (p && p.kind === 'videonote' && p.cid === S.cur) {
    const box = roundBox(p.mid);
    if (!box) { playerStop(); return; } // пузыря в новой переписке нет — не держим кружок без окна
    if (p.el.parentNode !== box) {
      roundPlace(p.el, box);
      if (p.want && p.el.paused) p.el.play().catch(() => {}); // Chromium останавливает вынутое из страницы
    }
  }
  playerSync();
  gifWatch();
}

// Гифки и видеостикеры двигаются, пока видны
function gifWatch() {
  if (!S.gifIO) {
    if (typeof IntersectionObserver === 'undefined') return;
    S.gifIO = new IntersectionObserver((list) => list.forEach((en) => gifSeen(en.target, en.isIntersecting)), { threshold: 0.2 });
  }
  document.querySelectorAll('#msgs video.gifv:not([data-watched])').forEach((v) => { v.dataset.watched = '1'; S.gifIO.observe(v); });
}
function gifSeen(v, on) {
  if (!v.isConnected) { S.gifIO?.unobserve(v); gifUnqueue(v); return; }
  v.dataset.seen = on ? '1' : '';
  if (!on) { gifUnqueue(v); v.pause(); return; } // ушла из вида до загрузки — из очереди
  if (S.state?.demo || !S.cur) return; // в демо роликов нет — остаётся обложка
  if (!v.getAttribute('src')) {
    const key = `${S.cur}:${v.dataset.gif}`, url = gifCached(key);
    if (!url) {
      if (Date.now() - (S.gifFail.get(key) || 0) > 60000) gifQueue(v); // не загрузилось только что — обложка
      return;
    }
    v.src = url;
  }
  v.play().catch(() => {});
}
// Ролик из памяти окна; взятый — самый свежий: забывается последним
function gifCached(key) {
  const url = S.gifBlob.get(key);
  if (!url) return '';
  S.gifBlob.delete(key);
  S.gifBlob.set(key, url);
  return url;
}
function gifQueue(v) {
  if (!S.gifWait.includes(v)) S.gifWait.push(v);
  gifPump();
}
function gifUnqueue(v) {
  const i = S.gifWait.indexOf(v);
  if (i >= 0) S.gifWait.splice(i, 1);
}
function gifPump() {
  while (S.gifBusy.size < GIF_LOADS && S.gifWait.length) {
    const v = S.gifWait.shift();
    if (!v.isConnected || v.dataset.seen !== '1' || !S.cur) continue;
    const key = `${S.cur}:${v.dataset.gif}`;
    if (S.gifBlob.has(key)) gifSeen(v, true);
    else if (!S.gifBusy.has(key)) gifLoad(key); // её уже качают — получит ролик, когда докачается
  }
}
// Ролик целиком (до GIF_MAX) — в blob:. Ушла гифка из вида, пока качалась, — ролик всё равно ложится в память
async function gifLoad(key) {
  S.gifBusy.add(key);
  const i = key.lastIndexOf(':'), cid = key.slice(0, i), id = key.slice(i + 1);
  let url = '';
  try {
    const r = await fetch(streamUrl(cid, id));
    const n = Number(r.headers.get('content-length')) || 0;
    if (r.ok && n > 0 && n <= GIF_MAX) {
      const b = await r.blob();
      if (b.size > 0 && b.size <= GIF_MAX) url = URL.createObjectURL(b);
    } else r.body?.cancel().catch(() => {});
  } catch (_) { /* нет связи или сообщение удалили — остаётся обложка */ }
  S.gifBusy.delete(key);
  if (url) { S.gifFail.delete(key); gifKeep(key, url, cid, id); } else S.gifFail.set(key, Date.now());
  gifPump();
}
function gifKeep(key, url, cid, id) {
  S.gifBlob.set(key, url);
  if (S.cur === cid) {
    for (const v of $$(`#msgs video.gifv[data-gif="${CSS.escape(id)}"]`)) {
      if (v.dataset.seen === '1' && !v.getAttribute('src')) gifSeen(v, true);
    }
  }
  // больше GIF_KEEP — забываем самые давние; что сейчас видно (в переписке или в окне просмотра) — не трогаем
  const inUse = new Set($$('#msgs video.gifv[data-seen="1"], #viewmodal video').map((v) => v.getAttribute('src')));
  for (const [k, u] of S.gifBlob) {
    if (S.gifBlob.size <= GIF_KEEP) break;
    if (k === key || inUse.has(u)) continue;
    S.gifBlob.delete(k);
    gifForget(u);
  }
}
// Забытый ролик: у гифок в переписке — снова обложка (станет видна — загрузится заново), сам blob: освобождается
function gifForget(url) {
  for (const v of $$('#msgs video.gifv')) {
    if (v.getAttribute('src') !== url) continue;
    v.pause();
    v.removeAttribute('src');
    v.load();
    v.classList.remove('on');
  }
  URL.revokeObjectURL(url);
}
document.addEventListener('playing', (e) => {
  if (e.target.classList?.contains('gifv')) e.target.classList.add('on');
}, true);
document.addEventListener('keydown', (e) => {
  if ((e.key !== 'Enter' && e.key !== ' ') || e.ctrlKey || e.altKey) return;
  const t = e.target;
  const act = t.matches?.('[data-act="round-toggle"], [data-act="view-open"]') ? t.dataset.act : '';
  if (!act) return;
  e.preventDefault();
  ACT[act]?.(t, e);
});

// ---- просмотр фото и видео
Object.assign(S, { viewer: null });
const vwFit = (w, h, W, H) => Math.min(1, W / w, H / h);
// точка (px, py) сцены остаётся под курсором
const vwZoomAt = (z, px, py, ns) => ({ s: ns, x: px - (px - z.x) * ns / z.s, y: py - (py - z.y) * ns / z.s });
// меньше сцены — по центру, больше — без пустых краёв
function vwClamp(z, w, h, W, H) {
  const cw = w * z.s, ch = h * z.s;
  return { s: z.s, x: cw <= W ? (W - cw) / 2 : Math.min(0, Math.max(W - cw, z.x)),
    y: ch <= H ? (H - ch) / 2 : Math.min(0, Math.max(H - ch, z.y)) };
}
const VW_KINDS = ['photo', 'video', 'gif'];
function labelAct(m) {
  return S.state?.settings?.ui_media === false && m.id && !m.deleted && VW_KINDS.includes(m.media)
    ? ` data-act="view-open" data-id="${esc(m.id)}" role="button" tabindex="0" aria-label="Открыть"` : '';
}
// Листание ← / → — фото и видео; гифка открывается одна, без листания (как в Telegram Desktop)
function viewItems() {
  return (S.view?.messages || []).filter((m) => m.id && !(m.filtered && !S.unfiltered.has(String(m.id)))
    && ((m.media === 'photo' && (!m.deleted || m.saved_photo)) || (m.media === 'video' && !m.deleted)));
}
function vwStopVideo() {
  const v = $('#viewmodal video');
  if (!v) return;
  v.pause();
  v.removeAttribute('src');
  v.load();
}
function viewerOpen(mid) {
  if (S.viewer || !msgById(mid)) return;
  playerStop();
  S.viewer = { cid: S.cur, id: String(mid), z: null, drag: null, dragged: false, loading: false,
    alone: !viewItems().some((x) => String(x.id) === String(mid)) };
  renderViewer();
}
function viewerClose() {
  if (!S.viewer) return;
  vwStopVideo();
  S.viewer = null;
  closeModal($('#viewmodal'));
}
function viewerBarHtml(m) {
  const who = m.out ? 'Ты' : (m.who || chatName(S.viewer ? S.viewer.cid : S.cur));
  const cap = String(m.text || '').trim() ? `<p class="vw-cap">${esc(m.text)}</p>` : '';
  return `<div class="vw-info"><b class="vw-who">${esc(who)}</b><span class="vw-when">${fullTime(m.t)}${m.deleted ? ' · удалено' : ''}</span>${cap}</div>`
    + `<div class="vw-acts">${vwDl(m)}<button class="btn small" data-act="vw-jump">Показать в чате</button>`
    + `${msgCan(m).forward ? '<button class="btn small" data-act="vw-forward">Переслать</button>' : ''}</div>`;
}
function vwNav(items) {
  const i = items.findIndex((x) => String(x.id) === S.viewer.id);
  const first = i <= 0, last = i < 0 || i >= items.length - 1;
  const more = S.view?.more !== false;
  return { i, prevHidden: S.viewer.alone || (first && !more), nextHidden: S.viewer.alone || last,
    spin: S.viewer.loading };
}
function vwButtons() {
  const host = $('#viewmodal');
  if (!host || !S.viewer) return;
  const n = vwNav(viewItems());
  const p = host.querySelector('.vw-nav.prev'), x = host.querySelector('.vw-nav.next');
  if (p) { p.hidden = n.prevHidden; p.innerHTML = n.spin ? '<span class="spin"></span>' : '‹'; }
  if (x) x.hidden = n.nextHidden;
}
function renderViewer() {
  const V = S.viewer, m = V && msgById(V.id);
  if (!m) { viewerClose(); return; }
  V.msg = m; // «Скачать» в окне работает и когда чат уже сменили
  if (S.play) playerStop();
  vwStopVideo();
  const items = viewItems();
  const n = vwNav(items);
  const url = (id) => `${photoUrl(V.cid, id)}&full=1`;
  let att;
  if (m.media === 'photo') att = `<img class="vw-img" alt="" draggable="false" data-act="vw-zoom" src="${url(m.id)}">`;
  else if (S.state?.demo) att = '<p class="vw-err">В демо видео не проигрывается</p>';
  else if (m.media === 'gif') att = `<video class="vw-video" autoplay loop muted playsinline src="${esc(gifCached(`${V.cid}:${m.id}`) || streamUrl(V.cid, m.id))}"></video>`; // уже в памяти окна — без нового запроса
  else att = `<video class="vw-video" controls autoplay playsinline src="${streamUrl(V.cid, m.id)}"></video>`;
  const host = modalHost('viewmodal', 'viewmodal');
  host.innerHTML = '<div class="sm-back vw-back" data-act="vw-back"></div>'
    + `<div class="vw-stage" data-act="vw-back">${att}</div>`
    + `<button class="vw-nav prev" data-act="vw-prev" title="Предыдущее (←)" aria-label="Предыдущее"${n.prevHidden ? ' hidden' : ''}>‹</button>`
    + `<button class="vw-nav next" data-act="vw-next" title="Следующее (→)" aria-label="Следующее"${n.nextHidden ? ' hidden' : ''}>›</button>`
    + `<button class="iconbtn vw-x" data-act="vw-close" title="Закрыть (Esc)" aria-label="Закрыть">${ICON.close}</button>`
    + `<div class="vw-bar">${viewerBarHtml(m)}</div>`;
  if (!host.contains(document.activeElement)) host.querySelector('.vw-x')?.focus({ preventScroll: true });
  const stage = host.querySelector('.vw-stage');
  const img = stage.querySelector('img.vw-img');
  if (img) {
    img.addEventListener('load', () => { if (S.viewer === V && V.id === String(m.id)) { V.z = null; vwApply(); } });
    img.addEventListener('error', () => { stage.innerHTML = '<p class="vw-err">Фото не загрузилось</p>'; });
  }
  const vid = stage.querySelector('video.vw-video');
  if (vid) {
    vid.addEventListener('error', () => {
      stage.innerHTML = `<p class="vw-err">${S.state?.demo ? 'В демо видео не проигрывается' : 'Видео не проигрывается в окне — скачай его и открой в плеере'}</p>`;
    });
  }
  if (!V.alone && n.i >= 0) {
    for (const k of [n.i - 1, n.i + 1]) if (items[k] && items[k].media === 'photo') new Image().src = url(items[k].id);
  }
}
async function viewerGo(step) {
  const V = S.viewer;
  if (!V || V.alone || V.loading) return;
  let items = viewItems();
  let i = items.findIndex((x) => String(x.id) === V.id);
  if (i === 0 && step < 0 && S.view?.more !== false) {
    V.loading = true;
    vwButtons();
    try { await loadOlder(); } finally { V.loading = false; }
    if (S.viewer !== V) return;
    items = viewItems();
    i = items.findIndex((x) => String(x.id) === V.id);
  }
  const nb = items[i + step];
  if (i < 0 || !nb) { vwButtons(); return; }
  V.id = String(nb.id);
  V.z = null;
  renderViewer();
}
function vwSize() {
  const img = $('#viewmodal .vw-img'), st = $('#viewmodal .vw-stage');
  if (!img || !st || !img.naturalWidth) return null;
  return { img, w: img.naturalWidth, h: img.naturalHeight, W: st.clientWidth, H: st.clientHeight, st };
}
function vwApply() {
  const V = S.viewer, d = V && vwSize();
  if (!d) return;
  const f = vwFit(d.w, d.h, d.W, d.H);
  V.fs = f;
  V.z = vwClamp(V.z || { s: f, x: 0, y: 0 }, d.w, d.h, d.W, d.H);
  d.img.style.transform = `translate(${V.z.x}px, ${V.z.y}px) scale(${V.z.s})`;
  d.img.classList.toggle('big', V.z.s > f + 1e-6);
}
function vwClick(e) {
  const V = S.viewer, d = V && vwSize();
  if (!d) return;
  if (V.dragged) { V.dragged = false; return; }
  if (!V.z) vwApply();
  const f = vwFit(d.w, d.h, d.W, d.H);
  if (V.z.s > f + 1e-6) V.z = null;
  else {
    const r = d.st.getBoundingClientRect();
    V.z = vwZoomAt(V.z, e.clientX - r.left, e.clientY - r.top, f < 1 ? 1 : 2);
  }
  vwApply();
}
document.addEventListener('wheel', (e) => {
  const st = e.target.closest?.('#viewmodal .vw-stage');
  const V = S.viewer, d = st && V && vwSize();
  if (!d) return;
  e.preventDefault();
  if (!V.z) vwApply();
  const f = vwFit(d.w, d.h, d.W, d.H);
  const ns = Math.min(8, Math.max(Math.min(f, 1), e.deltaY < 0 ? V.z.s * 1.25 : V.z.s / 1.25));
  if (ns === V.z.s) return;
  const r = d.st.getBoundingClientRect();
  V.z = vwZoomAt(V.z, e.clientX - r.left, e.clientY - r.top, ns);
  vwApply();
}, { passive: false });
document.addEventListener('pointerdown', (e) => {
  const V = S.viewer, d = V && e.target.closest?.('#viewmodal .vw-img') && vwSize();
  if (!d || e.button !== 0) return;
  V.dragged = false;
  if (!V.z) vwApply();
  if (d.w * V.z.s <= d.W && d.h * V.z.s <= d.H) return;
  V.drag = { x: e.clientX, y: e.clientY, zx: V.z.x, zy: V.z.y };
  try { d.img.setPointerCapture(e.pointerId); } catch (_) { /* не страшно */ }
});
document.addEventListener('pointermove', (e) => {
  const V = S.viewer;
  if (!V || !V.drag) return;
  const dx = e.clientX - V.drag.x, dy = e.clientY - V.drag.y;
  if (Math.abs(dx) > 4 || Math.abs(dy) > 4) V.dragged = true;
  if (!V.dragged) return;
  V.z = { s: V.z.s, x: V.drag.zx + dx, y: V.drag.zy + dy };
  vwApply();
});
document.addEventListener('pointerup', () => { if (S.viewer) S.viewer.drag = null; });
document.addEventListener('pointercancel', () => { if (S.viewer) S.viewer.drag = null; });
window.addEventListener('resize', () => {
  const V = S.viewer;
  if (!V || !V.z) return;
  if (Math.abs(V.z.s - (V.fs || 0)) < 1e-6) V.z = null;
  vwApply();
});
document.addEventListener('keydown', (e) => {
  if (!S.viewer || !$('#viewmodal:not(.closing)')) return;
  if ($('#ctxmenu') || S.askDone || S.danger || $('#fwdmodal') || $('#dgrmodal') || $('#fcmodal') || $('#profmodal') || S.protOpen || S.limOpen) return;
  if (e.key !== 'Escape' && e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
  e.preventDefault(); e.stopImmediatePropagation();
  if (e.key === 'Escape') viewerClose(); else viewerGo(e.key === 'ArrowLeft' ? -1 : 1);
});

// ---- скачать: кнопки, ход, отмена, вопрос про опасные, «Показать в папке»
// S.dl: "чат:номер" → {got, total, name, run} (идёт) или {done, name, path} (готово)
const SAVE_KINDS = new Set(['photo', 'video', 'voice', 'audio', 'file', 'gif', 'videonote']);
Object.assign(S, { dl: {}, dlSeq: {} }); // dlSeq: сколько итогов скачивания пришло по ключу

const dlKey = (cid, id) => `${cid}:${id}`;
function dlPct(d) { return d && d.total ? Math.min(100, Math.floor((d.got / d.total) * 100)) : 0; }
function dangerAsk(name, title) {
  return { title: 'Это похоже на вирус', text: `Антивирус Yukogram считает «${dlShowName(name)}» опасным: ${title}. Всё равно скачать? Сам Yukogram его не откроет.`, ok: 'Всё равно скачать' };
}
// Рискованное, которое антивирус проверить не смог (Telegram просит подождать, нет связи, проверка сломалась), — не молча
function uncheckedAsk(why) {
  return { title: 'Файл не проверен', text: `Проверить файл антивирусом не вышло: ${why}. Всё равно скачать?`, ok: 'Всё равно скачать' };
}
// Имя в вопросе — как на диске (downloads.safe_name): без управляющих знаков и знаков направления текста — с U+202E
// перед «gpj.scr» имя «фото…gpj.scr» выглядело бы как «фотоrcs.jpg»
function dlShowName(name) { return String(name || '').replace(/[\x00-\x1f\u200e\u200f\u202a-\u202e\u2066-\u2069]/g, '') || 'файл'; }
// Разметка — без пробелов и переводов строк между тегами: у пузыря white-space: pre-wrap
function dlBtn(m) {
  if (!m || m.media !== 'file' || !m.id || !msgCan(m).save) return '';
  const key = dlKey(S.cur, m.id), k = esc(key), d = S.dl[key];
  if (d && d.run) return `<button class="fdl run" type="button" data-act="dl-cancel" data-id="${esc(m.id)}" data-dl="${k}" title="Отменить скачивание" aria-label="Отменить скачивание"><b>${dlPct(d)} %</b>${ICON.close}</button>`;
  if (d && d.done && d.path) return `<button class="fdl ok" type="button" data-act="dl-show" data-path="${esc(d.path)}" data-dl="${k}" title="Сохранено: ${esc(d.name)} — показать в папке">✓</button>`;
  return `<button class="fdl" type="button" data-act="media-save" data-id="${esc(m.id)}" data-dl="${k}" title="Скачать в «Загрузки\\Yukogram»" aria-label="Скачать файл">${ICON.download}</button>`;
}
function dlPill(m) {
  if (!m || !m.id || m.media === 'file') return '';
  const key = dlKey(S.cur, m.id), d = S.dl[key];
  if (!d || !d.run) return '';
  return `<div class="dlpill" data-dl="${esc(key)}">Скачиваю ${dlPct(d)} % · <button class="linkbtn" type="button" data-act="dl-cancel" data-id="${esc(m.id)}">Отмена</button></div>`;
}
function vwDl(m) {
  if (!m || !m.id) return '';
  const key = dlKey(S.viewer ? S.viewer.cid : S.cur, m.id), d = S.dl[key];
  if (d && d.run) return `<span class="vw-dl" data-dl="${esc(key)}">Скачиваю ${dlPct(d)} % <button class="linkbtn" type="button" data-act="dl-cancel" data-id="${esc(m.id)}">Отмена</button></span>`;
  if (msgCan(m).save || (m.deleted && m.saved_photo)) return `<button class="btn small vw-dl" type="button" data-act="media-save" data-id="${esc(m.id)}" data-dl="${esc(key)}">${ICON.download} Скачать</button>`;
  return '';
}
// Чат и сообщение для скачивания: у открытого окна просмотра — его (оно может показывать сообщение не из S.view)
function dlTarget(mid) {
  const V = S.viewer;
  if (V && String(V.id) === String(mid)) return { cid: V.cid, m: (S.cur === V.cid && msgById(mid)) || V.msg || null };
  return { cid: S.cur, m: msgById(mid) };
}
// Ход меняет только свои кнопки на месте: пузырь целиком не перерисовывается (гифка и кружок не сбрасываются)
function dlSync(key) {
  const i = key.lastIndexOf(':'), cid = key.slice(0, i), id = key.slice(i + 1);
  const m = S.cur === cid ? msgById(id) : null, V = S.viewer;
  const vm = V && V.cid === cid && String(V.id) === id ? (m || V.msg || null) : null;
  for (const el of $$(`[data-dl="${CSS.escape(key)}"]`)) {
    const vw = el.classList.contains('vw-dl');
    const h = vw ? (vm ? vwDl(vm) : '') : !m ? '' : el.classList.contains('fdl') ? dlBtn(m) : dlPill(m);
    if (!h) { el.remove(); continue; }
    const t = document.createElement('template');
    t.innerHTML = h;
    el.replaceWith(t.content.firstElementChild);
  }
}
async function mediaSave(mid, sure = false) {
  const { cid, m } = dlTarget(mid);
  if (!cid || !m) return;
  const key = dlKey(cid, m.id), seq = S.dlSeq[key] || 0;
  if (m.media === 'file' && !sure) {
    const b = fcBadge(m);
    if (b && b.status === 'danger') {
      if (!(await askDanger(dangerAsk(m.file?.name || 'файл', b.title || 'в нём найдены признаки вируса')))) return;
      sure = true;
    }
  }
  // вопросы и повтор — про тот же чат и то же сообщение: пока ждал ответа, окно могли переключить на другой чат
  let r, unchecked = false;
  for (;;) {
    try { r = await api(`/api/chats/${enc(cid)}/msgs/download`, { mid: Number(mid), sure, unchecked }); } catch (e) { toast(e.message, 'err'); return; }
    if (r.danger && !sure) {
      if (!(await askDanger(dangerAsk(r.danger.name || 'файл', r.danger.title || 'в нём найдены признаки вируса')))) return;
      sure = true;
    } else if (r.unchecked && !sure && !unchecked) {
      if (!(await askDanger(uncheckedAsk(r.unchecked.why || 'ошибка')))) return;
      unchecked = true; // согласие — только на непроверенное: найдёт проверка опасное — спросит снова
    } else break;
  }
  if (!r.job) return;
  // событие могло прийти раньше ответа: итог (S.dlSeq вырос) или ход уже записаны — их не затираем
  if ((S.dlSeq[key] || 0) === seq && !(S.dl[key] && S.dl[key].run)) S.dl[key] = { got: 0, total: r.total || 0, name: r.name, run: true };
  if (S.cur === cid) { const cm = msgById(m.id); if (cm) redrawMsg(cm); }
  dlSync(key);
}
function dlCancel(mid) { return run(() => api(`/api/chats/${enc(dlTarget(mid).cid)}/msgs/download_cancel`, { mid: Number(mid) })); }
function toastAct(text, label, act, data = {}) {
  const el = document.createElement('div');
  el.className = 'toast act';
  const sp = document.createElement('span');
  sp.textContent = text;
  const b = document.createElement('button');
  b.className = 'btn small';
  b.dataset.act = act;
  for (const [k, v] of Object.entries(data)) b.dataset[k] = String(v);
  b.textContent = label;
  el.append(sp, b);
  $('#toasts').append(el);
  el.style.setProperty('--life', '9000ms');
  setTimeout(() => el.classList.add('out'), 9000);
  setTimeout(() => el.remove(), 9450);
}
function onDownload(ev) {
  const cid = String(ev.chat_id), key = dlKey(cid, ev.id);
  if (!ev.done) {
    S.dl[key] = { got: ev.got || 0, total: ev.total || 0, name: ev.name, run: true };
    dlSync(key);
    return;
  }
  S.dlSeq[key] = (S.dlSeq[key] || 0) + 1;
  if (ev.path) {
    S.dl[key] = { done: true, name: ev.name, path: ev.path };
    toastAct(`Сохранено: ${ev.name}`, 'Показать в папке', 'dl-show', { path: ev.path });
  } else {
    delete S.dl[key];
    if (ev.cancelled) toast('Скачивание отменено');
    else toast(`Не скачалось «${ev.name}»: ${ev.error || 'ошибка'}`, 'err');
  }
  const m = S.cur === cid ? msgById(ev.id) : null;
  if (m) redrawMsg(m);
  dlSync(key);
}
function downloadsDirHtml() {
  return `<div class="datadir"><span class="lbl">Папка загрузок</span><code>${esc((S.state && S.state.downloads_dir) || '')}</code><button class="btn small" data-act="downloads-open">Открыть</button></div><p class="help">Сюда Yukogram сохраняет фото, видео, голосовые и файлы по кнопке «Скачать». Сам он их не открывает.</p>`;
}

// ------------------------------------------------------------------ опросы

Object.assign(ICON, {
  poll: '<svg viewBox="0 0 24 24"><path d="M5 20V10M12 20V4M19 20v-7"/></svg>',
  undo: '<svg viewBox="0 0 24 24"><path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/></svg>',
});
// pollPick: «чат:номер» → Set выбранных вариантов (несколько ответов); pollBusy: у каких опросов голос в пути;
// pollForm: окно «Новый опрос» (или null)
Object.assign(S, { pollPick: {}, pollBusy: new Set(), pollForm: null });
const pollKey = (cid, id) => `${cid}:${id}`;

const pollShow = (p) => !!(p && (p.voted || p.closed));
function pollLabel(p) {
  return p.quiz ? (p.anon ? 'Анонимная викторина' : 'Викторина') : (p.anon ? 'Анонимный опрос' : 'Опрос');
}
function pollFoot(p) {
  const n = Number(p.total) || 0;
  let t = p.quiz
    ? (n ? `${fmtNum(n)} ${plural(n, 'ответ', 'ответа', 'ответов')}` : 'Пока никто не ответил')
    : (n ? `${fmtNum(n)} ${plural(n, 'голос', 'голоса', 'голосов')}` : 'Пока никто не голосовал');
  if (p.closed) t += p.quiz ? ' · викторина закрыта' : ' · опрос закрыт';
  return t;
}
// Без пробелов и переводов строк между тегами: у пузыря white-space: pre-wrap
function pollHtml(m) {
  if (m.media !== 'poll' || !m.poll || !m.id || m.deleted) return '';
  const p = m.poll, id = esc(m.id), key = pollKey(S.cur, m.id), busy = S.pollBusy.has(key);
  const picks = S.pollPick[key] || new Set(), show = pollShow(p), dis = busy ? ' disabled' : '';
  const opts = (p.opts || []).map((o, i) => {
    if (show) {
      const pct = Math.max(0, Math.min(100, Number(o.pct) || 0));
      const cls = `${o.chosen ? ' mine' : ''}${p.quiz && o.correct ? ' right' : ''}${p.quiz && o.chosen && !o.correct ? ' wrong' : ''}`;
      return `<div class="popt res${cls}"><span class="ppct">${pct}%</span><span class="pt">${esc(o.text)}${o.chosen ? '<b class="pmark">✓</b>' : ''}</span><i class="pbar" style="width:${pct}%"></i></div>`;
    }
    if (p.multi) return `<label class="popt pick"><input type="checkbox" data-poll-pick="${id}" value="${i}"${picks.has(i) ? ' checked' : ''}${dis}><span class="pt">${esc(o.text)}</span></label>`;
    return `<button class="popt vote" type="button" data-act="poll-vote" data-id="${id}" data-i="${i}"${dis}><span class="pt">${esc(o.text)}</span></button>`;
  }).join('');
  const go = !show && p.multi
    ? `<button class="btn small primary poll-go" type="button" data-act="poll-go" data-id="${id}"${!picks.size || busy ? ' disabled' : ''}>${busy ? '<span class="spin"></span>' : ''}Голосовать</button>` : '';
  const sol = show && p.quiz && p.solution ? `<div class="poll-sol">💡 ${esc(p.solution)}</div>` : '';
  const spin = busy && !p.multi ? '<span class="spin"></span> ' : '';
  return `<div class="poll${show ? ' res' : ''}" data-poll="${id}"><div class="poll-q">${esc(p.q)}</div><div class="poll-sub"${p.anon ? '' : ' title="Кто как голосовал, видят все участники"'}>${esc(pollLabel(p))}</div>${opts}${go}${sol}<div class="poll-foot">${spin}${esc(pollFoot(p))}</div></div>`;
}

// ---- голос: по номеру варианта (байты вариантов в окно не приходят)
async function pollVote(mid, picks) {
  const cid = S.cur, m = msgById(mid);
  if (!m || !m.poll) return;
  const key = pollKey(cid, m.id);
  if (S.pollBusy.has(key)) return;
  S.pollBusy.add(key);
  redrawMsg(m);
  try {
    const r = await api(`/api/chats/${enc(cid)}/msgs/vote`, { mid: Number(mid), options: picks });
    delete S.pollPick[key];
    patchMsg(cid, mid, { poll: r.poll });
  } catch (e) {
    toast(e.message, 'err');
  } finally {
    S.pollBusy.delete(key);
    if (S.cur === cid) { const m2 = msgById(mid); if (m2) redrawMsg(m2); }
  }
}
async function pollRetract(mid) {
  const cid = S.cur;
  const r = await run(() => api(`/api/chats/${enc(cid)}/msgs/vote_retract`, { mid: Number(mid) }));
  if (r && r.poll) patchMsg(cid, mid, { poll: r.poll });
}
// Галочка в опросе с несколькими ответами: пузырь не перерисовываем — только «Голосовать» серая или нет
document.addEventListener('change', (e) => {
  const t = e.target, id = t.dataset?.pollPick;
  if (id === undefined) return;
  const key = pollKey(S.cur, id), set = S.pollPick[key] || (S.pollPick[key] = new Set());
  const i = Number(t.value);
  if (t.checked) set.add(i); else set.delete(i);
  const go = t.closest('.poll')?.querySelector('[data-act="poll-go"]');
  if (go) go.disabled = !set.size || S.pollBusy.has(key);
});

// ---- новый опрос: меню у 📎 и окно «Новый опрос»
const pollAllowed = () => canSendHere() && (S.view.chat.kind !== 'private' || !!S.view.chat.bot);
function attachMenu(a) {
  if ($('#ctxmenu[data-attach]')) { closeMenu(); return; }
  const r = a.getBoundingClientRect();
  const m = popMenu(r.left, r.top - 4, `<button class="ctx-item ic" role="menuitem" data-act="attach-file">${ICON.clip}<span>Фото, видео или файл</span></button><button class="ctx-item ic" role="menuitem" data-act="poll-new">${ICON.poll}<span>Опрос</span></button>`);
  m.dataset.attach = '1';
  m.style.top = Math.max(8, r.top - m.offsetHeight - 4) + 'px';
}
function openPollForm() {
  if (!pollAllowed()) { toast('Здесь опрос не отправить', 'err'); return; }
  S.pollForm = { cid: S.cur, q: '', opts: ['', ''], anon: true, multi: false, quiz: false, right: null, sol: '', busy: false,
    channel: S.view.chat.kind === 'channel' };
  renderPollForm();
  $('#pf-q')?.focus();
}
function renderPollForm() {
  const f = S.pollForm;
  if (!f) return;
  const ae = document.activeElement;
  const keep = ae && $('#pollmodal')?.contains(ae) ? (ae.id ? '#' + ae.id : ae.dataset?.pfOpt !== undefined ? `[data-pf-opt="${ae.dataset.pfOpt}"]` : '') : '';
  const m = modalHost('pollmodal');
  const q = quoteFor(f.cid), qm = q != null && f.cid === S.cur ? quoteOf(msgById(q)) : null;
  const rows = f.opts.map((t, i) => `<div class="pf-opt">${f.quiz ? `<input type="radio" name="pf-right" data-pf-right="${i}" aria-label="Правильный ответ"${f.right === i ? ' checked' : ''}>` : ''}<input class="inp" data-pf-opt="${i}" maxlength="100" placeholder="Вариант ${i + 1}" value="${esc(t)}">${f.opts.length > 2 ? `<button class="iconbtn" data-act="pf-rm" data-i="${i}" aria-label="Убрать вариант">${ICON.close}</button>` : ''}</div>`).join('');
  m.innerHTML = `<div class="sm-back" data-act="poll-close"></div>
    <div class="sm-panel poll-panel" role="dialog" aria-label="Новый опрос">
      <header class="sm-head"><b>Новый опрос</b><span class="spacer"></span>
        <button class="iconbtn" data-act="poll-close" aria-label="Закрыть">${ICON.close}</button></header>
      <div class="sheet-body">
        <div><div class="lbl">Вопрос</div><input class="inp" id="pf-q" maxlength="255" placeholder="Задай вопрос" value="${esc(f.q)}"></div>
        <div><div class="lbl">Варианты ответа</div>${rows}${f.opts.length < 10
    ? '<button class="linkbtn pf-add" data-act="pf-add">+ Добавить вариант</button>' : '<p class="help">Вариантов — не больше 10</p>'}</div>
        <label class="sheet-opt"><input type="checkbox" id="pf-anon"${f.channel || f.anon ? ' checked' : ''}${f.channel ? ' disabled' : ''}><span>Анонимный<em>${f.channel ? 'в канале опрос всегда анонимный' : 'никто не увидит, кто как голосовал'}</em></span></label>
        <label class="sheet-opt"><input type="checkbox" id="pf-multi"${f.multi && !f.quiz ? ' checked' : ''}${f.quiz ? ' disabled' : ''}><span>Несколько ответов<em>можно выбрать больше одного</em></span></label>
        <label class="sheet-opt"><input type="checkbox" id="pf-quiz"${f.quiz ? ' checked' : ''}><span>Викторина<em>один правильный ответ — отметь его кружком</em></span></label>
        ${f.quiz ? `<div><div class="lbl">Объяснение (необязательно)</div><textarea class="inp" id="pf-sol" maxlength="200" rows="2" placeholder="Покажется после ответа">${esc(f.sol)}</textarea></div>` : ''}
        ${qm ? `<p class="help">Уйдёт ответом: ${esc(qWho(qm))} — «${esc(qText(qm))}»</p>` : ''}
      </div>
      <footer class="sheet-foot"><span class="spacer"></span>
        <button class="btn ghost" data-act="poll-close">Отмена</button>
        <button class="btn primary" data-act="pf-send"${f.busy ? ' disabled' : ''}>${f.busy ? 'Отправляю…' : 'Отправить'}</button></footer>
    </div>`;
  if (keep) { const el = $(keep, m); if (el) { el.focus(); if (el.setSelectionRange && el.value) el.setSelectionRange(el.value.length, el.value.length); } }
}
function pollFormBody(f) {
  const options = [], at = {};
  (f.opts || []).forEach((t, i) => { const s = String(t || '').trim(); if (s) { at[i] = options.length; options.push(s); } });
  const quiz = !!f.quiz;
  const correct = quiz && f.right != null && at[f.right] !== undefined ? at[f.right] : null;
  return { question: String(f.q || '').trim(), options, anonymous: f.channel ? true : !!f.anon, multiple: !quiz && !!f.multi,
    quiz, correct, solution: quiz ? String(f.sol || '').trim() : '' };
}
function pollFormCheck(b) {
  if (!b.question) return 'Напиши вопрос';
  if (b.options.length < 2) return 'Нужно хотя бы два варианта ответа';
  if (b.quiz && b.correct == null) return 'Выбери правильный ответ';
  return '';
}
async function pollFormSend() {
  const f = S.pollForm;
  if (!f || f.busy) return;
  const body = pollFormBody(f), bad = pollFormCheck(body);
  if (bad) { toast(bad, 'err'); return; }
  const reply = replyToNow(f.cid);
  f.busy = true;
  renderPollForm();
  try {
    await api(`/api/chats/${enc(f.cid)}/poll`, { ...body, reply_to: reply });
  } catch (e) {
    toast(e.message, 'err');
    f.busy = false;
    if (S.pollForm === f) renderPollForm();
    return;
  }
  quoteSent(f.cid, reply);
  pollFormClose();
}
function pollFormClose() {
  S.pollForm = null;
  closeModal($('#pollmodal'));
}
document.addEventListener('input', (e) => {
  const f = S.pollForm, t = e.target;
  if (!f || !t.closest?.('#pollmodal')) return;
  if (t.id === 'pf-q') f.q = t.value;
  else if (t.id === 'pf-sol') f.sol = t.value;
  else if (t.dataset.pfOpt !== undefined) f.opts[Number(t.dataset.pfOpt)] = t.value;
});
document.addEventListener('change', (e) => {
  const f = S.pollForm, t = e.target;
  if (!f || !t.closest?.('#pollmodal')) return;
  if (t.dataset.pfRight !== undefined) f.right = Number(t.dataset.pfRight);
  else if (t.id === 'pf-anon') f.anon = t.checked;
  else if (t.id === 'pf-multi') f.multi = t.checked;
  else if (t.id === 'pf-quiz') { f.quiz = t.checked; if (t.checked) f.multi = false; renderPollForm(); }
});
document.addEventListener('keydown', (e) => {
  const f = S.pollForm, t = e.target;
  if (!f || !$('#pollmodal:not(.closing)') || S.askDone || $('#ctxmenu') || e.isComposing) return;
  const stop = () => { e.preventDefault(); e.stopImmediatePropagation(); };
  if (e.key === 'Escape') { stop(); pollFormClose(); return; }
  if (e.key !== 'Enter') return;
  if (e.ctrlKey || e.metaKey) { stop(); pollFormSend(); return; }
  if (t.id === 'pf-q') { stop(); $('[data-pf-opt="0"]')?.focus(); }
  else if (t.dataset?.pfOpt !== undefined) {
    stop();
    const i = Number(t.dataset.pfOpt);
    if (i + 1 < f.opts.length) $(`[data-pf-opt="${i + 1}"]`)?.focus();
    else if (f.opts.length < 10) { f.opts.push(''); renderPollForm(); $(`[data-pf-opt="${f.opts.length - 1}"]`)?.focus(); }
  }
});

// ---- кнопки ботов
const BUTTON_PHONE = 'Такую кнопку пока жми в Telegram на телефоне';
// pressing: «чат:номер:ряд:столбец» нажатых кнопок, ответа на которые ждём
Object.assign(S, { pressing: new Set() });
function botBtnHtml(m, b, r, c) {
  if (!b || b.url) return '';
  const text = esc(String(b.text ?? '') || '…');
  const at = `data-id="${esc(m.id)}" data-r="${r}" data-c="${c}"`;
  if (b.kind === 'callback') {
    const busy = S.pressing.has(`${S.cur}:${m.id}:${r}:${c}`);
    return `<button class="kbtn cb${busy ? ' busy' : ''}" type="button" data-act="kbtn-press" ${at}${busy ? ' disabled' : ''}>${busy ? '<span class="spin"></span>' : ''}${text}</button>`;
  }
  if (b.kind === 'copy') return `<button class="kbtn cp" type="button" data-act="kbtn-copy" ${at} title="Скопировать">${text}</button>`;
  return `<button class="kbtn cmd" type="button" data-act="kbtn-other" ${at} title="${BUTTON_PHONE}">${text}</button>`;
}
const botBtnOf = (a) => msgById(a.dataset.id)?.buttons?.[Number(a.dataset.r)]?.[Number(a.dataset.c)] || null;

// Нажатие: кнопка крутится, пока бот отвечает (сервер ждёт до 10 секунд); ответ — строкой или окошком
async function botPress(a) {
  const cid = S.cur, mid = a.dataset.id, r = Number(a.dataset.r), c = Number(a.dataset.c);
  const m = msgById(mid), b = botBtnOf(a);
  const key = `${cid}:${mid}:${r}:${c}`;
  if (!m || !b || S.pressing.has(key)) return;
  S.pressing.add(key);
  redrawMsg(m);
  try {
    await botAnswer(await api(`/api/chats/${enc(cid)}/msgs/press`, { mid: Number(mid), row: r, col: c, text: String(b.text ?? '') }));
  } catch (e) {
    toast(e.message, 'err');
  } finally {
    S.pressing.delete(key);
    const now = S.cur === cid ? msgById(mid) : null;
    if (now) redrawMsg(now);
  }
}
async function botAnswer(res) {
  if (!res) return;
  if (res.text) { if (res.alert) await botAlert(res.text); else toast(res.text); }
  if (res.url) await openAnswerUrl(res.url, res.verdict);
}
// Окошко бота: одна кнопка «Понятно»; Esc и щелчок мимо закрывают его той же цепочкой, что и ask()
function botAlert(text) {
  if (S.askDone) S.askDone(false);
  return new Promise((resolve) => {
    const m = modalHost('askmodal', 'askmodal');
    S.askDone = () => { S.askDone = null; closeModal(m); resolve(); };
    m.innerHTML = `<div class="sm-back" data-act="ask-no"></div>
      <div class="sm-panel ask-panel info" role="alertdialog" aria-modal="true" aria-labelledby="ask-title">
        <div class="ask-body"><b id="ask-title">Бот пишет</b><p class="bot-say">${esc(text)}</p></div>
        <footer class="ask-foot"><button class="btn primary" data-act="ask-yes">Понятно</button></footer>
      </div>`;
    setTimeout(() => m.querySelector('[data-act="ask-yes"]')?.focus(), 40);
  });
}
// Адрес из ответа бота — тем же порядком, что и ссылка из сообщения (openMsgLink): проверка, предупреждение, открытие
async function openAnswerUrl(url, verdict) {
  const href = safeHref(url);
  if (!href) return;
  const ln = { url, text: '', via: 'button', verdict: verdict || undefined };
  let v = ln.verdict;
  if (needsCheck(ln, href)) {
    try {
      v = stricter(ln.verdict, await api('/api/protect/link', { url: href, shown: '' }));
    } catch (e) {
      v = stricter(ln.verdict, { level: 'warn', why: 'не получилось проверить ссылку', host: hostOf(href) });
    }
  }
  if (risky(linkLevel(v))) { linkWarn(href, v); return; }
  openExternal(href);
}

// ---- чаты с ботами
// В чате с ботом ИИ не работает: ни подсказок, ни спора, и Enter — просто отправить
function botChatAfterRender() {
  if (!S.view?.chat?.bot) { S.cmds = null; return; }
  $$('#chat [data-act="suggest-hint"], #chat .argue-chip, #chat .kbd-hint').forEach((el) => el.remove());
  const main = $('#chat .composer-main');
  if (main && !$('#botcmds')) {
    main.insertAdjacentHTML('beforebegin', '<div class="botcmds" id="botcmds" role="listbox" aria-label="Команды бота" hidden></div>');
    main.insertAdjacentHTML('afterend', '<div id="rkbd-host"></div>');
    $('[data-act="send-raw"]', main)?.insertAdjacentHTML('beforebegin', `<button class="cbtn" id="rk-toggle" type="button" data-act="rk-toggle" title="Кнопки бота" aria-label="Кнопки бота" hidden>${ICON.kbd}</button>`);
  }
  botKbdSync();
  cmdsSync();
}

// ---- чат с ботом: клавиатура под полем, «Запустить», команды по «/»
Object.assign(ICON, { kbd: '<svg viewBox="0 0 24 24"><rect x="3" y="6" width="18" height="12" rx="2.5"/><path d="M7 10h.01M11 10h.01M15 10h.01M7 14h10"/></svg>' });
// bot: чат → {commands, about}; kbd: чат → {mid, open}; kbForced: чат → номер сообщения, из «ответь мне» на которое уже сделан ответ
Object.assign(S, { bot: {}, kbd: {}, kbForced: {}, cmds: null });
async function loadBot(cid) {
  try { S.bot[cid] = await api(`/api/chats/${enc(cid)}/bot`); } catch (e) { S.bot[cid] = { commands: [], about: '' }; }
  if (S.cur === cid && S.view?.chat?.bot) { botKbdSync(); cmdsSync(); }
}
// Открыта ли клавиатура: что выбрал сам (⌨), иначе — одноразовая после твоего ответа спрятана
function botKbdOpen(cid, kb) {
  const st = S.kbd[cid];
  if (st && st.mid === kb.mid) return !!st.open;
  return !(kb.used && !kb.persistent);
}
function botKbdHtml(kb) {
  if (!kb || !Array.isArray(kb.rows) || !kb.rows.length) return '';
  const rows = kb.rows.map((row, r) => `<div class="rk-row">${row.map((b, c) => {
    const at = `type="button" data-act="rk-press" data-r="${r}" data-c="${c}"`;
    return b.kind === 'text'
      ? `<button class="rk-btn" ${at}>${esc(b.text)}</button>`
      : `<button class="rk-btn other" ${at} title="${BUTTON_PHONE}">${esc(b.text)}</button>`;
  }).join('')}</div>`).join('');
  return `<div class="rkbd${kb.resize ? '' : ' tall'}" id="rkbd" role="group" aria-label="Кнопки бота">${rows}</div>`;
}
function botStartHtml() {
  const about = String(S.bot[S.cur]?.about || '');
  return `<div class="botstart" id="botstart"><p>${esc(about || 'Бот ещё не запущен. Нажми «Запустить» — он пришлёт приветствие.')}</p><button class="btn primary" type="button" data-act="bot-start">Запустить</button></div>`;
}
// Подсказка в поле — у клавиатуры бота, даже если кнопок нет («ответь мне» без кнопок)
function botKbdPlaceholder(kb) { return (kb && kb.placeholder) || 'Сообщение'; }
// Всё, что показано под полем, берётся из chat.keyboard — его решает сервер (событие bot_keyboard и chat_view)
function botKbdSync() {
  const v = S.view, comp = $('#chat .composer');
  if (!v?.chat?.bot || !comp) return;
  const cid = S.cur, kb = v.chat.keyboard || null, msgs = v.messages || [];
  const fresh = !msgs.length;
  comp.classList.toggle('bot-new', fresh);
  const strip = $('#botstart');
  if (!fresh) strip?.remove();
  else if (strip) strip.outerHTML = botStartHtml();
  else comp.insertAdjacentHTML('afterbegin', botStartHtml());
  const rows = !!(kb && Array.isArray(kb.rows) && kb.rows.length);
  const open = rows && botKbdOpen(cid, kb);
  const tg = $('#rk-toggle');
  if (tg) { tg.hidden = !rows; tg.classList.toggle('on', open); tg.setAttribute('aria-pressed', String(open)); }
  const host = $('#rkbd-host');
  if (host) host.innerHTML = open ? botKbdHtml(kb) : '';
  const ta = $('#compose');
  if (ta) ta.placeholder = botKbdPlaceholder(kb);
  // «Ответь мне»: поле само становится ответом на это сообщение — один раз
  const last = msgs.length ? msgs[msgs.length - 1] : null;
  if (kb && kb.force && last && String(last.id) === String(kb.mid) && quoteFor(cid) == null && S.kbForced[cid] !== kb.mid) {
    S.kbForced[cid] = kb.mid;
    quoteSet(kb.mid);
  }
}
function botOnKeyboard(ev) {
  if (S.cur !== ev.chat_id || !S.view?.chat?.bot) return;
  S.view.chat.keyboard = ev.keyboard || null;
  botKbdSync();
}
// Сообщение в чате с ботом: клавиатуру решает сервер (bot_keyboard) — здесь только обновить «Запустить» и поле
function botOnMessage(ev) {
  if (S.cur !== ev.chat_id || !S.view?.chat?.bot) return;
  botKbdSync();
}

// Команды по «/»
function cmdMatch(cmds, text) {
  const m = /^\/([A-Za-z0-9_]{0,32})$/.exec(String(text || ''));
  if (!m || !Array.isArray(cmds)) return [];
  const q = m[1].toLowerCase();
  return cmds.filter((c) => String(c.command || '').toLowerCase().startsWith(q)).slice(0, 50);
}
// Список ещё к месту: показан и под текущий текст в поле есть команды (поле могли очистить без события input)
function cmdsLive(shown, cmds, text) { return !!shown && cmdMatch(cmds, text).length > 0; }
function cmdsHtml() {
  const { items, i } = S.cmds || { items: [], i: 0 };
  return items.map((c, k) => `<button class="cmd-item${k === i ? ' on' : ''}" type="button" data-act="cmd-pick" data-i="${k}" role="option" aria-selected="${k === i}"><b>/${esc(c.command)}</b><span>${esc(c.description || '')}</span></button>`).join('');
}
function cmdsSync() {
  const box = $('#botcmds');
  if (!box) return;
  const items = S.view?.chat?.bot && !S.msgEdit ? cmdMatch(S.bot[S.cur]?.commands, $('#compose')?.value) : [];
  if (!items.length) { S.cmds = null; box.hidden = true; box.innerHTML = ''; return; }
  S.cmds = { items, i: Math.min(S.cmds ? S.cmds.i : 0, items.length - 1) };
  box.innerHTML = cmdsHtml();
  box.hidden = false;
  $('.cmd-item.on', box)?.scrollIntoView({ block: 'nearest' });
}
function cmdPick(i, send) {
  const c = S.cmds?.items[i], ta = $('#compose');
  if (!c || !ta) return;
  if (send) {
    ta.value = '';
    autoGrow(ta);
    syncSendMic();
    cmdsSync();
    sendMessages([`/${c.command}`], replyToNow());
  } else {
    ta.value = `/${c.command} `;
    autoGrow(ta);
    syncSendMic();
    ta.focus();
    cmdsSync();
  }
}
document.addEventListener('input', (e) => { if (e.target.id === 'compose' && S.view?.chat?.bot) cmdsSync(); });
// Выше общего обработчика клавиш (он ниже по файлу и срабатывает позже): пока список открыт, он забирает ↓ ↑ Tab Enter Esc
document.addEventListener('keydown', (e) => {
  if (!S.cmds || e.target.id !== 'compose' || $('#botcmds')?.hidden || e.isComposing) return;
  if (S.msgEdit || !cmdsLive(true, S.bot[S.cur]?.commands, e.target.value)) { cmdsSync(); return; } // устарел — закрыть и пропустить клавишу
  const n = S.cmds.items.length;
  const go = (d) => { S.cmds.i = (S.cmds.i + d + n) % n; $('#botcmds').innerHTML = cmdsHtml(); $('.cmd-item.on', $('#botcmds'))?.scrollIntoView({ block: 'nearest' }); };
  if (e.key === 'ArrowDown') go(1);
  else if (e.key === 'ArrowUp') go(-1);
  else if (e.key === 'Tab' && !e.shiftKey) cmdPick(S.cmds.i, false);
  else if (e.key === 'Enter' && !e.shiftKey) cmdPick(S.cmds.i, true);
  else if (e.key === 'Escape') { S.cmds = null; const b = $('#botcmds'); b.hidden = true; b.innerHTML = ''; }
  else return;
  e.preventDefault();
  e.stopImmediatePropagation();
});
// Кого предлагать в списках: ботов — ни в новую группу, ни в обучение стилю
function newChatCandidates(chats) { return chats.filter((c) => c.kind === 'private' && !c.bot); }
function learnCandidates(chats) {
  const pick = chats.filter((c) => c.kind !== 'channel' && !c.bot).sort((a, b) => (a.kind === b.kind ? 0 : a.kind === 'private' ? -1 : 1));
  return { pick, sel: pick.filter((c) => c.kind === 'private' && !c.bot).slice(0, 10).map((c) => c.id) };
}

// ------------------------------------------------------------------ собеседник

async function loadPerson(key, fetch) {
  if (!key) return;
  const same = S.person && S.person.key === key;
  if (!same) S.person = { key, loading: true };
  else S.person.refreshing = true;
  renderPerson();
  try {
    const d = await api(`/api/people/${enc(key)}?fetch=${fetch ? 1 : 0}`);
    if (S.cur !== key) return;
    if (d.loading) { S.person = { key, loading: true, later: !!fetch }; renderPerson(); return; } // обновится по событию style
    const draft = S.person && S.person.key === key ? S.person.draft : undefined;
    S.person = { key, data: d, fetched: !!fetch || d.origin !== 'none', draft };
  } catch (e) {
    if (S.cur !== key) return;
    S.person = { key, error: e.message, fetched: !!fetch };
  }
  renderPerson();
}

function setPersonOpen(open) {
  if (wideScreen()) {
    S.personOpen = open;
    store.set('dv-person', open ? '1' : '0');
  } else {
    S.personTemp = open;
  }
  const P = S.person;
  if (open && S.cur && (!P || P.key !== S.cur || (!P.loading && !P.fetched))) loadPerson(S.cur, true);
  else renderPerson();
}

function personSourceText(d) {
  if (d.origin === 'learned') {
    const since = d.since ? new Date(d.since * 1000).toLocaleDateString('ru-RU', { day: 'numeric', month: 'long', year: 'numeric' }) : '';
    return `По выученной переписке: ${fmtNum(d.mine)} ${plural(d.mine, 'твоё сообщение', 'твоих сообщения', 'твоих сообщений')}${since ? `, начиная с ${since.replace(/ г\.$/, ' года')}` : ''}.`;
  }
  if (d.origin === 'recent') return `По последним ${fmtNum(d.count)} ${plural(d.count, 'сообщению', 'сообщениям', 'сообщениям')} чата, твоих — ${fmtNum(d.mine)}.`;
  return 'Yukogram ещё не видел переписку с этим человеком.';
}

function personLearnHtml(d) {
  const L = S.state.learning;
  if (L && L.running) return `<p class="hint"><span class="spin"></span> Учу переписку… ${L.done} из ${L.total}</p>`;
  if (d.learned || d.key.startsWith('src:') || S.state.tg.state !== 'ready') return '';
  return `<div class="actions"><button class="btn small" data-act="person-learn">Выучить всю переписку</button></div>
    <p class="help">Тогда портрет собеседника будет точнее, а переписка попадёт и в твой общий стиль.</p>`;
}

function renderPerson() {
  const el = $('#person'), root = $('#chat');
  if (!el || !root) return;
  const open = !!(personShown() && S.cur && S.view && !S.view.chat.bot);
  root.classList.toggle('with-person', open);
  el.hidden = !open;
  const btn = $('#pbtn');
  if (btn) { btn.classList.toggle('on', open); btn.setAttribute('aria-expanded', String(open)); }
  if (!open) return;
  // Если ты печатаешь в карточке — после перерисовки возвращаем курсор на место
  const ae = document.activeElement;
  const typing = ae && ae.id === 'person-card' && el.contains(ae) ? { a: ae.selectionStart, b: ae.selectionEnd, top: ae.scrollTop } : null;
  const c = S.view.chat, P = S.person;
  const head = `<div class="person-head">${avatar(c.name, c.id)}<div class="ph-name"><b>${esc(c.name)}</b><span>${c.kind === 'group' ? 'группа' : 'личная переписка'} · <span class="pid" title="ID в Telegram">ID ${esc(c.id)}</span></span></div>
    <button class="btn small iconbtn" data-act="person-close" aria-label="Закрыть панель «Собеседник»">${ICON.close}</button></div>`;
  if (!P || P.key !== S.cur || P.loading) { el.innerHTML = head + `<div class="person-body"><p class="hint"><span class="spin"></span> ${P && P.later !== undefined ? 'Стиль загружается…' : 'Смотрю переписку…'}</p></div>`; return; }
  if (P.error) { el.innerHTML = head + `<div class="person-body"><p class="err">${esc(P.error)}</p><div class="actions"><button class="btn small" data-act="person-retry">Ещё раз</button></div></div>`; return; }
  const d = P.data;
  const off = !S.state.settings.consider_person;
  const noChat = d.origin === 'none' && !d.can_fetch
    ? `<p class="hint">${S.state.tg.state === 'ready' ? '' : 'Подключи Telegram или '}выучи эту переписку в «Моём стиле» — тогда ИИ сможет составить портрет по переписке.</p>` : '';
  const card = P.draft !== undefined ? P.draft : d.card;
  const busy = P.building;
  el.innerHTML = head + `<div class="person-body">
    ${off ? `<div class="dnote warn"><span>Учёт собеседника выключен — Yukogram отвечает всем одинаково, не думая о том, кто перед ним.</span><a href="#settings/suggest">Включить</a></div>` : ''}
    <section>
      <h3>${c.kind === 'group' ? 'Что это за группа' : 'Какой это человек'}</h3>
      <p class="hint">${c.kind === 'group' ? 'Кто здесь и что это за люди: характер, что им важно, на что обижаются.' : 'Характер, что для него важно, чем живёт, что радует и что задевает.'} Yukogram отвечает с оглядкой на это, но пишет в твоём обычном стиле. ИИ составит по переписке, а ты поправишь.</p>
      <textarea class="inp pcard" id="person-card" rows="8" placeholder="Пока пусто. Нажми «Составить с ИИ» или напиши сам: например, «спокойный, ценит прямоту, обижается на шутки про работу, сейчас переезжает».">${esc(card)}</textarea>
      <div class="actions">
        <button class="btn small primary" data-act="person-build" ${busy ? 'disabled' : ''}>${busy ? '<span class="spin"></span> Составляю…' : (d.card ? 'Составить заново' : 'Составить с ИИ')}</button>
        <button class="btn small" data-act="person-save" ${busy ? 'disabled' : ''}>Сохранить</button>
        ${d.prev ? `<button class="btn small" data-act="person-undo" ${busy ? 'disabled' : ''} title="Прежние версии карточки хранятся: последние ${d.prev}">Вернуть прошлую</button>` : ''}
      </div>
      ${d.at ? `<p class="help">${d.ai ? 'Составлена с ИИ' : 'Сохранена'} ${esc(fullTime(d.at))}${P.draft !== undefined && P.draft !== d.card ? ' · есть несохранённые правки' : ''}${d.card ? ' · «Составить заново» дополняет карточку, твои правки не теряются' : ''}</p>` : ''}
    </section>
    ${d.their && d.their.length ? `<section><h3>Как пишет собеседник</h3><ul class="plines">${d.their.map((l) => `<li>${esc(l)}</li>`).join('')}</ul></section>` : ''}
    <section>
      <h3>Переписка</h3>
      <p class="pmeta">${esc(personSourceText(d))}</p>
      ${d.group_count ? `<p class="pmeta">Ещё ${fmtNum(d.group_count)} ${plural(d.group_count, 'его сообщение', 'его сообщения', 'его сообщений')} в общих группах: ${esc(d.group_chats.join(', '))}. Это тот же человек — Yukogram учитывает и их.</p>` : ''}
      ${noChat}
      ${personLearnHtml(d)}
    </section>
  </div>`;
  if (typing && !busy) {
    const ta = $('#person-card');
    if (ta) { ta.focus(); ta.setSelectionRange(typing.a, typing.b); ta.scrollTop = typing.top; }
  }
}

// ------------------------------------------------------------------ проверка без Telegram

const SB_PLACEHOLDER = 'привет, ты как?\nя: норм, на работе\nа вечером что делаешь?';
S.sb.effort = '';
function parseLines(text) {
  return text.split('\n').map((l) => l.trim()).filter(Boolean).map((l) => {
    const mine = /^(я|i|me)\s*:/i.test(l);
    return { out: mine, text: mine ? l.replace(/^(я|i|me)\s*:\s*/i, '') : l };
  });
}

function renderSandbox() {
  const f = S.sb;
  $('#main').innerHTML = `<div class="page"><div class="page-in wide">
    <h1 class="ptitle">Проверка</h1>
    <p class="psub">Напиши, что тебе прислали, — и посмотри, как ответил бы Yukogram и почему. Ничего никуда не отправляется, Telegram не нужен.</p>
    <div class="sb-grid">
      <div class="sb-form">
        <label>Собеседник из твоих переписок
          <select class="inp" id="sb-person">
            <option value="">Никто — только то, что написано ниже</option>
            ${(S.people || []).map((p) => `<option value="${esc(p.key)}" ${f.person === p.key ? 'selected' : ''}>${esc(p.name)}${p.kind === 'group' ? ' (группа)' : ''}${p.mine ? ` — ${fmtNum(p.mine)} ${plural(p.mine, 'твоё сообщение', 'твоих сообщения', 'твоих сообщений')}` : ''}${p.card ? ', есть карточка' : ''}</option>`).join('')}
          </select>
          <span class="help">${S.people === null ? 'Загружаю список…' : S.state?.style?.loading ? 'Стиль загружается…' : S.people.length ? 'Yukogram учтёт, какой это человек: его карточку и то, как он пишет.' : 'Список появится, когда Yukogram выучит твои переписки.'}</span></label>
        <div class="two">
          <label>Кто пишет<input class="inp" id="sb-who" value="${esc(f.who)}" maxlength="60"></label>
          <label>Кто это для тебя<input class="inp" id="sb-note" value="${esc(f.note)}" placeholder="подруга, общаемся легко"></label>
        </div>
        <label>Переписка<textarea class="inp" id="sb-lines" rows="8" placeholder="${esc(SB_PLACEHOLDER)}">${esc(f.lines)}</textarea>
          <span class="help">Каждая строка — отдельное сообщение. Свои сообщения начинай с «я:».</span></label>
        <div><div class="lbl">Режим ответа</div>
          <div class="chips" id="sb-tones">${S.state.tones.map((t) => `<button class="chip ${t.id === f.tone ? 'on' : ''}" data-act="sb-tone" data-tone="${esc(t.id)}">${esc(t.emoji)} ${esc(t.name)}</button>`).join('')}</div></div>
        <label><span>Что ответить по смыслу <span class="muted">— необязательно</span></span>
          <input class="inp" id="sb-hint" value="${esc(f.hint)}" placeholder="например: соглашайся, но только после восьми"></label>
        <div class="inline-row"><span class="lbl">Сколько вариантов</span>
          <div class="seg seg-sm" id="sb-n">${[1, 2, 3, 4, 5].map((n) => `<button class="${f.n === n ? 'on' : ''}" data-act="sb-n" data-n="${n}">${n}</button>`).join('')}</div></div>
        <label>Уровень усилий
          <select class="inp" id="sb-effort">
            <option value="" ${f.effort ? '' : 'selected'}>Как в настройках (${esc(effortName(S.state.settings.effort))})</option>
            ${EFFORTS.map(([v, n, note]) => `<option value="${v}" ${f.effort === v ? 'selected' : ''}>${n} — ${note}</option>`).join('')}
          </select>
          <span class="help">Только для этой проверки. Удобно сравнить, как меняются ответы.</span></label>
        <div class="actions"><button class="btn primary" data-act="sb-run" ${f.busy ? 'disabled' : ''}>${f.busy ? 'Думаю…' : 'Показать варианты'}</button></div>
      </div>
      <div class="sb-out" id="sb-out" aria-live="polite"></div>
    </div>
  </div></div>`;
  renderSbOut();
  if (S.people === null && !S.peopleLoading) {
    S.peopleLoading = true;
    api('/api/people').then((r) => r.people).catch(() => []).then((list) => {
      S.peopleLoading = false;
      if (S.page === 'sandbox') readSandboxForm(); // список ещё null: выбранный собеседник запоминается, а не теряется
      S.people = list;
      if (S.page === 'sandbox') renderSandbox();
    });
  }
}

function renderSbOut() {
  const el = $('#sb-out');
  if (!el) return;
  const f = S.sb;
  if (!f.history.length) {
    el.innerHTML = '<div class="sb-empty">Здесь появится переписка и варианты ответа — с объяснением, почему Yukogram ответил бы именно так.</div>';
    return;
  }
  let h = f.history.map((m) => `<div class="b ${m.out ? 'out' : 'in'}">${esc(m.text)}</div>`).join('');
  h += '<div class="double">';
  if (f.busy) h += '<div class="thinking"><span class="dots"><i></i><i></i><i></i></span><span class="tx">Yukogram подбирает ответ</span></div>';
  else if (f.res) {
    if (f.res.needs_you) h += `<div class="dnote warn"><span><b>В жизни тут лучше ответить самому.</b> ${esc(f.res.reason)}</span></div>`;
    h += consideredHtml(f.res) + weakHtml(f.res);
    h += '<div class="variants">' + f.res.variants.map((v) => `<div class="variant">${v.label ? `<div class="vlabel">${esc(v.label)}</div>` : ''}${v.messages.map((t) => `<div class="b out ghost">${esc(t)}</div>`).join('')}${v.why ? `<div class="vwhy">${esc(v.why)}</div>` : ''}</div>`).join('') + '</div>';
  }
  h += '</div>';
  if (f.res && !f.busy) {
    const r = f.res;
    let eff = r.effort ? effortName(r.effort).toLowerCase() : 'как у модели';
    if (!r.effort && r.effort_requested && r.effort_requested !== 'auto') eff += ` (уровень «${effortName(r.effort_requested).toLowerCase()}» эта модель не поддерживает)`;
    h += `<div class="cost">Модель: ${esc(r.model)}. Уровень усилий: ${esc(eff)}.${r.cost ? ` Запрос стоил ${money(r.cost)}.` : ''}</div>`;
  }
  el.innerHTML = h;
}

function readSandboxForm() {
  const f = S.sb;
  if (!$('#sb-who')) return;
  f.who = $('#sb-who').value.trim() || 'Собеседник';
  f.note = $('#sb-note').value;
  f.lines = $('#sb-lines').value;
  f.hint = $('#sb-hint').value;
  f.effort = $('#sb-effort')?.value || '';
  if (S.people !== null) f.person = $('#sb-person')?.value || ''; // пока список грузится, в списке только «Никто»
}

async function sandboxRun() {
  readSandboxForm();
  const f = S.sb;
  f.history = parseLines(f.lines);
  if (!f.history.length) { toast('Напиши, что тебе прислали', 'err'); $('#sb-lines')?.focus(); return; }
  f.busy = true;
  f.res = null;
  renderSandbox();
  try {
    f.res = await api('/api/sandbox', { who: f.who, note: f.note, lines: f.lines, hint: f.hint, tone: f.tone, n: f.n, effort: f.effort || null, person: f.person || null });
  } catch (e) { toast(e.message, 'err'); }
  f.busy = false;
  if (S.page === 'sandbox') renderSandbox();
}

// ------------------------------------------------------------------ мой стиль

async function renderStylePage() {
  if (!S.style) {
    $('#main').innerHTML = '<div class="loading"><span class="spin"></span> Загружаю…</div>';
    try { S.style = await api('/api/style'); } catch (e) { toast(e.message, 'err'); return; }
    if (S.page !== 'style') return;
  }
  renderStyle();
}

function renderStyle() {
  const s = S.style;
  if (!s) return;
  if (s.loading || s.error) { // стиль ещё читается с диска или не прочитался — никаких «выучи стиль» и «нет переписок»
    $('#main').innerHTML = `<div class="page"><div class="page-in"><h1 class="ptitle">Мой стиль</h1>
      ${s.error ? `<p class="err">${esc(s.error)}</p>${transferHtml()}` : '<p class="psub"><span class="spin"></span> Стиль загружается…</p>'}
    </div></div>`;
    return;
  }
  const st = s.stats || {};
  const focusId = document.activeElement?.id;
  const top = scrollBefore('style');
  const portrait = $('#portrait');
  const draft = portrait && portrait.dataset.dirty === '1' ? portrait.value : null;
  $('#main').innerHTML = `<div class="page"><div class="page-in">
    <h1 class="ptitle">Мой стиль</h1>
    <p class="psub">${st.n ? `Yukogram выучил ${fmtNum(st.n)} ${plural(st.n, 'твоё сообщение', 'твоих сообщения', 'твоих сообщений')} из ${st.chats} ${plural(st.chats, 'чата', 'чатов', 'чатов')}. Чем больше переписок, тем точнее он попадает в твою манеру.`
      : 'Дай Yukogram почитать твои переписки — он выучит, как ты пишешь: длину, словечки, скобочки, мат, как шутишь и как отказываешь.'}</p>
    ${s.needs_owner ? ownerHtml(s) : ''}
    <section class="sec"><h2>Выучить из Telegram</h2>
      <p class="hint">Самый простой способ: Yukogram сам скачает историю выбранных чатов. Лучше брать чаты, где ты много пишешь.</p>
      <div id="learn"></div>
    </section>
    <section class="sec"><h2>Загрузить экспорт</h2>
      <p class="hint">Если удобнее файлами: экспорт из Telegram Desktop в формате JSON. HTML тоже подойдёт — лучше архивом ZIP.</p>
      <label class="drop" id="drop"><input type="file" id="file-in" accept=".json,.html,.htm,.zip" multiple hidden>
        <span>Перетащи файлы сюда или <u>выбери на компьютере</u></span></label>
      <details class="how"><summary>Как сделать экспорт</summary>
        <ol><li>Открой Telegram Desktop на компьютере и нужный чат.</li>
          <li>Нажми ⋮ справа вверху и выбери «Экспорт истории чата».</li>
          <li>Сними галочки с фото, видео и файлов — нужен только текст. Формат — «Машиночитаемый JSON».</li>
          <li>Нажми «Экспортировать» и загрузи сюда файл result.json.</li></ol>
        <p>Все чаты сразу: Настройки → Продвинутые настройки → «Экспорт данных из Telegram», отметь личные чаты и формат JSON.</p>
      </details>
    </section>
    ${s.sources.length ? sourcesHtml(s) : ''}
    ${st.n ? habitsHtml(st) : ''}
    <section class="sec"><h2>Портрет стиля</h2>
      <p class="hint">Твоя манера, описанная словами. ИИ составляет его по перепискам, а ты можешь поправить — Yukogram опирается на портрет в каждом ответе.</p>
      <textarea class="inp portrait" id="portrait" rows="12" placeholder="Пока пусто. Нажми «Составить с ИИ» или опиши свою манеру сам: как пишешь, какие словечки, чего никогда не делаешь.">${esc(draft ?? s.profile)}</textarea>
      <div class="actions">
        <button class="btn primary" data-act="build-profile" ${st.n ? '' : 'disabled'}>${s.profile ? 'Составить заново с ИИ' : 'Составить с ИИ'}</button>
        <button class="btn" data-act="save-profile">Сохранить</button>
      </div>
    </section>
    ${transferHtml()}
  </div></div>`;
  if (draft !== null) $('#portrait').dataset.dirty = '1';
  renderLearn();
  scrollAfter('style', top);
  if (focusId) document.getElementById(focusId)?.focus({ preventScroll: true });
}

function transferHtml() {
  const href = (full) => `/api/backup?full=${full ? 1 : 0}&token=${enc(TOKEN)}`;
  const R = S.restore;
  const bad = !!S.style?.error; // стиль не прочитался — сервер копию не отдаст (409), ссылки на неё только уведут окно на JSON
  let ask = '';
  if (R && R.busy) ask = `<div class="dnote"><span class="spin"></span><span>Загружаю «${esc(R.name)}»…</span></div>`;
  else if (R) {
    ask = `<div class="dnote warn restore-ask"><span>Загрузить «${esc(R.name)}»? Твой стиль, режимы ответа, заметки и карточки собеседников заменятся данными из файла. Перед этим Yukogram сохранит копию нынешних данных в папку backups.</span>
      <span class="ask-btns"><button class="btn small primary" data-act="restore-go">Загрузить</button><button class="btn small" data-act="restore-cancel">Отмена</button></span></div>`;
  }
  return `<section class="sec" id="sec-transfer"><h2>Перенос и резервная копия</h2>
    <p class="hint">Новые версии Yukogram подхватывают твой стиль сами: он хранится в общей папке на этом компьютере, а не рядом с программой. Файл нужен, чтобы перенести стиль на другой компьютер или сохранить копию на всякий случай.</p>
    <div class="actions">
      ${bad ? '' : `<a class="btn primary" href="${href(false)}" download data-act="backup-style">Сохранить стиль в файл</a>`}
      <button class="btn" data-act="restore-pick">Загрузить из файла</button>
      <input type="file" id="restore-in" accept=".zip,application/zip" hidden>
    </div>
    ${ask}
    <p class="help">В файле стиля — выученные переписки, портрет, режимы ответа, заметки о людях и карточки собеседников. Ключей и входа в Telegram в нём нет. Загрузить можно и архив папки data от старой версии.</p>
    ${bad ? '<p class="help">Пока стиль не прочитался, сохранить его в файл нельзя. Загрузить его из файла — можно.</p>' : `<details class="how"><summary>Перенести всё, включая вход в Telegram</summary>
      <p>Файл «всё» содержит ещё настройки, ключи ИИ и вход в Telegram — на новом компьютере не придётся входить заново. Это доступ к твоему аккаунту: храни файл как пароль и никому не отправляй.</p>
      <div class="actions"><a class="btn" href="${href(true)}" download data-act="backup-full">Сохранить всё в файл</a></div>
    </details>`}
    ${dataDirHtml()}
  </section>`;
}

const AUTOSTART = [['window', 'С окном, как приложение'], ['tray', 'У часов, без окна'], ['off', 'Не запускать']];
function autostartHtml() {
  const a = S.state.autostart || {};
  if (!a.available) return field('autostart', 'Запускать вместе с Windows', `<span class="muted">${esc(a.reason || 'Недоступно')}</span>`);
  const seg = `<div class="seg" role="group" aria-label="Автозапуск">${AUTOSTART.map(([v, n]) => `<button class="${a.mode === v ? 'on' : ''}" data-act="set-autostart" data-v="${v}" aria-pressed="${a.mode === v}">${n}</button>`).join('')}</div>`;
  const help = a.mode === 'tray' ? 'Когда ты входишь в Windows, Yukogram тихо запускается у часов и сразу отвечает. Окно — по щелчку на значке.'
    : a.mode === 'window' ? 'Когда ты входишь в Windows, Yukogram запускается и сразу открывает окно.'
      : 'Сейчас Yukogram запускается, только когда ты сам открываешь Yukogram.exe.';
  return field('autostart', 'Запускать вместе с Windows', seg, help + (a.other ? ' Сейчас автозапуск указывает на другую копию Yukogram — выбери режим ещё раз, чтобы запускалась эта.' : ''))
    + field('shortcuts', 'Ярлыки «Yukogram»', '<button class="btn small" data-act="make-shortcuts">На рабочий стол и в «Пуск»</button>', 'Открывать Yukogram как обычное приложение — с окном. Окно можно закрыть: Yukogram продолжит отвечать из трея.');
}

const dataDirHtml = () => `<div class="datadir"><span class="lbl">Папка с данными</span><code>${esc(S.state.data_dir || '')}</code><button class="btn small" data-act="data-open">Открыть</button></div>`;

function ownerHtml(s) {
  return `<section class="sec owner-sec"><h2>Кто из них ты?</h2>
    <p class="hint">В загруженных файлах несколько авторов. Отметь себя — Yukogram будет учиться на твоих сообщениях, а не на чужих.</p>
    <div class="owners">${s.authors.map((a) => `<button class="btn" data-act="set-owner" data-key="${esc(a.key)}">${esc(a.name)} <span class="muted">${fmtNum(a.count)} сообщ., ${a.chats} ${plural(a.chats, 'чат', 'чата', 'чатов')}</span></button>`).join('')}</div>
  </section>`;
}

function sourcesHtml(s) {
  return `<section class="sec"><h2>Откуда выучено</h2>
    <p class="hint">Все эти чаты можно выгрузить читаемыми файлами — по одному на чат, в архиве в «Загрузках». Туда же попадут удалённые и изменённые сообщения.</p>
    <div class="actions" style="margin:0 0 12px"><button class="btn" data-act="export-chats">${ICON.download} Выгрузить чаты</button></div>
    <div class="sources">${s.sources.map((x) => `<div class="src">
    <div><b>${esc(x.title)}</b> <span class="meta">${x.origin === 'telegram' ? 'из Telegram' : 'из файла'}${x.kind === 'group' ? ', группа' : ''}</span></div>
    <span class="meta">твоих ${fmtNum(x.mine)} из ${fmtNum(x.count)}</span>
    <button class="btn small ${S.ask === 'src:' + x.id ? 'danger' : ''}" data-act="src-remove" data-id="${esc(x.id)}">${S.ask === 'src:' + x.id ? 'Точно убрать?' : 'Убрать'}</button>
  </div>`).join('')}</div></section>`;
}

function habitsHtml(st) {
  const bars = [['С маленькой буквы', st.lower_start], ['Точка в конце', st.end_period], ['Несколько сообщений подряд', st.burst_multi],
    ['Скобочка вместо смайла', st.smile], ['Эмодзи', st.emoji], ['Смех: ахах, ору', st.laugh], ['Вопросы', st.question], ['Мат', st.mat]];
  const chips = (arr) => (arr && arr.length ? `<div class="chips">${arr.map((w) => `<span class="chip">${esc(w)}</span>`).join('')}</div>` : '<span class="muted">пока не видно</span>');
  return `<section class="sec"><h2>Привычки в цифрах</h2>
    <p class="hint">Доля твоих сообщений с каждой особенностью. Yukogram держится этих пропорций.</p>
    <div class="habits">${bars.map(([n, v]) => `<div class="habit"><span>${n}</span><div class="bar"><i style="width:${Math.round((v || 0) * 100)}%"></i></div><b>${Math.round((v || 0) * 100)}%</b></div>`).join('')}</div>
    <div class="facts">
      <div><span>Обычная длина</span><span>${st.med_len} ${plural(st.med_len, 'символ', 'символа', 'символов')}, около ${String(st.avg_words).replace('.', ',')} слова</span></div>
      <div><span>Частые короткие ответы</span>${chips(st.top_short)}</div>
      <div><span>Частые слова</span>${chips((st.top_words || []).slice(0, 20))}</div>
      ${st.top_emoji?.length ? `<div><span>Любимые эмодзи</span>${chips(st.top_emoji)}</div>` : ''}
      ${st.laugh_forms?.length ? `<div><span>Как смеёшься</span>${chips(st.laugh_forms)}</div>` : ''}
    </div></section>`;
}

function renderLearn() {
  const el = $('#learn');
  if (!el) return;
  const st = S.state, L = st.learning;
  if (st.tg.state !== 'ready') { el.innerHTML = '<p class="hint">Подключи Telegram в <a href="#settings/telegram">настройках</a> — и Yukogram сам скачает нужные переписки.</p>'; return; }
  if (L && L.running) {
    el.innerHTML = `<div class="progress"><i style="width:${Math.round((L.done / Math.max(1, L.total)) * 100)}%"></i></div>
      <p class="hint"><span class="spin"></span> ${esc(L.current || 'Готовлюсь…')} — ${L.done} из ${L.total}${L.fetched ? `, скачано ${fmtNum(L.fetched)} сообщений` : ''}</p>`;
    return;
  }
  let h = '';
  if (L && L.total) h += `<p class="hint">${L.error ? esc(L.error) : `Готово: новых твоих сообщений — ${fmtNum(L.added)}.`}</p>`;
  const learned = learnedPeers();
  if (!S.learnPick) {
    el.innerHTML = h + `<div class="actions"><button class="btn primary" data-act="learn-pick">Выбрать чаты</button>
      ${learned.size ? `<button class="btn" data-act="learn-refresh" title="Только сообщения, которые пришли после прошлого обучения">Докачать новое во всех выученных (${learned.size})</button>` : ''}</div>
      ${learned.size ? '<p class="help">Уже выученные чаты заново не пролистываются: Yukogram докачивает только новые сообщения и добавляет их к тому, что уже знает.</p>' : ''}`;
    return;
  }
  el.innerHTML = h + `<div class="learn-list">${S.learnPick.map((c) => `<label><input type="checkbox" data-learn="${esc(c.id)}" ${S.learnSel.has(c.id) ? 'checked' : ''}> ${esc(c.name)}${c.kind === 'group' ? ' <span class="muted">группа</span>' : ''}${learned.has(String(c.id)) ? ' <span class="muted">выучен — докачаю только новое</span>' : ''}</label>`).join('')}</div>
    <div class="actions">
      <select class="inp" id="learn-limit" style="width:auto" aria-label="Сколько сообщений брать">${[0, 50000, 10000, 2000].map((n) => `<option value="${n}" ${S.learnLimit === n ? 'selected' : ''}>${n ? `последние ${fmtNum(n)} сообщений из каждого` : 'весь чат целиком'}</option>`).join('')}</select>
      <button class="btn primary" data-act="learn-go" ${S.learnSel.size ? '' : 'disabled'}>Выучить: ${S.learnSel.size} ${plural(S.learnSel.size, 'чат', 'чата', 'чатов')}</button>
      <button class="btn" data-act="learn-close">Отмена</button>
    </div>
    <p class="help">Чем больше сообщений, тем точнее стиль и портреты собеседников. Весь чат качается дольше: Telegram отдаёт около 100 сообщений в секунду, так что чат на 50 000 сообщений займёт минут десять. Скачанное сохраняется по ходу: если обучение прервётся, запусти его снова — Yukogram продолжит с того же места.</p>`;
}

// Чаты, уже выученные из Telegram (по ним докачиваются только новые сообщения)
function learnedPeers() {
  return new Set(((S.style && S.style.sources) || []).filter((s) => s.origin === 'telegram' && s.peer).map((s) => String(s.peer)));
}

async function uploadFiles(files) {
  for (const file of files) {
    toast(`Читаю «${file.name}»…`);
    try {
      const r = await api('/api/style/upload', undefined, { raw: await file.arrayBuffer(), filename: file.name });
      S.style = r.summary;
      const n = r.added.length;
      toast(n === 1 ? `Добавлен чат «${r.added[0].title}»` : `Добавлено ${n} ${plural(n, 'чат', 'чата', 'чатов')}`);
    } catch (e) { toast(`${file.name}: ${e.message}`, 'err'); }
  }
  if (S.page === 'style') renderStyle();
}

// ------------------------------------------------------------------ режимы ответа

function renderModes() {
  const top = scrollBefore('modes');
  $('#main').innerHTML = `<div class="page"><div class="page-in">
    <h1 class="ptitle">Режимы ответа</h1>
    <p class="psub">Режим задаёт, как Yukogram отвечает. Его выбирают для каждого чата отдельно, а в подсказках можно попросить ещё варианты в другом режиме. Тексты можно править — изменения сохраняются сами.</p>
    <div class="tones">${S.state.tones.map((t) => `<div class="tone" data-id="${esc(t.id)}">
      <div class="tone-head">
        <input class="inp emoji-in" data-tone-field="emoji" value="${esc(t.emoji)}" maxlength="4" aria-label="Значок">
        <input class="inp tone-name" data-tone-field="name" value="${esc(t.name)}" maxlength="40" aria-label="Название">
        <span class="spacer"></span>
        ${t.id === 'me' ? '<span class="muted">основной</span>' : `<button class="btn small danger" data-act="tone-del" data-id="${esc(t.id)}">${S.ask === 'tone:' + t.id ? 'Точно удалить?' : 'Удалить'}</button>`}
      </div>
      <textarea class="inp" data-tone-field="prompt" rows="2" aria-label="Как отвечать">${esc(t.prompt)}</textarea>
      ${t.id === 'me' ? '' : `<label class="argue-chk"><input type="checkbox" data-tone-field="argue" ${t.argue ? 'checked' : ''}> Для споров — Yukogram разбирает слабые места собеседника и сам никогда не отвечает</label>`}
    </div>`).join('')}</div>
    <section class="sec"><h2>Свой режим</h2>
      <div class="tone-new">
        <div class="tn-row"><input class="inp emoji-in" id="nt-emoji" maxlength="4" placeholder="💬" aria-label="Значок">
          <input class="inp" id="nt-name" maxlength="40" placeholder="Название, например «С начальником»"></div>
        <textarea class="inp" id="nt-prompt" rows="3" placeholder="Как отвечать в этом режиме. Например: коротко, на «вы», без смайлов, всегда подтверждать время."></textarea>
        <label class="argue-chk"><input type="checkbox" id="nt-argue"> Для споров — Yukogram разбирает слабые места собеседника и сам никогда не отвечает</label>
        <div class="actions"><button class="btn primary" data-act="tone-add">Добавить режим</button></div>
      </div>
    </section>
    <section class="sec"><button class="btn" data-act="tone-reset">${S.ask === 'tones-reset' ? 'Точно вернуть стандартные?' : 'Вернуть стандартные режимы'}</button></section>
  </div></div>`;
  scrollAfter('modes', top);
}

async function saveToneRow(row) {
  if (!row) return;
  const get = (f) => row.querySelector(`[data-tone-field="${f}"]`).value;
  const argue = row.querySelector('[data-tone-field="argue"]');
  const body = { id: row.dataset.id, emoji: get('emoji'), name: get('name'), prompt: get('prompt') };
  if (argue) body.argue = argue.checked;
  const r = await run(() => api('/api/tones/save', body));
  if (r) { S.state.tones = r.tones; flashSaved(); }
}

// ------------------------------------------------------------------ журнал

const JK = { auto_sent: ['Ответил сам', 'green'], you_sent: ['Отправил ты', ''], needs_you: ['Позвал тебя', 'amber'],
  cancelled: ['Не отправлено', ''], error: ['Ошибка', 'red'], info: ['Событие', ''] };
const JTRIG = { stop_word: 'стоп-слово', style: 'не похоже на тебя', model: 'решил ИИ', voice: 'голосовое не расшифровано', video: 'видео не посмотрел', gate_after: 'режим сменился, пока ИИ думал',
  gate_send: 'остановлено перед отправкой', mode_switch: 'сменили режим', forced: '«Отправить сейчас»', auto: 'по таймеру',
  ai_down: 'ИИ недоступен', ai_up: 'ИИ вернулся', ai_login: 'нет входа в ИИ', flood: 'Telegram: подожди', limit80: 'лимит 80%', limit100: 'лимит исчерпан', limit_week90: 'неделя Claude 90%', limit_week95: 'беречь лимит',
  pause: 'пауза', resume: 'пауза снята' };
const MODE_RU = { off: 'Выкл', suggest: 'Подсказки', auto: 'Авто' };

// Почему так вышло: режим чата, тон, что сработало, модель — мелким шрифтом под записью
function journalWhy(x) {
  const bits = [];
  if (x.mode) bits.push(MODE_RU[x.mode] || x.mode);
  if (x.tone) bits.push(toneName(x.tone));
  if (x.trigger) bits.push(JTRIG[x.trigger] || x.trigger);
  if (x.model) bits.push(x.model + (x.effort ? `, ${x.effort}` : ''));
  return bits.length ? `<span class="jmeta">${esc(bits.join(' · '))}</span>` : '';
}
const JF = [['all', 'Всё'], ['auto_sent', 'Ответил сам'], ['needs_you', 'Позвал тебя'], ['cancelled', 'Не отправлено'], ['error', 'Ошибки']];

async function renderJournal() {
  $('#main').innerHTML = `<div class="page"><div class="page-in">
    <h1 class="ptitle">Журнал</h1>
    <p class="psub">Что Yukogram делал: какие ответы отправил сам, где позвал тебя и почему что-то не ушло.</p>
    <div class="seg seg-sm jfilter" id="jfilter">${JF.map(([k, n]) => `<button class="${S.jfilter === k ? 'on' : ''}" data-act="jfilter" data-v="${k}">${n}</button>`).join('')}</div>
    <div class="jlist" id="jlist"><div class="loading"><span class="spin"></span> Загружаю…</div></div>
  </div></div>`;
  if (!S.journal) {
    try { S.journal = (await api('/api/journal')).items; } catch (e) { toast(e.message, 'err'); S.journal = []; }
  }
  renderJournalList();
}

function renderJournalList() {
  const el = $('#jlist');
  if (!el || !S.journal) return;
  const items = S.journal.filter((x) => S.jfilter === 'all' || x.kind === S.jfilter);
  if (!items.length) { el.innerHTML = '<div class="empty-list">Пока пусто. Здесь появятся авто-ответы и случаи, когда Yukogram позвал тебя.</div>'; return; }
  el.innerHTML = items.slice(0, 300).map((x) => {
    const [label, cls] = JK[x.kind] || [x.kind, ''];
    return `<div class="jrow"><time>${fullTime(x.t)}</time><span class="jkind ${cls}">${label}</span>
      <div class="jtext">${x.chat ? `<span class="chat-name">${esc(x.chat)}</span>${x.text ? ': ' : ''}` : ''}${esc(x.text)}${x.note ? `<span class="jnote">${esc(x.note)}</span>` : ''}${journalWhy(x)}</div></div>`;
  }).join('');
}

// ------------------------------------------------------------------ полоса над полем ввода

async function loadScheduled(cid) {
  try { S.sched[cid] = (await api(`/api/chats/${enc(cid)}/scheduled`)).scheduled; } catch (e) { S.sched[cid] = []; }
  if (S.cur === cid) renderCbar();
}

function renderCbar() {
  const el = $('#cbar');
  if (!el || !S.view) return;
  if (S.shot) {
    const n = S.shot.size;
    el.innerHTML = `<div class="cbar-row shotbar">${ICON.camera}<span>${n ? `Выбрано: ${n}` : 'Выбери сообщения щелчком'}</span><span class="spacer"></span>
      <button class="btn small" data-act="shot-copy" ${n ? '' : 'disabled'}>Скопировать</button>
      <button class="btn small primary" data-act="shot-save" ${n ? '' : 'disabled'}>Сохранить картинку</button>
      <button class="btn small ghost" data-act="shot">Отмена</button></div>`;
    return;
  }
  if (S.pick) { el.innerHTML = pickBarHtml(); return; }
  let h = sendingHtml(S.sendProgress[S.cur]);
  h += editBarHtml() || quoteBarHtml();
  if (S.schedOpen) {
    h += `<div class="cbar-row sched">${ICON.clock}<span>Отправить позже — текст из поля:</span>
      <button class="chip" data-act="sched-at" data-v="60">через час</button>
      <button class="chip" data-act="sched-at" data-v="evening">вечером в 19:00</button>
      <button class="chip" data-act="sched-at" data-v="morning">завтра в 9:00</button>
      <input class="inp" type="datetime-local" id="sched-dt"><button class="btn small primary" data-act="sched-at" data-v="custom">Запланировать</button>
      <button class="btn small ghost" data-act="sched-open">Отмена</button></div>`;
  }
  const list = S.sched[S.cur] || [];
  if (list.length) {
    h += `<div class="cbar-row"><button class="linkbtn" data-act="sched-toggle">${ICON.clock} Запланировано: ${list.length} ${S.schedShow ? '— скрыть' : '— показать'}</button></div>`;
    if (S.schedShow) {
      h += list.map((x) => `<div class="cbar-row schedrow"><b>${esc(fullTime(x.t))}</b><span class="stext">${esc(x.text)}</span><button class="btn small ghost" data-act="sched-cancel" data-id="${esc(x.id)}">Отменить</button></div>`).join('');
    }
  }
  el.innerHTML = h;
  syncEditComposer();
}

function scheduleSend(kind) {
  const ta = $('#compose');
  const text = (ta?.value || '').trim();
  if (!text) { toast('Сначала напиши сообщение в поле', 'err'); return; }
  const now = new Date();
  let at;
  if (kind === 'evening') { at = new Date(now); at.setHours(19, 0, 0, 0); if (at <= now) at.setDate(at.getDate() + 1); }
  else if (kind === 'morning') { at = new Date(now); at.setDate(at.getDate() + 1); at.setHours(9, 0, 0, 0); }
  else if (kind === 'custom') { const v = $('#sched-dt')?.value; if (!v) { toast('Выбери дату и время', 'err'); return; } at = new Date(v); }
  else at = new Date(now.getTime() + Number(kind) * 60000);
  const cid = S.cur;
  run(async () => {
    const r = await api(`/api/chats/${enc(cid)}/schedule`, { text, at: at.getTime() / 1000 });
    S.sched[cid] = r.scheduled;
    if (ta) { ta.value = ''; autoGrow(ta); cmdsSync(); }
    S.schedOpen = false;
    renderCbar();
    toast(`Уйдёт ${dueLabel(at.getTime() / 1000)} — отправит сам Telegram`);
  });
}

// ------------------------------------------------------------------ скриншот сообщений

function wrapText(ctx, text, max) {
  const out = [];
  for (const para of String(text).split('\n')) {
    let line = '';
    for (const word of para.split(/(\s+)/)) {
      const test = line + word;
      if (ctx.measureText(test).width <= max || !line.trim()) {
        if (ctx.measureText(test).width > max) {  // одно слово длиннее строки — режем по буквам
          for (const ch of Array.from(word)) {
            if (ctx.measureText(line + ch).width > max && line) { out.push(line); line = ''; }
            line += ch;
          }
        } else line = test;
      } else { out.push(line.trimEnd()); line = word.trimStart(); }
    }
    out.push(line.trimEnd());
  }
  return out.length ? out : [''];
}

function shotCanvas() {
  const msgs = S.view.messages.filter((m) => S.shot.has(String(m.id)));
  const root = getComputedStyle(document.documentElement);
  const fam = getComputedStyle(document.body).fontFamily;
  const FS = parseInt(root.getPropertyValue('--fs'), 10) || 15, LH = Math.round(FS * 1.38);
  const R = parseInt(root.getPropertyValue('--br'), 10) || 16, W = 640, PAD = 18, MAXW = 440, SC = 2;
  const cv = document.createElement('canvas'), ctx = cv.getContext('2d');
  const font = `${FS}px ${fam}`, small = `11px ${fam}`, bold = `600 13px ${fam}`;
  const muted = root.getPropertyValue('--muted').trim() || '#888';
  ctx.font = font;
  const items = msgs.map((m) => {
    const el = document.querySelector(`#msgs .b[data-mid="${CSS.escape(String(m.id))}"]`);
    const st = el ? getComputedStyle(el) : null;
    const img = el ? el.querySelector('img[data-photo]') : null;
    const imgOk = img && img.complete && img.naturalWidth ? img : null;
    const sticker = m.media === 'sticker' && imgOk;
    const text = m.text || (m.media && !imgOk ? mediaLabel(m.media, m.emoji) : '');
    ctx.font = font;
    const lines = text ? wrapText(ctx, text, MAXW - 24) : [];
    const name = !m.out && S.view.chat.kind === 'group' ? (m.who || '') : '';
    const iw = imgOk ? Math.min(sticker ? 150 : 280, imgOk.naturalWidth) : 0;
    const ih = imgOk ? Math.round(imgOk.naturalHeight * iw / imgOk.naturalWidth) : 0;
    ctx.font = font;
    const tw = Math.max(0, ...lines.map((l) => ctx.measureText(l).width));
    const w = sticker ? iw : Math.min(MAXW, Math.max(tw + 24, iw + 24, name ? 110 : 0, 72));
    const h = sticker ? ih + 18 : (name ? 18 : 0) + (ih ? ih + 6 : 0) + lines.length * LH + 26;
    return { m, st, lines, name, img: imgOk, iw, ih, w, h, sticker };
  });
  const H = PAD * 2 + items.reduce((s, it) => s + it.h + 6, 0) + 14;
  cv.width = W * SC; cv.height = H * SC;
  ctx.scale(SC, SC);
  const box = $('#msgs');
  let bg = box ? getComputedStyle(box).backgroundColor : '';
  if (!bg || bg === 'rgba(0, 0, 0, 0)') bg = root.getPropertyValue('--bg').trim() || '#eceef3';
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, W, H);
  ctx.textBaseline = 'top';
  let y = PAD;
  for (const it of items) {
    const x = it.m.out ? W - PAD - it.w : PAD;
    if (it.sticker) {
      ctx.drawImage(it.img, x, y, it.iw, it.ih);
      ctx.font = small; ctx.fillStyle = muted;
      const t = tfmt(it.m.t);
      ctx.fillText(t, x + it.w - ctx.measureText(t).width, y + it.ih + 3);
      y += it.h + 6;
      continue;
    }
    const fill = it.st && it.st.backgroundColor !== 'rgba(0, 0, 0, 0)' ? it.st.backgroundColor : '#ffffff';
    ctx.fillStyle = fill;
    ctx.beginPath();
    if (ctx.roundRect) ctx.roundRect(x, y, it.w, it.h, R); else ctx.rect(x, y, it.w, it.h);
    ctx.fill();
    let ty = y + 8;
    if (it.name) { ctx.font = bold; ctx.fillStyle = nameColor(it.m.sid || it.m.who); ctx.fillText(it.name, x + 12, ty); ty += 18; }
    if (it.img) { ctx.drawImage(it.img, x + 12, ty, it.iw, it.ih); ty += it.ih + 6; }
    ctx.font = font; ctx.fillStyle = it.st ? it.st.color : '#141821';
    for (const l of it.lines) { ctx.fillText(l, x + 12, ty); ty += LH; }
    ctx.font = small; ctx.fillStyle = muted;
    const t = tfmt(it.m.t);
    ctx.fillText(t, x + it.w - 12 - ctx.measureText(t).width, y + it.h - 17);
    y += it.h + 6;
  }
  ctx.font = small; ctx.fillStyle = muted;
  ctx.fillText(`${S.view.chat.name} · Yukogram`, PAD, H - PAD + 2);
  return cv;
}

function makeShot(how) {
  if (!S.shot || !S.shot.size) return;
  let cv;
  try { cv = shotCanvas(); } catch (e) { toast('Не получилось нарисовать картинку: ' + e.message, 'err'); return; }
  cv.toBlob((blob) => {
    if (!blob) { toast('Не получилось нарисовать картинку', 'err'); return; }
    if (how === 'copy') {
      navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })])
        .then(() => toast('Картинка скопирована — вставь её куда нужно (Ctrl+V)'))
        .catch(() => toast('Скопировать не вышло — сохрани картинкой', 'err'));
      return;
    }
    const r = new FileReader();
    r.onload = () => run(async () => {
      const res = await api('/api/shot', { data: String(r.result).split(',')[1] || '' });
      toast(`Сохранено: ${res.path}`, '', 9000);
      ACT.shot();
    });
    r.readAsDataURL(blob);
  }, 'image/png');
}

// ------------------------------------------------------------------ статистика переписки

const fmtDur = (s) => (s == null ? '—' : s < 60 ? `${s} сек` : s < 3600 ? `${Math.round(s / 60)} мин` : `${Math.floor(s / 3600)} ч ${Math.round((s % 3600) / 60)} мин`);

function renderStats() {
  $('#main').innerHTML = `<div class="page"><div class="page-in wide">
    <h1 class="ptitle">Статистика переписки</h1>
    <p class="psub">По выученным перепискам: кто кому чаще пишет, кто начинает разговор, кто быстрее отвечает, в какие часы и какие эмодзи любит.</p>
    <div class="stats-grid"><div class="st-list" id="st-list"><div class="loading"><span class="spin"></span> Считаю…</div></div><div id="st-detail"></div></div>
  </div></div>`;
  loadStats();
}

async function loadStats() {
  let wait = '';
  try {
    const r = await api('/api/stats');
    S.stats = r.chats;
    wait = r.error ? esc(r.error) : r.loading ? '<span class="spin"></span> Стиль загружается…' : '';
  } catch (e) { toast(e.message, 'err'); S.stats = []; }
  const el = $('#st-list');
  if (!el) return;
  if (wait) { el.innerHTML = `<div class="empty-list">${wait}</div>`; return; }
  if (!S.stats.length) { el.innerHTML = '<div class="empty-list">Пока нечего считать — выучи стиль по перепискам (раздел «Мой стиль»).</div>'; return; }
  const max = S.stats[0].total || 1;
  el.innerHTML = S.stats.map((c) => `<button class="st-item ${S.statSel === c.id ? 'on' : ''}" data-act="stat-pick" data-id="${esc(c.id)}">
      ${avatar(c.title, c.peer)}<span class="st-name">${esc(c.title)}<i style="width:${Math.max(3, Math.round(c.total / max * 100))}%"></i></span><b>${fmtNum(c.total)}</b></button>`).join('');
  if (!S.statSel) { S.statSel = S.stats[0].id; }
  loadStatDetail();
}

async function loadStatDetail() {
  $$('#st-list .st-item').forEach((b) => b.classList.toggle('on', b.dataset.id === S.statSel));
  const el = $('#st-detail');
  if (!el || !S.statSel) return;
  el.innerHTML = '<div class="loading"><span class="spin"></span> Считаю…</div>';
  let d;
  try { d = await api(`/api/stats/${enc(S.statSel)}`); } catch (e) { el.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  const pct = d.total ? Math.round(d.mine / d.total * 100) : 0;
  const bars = (arr, labels, cls = '') => {
    const mx = Math.max(1, ...arr.map((v) => (Array.isArray(v) ? v[0] + v[1] : v)));
    return `<div class="bars ${cls}">${arr.map((v, i) => {
      const [a, b] = Array.isArray(v) ? v : [v, 0];
      return `<div class="bar" title="${esc(labels[i])}: ${a + b}"><i class="b2" style="height:${(b / mx) * 100}%"></i><i class="b1" style="height:${(a / mx) * 100}%"></i><span>${esc(labels[i])}</span></div>`;
    }).join('')}</div>`;
  };
  const hours = d.hours_me.map((v, i) => [v, d.hours_them[i]]);
  const hl = Array.from({ length: 24 }, (_, i) => (i % 3 === 0 ? String(i) : ''));
  const wd = ['пн', 'вт', 'ср', 'чт', 'пт', 'сб', 'вс'];
  const ml = d.months.map(([k]) => k.slice(5) + '.' + k.slice(2, 4));
  const startsWho = d.starts.me === d.starts.them ? 'поровну' : d.starts.me > d.starts.them ? 'чаще ты' : 'чаще собеседник';
  el.innerHTML = `<h2 class="st-title">${esc(d.title)}</h2>
    <p class="muted">${d.first ? `с ${esc(new Date(d.first * 1000).toLocaleDateString('ru-RU'))} по ${esc(new Date(d.last * 1000).toLocaleDateString('ru-RU'))} · ` : ''}${fmtNum(d.days)} ${plural(d.days, 'день', 'дня', 'дней')} переписки</p>
    <div class="tiles">
      <div class="tile"><b>${fmtNum(d.total)}</b><span>сообщений</span></div>
      <div class="tile green"><b>${pct}%</b><span>твоих (${fmtNum(d.mine)})</span></div>
      <div class="tile"><b>${fmtNum(d.starts.me)} / ${fmtNum(d.starts.them)}</b><span>начинает разговор: ${startsWho}</span></div>
      <div class="tile amber"><b>${fmtDur(d.reply_me)}</b><span>ты отвечаешь (обычно)</span></div>
      <div class="tile"><b>${fmtDur(d.reply_them)}</b><span>${d.kind === 'group' ? 'отвечают тебе' : 'отвечают тебе'}</span></div>
    </div>
    <section class="sec"><h2>По часам <span class="legend"><i class="l1"></i>ты <i class="l2"></i>${d.kind === 'group' ? 'остальные' : 'собеседник'}</span></h2>${bars(hours, hl)}</section>
    <section class="sec"><h2>По дням недели</h2>${bars(d.week, wd, 'wide')}</section>
    ${d.months.length > 1 ? `<section class="sec"><h2>По месяцам</h2>${bars(d.months.map(([, v]) => v), ml, 'wide')}</section>` : ''}
    <section class="sec"><h2>Любимые эмодзи</h2>
      <p><span class="muted">Ты:</span> <span class="emo">${d.emoji_me.join(' ') || '—'}</span></p>
      <p><span class="muted">${d.kind === 'group' ? 'Остальные' : 'Собеседник'}:</span> <span class="emo">${d.emoji_them.join(' ') || '—'}</span></p>
    </section>`;
}

// ------------------------------------------------------------------ сводка и обещания

const REMIND = [['60', 'через час'], ['180', 'через 3 часа'], ['evening', 'вечером'], ['morning', 'завтра утром']];
const dueCount = () => S.state?.promises?.due || 0;
function minutesTo(hour, tomorrow = false) {
  const now = new Date(), at = new Date(now);
  at.setHours(hour, 0, 0, 0);
  if (tomorrow || at <= now) at.setDate(at.getDate() + 1);
  return Math.max(1, Math.round((at - now) / 60000));
}
function dueLabel(ts) {
  const d = new Date(ts * 1000), now = new Date();
  const tm = d.toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' });
  if (d.toDateString() === now.toDateString()) return `сегодня в ${tm}`;
  const t = new Date(now); t.setDate(now.getDate() + 1);
  if (d.toDateString() === t.toDateString()) return `завтра в ${tm}`;
  return d.toLocaleDateString('ru-RU', { weekday: 'long', day: 'numeric', month: 'long' }) + ` в ${tm}`;
}

function renderDigest() {
  $('#main').innerHTML = `<div class="page"><div class="page-in">
    <h1 class="ptitle">Сводка</h1>
    <p class="psub">Что Yukogram сделал за день, где звал тебя, кто ждёт ответа — и что ты обещал.</p>
    <div class="seg seg-sm" id="digest-day">${[['today', 'Сегодня'], ['yesterday', 'Вчера']].map(([k, n]) => `<button class="${S.digestDay === k ? 'on' : ''}" data-act="digest-day" data-v="${k}">${n}</button>`).join('')}</div>
    <div id="digest"><div class="loading"><span class="spin"></span> Собираю…</div></div>
  </div></div>`;
  loadDigest();
}

async function loadDigest() {
  if (S.page !== 'digest') return;
  $$('#digest-day button').forEach((b) => b.classList.toggle('on', b.dataset.v === S.digestDay));
  const d = new Date();
  if (S.digestDay === 'yesterday') d.setDate(d.getDate() - 1);
  const day = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  try {
    const [dg, pl] = await Promise.all([api(`/api/digest?day=${day}`), api('/api/promises')]);
    S.digest = dg;
    S.promisesList = pl;
  } catch (e) { toast(e.message, 'err'); return; }
  renderDigestBody();
}

function renderDigestBody() {
  const el = $('#digest');
  if (!el || !S.digest) return;
  const g = S.digest, pl = S.promisesList || { open: [], done: [] };
  const tile = (n, label, cls = '') => `<div class="tile ${cls}"><b>${fmtNum(n)}</b><span>${label}</span></div>`;
  const now = Date.now() / 1000;
  const prow = (x) => `<div class="prow ${x.due <= now ? 'due' : ''}">
      <div class="pmain"><div class="ptop"><b>${esc(x.chat_name)}</b><span class="tag ${x.kind === 'promise' ? 'edit' : 'info'}">${x.kind === 'promise' ? (x.by === 'auto' ? 'обещал Yukogram' : 'ты обещал') : 'напоминание'}</span>
        <span class="muted">${x.due <= now ? 'пора: ' : ''}${esc(dueLabel(x.due))}</span></div>
        <div class="ptext">${x.who ? `<span class="muted">${esc(x.who)}: </span>` : ''}«${esc(x.text)}»</div></div>
      <div class="pacts"><button class="btn small primary" data-act="promise-act" data-id="${esc(x.id)}" data-v="done">Сделано</button>
        <button class="btn small" data-act="promise-act" data-id="${esc(x.id)}" data-v="snooze" data-m="60">+1 час</button>
        <button class="btn small" data-act="open-chat-go" data-id="${esc(x.chat)}">Открыть чат</button>
        <button class="btn small ghost" data-act="promise-act" data-id="${esc(x.id)}" data-v="remove">Убрать</button></div>
    </div>`;
  el.innerHTML = `
    <div class="tiles">${tile(g.auto_sent, 'ответил сам', 'green')}${tile(g.needs_you.length, 'звал тебя', 'amber')}${tile(g.you_sent, 'ты отправил через Yukogram')}${tile(g.deleted, 'удалили сообщений', 'red')}</div>
    ${g.auto_chats.length ? `<p class="muted dg-line">Отвечал сам: ${g.auto_chats.map(([n, k]) => `${esc(n)} (${k})`).join(', ')}</p>` : ''}
    <section class="sec"><h2>Обещания и напоминания ${pl.open.length ? `<span class="muted">· ${pl.open.length}</span>` : ''}</h2>
      ${pl.open.length ? `<div class="plist">${pl.open.map(prow).join('')}</div>` : '<p class="hint">Пока ничего. Напиши «завтра скину» — и Yukogram напомнит. Или нажми будильник на любом сообщении.</p>'}
    </section>
    ${S.digestDay === 'today' ? `<section class="sec"><h2>Ждут ответа ${g.waiting.length ? `<span class="muted">· ${g.waiting.length}</span>` : ''}</h2>
      ${g.waiting.length ? `<div class="wlist">${g.waiting.map((c) => `<div class="citem" data-act="open-chat-go" data-id="${esc(c.id)}" role="button" tabindex="0">${avatar(c.name, c.id)}
        <div class="cbody"><div class="cline"><span class="cname">${esc(c.name)}</span><span class="ctime">${listTime(c.t)}</span></div>
        <div class="cline"><span class="clast">${esc(c.last || '')}</span><span class="cflags"><b class="unread">${c.unread}</b></span></div></div></div>`).join('')}</div>` : '<p class="hint">Никто не ждёт — все прочитаны.</p>'}
    </section>` : ''}
    <section class="sec"><h2>Где Yukogram звал тебя ${g.needs_you.length ? `<span class="muted">· ${g.needs_you.length}</span>` : ''}</h2>
      ${g.needs_you.length ? `<div class="jlist">${g.needs_you.map((x) => `<div class="jrow"><time>${hhmm(x.t)}</time><span class="jkind amber">Позвал тебя</span>
        <div class="jtext"><span class="chat-name">${esc(x.chat)}</span>${x.text ? ': ' + esc(x.text) : ''}${x.note ? `<span class="jnote">${esc(x.note)}</span>` : ''}</div></div>`).join('')}</div>` : '<p class="hint">Ни разу.</p>'}
    </section>`;
}

// ------------------------------------------------------------------ оформление

const ACCENTS = ['#3390ec', '#4a3aff', '#8e5cf7', '#e05297', '#e5533d', '#f08c24', '#2fa84f', '#14a3a3', '#5b6b7f'];
const WALLS = [['doodle', 'Узор'], ['dawn', 'Рассвет'], ['sea', 'Море'], ['mint', 'Мята'], ['sunset', 'Закат'],
  ['solid', 'Цвет'], ['none', 'Без фона'], ['image', 'Своя картинка']];

function lookPreview() {
  return `<div class="look-preview wall" aria-hidden="true">
    <div class="day">Сегодня</div>
    <div class="b in"><span class="who" style="color:${nameColor('Аня')}">Аня</span>го вечером в кино?<span class="t">${tfmt(Date.now() / 1000 - 120)}</span></div>
    <div class="b out">го, во сколько?<span class="t">${tfmt(Date.now() / 1000 - 60)}<span class="tick">✓</span></span></div>
    <div class="b out ghost">давай в 8)</div>
  </div>`;
}

// ------------------------------------------------------------------ удалённые и изменённые

const ARCH_KINDS = [['all', 'Все'], ['deleted', 'Удалённые'], ['edited', 'Изменённые']];

function renderDeleted() {
  $('#main').innerHTML = `<div class="page"><div class="page-in">
    <h1 class="ptitle">Удалённые и изменённые</h1>
    <p class="psub">Сообщения, которые удалили или изменили после отправки, — во всех чатах. Yukogram видит только то, что пришло, пока он работал.</p>
    <div class="arch-bar">
      <div class="seg seg-sm" id="arch-kind">${ARCH_KINDS.map(([k, n]) => `<button class="${S.archKind === k ? 'on' : ''}" data-act="arch-kind" data-v="${k}">${n}</button>`).join('')}</div>
      <input class="inp" id="arch-q" type="search" placeholder="Поиск по тексту, имени, чату" value="${esc(S.archQ)}" autocomplete="off">
    </div>
    <div class="arch-stats muted" id="arch-stats"></div>
    <div class="arch-list" id="arch-list"><div class="loading"><span class="spin"></span> Загружаю…</div></div>
  </div></div>`;
  loadDeleted();
}

async function loadDeleted() {
  if (S.page !== 'deleted') return;
  $$('#arch-kind button').forEach((b) => b.classList.toggle('on', b.dataset.v === S.archKind));
  try {
    S.arch = await api(`/api/archive?kind=${enc(S.archKind)}&q=${enc(S.archQ)}`);
  } catch (e) { toast(e.message, 'err'); S.arch = { items: [], stats: null }; }
  renderDeletedList();
}

function renderDeletedList() {
  const el = $('#arch-list');
  if (!el || !S.arch) return;
  const st = S.arch.stats;
  const se = $('#arch-stats');
  if (se && st) se.textContent = `Сохранено ${fmtNum(st.messages)} ${plural(st.messages, 'сообщение', 'сообщения', 'сообщений')}: удалено ${fmtNum(st.deleted)}, изменено ${fmtNum(st.edited)} · ${(st.bytes / 1048576).toFixed(1).replace('.', ',')} МБ`;
  if (!S.state.settings.archive_on) {
    el.innerHTML = '<div class="empty-list">Сохранение выключено — включи его в Настройках → «Удалённые и изменённые».</div>';
    return;
  }
  if (!S.arch.items.length) {
    el.innerHTML = `<div class="empty-list">${S.archQ ? 'Ничего не нашлось.' : 'Пока пусто. Когда кто-нибудь удалит или изменит сообщение, оно появится здесь.'}</div>`;
    return;
  }
  el.innerHTML = S.arch.items.map((m) => {
    const photo = m.saved_photo ? `<img class="ph" loading="lazy" alt="фото" data-photo src="${photoUrl(m.chat, m.id)}">` : '';
    const media = m.media ? `<span class="media">${esc(mediaLabel(m.media, m.emoji))}</span> ` : '';
    const open = S.openEdits.has(String(m.id));
    return `<div class="arow ${m.deleted ? 'is-del' : 'is-edit'}">
      <div class="ahead"><b class="chat-name">${esc(m.chat_name || 'чат')}</b><span class="muted">${esc(m.out ? 'Ты · ' : (m.who && m.who !== m.chat_name ? m.who + ' · ' : ''))}${esc(fullTime(m.t))}</span>
        <span class="spacer"></span>
        ${m.deleted ? `<span class="tag del">${ICON.trash} удалено ${esc(fullTime(m.deleted))}</span>` : '<span class="tag edit">изменено</span>'}</div>
      <div class="atext">${photo}${media}${esc(m.text) || (m.media ? '' : '<i class="muted">пусто</i>')}</div>
      ${m.edits && m.edits.length ? `<button class="btn small ghost" data-act="edits-toggle" data-id="${esc(m.id)}">${open ? 'Скрыть прошлые версии' : `Как было (${m.edits.length})`}</button>
        ${open ? `<div class="edits">${m.edits.slice().reverse().map((e) => `<div class="edit"><span>было${e.t ? ' до ' + esc(fullTime(e.t)) : ''}:</span> ${esc(e.text) || '<i>пусто</i>'}</div>`).join('')}</div>` : ''}` : ''}
      <div class="aacts"><button class="btn small" data-act="arch-open" data-chat="${esc(m.chat)}">Открыть чат</button>
        <button class="btn small ghost" data-act="arch-forget" data-chat="${esc(m.chat)}" data-id="${esc(m.id)}">Убрать</button></div>
    </div>`;
  }).join('');
}

// ------------------------------------------------------------------ справка

const HELP_TIPS = [
  ['Режим чата', '«Выкл» — Yukogram молчит, варианты только по кнопке. «Подсказки» — предлагает варианты на каждое новое сообщение. «Авто» — отвечает сам после отсчёта, который можно отменить.'],
  ['Режим ответа', 'Тон для каждого чата: «Как я», «Коротко», «С юмором» и другие. Под вариантами можно попросить ещё в другом тоне.'],
  ['Нижнее поле в чате', 'Enter — Yukogram сформулирует ответ твоими словами (можно написать смысл). Ctrl+Enter — отправить текст как есть.'],
  ['Уровень усилий', 'В Настройках → ИИ. Выше — модель дольше думает: точнее, но медленнее и затратнее. В «Проверке» можно сравнить уровни.'],
  ['Собеседник', 'Кнопка «Собеседник» в чате: какой это человек — его характер, что ему важно, что его задевает, — и как он пишет. Yukogram учитывает это в каждом ответе, но пишет в твоём обычном стиле, а над вариантами пишет, что учёл.'],
  ['Спор и перепалка', 'Режимы «Переспорить» и «Перепалка» — внизу чата или в списке режимов. Yukogram разбирает, где собеседник неправ, ищет, что он писал раньше, и предлагает ходы разными тактиками. В споре он никогда не отвечает сам.'],
  ['Новая версия', 'Стиль, настройки и вход в Telegram хранятся в общей папке и подхватываются новой версией сами. На другой компьютер — «Мой стиль» → «Сохранить стиль в файл».'],
  ['Автозапуск', 'Настройки → Программа → «Запускать вместе с Windows»: не запускать, тихо у часов или с окном.'],
  ['Значок у часов', 'Щелчок — открыть окно Yukogram. Правая кнопка — пауза авто-ответов, «Открыть в браузере» и выключение. Крестик в окне Yukogram его не выключает.'],
  ['Когда Yukogram не отвечает сам', 'Стоп-слова (деньги, коды, пароли), темы из списка «О чём всегда звать тебя», ответ не в твоём стиле, пауза, спор, лимит запросов, ИИ не отвечает — тогда он показывает варианты и зовёт тебя. Почему — видно в «Журнале».'],
  ['Фото и голосовые', 'Свежие фото собеседника Yukogram показывает Claude, а голосовые и кружки расшифровывает Telegram, а когда тот не может (нет Premium) — распознаватель речи прямо на этом компьютере (звук Claude не принимает). И отвечает на них. Выключить — Настройки → Подсказки.'],
  ['Учить стиль заново','Уже выученные чаты не пролистываются с начала: Yukogram докачивает только новые сообщения. «Мой стиль» → «Докачать новое во всех выученных».'],
  ['Если что-то не так', 'Загляни в «Журнал». Подробный журнал программы — файлы log.txt и console.log в папке с данными: Настройки → Программа → «Открыть».'],
];

async function renderHelp() {
  if (!S.changelog) {
    $('#main').innerHTML = '<div class="loading"><span class="spin"></span> Загружаю…</div>';
    try { S.changelog = await api('/api/changelog'); } catch (e) { toast(e.message, 'err'); return; }
    if (S.page !== 'help') return;
  }
  const { version, versions } = S.changelog;
  const total = versions.reduce((n, v) => n + v.items.length, 0);
  const most = Math.max(...versions.map((v) => v.items.length));
  const word = (n) => plural(n, 'добавление', 'добавления', 'добавлений');
  $('#main').innerHTML = `<div class="page"><div class="page-in">
    <h1 class="ptitle">Справка</h1>
    <p class="psub">Сейчас установлена версия ${esc(version)}. Всего ${versions.length} ${plural(versions.length, 'версия', 'версии', 'версий')} и ${total} ${word(total)}.</p>
    <section class="sec"><h2>Коротко о главном</h2>
      <dl class="tips">${HELP_TIPS.map(([t, d]) => `<div><dt>${esc(t)}</dt><dd>${esc(d)}</dd></div>`).join('')}</dl>
    </section>
    <section class="sec"><h2>История версий</h2>
      <div class="versions">${versions.map((v) => `
        <article class="ver ${v.version === version ? 'cur' : ''}">
          <header>
            <span class="ver-num">${esc(v.version)}</span>
            <span class="ver-title">${esc(v.title)}</span>
            ${v.version === version ? '<span class="chip on">установлена</span>' : ''}
            <span class="spacer"></span>
            <time>${esc(v.date)}</time>
          </header>
          <div class="ver-count"><div class="bar"><i style="width:${Math.round((v.items.length / most) * 100)}%"></i></div><b>${v.items.length} ${word(v.items.length)}</b></div>
          <ul>${v.items.map((it) => `<li>${esc(it)}</li>`).join('')}</ul>
        </article>`).join('')}</div>
    </section>
  </div></div>`;
  if (S.state.settings.seen_version !== version) {
    try {
      const r = await api('/api/settings', { seen_version: version });
      S.state.settings = r.settings;
      renderNav();
    } catch (e) { /* не страшно */ }
  }
}

// ------------------------------------------------------------------ настройки

const field = (key, label, inner, help = '') => `<div class="row"><label for="f-${key}">${label}</label><div>${inner}${help ? `<div class="help">${help}</div>` : ''}</div></div>`;
const txt = (key, ph = '', type = 'text') => `<input class="inp" type="${type}" id="f-${key}" data-set="${key}" value="${esc(S.state.settings[key])}" placeholder="${esc(ph)}" autocomplete="off" spellcheck="false">`;
const num = (key, min, max, suffix = '') => `<input class="inp num" type="number" id="f-${key}" data-set="${key}" min="${min}" max="${max}" value="${esc(S.state.settings[key])}">${suffix ? `<span class="suffix">${suffix}</span>` : ''}`;
const sw = (key) => `<label class="sw"><input type="checkbox" id="f-${key}" data-set="${key}" ${S.state.settings[key] ? 'checked' : ''}><span></span></label>`;
function voiceHelp() {
  const md = (S.state && S.state.media) || {};
  const local = !!(S.state && S.state.stt && S.state.stt.installed);
  let t = 'Claude сам звук не слушает, поэтому голосовые и кружки сначала расшифровывает Telegram, а когда он не может — распознаватель речи на этом компьютере. Claude получает текст. ';
  if (md.premium === true) t += 'У тебя Telegram Premium — Telegram расшифровывает всё.';
  else if (md.premium === false) t += 'Telegram Premium нет: Telegram даёт пару бесплатных расшифровок в неделю, остальное — распознаватель на этом компьютере.';
  if (md.trial_left != null) t += ` Бесплатных расшифровок Telegram осталось: ${md.trial_left}.`;
  if (md.voice_block && !local) t += ` Сейчас: ${md.voice_block}.`;
  return esc(t);
}

// Распознавание речи на этом компьютере: установлено / ставится (с прогрессом) / кнопка «Установить»
function sttHtml() {
  const t = (S.state && S.state.stt) || {};
  if (!S.state || S.state.demo) return '';
  if (t.installed) return '<p class="help">✅ Распознавание речи на этом компьютере установлено — голосовые расшифровываются и без Telegram Premium, звук никуда не уходит.</p>';
  if (t.installing) {
    const mb = (x) => fmtNum(Math.round((x || 0) / 1048576));
    const pct = t.total ? Math.max(2, Math.round((t.done / t.total) * 100)) : 5;
    return `<div class="progress"><i style="width:${pct}%"></i></div>
      <p class="help"><span class="spin"></span> ${esc(t.stage || 'Ставлю распознавание речи…')}${t.total ? ` — ${mb(t.done)} из ${mb(t.total)} МБ` : ''}
      <button class="btn small" data-act="stt-cancel">Отменить</button></p>`;
  }
  return `<div class="actions"><button class="btn" data-act="stt-install">Установить распознавание речи (~${t.size_mb || 600} МБ)</button></div>
    ${t.error ? `<p class="help err">Не получилось: ${esc(t.error)}</p>` : ''}
    <p class="help">Один раз скачается распознаватель речи Whisper — дальше голосовые расшифровываются на этом компьютере, бесплатно, звук никуда не уходит. Если Telegram сам не расшифрует голосовое, Yukogram поставит распознаватель и без кнопки.</p>`;
}
const area = (key, rows = 4) => `<textarea class="inp" id="f-${key}" data-set="${key}" rows="${rows}" spellcheck="false">${esc(S.state.settings[key])}</textarea>`;

function renderSettings() {
  const st = S.state, s = st.settings, prov = s.llm_provider;
  const top = scrollBefore('settings');
  const sections = `
    <section class="sec" id="sec-ai"><h2>ИИ</h2><div id="ai-block"></div></section>

    <section class="sec" id="sec-telegram"><h2>Telegram</h2><div id="tg-block"></div></section>

    <section class="sec" id="sec-suggest"><h2>Подсказки</h2>
      ${field('variants', 'Сколько вариантов предлагать', num('variants', 1, 5))}
      ${field('auto_suggest', 'Предлагать варианты сразу', sw('auto_suggest'), 'Как только тебе написали в чате с подсказками. Если выключить — Yukogram только сообщит о сообщении, а варианты будут по кнопке. Так дешевле.')}
      ${field('history_len', 'Сколько сообщений видит ИИ', num('history_len', 6, 300, 'последних, твоих и чужих'))}
      ${field('style_polish', 'Подгонять точки и заглавные', sw('style_polish'), 'Если ты почти не ставишь точку в конце и пишешь с маленькой буквы — Yukogram тоже не будет.')}
      ${field('consider_person', 'Учитывать собеседника', sw('consider_person'), 'Какой это человек: его характер, что для него важно, что его задевает (карточка собеседника), и как он пишет. Пишет Yukogram всё равно в твоём общем стиле. Если выключить, Yukogram отвечает всем одинаково.')}
      ${field('see_photos', 'Смотреть фото', sw('see_photos'), 'Фото из свежих сообщений собеседника (до 4 за раз) уходят в Claude вместе с перепиской: он видит, что на них, и отвечает с учётом этого.')}
      ${field('see_videos', 'Смотреть видео', sw('see_videos'), 'Видео, гифки и кружки: Yukogram берёт из ролика несколько кадров (Claude видит их картинками), а речь из видео расшифровывает распознаватель на этом компьютере. Видео больше 40 МБ — только обложка. По ссылкам Yukogram не переходит никогда.')}
      ${field('react_on', 'Ставить реакции', sw('react_on'), 'Yukogram может ответить реакцией (😂, 👍, ❤…) — или поставить её вместе с ответом, — если ты сам так делаешь в этой переписке. Видит, где ты ставил реакции раньше.')}
      ${field('stickers_on', 'Отвечать твоими стикерами', sw('stickers_on'), 'Только твоими: Yukogram берёт стикеры, которые ты сам отправлял (из выученных переписок и новых), и выбирает по эмодзи. Чужих и выдуманных не бывает.')}
      ${field('see_stickers', 'Смотреть стикеры', sw('see_stickers'), 'Claude видит сам стикер картинкой (у анимированных — первый кадр), а не только эмодзи, — и понимает, что им хотели сказать.')}
      ${field('hear_voice', 'Слушать голосовые', sw('hear_voice'), voiceHelp())}
      ${st.demo ? '' : `<div class="row"><label>Распознавание речи</label><div id="stt-box">${sttHtml()}</div></div>`}
    </section>

    <section class="sec" id="sec-auto"><h2>Авто-ответы</h2>
      <p class="hint">Работают только в чатах, где выбран режим «Авто».</p>
      ${field('auto_delay_min', 'Отвечать через', `<div class="pair">${num('auto_delay_min', 0, 3600)}<span>до</span>${num('auto_delay_max', 0, 3600, 'сек')}</div>`, 'Случайная пауза, как у живого человека. Пока идёт отсчёт, ответ можно отменить или поправить.')}
      ${field('wait_typing', 'Ждать, пока собеседник допишет', `<div class="pair">${num('wait_typing', 0, 120, 'сек')}</div>`, 'Люди часто пишут несколькими сообщениями подряд. Если видно «печатает…», Yukogram ждёт, пока собеседник перестанет, а не печатает 3 секунды — отвечает, не дожидаясь всей паузы. Касается и подсказок.')}
      ${field('auto_ask_if_unsure', 'Если не уверен — звать тебя', sw('auto_ask_if_unsure'), 'Встречи, деньги, обещания, серьёзные разговоры, голосовые и незнакомцы: Yukogram не отвечает сам, а показывает варианты тебе.')}
      ${field('escalate_topics', 'О чём всегда звать тебя', area('escalate_topics', 6), 'Каждая тема — с новой строки. ИИ видит этот список и в таких разговорах не отвечает сам, а зовёт тебя с объяснением.')}
      ${field('escalate_words', 'Стоп-слова', area('escalate_words', 3), 'Через запятую. Если в сообщении есть слово, которое начинается так, авто-ответ не уйдёт никогда — даже если ИИ уверен. Проверяется без ИИ.')}
      ${field('auto_pause_on_manual', 'Когда ты пишешь сам, не вмешиваться', `<div class="pair">${num('auto_pause_on_manual', 0, 1440, 'мин')}</div>`)}
      ${field('auto_max_per_hour', 'Не больше авто-ответов в чат', `<div class="pair">${num('auto_max_per_hour', 1, 120, 'в час')}</div>`)}
      ${field('auto_typing', 'Показывать «печатает…»', sw('auto_typing'), 'Сколько печатать — в разделе «Как Yukogram печатает».')}
      ${field('auto_mark_read', 'Отмечать прочитанным перед ответом', sw('auto_mark_read'))}
      ${field('groups_only_mentions', 'В группах — только когда обращаются к тебе', sw('groups_only_mentions'), 'Когда тебя упомянули или ответили на твоё сообщение.')}
    </section>

    <section class="sec" id="sec-typing"><h2>Как Yukogram печатает</h2>
      <p class="hint">Пока Yukogram «печатает», собеседник видит «печатает…». Общее для авто-ответов и для отправки из подсказок.</p>
      ${field('typing_speed', 'Скорость печати', `<div class="pair">${num('typing_speed', 1, 60, 'символов в секунду')}</div>`, 'Длинное сообщение печатается дольше, короткое — быстрее. Обычный человек на телефоне — около 5–15 символов в секунду.')}
      ${field('typing_max', 'Не дольше', `<div class="pair">${num('typing_max', 1, 120, 'сек на сообщение')}</div>`)}
      ${field('typing_gap', 'Пауза между сообщениями', `<div class="pair">${num('typing_gap', 0, 60, 'сек')}</div>`, 'Когда ответ — несколько коротких сообщений подряд.')}
      ${field('send_typing', 'Печатать и когда отправляю сам', sw('send_typing'), 'Кнопки «Отправить» в подсказках и «Отправить как есть»: сначала «печатает…», потом сообщение.')}
      ${field('send_delay_min', 'Когда отправляю сам — отправлять через', `<div class="pair">${num('send_delay_min', 0, 3600)}<span>до</span>${num('send_delay_max', 0, 3600, 'сек')}</div>`, '0 и 0 — сразу. Иначе, как в авто-ответе, идёт отсчёт: его можно отменить, поправить текст или отправить сейчас.')}
    </section>

    <section class="sec" id="sec-premium"><h2>Как Premium — только локально</h2>
      <p class="hint">То, что в Telegram за Premium или есть только в модах вроде AyuGram, — здесь, на этом компьютере. Голосовые Yukogram уже расшифровывает сам, удалённые сообщения — ниже.</p>
      ${field('ghost', 'Режим призрака', sw('ghost'), 'Yukogram не выдаёт, что ты здесь. Включается и в меню ☰. Касается того, что делает Yukogram; Telegram на телефоне живёт своей жизнью.')}
      ${field('ghost_read', '…не отмечать прочитанным', sw('ghost_read'), 'Даже когда Yukogram отвечает. Отметить вручную — кнопка с глазом в заголовке чата или «Прочитать все чаты» в меню.')}
      ${field('ghost_typing', '…не показывать «печатает…»', sw('ghost_typing'))}
      ${field('ghost_offline', '…не появляться в сети', sw('ghost_offline'), 'Yukogram сам говорит Telegram, что ты не в сети, — и после каждой отправки.')}
      ${field('streamer', 'Режим стримера', sw('streamer'), 'Имена, фото и тексты размыты, пока не наведёшь мышь, — чтобы показывать экран без лишнего.')}
      ${field('filters', 'Фильтры', area('filters', 4), 'Сообщения с этими словами Yukogram скрывает в чате (их можно раскрыть). Каждое правило — с новой строки: слово или /регулярное выражение/. Проверяется и имя отправителя.')}
      ${field('filters_skip', 'Не отвечать на скрытое', sw('filters_skip'), 'На сообщения, скрытые фильтром, Yukogram не отвечает и не предлагает вариантов.')}
      <div class="row"><label>Ещё</label><div class="help" style="margin:0">Перевод: кнопка «Перевести» на сообщении не на русском. «Что я пропустил»: кнопка со строчками в заголовке чата. Поиск по всем сообщениям, и удалённым тоже: в поиске над чатами, от трёх букв.</div></div>
    </section>

    <section class="sec" id="sec-promises"><h2>Обещания, сводка, стиль</h2>
      ${field('promises_on', 'Напоминать об обещаниях', sw('promises_on'), 'Ты (или Yukogram за тебя) написал «завтра скину», «позвоню вечером», «ща гляну» — Yukogram напомнит в это время. Если когда — не сказано, через 3 часа. Без ИИ. Напоминание на любое сообщение — кнопка с будильником на сообщении.')}
      ${field('digest_on', 'Сводка за день', `<div class="pair">${sw('digest_on')}<span class="muted">в</span><input class="inp time" type="time" id="f-digest_time" data-set="digest_time" value="${esc(s.digest_time)}"></div>`, 'Уведомлением: сколько Yukogram ответил сам, где звал тебя, кто ждёт ответа, что ты обещал. Подробно — в разделе «Сводка».')}
      ${field('auto_learn', 'Дообучать стиль само', sw('auto_learn'), 'Раз в сутки Yukogram докачивает новые сообщения из уже выученных чатов — стиль не устаревает. Как кнопка «Докачать новое», только без тебя.')}
    </section>

    <section class="sec" id="sec-archive"><h2>Удалённые и изменённые</h2>
      <p class="hint">Yukogram хранит у себя копию переписки — поэтому видно, что удалили и как было до правки. Только то, что пришло, пока Yukogram работал. Всё лежит на этом компьютере.</p>
      ${field('archive_on', 'Сохранять сообщения', sw('archive_on'), 'Удалённые сообщения остаются в чате с пометкой «удалено», у изменённых — кнопка «изменено» с прошлым текстом. Все сразу — в разделе «Удалённые».')}
      ${field('archive_mode', 'Где сохранять', `<div class="seg">${[['all', 'Во всех чатах'], ['only', 'Только в выбранных']].map(([v, n]) => `<button class="${(s.archive_mode || 'all') === v ? 'on' : ''}" data-act="set-ui" data-k="archive_mode" data-v="${v}">${n}</button>`).join('')}</div>`, 'В самом чате можно включить или выключить отдельно: нажми на имя или фото в шапке чата — откроется профиль, и под сведениями о человеке будет блок «Удалённые и правки в этом чате». «Во всех, кроме…» — это «Во всех чатах» и выключить в нужных.')}
      <div id="arch-warn">${archWarnHtml()}</div>
      <div class="row"><label>Чаты, где иначе</label><div id="arch-list">${archListHtml()}</div></div>
      ${field('archive_photos', 'Сохранять фото из личек', sw('archive_photos'), 'Тогда видно и удалённые фото, и исчезающие.')}
      ${field('notify_deleted', 'Уведомлять об удалении', sw('notify_deleted'), 'Кто-то удалил сообщение — придёт уведомление с его текстом.')}
      ${field('archive_days', 'Хранить обычные сообщения', `<div class="pair">${num('archive_days', 1, 3650, 'дней')}</div>`, 'Удалённые и изменённые хранятся всегда, пока не уберёшь сам.')}
      <div class="row"><label>Очистить</label><div><button class="btn small" data-act="arch-clear">Убрать всю копию переписки</button></div></div>
    </section>

    <section class="sec" id="sec-look"><h2>Оформление</h2>
      <p class="hint">Как в Telegram, только настраивается больше. Видно сразу.</p>
      ${lookPreview()}
      ${field('theme', 'Тема', `<div class="seg">${[['system', 'Как в системе'], ['light', 'Светлая'], ['dark', 'Тёмная'], ['night', 'Ночная']].map(([v, n]) => `<button class="${s.theme === v ? 'on' : ''}" data-act="set-theme" data-v="${v}">${n}</button>`).join('')}</div>`)}
      ${field('ui_accent', 'Главный цвет', `<div class="swatches">${ACCENTS.map((c) => `<button class="swatch ${s.ui_accent.toLowerCase() === c ? 'on' : ''}" style="background:${c}" data-act="set-accent" data-v="${c}" aria-label="Цвет ${c}"></button>`).join('')}
        <label class="swatch custom" title="Свой цвет"><input type="color" id="f-ui_accent" data-set="ui_accent" value="${esc(s.ui_accent)}"></label></div>`)}
      ${field('ui_wall', 'Фон чата', `<div class="walls">${WALLS.map(([v, n]) => `<button class="wall-tile ${s.ui_wall === v ? 'on' : ''}" data-wall="${v}" data-act="set-wall" data-v="${v}"><i></i><span>${n}</span></button>`).join('')}</div>
        <input type="file" id="wall-file" accept="image/jpeg,image/png,image/webp" hidden>
        ${s.ui_wall === 'solid' ? `<div class="pair" style="margin-top:8px"><span class="muted">Цвет фона</span><input type="color" id="f-ui_wall_color" data-set="ui_wall_color" value="${esc(s.ui_wall_color)}"></div>` : ''}`)}
      ${field('ui_bubble', 'Мои сообщения', `<div class="seg">${[['tint', 'Оттенок цвета'], ['green', 'Как в Telegram'], ['solid', 'Ярко']].map(([v, n]) => `<button class="${s.ui_bubble === v ? 'on' : ''}" data-act="set-ui" data-k="ui_bubble" data-v="${v}">${n}</button>`).join('')}</div>`)}
      ${field('ui_font', 'Размер текста', `<div class="pair"><input type="range" class="range" id="f-ui_font" data-set="ui_font" data-live="--fs" min="12" max="22" value="${s.ui_font}"><span class="suffix" id="v-ui_font">${s.ui_font} px</span></div>`)}
      ${field('ui_radius', 'Скругление сообщений', `<div class="pair"><input type="range" class="range" id="f-ui_radius" data-set="ui_radius" data-live="--br" min="4" max="24" value="${s.ui_radius}"><span class="suffix" id="v-ui_radius">${s.ui_radius} px</span></div>`)}
      ${field('ui_enter', 'Enter в поле сообщения', `<div class="seg">${[['suggest', 'Yukogram сформулирует'], ['send', 'Отправить как есть']].map(([v, n]) => `<button class="${s.ui_enter === v ? 'on' : ''}" data-act="set-ui" data-k="ui_enter" data-v="${v}">${n}</button>`).join('')}</div>`, 'Второе действие — Ctrl+Enter. Shift+Enter — новая строка.')}
      ${field('ui_rail', 'Папки слева', sw('ui_rail'), 'Все чаты, Личные, Группы, с Yukogram и «Нужен ты». Если выключить — папки вкладками над списком.')}
      ${field('ui_avatars', 'Фото профилей', sw('ui_avatars'), 'Yukogram скачивает маленькие фото из Telegram раз в несколько дней и хранит у себя.')}
      ${field('ui_compact', 'Плотный список чатов', sw('ui_compact'))}
      ${field('ui_seconds', 'Время с секундами', sw('ui_seconds'))}
      ${field('ui_scale', 'Масштаб интерфейса', `<div class="pair"><input type="range" class="range" id="ui-scale" min="80" max="160" step="5" value="${s.ui_scale || 100}"><span class="suffix" id="ui-scale-v">${s.ui_scale || 100}%</span></div>`, 'Всё окно крупнее или мельче — как «Масштаб» в Telegram.')}
      ${field('ui_motion', 'Анимации', `<div class="seg">${[['full', 'Все'], ['light', 'Лёгкие'], ['off', 'Без анимаций']].map(([v, n]) => `<button class="${(s.ui_motion || 'full') === v ? 'on' : ''}" data-act="set-ui" data-k="ui_motion" data-v="${v}">${n}</button>`).join('')}</div>`, 'Плавные переходы, перестановка чатов, волны от нажатий, смена темы кругом, «жидкие» шкалы лимитов. «Лёгкие» — без украшений, только движение по делу.')}
      ${field('ui_media', 'Картинки в чате', sw('ui_media'), 'Фото, стикеры и обложки видео, гифок и кружков — прямо в переписке, как в Telegram. Если выключить — пометки вроде «[стикер 😂]».')}
    </section>

    <section class="sec" id="sec-notify"><h2>Уведомления о сообщениях</h2>
      ${field('msg_notify', 'О новых сообщениях', `<div class="seg">${[['smart', 'Только важные'], ['all', 'Обо всех'], ['off', 'Не уведомлять']].map(([v, n]) => `<button class="${s.msg_notify === v ? 'on' : ''}" data-act="set-ui" data-k="msg_notify" data-v="${v}">${n}</button>`).join('')}</div>`, 'Важные: чаты со звёздочкой ★ (в заголовке чата), упоминания и ответы тебе в группах и сообщения с ключевыми словами. В чатах, где работает Yukogram, он и так зовёт тебя сам.')}
      ${field('notify_words', 'Ключевые слова', txt('notify_words', 'например: срочно, созвон, деньги'), 'Через запятую. Сообщение с таким словом — всегда уведомление.')}
      ${field('quiet_on', 'Тихие часы', `<div class="pair">${sw('quiet_on')}<span class="muted">с</span><input class="inp time" type="time" id="f-quiet_from" data-set="quiet_from" value="${esc(s.quiet_from)}"><span class="muted">до</span><input class="inp time" type="time" id="f-quiet_to" data-set="quiet_to" value="${esc(s.quiet_to)}"></div>`, 'Ночью уведомления молчат — кроме чатов со звёздочкой. Напоминания об обещаниях ждут утра, а утром — «пока ты спал»: что Yukogram сделал сам и кто писал.')}
      ${field('quiet_auto', 'Ночью отвечать самому', sw('quiet_auto'), 'В тихие часы чаты с режимом «Подсказки» работают как «Авто»: Yukogram отвечает сам, со всеми обычными проверками. Утром всё снова как было.')}
    </section>

    <section class="sec" id="sec-view"><h2>Уведомления на рабочем столе</h2>
      ${NATIVE()
        ? field('notify', 'Уведомления на рабочем столе', sw('notify'), 'Когда Yukogram предложил варианты или зовёт тебя, а его окно закрыто или свёрнуто. Уведомление приходит от значка у часов, щелчок по нему открывает нужный чат.')
        : field('notify', 'Уведомления на рабочем столе', `<div class="pair">${sw('notify')}<button class="btn small" data-act="notify-perm" id="perm-btn">${permText()}</button></div>`, 'Когда Yukogram предложил варианты или зовёт тебя. Вкладка с Yukogram должна быть открыта.')}
      ${field('sound', 'Звук', sw('sound'))}
    </section>

    <section class="sec" id="sec-money"><h2>Расходы на ИИ</h2>
      ${prov === 'claude_code'
        ? `<p>Ответы идут по твоей подписке Claude: деньги не списываются, тратятся лимиты. Запросов к Claude: ${fmtNum(st.usage.calls)}.</p>
           <p class="hint">Сколько лимита осталось, видно в настройках claude.ai (раздел об использовании) или командой /usage в Claude Code.</p>`
        : `<p>Сегодня ${money(st.usage.today)}, в этом месяце ${money(st.usage.month)}, всего ${money(st.usage.total)}. Запросов: ${fmtNum(st.usage.calls)}.</p>
           <p class="hint">Примерно: Haiku 5.5 — доли цента за ответ, Sonnet 5.5 — 1–2 цента. Точные цены — на platform.claude.com.</p>`}
      ${field('limit_guard', 'Беречь лимит Claude', sw('limit_guard'), 'Когда неделя Claude (все модели) дошла до 95%, Yukogram сам не ходит к ИИ — не отвечает за тебя и не дочитывает сообщения — до сброса лимита. Всё, что запускаешь кнопкой, работает. О 90% он предупредит заранее. Проценты спрашивает у Anthropic, как это делает сам Claude Code.')}
      ${field('daily_max_calls', 'Дневной лимит запросов', `<div class="pair">${num('daily_max_calls', 0, 100000, 'в день')}</div>`, `Сегодня: ${fmtNum((st.limit || {}).today || 0)}. При 80% Yukogram предупредит, при 100% — до завтра перестанет отвечать и подбирать варианты сам (по кнопке — можно). 0 — без лимита.`)}
    </section>

    <section class="sec" id="sec-files"><h2>Проверка файлов</h2>
      <p class="hint">Присланный файл Yukogram скачивает в память и разбирает: настоящий тип (не прячется ли программа под фото), что умеет программа (пароли браузеров, вход Telegram, кошельки, отправка в бота), сценарии, архивы, ярлыки, документы, приложения Android. Потом — Защитник Windows. У файла в переписке появляется щит: безопасно, осторожно или опасно и что это — стиллер, троян, шифровальщик. Сам файл никуда не отправляется.</p>
      <div class="actions" style="margin-bottom:10px"><button class="btn" data-act="fc-tool">${ICON.shield} Проверить файл с компьютера</button></div>
      ${downloadsDirHtml()}
      ${field('filecheck_auto', 'Проверять присланные файлы сразу', sw('filecheck_auto'), 'Иначе — по щелчку по файлу.')}
      ${field('filecheck_where', 'Где', `<div class="seg">${[['private', 'Только лички'], ['groups', 'Лички и группы'], ['all', 'И каналы']].map(([v, n]) => `<button class="${s.filecheck_where === v ? 'on' : ''}" data-act="set-ui" data-k="filecheck_where" data-v="${v}">${n}</button>`).join('')}</div>`)}
      ${field('filecheck_max_mb', 'Скачивать для проверки', `<div class="pair">${num('filecheck_max_mb', 1, 200, 'МБ и меньше')}</div>`, 'Файлы больше проверяются по имени и началу файла. Фото, видео и музыка, присланные файлом, — только по началу (не прячется ли там программа).')}
      ${field('filecheck_notify', 'Предупреждать об опасных', sw('filecheck_notify'), 'Уведомление, если прислали вирус, стиллер или фишинг.')}
      ${S.state.windows ? field('filecheck_defender', 'Защитник Windows', sw('filecheck_defender'), 'Ещё одна проверка — базами Защитника и облаком Microsoft. Если он найдёт угрозу, Windows может и сама показать уведомление — это нормально.') : ''}
      ${field('vt_key', 'Ключ VirusTotal', txt('vt_key', 'необязательно', 'password'), 'Бесплатный ключ: зарегистрируйся на <a href="https://www.virustotal.com/gui/join-us" target="_blank" rel="noopener">virustotal.com</a> → профиль → API Key. Тогда к итогу добавится мнение ~70 антивирусов. Туда уходит только хэш (отпечаток) файла, сам файл — нет.')}
      ${field('learn_feeds', 'Учиться на свежих базах abuse.ch', sw('learn_feeds'), 'Раз в день Yukogram скачивает открытые списки свежих вирусов и адресов их серверов и сверяет с ними файлы — у тебя на компьютере. Файлы и их хэши никуда не уходят. Нужен ключ ниже.')}
      ${field('abuse_key', 'Ключ abuse.ch', txt('abuse_key', 'бесплатный', 'password'), 'Получи его на <a href="https://auth.abuse.ch/" target="_blank" rel="noopener">auth.abuse.ch</a>: войди (Google, GitHub, X, LinkedIn или письмом) и в профиле, в разделе «Optional», создай Auth-Key. Ключ хранится только на этом компьютере.')}
      <div class="actions"><button class="btn" data-act="fc-tool">${ICON.spark} Чему научился анализатор</button></div>
    </section>

    <section class="sec" id="sec-protect"><h2>Защита</h2>
      <p class="hint">Ссылки в сообщениях, входы в твой аккаунт и разводы в переписке. Всё проверяется на этом компьютере; в Claude уходит только то, что правила сочли подозрительным. Устройства выкидывает только твоя кнопка.</p>
      <div class="actions" style="margin-bottom:10px"><button class="btn" data-act="protect">${ICON.guard} Устройства, код входа и журнал</button></div>
      ${field('protect_links', 'Проверять ссылки', sw('protect_links'), 'Подделки известных сайтов, скрытые подмены и ссылки из баз abuse.ch — без сети, сам сайт не открывается. Опасная ссылка помечена ⚠ и открывается только после предупреждения.')}
      ${field('protect_account', 'Следить за входами в аккаунт', sw('protect_account'), 'Новое устройство, чужой вход по твоему коду, код без запроса — сразу уведомление, даже в тихие часы.')}
      ${field('protect_scam', 'Антимошенник', sw('protect_scam'), 'Правила ищут разводы в личках и группах: просят код или деньги, зовут проголосовать, пишут от имени поддержки, раздают призы. Над таким сообщением — плашка, авто-ответ на него не уходит.')}
      ${field('protect_scam_ai', 'Дочитывать подозрительное с Claude', sw('protect_scam_ai'), 'Только то, что правила сочли подозрительным: само сообщение, до 3 предыдущих и в контактах ли отправитель. Без Claude решают одни правила.')}
      ${field('protect_ai_daily', 'Не больше проверок Claude', `<div class="pair">${num('protect_ai_daily', 1, 200, 'в день')}</div>`, 'Группам — не больше половины. Когда лимиты ИИ на исходе, работают только правила.')}
    </section>

    <section class="sec" id="sec-privacy"><h2>Журнал и приватность</h2>
      <p class="hint">Что уходит в ИИ: портрет твоего стиля, примеры из выученных переписок (вместе с репликами собеседников), последние сообщения чата, свежие фото собеседника и карточка собеседника. Целиком переписки не отправляются, но фрагменты чужих сообщений — да. Голосовые расшифровывает Telegram, в ИИ уходит только текст. Чат, который не хочешь показывать ИИ, убери в «Моём стиле».</p>
      ${field('journal_days', 'Хранить журнал', `<div class="pair">${num('journal_days', 1, 3650, 'дней')}</div>`)}
      ${field('journal_texts', 'Тексты сообщений в журнале', sw('journal_texts'), 'Если выключить, в журнале останется только что и почему произошло — без текстов. Уже записанные тексты тоже сотрутся.')}
    </section>

    <section class="sec" id="sec-app"><h2>Программа</h2>
      <p class="hint">Пока Yukogram включён, он живёт в трее — значок у часов. ${NATIVE() ? 'Окно можно закрыть крестиком: Yukogram продолжит отвечать. ' : ''}Выключить можно там или здесь. Снова включить — запустить Yukogram.exe.</p>
      ${autostartHtml()}
      ${S.state.windows ? field('keep_awake', 'Не давать компьютеру засыпать', `<div class="seg">${[['auto', 'Пока есть чаты с «Авто»'], ['always', 'Всегда'], ['off', 'Нет']].map(([v, n]) => `<button class="${s.keep_awake === v ? 'on' : ''}" data-act="set-ui" data-k="keep_awake" data-v="${v}">${n}</button>`).join('')}</div>`, `Пока Yukogram отвечает, Windows не уходит в сон сама — экран при этом гаснет как обычно. Крышка ноутбука и кнопка питания всё равно усыпляют, а выключенный компьютер не отвечает. ${S.state.awake ? '<b>Сейчас: не даю засыпать.</b>' : 'Сейчас компьютер засыпает как обычно.'}`) : ''}
      ${NATIVE() ? '<div class="actions"><button class="btn" data-act="open-browser">Открыть в браузере</button></div>' : ''}
      ${dataDirHtml()}
      <p class="help">Здесь стиль, настройки, вход в Telegram и журналы. Новые версии Yukogram берут данные отсюда сами. Удалить Yukogram полностью — удалить папку программы и эту папку. Ключи в настройках зашифрованы — на другом компьютере они не прочитаются.</p>
      ${field('backup_dir', 'Ещё одна папка для копии стиля', txt('backup_dir', 'например, C:\\Users\\…\\OneDrive\\Yukogram'), 'Раз в сутки Yukogram сохраняет копию стиля в папку backups внутри папки с данными, а если указать здесь папку — ещё и туда (OneDrive, флешка). В копии нет ключей и входа в Telegram. При обновлении версии сам делает полную копию данных.')}
      <div class="actions"><button class="btn danger" data-act="app-quit">${S.ask === 'quit' ? 'Точно выключить?' : 'Выключить Yukogram'}</button></div>
    </section>`;
  openSettingsModal(sections, top);
}

// Окно настроек — как в Telegram: поверх чатов, вверху профиль, ниже разделы; раздел открывается тут же
const SET_GROUPS = [
  ['premium', 'Как Premium — локально', 'star', ['premium']],
  ['telegram', 'Telegram', 'user', ['telegram']],
  ['ai', 'ИИ — Claude', 'spark', ['ai']],
  ['notify', 'Уведомления и звуки', 'bell', ['notify', 'view']],
  ['suggest', 'Подсказки', 'chat', ['suggest']],
  ['auto', 'Авто-ответы', 'modes', ['auto', 'typing']],
  ['promises', 'Обещания, сводка, стиль', 'digest', ['promises']],
  ['archive', 'Удалённые и изменённые', 'trash', ['archive']],
  ['files', 'Проверка файлов', 'shield', ['files']],
  ['protect', 'Защита', 'guard', ['protect']],
  ['look', 'Оформление', 'moon', ['look']],
  ['privacy', 'Журнал и приватность', 'lock', ['privacy']],
  ['money', 'Расходы на ИИ', 'chart', ['money']],
  ['app', 'Программа', 'gear', ['app']],
];
const settingsGroup = (sub) => SET_GROUPS.find((g) => g[0] === sub || g[3].includes(sub)) || null;

function settingsValue(id) {
  const st = S.state, s = st.settings;
  switch (id) {
    case 'premium': return s.ghost ? 'призрак включён' : '';
    case 'telegram': return st.tg.state === 'ready' ? 'подключён' : st.demo ? 'демо' : 'не подключён';
    case 'ai': return st.ai.provider === 'claude_code' ? 'по подписке' : st.ai.provider === 'openai' ? 'свой сервис' : 'ключ API';
    case 'notify': return { smart: 'только важные', all: 'обо всех', off: 'выключены' }[s.msg_notify] || '';
    case 'auto': return s.paused ? 'на паузе' : '';
    case 'files': return s.filecheck_auto ? 'проверяю сам' : 'по кнопке';
    case 'protect': {
      const on = [s.protect_links, s.protect_account, s.protect_scam].filter(Boolean).length;
      return on === 3 ? 'включена' : on ? 'частично' : 'выключена';
    }
    case 'look': return { system: 'как в системе', light: 'светлая', dark: 'тёмная', night: 'ночная' }[s.theme] || '';
    case 'app': return st.version;
    default: return '';
  }
}

function settingsMenuHtml() {
  const st = S.state, s = st.settings, me = st.tg.me || {};
  const item = ([id, title, ic]) => `<a class="sm-item" href="#settings/${id}">${ICON[ic] || ''}<span>${esc(title)}</span><em>${esc(settingsValue(id))}</em></a>`;
  const scale = s.ui_scale || 100;
  return `<div class="sm-profile">
      ${st.demo ? LOGO : avatar(me.name || 'Я', me.id)}
      <div class="smp-text"><b>${esc(st.demo ? 'Демо-режим' : (me.name || 'Telegram не подключён'))}${me.premium ? ' <span class="prem" title="Telegram Premium">★</span>' : ''}</b>
        ${me.id ? `<span>${esc(String(me.id))}</span>` : ''}
        ${me.username ? `<span class="muted">@${esc(me.username)}</span>` : ''}</div>
    </div>
    <div class="sm-group">${item(SET_GROUPS[0])}</div>
    <div class="sm-group">${SET_GROUPS.slice(1, 11).map(item).join('')}</div>
    <div class="sm-group">
      <label class="sm-item sm-toggle">${ICON.zoom}<span>Масштаб интерфейса</span><span class="sw"><input type="checkbox" data-act="scale-toggle" ${scale !== 100 ? 'checked' : ''}><span></span></span></label>
      ${scale !== 100 ? `<div class="sm-scale"><input type="range" class="range" id="ui-scale" min="80" max="160" step="5" value="${scale}"><b id="ui-scale-v">${scale}%</b></div>` : ''}
    </div>
    <div class="sm-group">${SET_GROUPS.slice(11).map(item).join('')}</div>
    <div class="sm-group">
      <a class="sm-item" href="#style">${ICON.style}<span>Мой стиль</span><em></em></a>
      <a class="sm-item" href="#modes">${ICON.modes}<span>Режимы ответа</span><em></em></a>
      <a class="sm-item" href="#help">${ICON.help}<span>Справка и что нового</span><em>${st.settings.seen_version !== st.version ? 'новое' : ''}</em></a>
    </div>
    <p class="sm-note">Ключи, переписки и стиль хранятся только на этом компьютере. Наружу переписка уходит только в выбранный ИИ — чтобы он написал ответ.</p>`;
}

function modalHost(id, cls = '') {
  let m = document.getElementById(id);
  if (m && m.classList.contains('closing')) { m.remove(); m = null; }
  if (!m) {
    m = document.createElement('div');
    m.id = id;
    m.className = ('setmodal ' + cls).trim();
    document.body.appendChild(m);
    m.classList.add('fresh');
    setTimeout(() => m.classList.remove('fresh'), 650);
  }
  return m;
}
// Закрыть окно поверх — с коротким «уходом»
function closeModal(m) {
  if (!m || !m.isConnected) return;
  if (motion() === 'off') { m.remove(); return; }
  m.classList.add('closing');
  m.style.pointerEvents = 'none';
  setTimeout(() => m.remove(), 190);
}

function openSettingsModal(sections, top) {
  const m = modalHost('setmodal');
  const g = S.sub ? settingsGroup(S.sub) : null;
  m.innerHTML = `<div class="sm-back" data-act="settings-close"></div>
    <div class="sm-panel" role="dialog" aria-label="Настройки">
      <header class="sm-head">${g ? `<button class="iconbtn" data-act="settings-home" aria-label="Назад">${ICON.back}</button>` : ''}
        <b>${esc(g ? g[1] : 'Настройки')}</b><span class="spacer"></span>
        <button class="iconbtn" data-act="settings-close" aria-label="Закрыть">${ICON.close}</button></header>
      <div class="sm-body" id="sm-body">${g ? `<div class="sm-sections ${g[3].length === 1 ? 'one' : ''}">${sections}</div>` : settingsMenuHtml()}</div>
    </div>`;
  if (g) $$('#sm-body .sec').forEach((sec) => { sec.hidden = !g[3].includes(sec.id.replace('sec-', '')); });
  renderAiBlock();
  renderTgBlock();
  if (!scrollAfter('settings', top) && g && S.sub !== g[0]) document.getElementById('sec-' + S.sub)?.scrollIntoView({ block: 'start' });
}

function renderAiBlock() {
  const el = $('#ai-block');
  if (!el) return;
  if (document.activeElement?.closest?.('#ai-block') && document.activeElement.tagName !== 'BUTTON') return;
  const st = S.state, s = st.settings, prov = s.llm_provider, cc = st.ai.cc || {};
  const modelSel = (key) => {
    const cur = s[key];
    const list = st.models.some((m) => m.id === cur) ? st.models : [...st.models, { id: cur, name: cur, note: 'своя модель' }];
    return `<select class="inp" id="f-${key}" data-set="${key}">${list.map((m) => `<option value="${esc(m.id)}" ${m.id === cur ? 'selected' : ''}>${esc(m.name)} — ${esc(m.note)}</option>`).join('')}</select>`;
  };
  const ccSel = (key) => `<select class="inp" id="f-${key}" data-set="${key}">${st.cc_models.map((m) => `<option value="${esc(m.id)}" ${m.id === s[key] ? 'selected' : ''}>${esc(m.name)} — ${esc(m.note)}</option>`).join('')}</select>`;
  let body;
  if (prov === 'claude_code') {
    let status;
    if (cc.found === null || cc.found === undefined) status = '<span class="spin"></span> Проверяю Claude Code…';
    else if (!cc.found) status = '<span class="err">Claude Code пока не установлен на этом компьютере.</span>';
    else if (cc.logged_in === false) status = 'Claude Code установлен, но <b>не вошёл в аккаунт</b>.';
    else {
      const viaKey = cc.method && !['claude.ai', 'oauth_token'].includes(cc.method);
      status = `Claude Code готов${cc.account ? ': ' + esc(cc.account) : ''}${cc.plan ? ` · подписка ${esc(cc.plan)}` : ''}.${viaKey ? ` <span class="err">Сейчас он вошёл не по подписке (${esc(cc.method)}) — нажми «Войти в Claude».</span>` : ''}`;
    }
    body = `
      <div class="row"><label>Claude Code</label><div>
        <p class="cc-status">${status}</p>
        <div class="actions" style="margin-top:6px">
          ${cc.found === false && st.windows ? '<button class="btn primary" data-act="cc-install">Установить Claude Code</button>' : ''}
          ${cc.found ? `<button class="btn ${cc.logged_in === false ? 'primary' : ''}" data-act="cc-login">Войти в Claude</button>` : ''}
          <button class="btn" data-act="ai-check">Проверить</button>
        </div>
        <div class="help">Yukogram пишет ответы через официальный Claude Code, в который ты входишь своим аккаунтом Claude. Нужен план Pro, Max или Ultra. Ответы тратят те же лимиты, что и чаты с Claude (5-часовой и недельный), — пополнять баланс не нужно.</div>
        ${cc.found === false ? `<details class="how"><summary>Как установить вручную</summary>
          <p>Открой PowerShell (Win+X → «Терминал») и вставь эту команду:</p><code class="cmd">${esc(st.cc_install)}</code>
          <p>Потом выполни <code>claude</code>, войди своим аккаунтом Claude и нажми здесь «Проверить».</p></details>` : ''}
      </div></div>
      ${field('cc_model', 'Модель для ответов', ccSel('cc_model'), 'Для переписки обычно хватает Haiku. Если ответы не похожи на тебя — попробуй Sonnet.')}
      ${field('cc_profile_model', 'Модель для портрета стиля', ccSel('cc_profile_model'), 'Нужна редко — когда составляешь портрет стиля.')}
      <details class="how"><summary>Дополнительно</summary>${field('claude_path', 'Путь к claude', txt('claude_path', 'находится сам'), 'Заполни, только если Yukogram не находит установленный Claude Code.')}</details>`;
  } else if (prov === 'anthropic') {
    body = `
      ${field('anthropic_key', 'Ключ Claude API', `<div class="keyrow">${txt('anthropic_key', 'sk-ant-…', 'password')}<button class="btn" data-act="ai-check">Проверить</button></div>`,
        'Создай ключ на <a href="https://platform.claude.com/" target="_blank" rel="noopener">platform.claude.com</a> в разделе API keys и пополни баланс. Оплата отдельно от подписки, по факту.')}
      ${field('model', 'Модель для ответов', modelSel('model'))}
      ${field('profile_model', 'Модель для портрета стиля', modelSel('profile_model'), 'Нужна редко — когда составляешь портрет стиля, поэтому тут лучше модель посильнее.')}`;
  } else {
    body = `
      ${field('openai_base', 'Адрес API', txt('openai_base', 'https://openrouter.ai/api/v1'), 'Любой OpenAI-совместимый сервис: OpenRouter, DeepSeek, Groq — или Ollama на этом компьютере: http://localhost:11434/v1')}
      ${field('openai_key', 'Ключ', `<div class="keyrow">${txt('openai_key', 'для Ollama не нужен', 'password')}<button class="btn" data-act="ai-check">Проверить</button></div>`)}
      ${field('openai_model', 'Модель', txt('openai_model', 'название модели у сервиса'))}`;
  }
  const effSel = (key) => `<select class="inp" id="f-${key}" data-set="${key}">${EFFORTS.map(([v, n, note]) => `<option value="${v}" ${s[key] === v ? 'selected' : ''}>${n} — ${note}</option>`).join('')}</select>`;
  const costWord = prov === 'claude_code' ? 'быстрее тратят лимиты подписки' : prov === 'anthropic' ? 'стоят дороже' : 'могут стоить дороже';
  const effortHelp = `Чем выше уровень, тем дольше модель думает перед ответом: ответы точнее, но приходят медленнее и ${costWord}. Для переписки обычно хватает низкого.`
    + (prov === 'openai' ? ' Работает только с моделями, которые умеют рассуждать.' : '')
    + ' Если модель не поддерживает выбранный уровень, Yukogram возьмёт её обычный.';
  el.innerHTML = `
    ${field('provider', 'Кто пишет ответы', `<div class="seg">${[['claude_code', 'Claude по подписке'], ['anthropic', 'Claude по ключу API'], ['openai', 'Другой сервис']].map(([v, n]) => `<button class="${prov === v ? 'on' : ''}" data-act="set-provider" data-v="${v}">${n}</button>`).join('')}</div>`)}
    ${body}
    ${field('effort', 'Уровень усилий для ответов', effSel('effort'), effortHelp)}
    ${field('profile_effort', 'Уровень усилий для портрета стиля', effSel('profile_effort'), 'Портрет составляется редко, поэтому тут можно взять уровень повыше.')}
    ${field('owner_name', 'Как тебя зовут', txt('owner_name', 'Например: Саша'), 'Необязательно. Так ИИ понимает, от чьего имени пишет.')}`;
}

let ccPoll = 0;
function pollCc(done) {
  clearInterval(ccPoll);
  let n = 0;
  ccPoll = setInterval(async () => {
    n += 1;
    try {
      const r = await api('/api/ai/cc/status', {});
      if (done(r.cc) || n > 45) clearInterval(ccPoll);
    } catch (e) { clearInterval(ccPoll); }
  }, 4000);
}

function renderTgBlock() {
  const el = $('#tg-block');
  if (!el) return;
  const st = S.state.tg;
  if (S.state.demo) { el.innerHTML = '<p class="hint">В демо-режиме Telegram не нужен: чаты выдуманные.</p>'; return; }
  const focused = document.activeElement?.closest?.('#tg-block') ? document.activeElement.id : null;
  const creds = field('tg_api_id', 'api_id', txt('tg_api_id', '1234567')) + field('tg_api_hash', 'api_hash', txt('tg_api_hash', '0123456789abcdef…', 'password'));
  const how = `<details class="how"><summary>Где взять api_id и api_hash</summary>
    <ol><li>Открой <a href="https://my.telegram.org" target="_blank" rel="noopener">my.telegram.org</a> и войди по своему номеру — код придёт в Telegram.</li>
      <li>Выбери «API development tools».</li>
      <li>Впиши любое название и короткое имя приложения (например, Yukogram), платформа — Desktop. Нажми «Create application».</li>
      <li>Скопируй сюда App api_id и App api_hash.</li></ol>
    <p>Это официальный способ подключать свои программы к Telegram. Ключи личные — никому их не показывай.</p></details>`;
  let h = '';
  switch (st.state) {
    case 'no_creds':
      h = `<p class="hint">Yukogram входит в твой аккаунт как ещё одно устройство — так же, как Telegram на компьютере. Для этого нужны два личных ключа.</p>
        ${creds}${how}${st.error ? `<p class="err">${esc(st.error)}</p>` : ''}
        <div class="actions"><button class="btn primary" data-act="tg-start">Подключиться</button></div>`;
      break;
    case 'connecting':
      h = '<p class="hint"><span class="spin"></span> Подключаюсь к Telegram…</p>';
      break;
    case 'error':
      h = `<p class="err">${esc(st.error)}</p>${creds}<div class="actions"><button class="btn primary" data-act="tg-start">Попробовать снова</button></div>`;
      break;
    case 'need_phone':
      h = `<p class="hint">Введи номер телефона от Telegram — придёт код для входа.</p>
        ${field('phone', 'Телефон', `<input class="inp" id="tg-phone" type="tel" autocomplete="tel" placeholder="+972…" value="${esc(st.phone || '')}">`)}
        <div class="actions"><button class="btn primary" data-act="tg-code">Получить код</button></div>
        <details class="how"><summary>Изменить api_id и api_hash</summary>${creds}<div class="actions"><button class="btn" data-act="tg-start">Сохранить и переподключиться</button></div></details>`;
      break;
    case 'need_code':
      h = `<p class="hint">Код отправлен в Telegram — в чат «Telegram» на телефоне. Номер ${esc(st.phone)}.</p>
        ${field('code', 'Код', '<input class="inp" id="tg-code" inputmode="numeric" autocomplete="one-time-code" placeholder="12345">')}
        <div class="actions"><button class="btn primary" data-act="tg-signin">Войти</button><button class="btn" data-act="tg-start">Другой номер</button></div>
        <p class="help">Никому не пересылай этот код: если он окажется в чужом чате, Telegram заблокирует вход.</p>`;
      break;
    case 'need_password':
      h = `<p class="hint">У аккаунта включена двухэтапная проверка — введи облачный пароль.</p>
        ${field('pass', 'Облачный пароль', '<input class="inp" id="tg-pass" type="password" autocomplete="current-password">')}
        <div class="actions"><button class="btn primary" data-act="tg-password">Войти</button></div>`;
      break;
    case 'ready':
      h = `<p>Подключено: <b>${esc(st.me?.name || '')}</b>${st.me?.username ? ` (@${esc(st.me.username)})` : ''}.</p>
        <p class="help">Вход хранится в файле telegram.session в папке с данными. Это доступ к аккаунту — никому его не отдавай. В списке устройств Telegram он называется «Yukogram (ПК)».</p>
        <div class="actions"><button class="btn danger" data-act="tg-logout">${S.ask === 'logout' ? 'Точно выйти?' : 'Выйти из аккаунта'}</button></div>`;
      break;
    default:
      h = `<p class="hint">${esc(st.state)}</p>`;
  }
  el.innerHTML = h;
  if (focused) document.getElementById(focused)?.focus();
}

async function uploadWall(file) {
  if (!file) return;
  if (file.size > 8e6) { toast('Картинка для фона — до 8 МБ', 'err'); return; }
  const data = await new Promise((ok, fail) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result).split(',')[1] || '');
    r.onerror = () => fail(new Error('Не получилось прочитать картинку'));
    r.readAsDataURL(file);
  });
  run(async () => {
    const r = await api('/api/ui/wall/save', { mime: file.type, data });
    S.state.settings = r.settings;
    S.wallV += 1;
    applyTheme();
    if (S.page === 'settings') renderSettings();
  }, 'Фон чата поставлен');
}

async function saveSetting(key, value, rerender = false) {
  try {
    const r = await api('/api/settings', { [key]: value });
    S.state.settings = r.settings;
    if (key === 'theme' || key.startsWith('ui_')) applyTheme();
    if (key.startsWith('ui_') && S.page === 'chats') { renderChatList(); if (S.view) renderChat(); }
    const inp = document.getElementById('f-' + key);
    if (inp && inp.type === 'number') inp.value = r.settings[key];
    if (key === 'llm_provider') S.state.ai.provider = value;
    if (rerender && S.page === 'settings') renderSettings();
    renderTop();
    flashSaved();
  } catch (e) {
    toast(e.message, 'err');
    if (S.page === 'settings') renderSettings();
  }
}

async function flush(keys) {
  const changes = {};
  for (const k of keys) {
    const inp = document.getElementById('f-' + k);
    if (inp && inp.value !== S.state.settings[k] && !inp.value.startsWith('•')) changes[k] = inp.value;
  }
  if (!Object.keys(changes).length) return;
  const r = await api('/api/settings', changes);
  S.state.settings = r.settings;
}

// ------------------------------------------------------------------ действия

function confirmTwice(key, rerender) {
  if (S.ask === key) { S.ask = null; return true; }
  S.ask = key;
  rerender();
  setTimeout(() => { if (S.ask === key) { S.ask = null; rerender(); } }, 4000);
  return false;
}

const ACT = {
  'edits-toggle': (a) => {
    const id = a.dataset.id;
    if (S.openEdits.has(id)) S.openEdits.delete(id); else S.openEdits.add(id);
    if (S.page === 'deleted') renderDeletedList(); else renderMsgs();
  },
  'arch-kind': (a) => { S.archKind = a.dataset.v; loadDeleted(); },
  'arch-open': (a) => { location.hash = '#chats'; setTimeout(() => openChat(a.dataset.chat), 0); },
  'arch-forget': (a) => run(async () => {
    await api('/api/archive/forget', { chat: a.dataset.chat, id: Number(a.dataset.id) });
    if (S.arch) S.arch.items = S.arch.items.filter((x) => !(x.chat === a.dataset.chat && String(x.id) === a.dataset.id));
    renderDeletedList();
  }),
  'arch-clear': () => {
    if (!confirm('Убрать всю свою копию переписки — и удалённые, и изменённые сообщения? Вернуть их будет нельзя.')) return;
    run(async () => { await api('/api/archive/clear', {}); S.arch = null; if (S.page === 'deleted') loadDeleted(); }, 'Своя копия переписки очищена');
  },
  'arch-chat': async (a) => {
    const id = a.dataset.id;
    const r = await run(() => api(`/api/chats/${enc(id)}/config`, { [a.dataset.k]: a.dataset.v }));
    if (!r || !r.chat) return;
    updArchChats(id, r.chat);
    renderArchBlocks(id);
    renderArchList();
  },
  'arch-reset-chat': async (a) => {
    const id = a.dataset.id;
    const r = await run(() => api(`/api/chats/${enc(id)}/config`, { keep_deleted: '', keep_photos: '', notify_deleted: '' }));
    if (r && r.chat) { updArchChats(id, r.chat); renderArchList(); renderArchBlocks(id); }
  },
  'arch-clear-chat': (a) => {
    if (!confirm('Стереть всё, что Yukogram сохранил из этого чата: удалённые и изменённые сообщения, фото? Вернуть будет нельзя.')) return;
    run(async () => { await api('/api/archive/clear_chat', { chat: a.dataset.id }); S.arch = null; if (S.page === 'deleted') loadDeleted(); }, 'Сохранённое из этого чата стёрто');
  },
  'toggle-pause': () => run(async () => {
    const st = await api('/api/pause', { paused: !S.state.settings.paused });
    setState(st);
    toast(st.settings.paused ? 'Авто-ответы на паузе. Подсказки продолжают работать.' : 'Авто-ответы снова включены');
  }),
  folder: (a) => {
    S.filter = a.dataset.v;
    if (S.page !== 'chats') { location.hash = '#chats'; return; }
    renderFtabs();
    renderNav();
    renderChatList();
  },
  drawer: () => {
    S.drawer = !S.drawer;
    const d = $('#drawer');
    if (S.drawer && d) { d.classList.add('fresh'); setTimeout(() => d.classList.remove('fresh'), 800); }
    renderDrawer();
  },
  limits: () => { if (S.drawer) { S.drawer = false; renderDrawer(); } openLimits(); },
  'fc-open': (a) => openFileCheck(S.cur, a.dataset.id),
  'fc-again': (a) => openFileCheck(a.dataset.cid, a.dataset.id, true),
  'fc-close': () => { S.fcOpen = null; closeModal($('#fcmodal')); },
  'fc-tool': () => { if (S.drawer) { S.drawer = false; renderDrawer(); } openFcTool(); },
  'fc-pick': () => fcRun(api('/api/filecheck/pick', {}), ''),
  'fc-path': (a) => fcRun(api('/api/filecheck/path', { path: a.dataset.path }), a.dataset.path.split(/[\\/]/).pop()),
  'fc-show': async (a) => {
    try { showFcReport(await api('/api/filecheck/get?key=' + enc(a.dataset.key))); } catch (e) { toast(e.message, 'err'); }
  },
  'fc-explain': async (a) => {
    if (S.fcExplain || !S.fcReport) return;
    const rep = S.fcReport;
    S.fcExplain = true;
    showFcReport(rep);
    const r = await run(() => api('/api/filecheck/explain', { key: a.dataset.key }));
    S.fcExplain = false;
    if (r && r.text) rep.ai = r.text;
    if (S.fcOpen === rep.key) showFcReport(rep);
  },
  'fc-copy': (a) => { navigator.clipboard?.writeText(a.dataset.v).then(() => toast('Скопировано'), () => {}); },
  'fc-mark': async (a) => {
    const mark = a.dataset.mark;
    const r = await run(() => api('/api/filecheck/mark', { key: a.dataset.key, mark }));
    if (!r || !r.key) return;
    if (S.fcOpen === r.key) showFcReport(r);
    toast(mark === 'bad' ? 'Запомнил: это вирус' : mark === 'safe' ? 'Запомнил: ложная тревога' : 'Отметка снята');
  },
  'rep-set': async (a) => {
    const v = +a.dataset.v, name = a.dataset.name || '';
    const r = await run(() => api('/api/rep', { entity: a.dataset.entity, kind: a.dataset.kind, name, value: v }));
    if (!r) return;
    applyRepList(r.rep);
    syncRepButtons(r.entity, r.value);
    if (S.view) renderChatHead();
    if (S.fcReport && S.fcOpen === S.fcReport.key) {
      try { showFcReport(await api('/api/filecheck/get?key=' + enc(S.fcReport.key))); } catch (e) { /* проверку могли убрать */ }
    }
    if (S.learn) { S.learn.rep = r.rep; S.learn.counts = { ...(S.learn.counts || {}), rep: r.rep.length }; drawLearn(); }
    toast(v > 0 ? `${name || 'Отметка'}: +реп` : v < 0 ? `${name || 'Отметка'}: −реп` : 'Отметка снята');
  },
  'learn-sync': async () => {
    if (S.learn) { S.learn.busy = true; drawLearn(); }
    const r = await run(() => api('/api/learn/sync', {}));
    if (r) { S.learn = r; toast(r.skipped || 'Базы обновлены'); } else if (S.learn) S.learn.busy = false;
    drawLearn();
  },
  'learn-forget': async (a) => {
    const r = await run(() => api('/api/learn/forget', { key: a.dataset.key }));
    if (r) { S.learn = r; drawLearn(); toast('Забыл этот файл'); }
  },
  'learn-reset': async () => {
    if (!confirm('Сбросить всё, чему анализатор научился на твоих файлах, и твои отметки? Свежие базы и ±реп останутся.')) return;
    const r = await run(() => api('/api/learn/reset', {}));
    if (r) { S.learn = r; drawLearn(); toast('Обучение сброшено'); }
  },
  'learn-settings': () => { S.fcOpen = null; closeModal($('#fcmodal')); location.hash = '#settings/files'; },
  // «Защита»: окно-вопрос, плашки разводов, устройства, код входа
  'ask-yes': () => S.askDone?.(true),
  'ask-no': () => S.askDone?.(false),
  protect: () => openProtect(),
  'prot-close': () => closeProtect(),
  'prot-settings': () => { closeProtect(); location.hash = '#settings/protect'; },
  'prot-chat': (a) => {
    const id = a.dataset.cid;
    closeProtect();
    S.cur = id;
    S.view = null;
    if (S.page !== 'chats') location.hash = '#chats'; else openChat(id);
  },
  'scam-more': (a) => {
    const k = S.cur + ':' + a.dataset.id;
    if (SCAM_OPEN.has(k)) SCAM_OPEN.delete(k); else SCAM_OPEN.add(k);
    setScam(S.cur, a.dataset.id);
  },
  'scam-ok': async (a) => {
    const cid = S.cur, mid = a.dataset.id;
    const r = await run(() => api('/api/protect/dismiss', { cid, mid: Number(mid) }));
    if (!r) return;
    setScam(cid, mid, null);
    toast(scamOkText(r));
  },
  'scam-block': async (a) => {
    const cid = S.cur, mid = a.dataset.id;
    const m = S.view?.messages.find((x) => String(x.id) === String(mid));
    const group = S.view?.chat?.kind === 'group';
    const who = (m && m.who) || (group ? 'Отправитель' : chatName(cid));
    const yes = await ask({
      level: 'danger', danger: true, ok: 'Заблокировать',
      title: group ? 'Заблокировать отправителя?' : 'Заблокировать и пожаловаться на спам?',
      body: group ? `<p><b>${esc(who)}</b> больше не сможет писать тебе в личку. Жалоба на спам из группы не отправляется — иначе она ушла бы на всю группу.</p>`
        : `<p><b>${esc(who)}</b> больше не сможет тебе писать, а Telegram получит жалобу на спам. Переписка останется у тебя.</p>`,
    });
    if (!yes) return;
    const r = await run(() => api('/api/protect/block', { cid, mid: Number(mid) }));
    if (!r) return;
    if (r.blocked) { S.blocked.add(cid + ':' + mid); setScam(cid, mid); }
    toast(r.blocked ? (r.reported ? 'Отправитель заблокирован, жалоба на спам отправлена' : 'Отправитель заблокирован')
      : r.reported ? 'Жалоба на спам отправлена, а заблокировать не вышло' : 'Telegram не дал заблокировать отправителя', r.blocked || r.reported ? '' : 'err');
  },
  'login-hide': (a) => { S.loginHidden.add(a.dataset.key); renderLoginBar(); if (S.drawer) renderDrawer(); },
  'dev-trust': async (a) => {
    const h = a.dataset.hash, yes = a.dataset.yes === '1';
    if (yes && urgentDevice(S.protect, h) && !(await ask({
      level: 'danger', danger: true, ok: 'Да, это я', title: 'Это точно ты?',
      body: `<p>Об этом устройстве была срочная тревога: на нём ввели код входа в твой аккаунт. Если это не ты — не отмечай, а выкинь его и никому не говори код.</p>
        <p class="muted">Отметка «Это я» уберёт тревогу, и «Выкинуть все чужие» это устройство не тронет.</p>`,
    }))) return;
    if (!(await run(() => api('/api/protect/trust', { hash: h, yes })))) return;
    const d = (S.protect?.devices || []).find((x) => String(x.hash) === h);
    if (d) d.trusted = yes;
    renderLoginBar();
    if (S.protOpen) drawProtect();
    toast(yes ? 'Запомнил: это ты. «Выкинуть все чужие» это устройство не тронет' : 'Отметка «Это я» снята');
    loadProtect();
  },
  'dev-kick': async (a) => {
    const h = a.dataset.hash;
    const devices = S.protect?.devices || [];
    const d = devices.find((x) => String(x.hash) === h);
    const alone = aloneAfterKick(devices, h);  // других устройств не останется — код входа будет приходить только сюда
    const yes = await ask({
      level: 'danger', danger: true, ok: 'Выкинуть', title: 'Выкинуть устройство из аккаунта?',
      body: `<p><b>${esc(d ? devName(d) : 'Устройство')}</b>${d && devPlace(d) ? ` <span class="muted dv-place">· ${esc(devPlace(d))}</span>` : ''}</p>
        ${alone ? `<p class="ask-warn">Тогда код для входа на телефоне придёт только сюда.</p>
        <p class="muted">На нём сразу выйдет Telegram. Войти снова поможет «Показать код входа» в «Защите».</p>`
        : '<p class="muted">На нём сразу выйдет Telegram. Если это был ты — просто войдёшь заново.</p>'}`,
    });
    if (!yes) return;
    if (!(await run(() => api('/api/protect/kick', { hash: h })))) return;
    if (S.protect) S.protect.devices = (S.protect.devices || []).filter((x) => String(x.hash) !== h);
    renderLoginBar();
    if (S.protOpen) drawProtect();
    toast(alone ? 'Устройство выкинуто. Теперь код для входа придёт только сюда — его покажет «Показать код входа» в «Защите»'
      : 'Устройство выкинуто из аккаунта', '', alone ? 9000 : 0);
    loadProtect();
  },
  'dev-kick-others': async () => {
    const P = S.protect || {};
    const others = (P.devices || []).filter((d) => !d.current && !d.trusted);
    if (!others.length) { toast('Чужих устройств нет'); return; }
    const yes = await ask({
      level: 'danger', danger: true, ok: 'Выкинуть все чужие', title: 'Выкинуть все чужие устройства?',
      body: `<ul class="ask-list">${others.map((d) => `<li>${esc(devName(d))}${devPlace(d) ? ` <span class="muted dv-place">· ${esc(devPlace(d))}</span>` : ''}</li>`).join('')}</ul>
        <p class="muted">Останутся Yukogram на этом компьютере и устройства, отмеченные «Это я».</p>
        ${P.alone_if_kick_others ? '<p class="ask-warn">Тогда код для входа на телефоне придёт только сюда.</p>' : ''}`,
    });
    if (!yes) return;
    // ровно тот список, который ты подтвердил: появившееся потом Yukogram не тронет
    const r = await run(() => api('/api/protect/kick-others', { hashes: others.map((d) => String(d.hash)) }));
    if (!r) return;
    let text = r.kicked ? `Выкинуто устройств: ${r.kicked}` : 'Никого не выкинул';
    if (r.failed) text += `, не вышло: ${r.failed}`;
    text = sentence(text);
    if (r.reason) text += ' ' + sentence(r.reason);
    if (r.alone) text += ' Теперь код для входа на новом телефоне придёт только сюда — его покажет «Показать код входа».';
    toast(text, r.kicked ? '' : 'err', 9000);
    loadProtect();
  },
  'prot-code': async () => {
    if (loginCodeBusy) return;
    loginCodeBusy = true;
    drawCodeBox();
    try {
      const r = await api('/api/protect/code', {});
      loginCodeBusy = false;
      if (S.protOpen) showLoginCode(r.code, Number(r.until) || 0);  // окно уже закрыли — код и не показываем
    } catch (e) {
      loginCodeBusy = false;
      drawCodeBox();
      toast(e.message, 'err');
    }
  },
  'prot-code-hide': () => wipeLoginCode(),
  'limits-close': () => { S.limOpen = false; renderLimits(); },
  'limits-probe': async () => {
    if (S.limBusy) return;
    S.limBusy = true;
    renderLimits();
    const r = await run(() => api('/api/limits/probe', {}));
    S.limBusy = false;
    if (r && typeof r === 'object' && S.state) S.state.limits = r;
    renderLimits();
    renderNav();
  },
  night: () => setThemeAnimated(darkNow() ? 'light' : 'night').then(() => renderDrawer()),
  'skip-login': () => { S.skipLogin = true; location.hash = '#sandbox'; renderMain(); },
  'set-accent': (a) => saveSetting('ui_accent', a.dataset.v, true),
  'set-wall': (a) => { if (a.dataset.v === 'image') { $('#wall-file')?.click(); return; } saveSetting('ui_wall', a.dataset.v, true); },
  'drawer-go': (a) => { S.drawer = false; renderDrawer(); const h = a.getAttribute('href'); if (location.hash === h) renderMain(); else location.hash = h; },
  'set-ui': (a) => saveSetting(a.dataset.k, a.dataset.v, true),
  'toggle-set': (a) => saveSetting(a.dataset.k, !S.state.settings[a.dataset.k]).then(() => {
    renderDrawer();
    if (S.page === 'chats' && S.view) renderChatHead();
    if (S.page === 'settings') renderSettings();
  }),
  'read-all': () => run(async () => {
    const r = await api('/api/read_all', {});
    S.chats.forEach((c) => { c.unread = 0; });
    renderChatList(); renderNav();
    toast(r.chats ? `Прочитано чатов: ${r.chats}` : 'Непрочитанных нет');
  }),
  'mark-read': () => run(async () => {
    await api(`/api/chats/${enc(S.cur)}/read`, {});
    const c = S.chats.find((x) => x.id === S.cur); if (c) c.unread = 0;
    renderChatList(); renderNav();
  }, 'Отмечено прочитанным'),
  translate: (a) => {
    const id = a.dataset.id, key = S.cur + ':' + id, cid = S.cur;
    S.tr[key] = true;
    renderMsgs();
    api(`/api/chats/${enc(cid)}/translate`, { id: Number(id) })
      .then((r) => { S.tr[key] = r.text; })
      .catch((e) => { delete S.tr[key]; toast(e.message, 'err'); })
      .finally(() => { if (S.cur === cid) renderMsgs(); });
  },
  unfilter: (a) => { S.unfiltered.add(a.dataset.id); renderMsgs(); },
  summary: () => {
    const cid = S.cur;
    S.sum[cid] = true;
    renderDouble();
    api(`/api/chats/${enc(cid)}/summary`, {})
      .then((r) => { S.sum[cid] = r.text; })
      .catch((e) => { delete S.sum[cid]; toast(e.message, 'err'); })
      .finally(() => { if (S.cur === cid) renderDouble(); });
  },
  'summary-close': () => { delete S.sum[S.cur]; renderDouble(); },
  star: () => setChatField('star', !S.view?.chat?.star).then(() => { if (S.view) renderChatHead(); }),
  shot: () => {
    S.pick = null;
    S.shot = S.shot ? null : new Set();
    $('#msgs')?.classList.toggle('shotmode', !!S.shot);
    $('#msgs')?.classList.remove('pickmode');
    $$('#msgs .b.sel').forEach((b) => b.classList.remove('sel'));
    if (S.shot) toast('Щёлкай по сообщениям, которые попадут на картинку');
    renderCbar();
  },
  'shot-save': () => makeShot('save'),
  'shot-copy': () => makeShot('copy'),
  'sched-open': () => { S.schedOpen = !S.schedOpen; renderCbar(); },
  'sched-toggle': () => { S.schedShow = !S.schedShow; renderCbar(); },
  'sched-at': (a) => scheduleSend(a.dataset.v),
  'sched-cancel': (a) => run(async () => {
    const r = await api(`/api/chats/${enc(S.cur)}/scheduled/cancel`, { id: Number(a.dataset.id) });
    S.sched[S.cur] = r.scheduled;
    renderCbar();
  }, 'Отменено'),
  'stat-pick': (a) => { S.statSel = a.dataset.id; loadStatDetail(); },
  'remind-menu': (a) => { S.remindOpen = a.dataset.id || null; renderMsgs(); },
  remind: (a) => {
    const minutes = a.dataset.m === 'evening' ? minutesTo(19) : a.dataset.m === 'morning' ? minutesTo(10, true) : Number(a.dataset.m);
    S.remindOpen = null;
    renderMsgs();
    run(async () => {
      const r = await api(`/api/chats/${enc(S.cur)}/remind`, { id: Number(a.dataset.id), minutes });
      toast(`Напомню ${dueLabel(r.item.due)}`);
    });
  },
  'promise-act': (a) => run(async () => {
    S.promisesList = await api(`/api/promises/${enc(a.dataset.id)}`, { action: a.dataset.v, minutes: Number(a.dataset.m || 60) });
    if (S.page === 'digest') loadDigest();
  }),
  'digest-day': (a) => { S.digestDay = a.dataset.v; loadDigest(); },
  'export-chats': () => {
    if (S.exporting) return;
    S.exporting = true;
    $$('[data-act="export-chats"]').forEach((b) => { b.disabled = true; b.innerHTML = '<span class="spin"></span> Выгружаю…'; });
    run(async () => {
      const r = await api('/api/export/chats', {});
      toast(`Готово: ${fmtNum(r.chats)} ${plural(r.chats, 'чат', 'чата', 'чатов')}, ${fmtNum(r.messages)} ${plural(r.messages, 'сообщение', 'сообщения', 'сообщений')}. Файл: ${r.path}`, '', 12000);
    }).finally(() => {
      S.exporting = false;
      $$('[data-act="export-chats"]').forEach((b) => { b.disabled = false; b.innerHTML = `${ICON.download} Выгрузить чаты`; });
    });
  },
  'open-chat': (a) => openChat(a.dataset.id),
  'open-chat-go': (a) => { const id = a.dataset.id; S.cur = id; S.view = null; if (S.page !== 'chats') location.hash = '#chats'; else openChat(id); },
  'close-chat': () => { S.cur = null; S.view = null; renderChatList(); renderChat(); },
  'set-mode': (a) => setChatField('mode', a.dataset.v),
  suggest: () => doSuggest({}),
  'suggest-hint': async () => {
    if (S.view?.chat?.bot) return ACT['send-raw']();
    const ta = $('#compose');
    const hint = ta.value.trim();
    if (await doSuggest(hint ? { hint } : {})) { ta.value = ''; autoGrow(ta); }
  },
  'send-raw': async () => {
    if (S.msgEdit) { editSave(); return; }
    const ta = $('#compose');
    const text = ta.value.trim();
    if (!text) { ta.focus(); return; }
    if (await sendMessages([text], replyToNow())) { ta.value = ''; autoGrow(ta); cmdsSync(); }
  },
  regen: (a) => doSuggest({ tone: a.dataset.tone, hint: S.view?.live?.suggest?.hint || '' }),
  dismiss: () => run(() => api(`/api/chats/${enc(S.cur)}/dismiss`, {})),
  'edit-variant': (a) => {
    S.editing = { id: S.view.live.suggest.id, i: +a.dataset.i };
    renderDouble();
    const ta = $('#vedit-' + a.dataset.i);
    if (ta) { ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); }
  },
  'edit-cancel': () => { S.editing = null; renderDouble(); },
  'send-variant': async (a) => {
    const s = S.view?.live?.suggest;
    if (!s) return;
    const i = +a.dataset.i;
    const ta = $('#vedit-' + i);
    const msgs = ta ? ta.value.split('\n').map((x) => x.trim()).filter(Boolean) : s.variants[i].messages;
    const reaction = ta ? '' : (s.variants[i].reaction || '');
    if (!msgs.length && !reaction) { toast('Пустое сообщение', 'err'); return; }
    S.editing = null;
    await sendMessages(msgs, replyToNow() ?? (s.to ? s.to.id : null), reaction ? { reaction, react_to: s.react_to } : null);
  },
  'job-cancel': (a) => run(() => api(`/api/jobs/${enc(a.dataset.id)}/cancel`, {})),
  'job-now': (a) => run(() => api(`/api/jobs/${enc(a.dataset.id)}/now`, {})),
  'job-edit': async (a) => {
    const job = S.view?.live?.job;
    if (!job) return;
    if (await run(() => api(`/api/jobs/${enc(a.dataset.id)}/cancel`, {}))) {
      const ta = $('#compose');
      ta.value = job.messages.join('\n');
      cmdsSync();
      autoGrow(ta);
      ta.focus();
    }
  },
  'unpause-chat': () => setChatField('mode', 'auto'),
  'demo-msg': async () => {
    const ta = $('#compose');
    const text = ta.value.trim() || 'ну что, ты как?';
    if (await run(() => api('/api/demo/incoming', { chat_id: S.cur, text }))) { ta.value = ''; autoGrow(ta); }
  },

  'set-provider': (a) => saveSetting('llm_provider', a.dataset.v, true),
  'set-theme': (a) => setThemeAnimated(a.dataset.v),
  'ai-check': async (a) => {
    a.disabled = true;
    a.innerHTML = '<span class="spin"></span> Проверяю…';
    try {
      await flush(['anthropic_key', 'openai_base', 'openai_key', 'openai_model', 'claude_path']);
      const r = await api('/api/ai/check', {});
      toast(r.reply ? `Работает: Claude ответил «${r.reply}»` : `Работает. Доступно моделей: ${r.models.length}`);
    } catch (e) { toast(e.message, 'err'); }
    a.disabled = false;
    a.textContent = 'Проверить';
    renderTop();
    renderAiBlock();
  },
  'cc-install': async () => {
    const r = await run(() => api('/api/ai/cc/install', {}));
    if (r) { toast(r.message); pollCc((cc) => cc.found); }
  },
  'cc-login': async () => {
    const r = await run(() => api('/api/ai/cc/login', {}));
    if (r) { toast(r.message); pollCc((cc) => cc.logged_in === true); }
  },
  'notify-perm': (a) => {
    if (!('Notification' in window)) return;
    if (Notification.permission === 'denied') { toast('Уведомления запрещены в настройках браузера для этой страницы — разреши их там'); return; }
    Notification.requestPermission().then(() => { a.textContent = permText(); });
  },
  'tg-start': async () => {
    try { await flush(['tg_api_id', 'tg_api_hash']); } catch (e) { toast(e.message, 'err'); return; }
    await run(() => api('/api/tg/start', {}));
  },
  'tg-code': () => run(() => api('/api/tg/code', { phone: $('#tg-phone')?.value || '' })),
  'tg-signin': () => run(() => api('/api/tg/signin', { code: $('#tg-code')?.value || '' })),
  'tg-password': () => run(() => api('/api/tg/password', { password: $('#tg-pass')?.value || '' })),
  'tg-logout': () => { if (confirmTwice('logout', renderTgBlock)) run(() => api('/api/tg/logout', {})); },
  'app-quit': async () => {
    if (!confirmTwice('quit', renderSettings)) return;
    if (await run(() => api('/api/quit', {}))) {
      S.quitting = true;
      const box = $('#offline > div');
      if (box) box.innerHTML = '<p><b>Yukogram выключен</b></p><p class="muted">Чтобы включить снова, запусти Yukogram.exe. Эту вкладку можно закрыть.</p>';
      $('#offline').hidden = false;
    }
  },

  'learn-pick': async () => {
    if (!S.chats.length) {
      try { S.chats = (await api('/api/chats')).chats; S.chatsLoaded = true; } catch (e) { toast(e.message, 'err'); return; }
    }
    const lc = learnCandidates(S.chats);
    S.learnPick = lc.pick;
    S.learnSel = new Set(lc.sel);
    renderLearn();
  },
  'learn-go': () => run(async () => {
    const r = await api('/api/style/learn', { chats: [...S.learnSel], limit: S.learnLimit });
    S.state.learning = r.learning;
    S.learnPick = null;
    renderLearn();
  }),
  'learn-close': () => { S.learnPick = null; renderLearn(); },
  'learn-refresh': () => run(async () => {
    const r = await api('/api/style/learn', { chats: [...learnedPeers()], limit: 0, only_new: true });
    S.state.learning = r.learning;
    renderLearn();
  }, 'Докачиваю новые сообщения из выученных чатов'),
  'src-remove': (a) => {
    if (!confirmTwice('src:' + a.dataset.id, renderStyle)) return;
    run(async () => { S.style = await api('/api/style/remove', { id: a.dataset.id }); renderStyle(); });
  },
  'set-owner': (a) => run(async () => { S.style = await api('/api/style/owner', { key: a.dataset.key }); renderStyle(); }, 'Готово — учусь на твоих сообщениях'),
  'build-profile': async (a) => {
    a.disabled = true;
    a.innerHTML = '<span class="spin"></span> Составляю… это до минуты';
    try {
      S.style = await api('/api/style/profile/build', {});
      toast('Портрет готов. Прочитай и поправь, если что-то не так.');
    } catch (e) { toast(e.message, 'err'); }
    if (S.page === 'style') renderStyle();
  },
  'save-profile': () => run(async () => {
    S.style = await api('/api/style/profile', { text: $('#portrait').value });
    renderStyle();
  }, 'Портрет сохранён'),

  'tone-add': async () => {
    const r = await run(() => api('/api/tones/save', { emoji: $('#nt-emoji').value, name: $('#nt-name').value, prompt: $('#nt-prompt').value, argue: !!$('#nt-argue')?.checked }));
    if (r) { S.state.tones = r.tones; renderModes(); toast('Режим добавлен'); }
  },
  'tone-del': (a) => {
    if (!confirmTwice('tone:' + a.dataset.id, renderModes)) return;
    run(async () => { S.state.tones = (await api('/api/tones/delete', { id: a.dataset.id })).tones; renderModes(); });
  },
  'tone-reset': () => {
    if (!confirmTwice('tones-reset', renderModes)) return;
    run(async () => { S.state.tones = (await api('/api/tones/reset', {})).tones; renderModes(); }, 'Стандартные режимы вернулись');
  },

  'quick-tone': async (a) => {
    const ta = $('#compose');
    const hint = ta.value.trim();
    if (await doSuggest({ tone: a.dataset.tone, ...(hint ? { hint } : {}) })) { ta.value = ''; autoGrow(ta); }
  },
  'person-toggle': () => setPersonOpen(!personShown()),
  'person-close': () => { setPersonOpen(false); const b = $('#pbtn'); (b && b.offsetParent !== null ? b : $('#chead-top [data-act="chat-menu"]'))?.focus(); },
  'person-retry': () => loadPerson(S.cur, true),
  'person-save': async () => {
    const P = S.person, key = S.cur;
    if (!P || !P.data) return;
    const text = $('#person-card')?.value ?? P.data.card;
    const r = await run(() => api(`/api/people/${enc(key)}/card`, { text }), text.trim() ? 'Карточка сохранена' : 'Карточка очищена');
    if (r && S.person && S.person.key === key) { S.person.data = r; S.person.draft = undefined; renderPerson(); }
  },
  'person-build': async () => {
    const P = S.person, key = S.cur;
    if (!P || !P.data || P.building) return;
    P.building = true;
    $('#person-card')?.blur();
    renderPerson();
    try {
      const r = await api(`/api/people/${enc(key)}/card/build`, {});
      if (S.person && S.person.key === key) { S.person.data = r; S.person.draft = undefined; }
      toast('Карточка готова — прочитай и поправь, если что-то не так');
    } catch (e) { toast(e.message, 'err'); }
    if (S.person && S.person.key === key) S.person.building = false;
    renderPerson();
  },
  'stt-install': () => run(async () => {
    const r = await api('/api/stt/install', {});
    S.state.stt = r.stt;
    const el = $('#stt-box'); if (el) el.innerHTML = sttHtml();
  }, 'Ставлю распознавание речи — прогресс тут же'),
  'stt-cancel': () => run(async () => { const r = await api('/api/stt/cancel', {}); S.state.stt = r.stt; }),
  'person-undo': async () => {
    const P = S.person, key = S.cur;
    if (!P || !P.data || P.building) return;
    const r = await run(() => api(`/api/people/${enc(key)}/card/undo`, {}), 'Вернул прошлую версию карточки');
    if (r && S.person && S.person.key === key) { S.person.data = r; S.person.draft = undefined; renderPerson(); }
  },
  'person-learn': () => run(async () => {
    const r = await api('/api/style/learn', { chats: [S.cur], limit: 0 });
    S.state.learning = r.learning;
    renderPerson();
  }, 'Учу всю переписку — это займёт немного времени'),
  'restore-pick': () => $('#restore-in')?.click(),
  'restore-cancel': () => { S.restore = null; renderStyle(); },
  'restore-go': async () => {
    const R = S.restore;
    if (!R || R.busy) return;
    R.busy = true;
    renderStyle();
    try {
      const r = await api('/api/restore', undefined, { raw: await R.file.arrayBuffer(), filename: R.name });
      S.restore = null;
      toast(r.full ? 'Готово: загружено всё, включая вход в Telegram. Обновляю страницу…'
        : `Готово: стиль загружен — ${fmtNum(r.messages)} ${plural(r.messages, 'твоё сообщение', 'твоих сообщения', 'твоих сообщений')}. Обновляю страницу…`, '', 5000);
      setTimeout(() => location.reload(), 1600);
    } catch (e) {
      S.restore = null;
      toast(e.message, 'err');
      renderStyle();
    }
  },
  'backup-style': (a) => { location.href = a.href; toast('Сохраняю стиль в файл — он появится в папке «Загрузки»'); },
  'open-browser': () => { if (window.dvOpen) window.dvOpen(location.origin + '/'); },
  'glob-open': (a) => {
    if (a.dataset.kind === 'private') { openProfile(a.dataset.id); return; }
    S.q = ''; const qi = $('#chat-q'); if (qi) qi.value = '';
    openChat(a.dataset.id);
  },
  profile: (a) => openProfile(a.dataset.id),
  'profile-close': () => closeModal($('#profmodal')),
  'prof-open': (a) => { $('#profmodal')?.remove(); if (S.page !== 'chats') { S.cur = a.dataset.id; S.view = null; location.hash = '#chats'; } else openChat(a.dataset.id); },
  join: (a) => run(async () => {
    const id = a.dataset.id || S.cur;
    await api(`/api/chats/${enc(id)}/join`, {});
    $('#profmodal')?.remove();
    S.chatsLoaded = false;
    await loadChats();
    if (S.cur === id) openChat(id);
  }, 'Готово: ты подписан'),
  'chat-search': () => { S.csearch = S.csearch ? null : { q: '', items: null }; renderChatHead(); },
  jump: (a) => run(async () => {
    const cid = S.cur, mid = Number(a.dataset.id);
    const r = await api(`/api/chats/${enc(cid)}/around?id=${mid}`);
    if (S.cur !== cid || !S.view) return;
    S.view.messages = r.messages;
    S.view.jumped = true;
    S.view.more = true;
    S.csearch = null;
    renderChatHead();
    renderMsgs({ to: mid });
  }),
  'to-latest': () => { if (S.cur) openChat(S.cur); },
  'settings-close': () => { location.hash = S.behindHash && S.behindHash !== '#settings' ? S.behindHash : '#chats'; },
  'settings-home': () => { location.hash = '#settings'; },
  'scale-toggle': (a) => { saveSetting('ui_scale', a.checked ? 125 : 100, true); },
  'make-shortcuts': () => run(async () => {
    const r = await api('/api/shortcuts', {});
    toast(r.paths.length ? `Готово: ярлыки «Yukogram» на рабочем столе и в меню «Пуск»` : 'Ярлыки не создались', r.paths.length ? '' : 'err', 6000);
  }),
  'set-autostart': (a) => run(async () => {
    const r = await api('/api/autostart', { mode: a.dataset.v });
    S.state.autostart = { available: r.available, reason: r.reason, mode: r.mode, other: r.other };
    if (S.page === 'settings') renderSettings();
    const msg = { off: 'Автозапуск выключен', tray: 'Готово: Yukogram будет тихо запускаться у часов вместе с Windows', window: 'Готово: Yukogram будет запускаться вместе с Windows и открывать окно' }[r.mode];
    toast(msg + (r.removed && r.removed.length ? '. Старый ярлык из папки автозагрузки убран — теперь автозапуск настраивается здесь.' : ''), '', 6000);
  }),
  'backup-full': (a) => { location.href = a.href; toast('Сохраняю всё в файл. Храни его как пароль — в нём вход в Telegram.', '', 6000); },
  'data-open': () => run(async () => { const r = await api('/api/data/open', {}); toast('Открыл папку: ' + r.path); }),

  'sb-tone': (a) => { S.sb.tone = a.dataset.tone; $$('#sb-tones .chip').forEach((b) => b.classList.toggle('on', b === a)); },
  'sb-n': (a) => { S.sb.n = +a.dataset.n; $$('#sb-n button').forEach((b) => b.classList.toggle('on', b === a)); },
  'sb-run': () => sandboxRun(),
  jfilter: (a) => { S.jfilter = a.dataset.v; $$('#jfilter button').forEach((b) => b.classList.toggle('on', b === a)); renderJournalList(); },
};

// Отправка вложений
Object.assign(ACT, {
  attach: (a) => {
    if (!canSendHere()) { toast('В этот чат писать нельзя', 'err'); return; }
    if (pollAllowed()) { attachMenu(a); return; }
    $('#attach-in')?.click();
  },
  'sheet-close': () => closeSendSheet(),
  'sheet-rm': (a) => {
    const s = S.sendSheet;
    if (!s || s.busy) return;
    const x = s.items.find((i) => i.id === a.dataset.id);
    if (!x) return;
    if (x.url) URL.revokeObjectURL(x.url);
    dropUploads(s, [x]); // уже загруженный (прошлая попытка) — стереть и на сервере
    s.items = s.items.filter((i) => i !== x);
    if (s.items.length) renderSendSheet();
    else closeSendSheet();
  },
  'sheet-send': () => sheetSend(),
  'send-cancel': () => run(() => api(`/api/chats/${enc(S.cur)}/send_cancel`, {})),
  'voice-start': () => startRecording(),
  'voice-cancel': () => cancelRecording(),
  'voice-send': () => sendRecording(),
  panel: () => {
    if (!canSendHere()) { toast('В этот чат писать нельзя', 'err'); return; }
    S.panel = S.panel ? null : { ...(S.panelLast || { tab: 'emoji', set: 'recent' }) };
    renderPanel();
  },
  'panel-tab': (a) => { if (!S.panel) return; S.panelData.err = ''; S.panel.tab = a.dataset.v; S.panelLast = { ...S.panel }; renderPanel(); },
  'panel-set': (a) => { if (!S.panel) return; S.panelData.err = ''; S.panel.set = a.dataset.v; S.panelLast = { ...S.panel }; renderPanel(); },
  'panel-retry': () => { S.panelData.err = ''; renderPanel(); },
  'emoji-put': (a) => putEmoji(a.dataset.e),
  'sticker-send': (a) => sendDoc(a.dataset.id, 'sticker'),
  'gif-send': (a) => sendDoc(a.dataset.id, 'gif'),
});
// Меню чата и окно-вопрос
Object.assign(ACT, {
  'chat-menu': (a) => {
    if (S.menu?.from === 'head') { closeMenu(); return; }
    const r = a.getBoundingClientRect();
    if (S.cur) openChatMenu(S.cur, r.right, r.bottom + 4, 'head');
  },
  'chat-do': (a) => chatDo(a.dataset.id, a.dataset.do, a.dataset.do === 'mute' ? Number(a.dataset.s) : undefined),
  'head-act': (a) => { closeMenu(); ACT[a.dataset.to]?.(a); },
  'head-tone-open': () => { if (S.menu) { S.menu.toneOpen = !S.menu.toneOpen; renderChatMenu('head-tone-open'); } },
  'head-tone': (a) => { closeMenu(); setChatField('tone', a.dataset.v); },
  'chat-mute-open': () => { if (S.menu) { S.menu.muteOpen = !S.menu.muteOpen; renderChatMenu('chat-mute-open'); } },
  'dgr-yes': () => answerDanger({ both: !!$('#dgr-both')?.checked }),
  'dgr-no': () => answerDanger(null),
});
// Новая группа и канал
Object.assign(ACT, {
  'new-menu': (a) => {
    if ($('#ctxmenu')) { closeMenu(); return; }
    if (S.state.tg.state !== 'ready') { toast('Сначала подключи Telegram в настройках'); return; }
    const r = a.getBoundingClientRect();
    popMenu(r.left, r.bottom + 4, `<button class="ctx-item ic" role="menuitem" data-act="new-chat" data-v="group">${ICON.group}<span>Новая группа</span></button>
      <button class="ctx-item ic" role="menuitem" data-act="new-chat" data-v="channel">${ICON.megaphone}<span>Новый канал</span></button>`);
  },
  'new-chat': (a) => { closeMenu(); openNewChat(a.dataset.v === 'channel' ? 'channel' : 'group'); },
  'new-close': () => closeNewChat(),
  'new-create': () => newChatCreate(),
});
// Контакты и свой профиль
Object.assign(ACT, {
  'contact-menu': (a) => { const r = a.getBoundingClientRect(); openContactMenu(a.dataset.id, r.right, r.bottom + 4, true); },
  'contact-write': (a) => { closeMenu(); openChat(a.dataset.id); },
  'contact-edit': (a) => {
    closeMenu();
    const id = a.dataset.id, c = (S.contacts || []).find((k) => k.id === id);
    const name = a.dataset.name || chatName(id);
    openContactForm('edit', c ? { id, name, first: c.first_name, last: c.last_name } : { id, name });
  },
  'contact-del': (a) => { closeMenu(); contactDelete(a.dataset.id, a.dataset.name || chatName(a.dataset.id)); },
  'contacts-retry': () => { S.contactsErr = ''; loadContacts(); },
  'contact-add': (a) => { closeMenu(); openContactForm('add', { id: a.dataset.id, name: a.dataset.name || chatName(a.dataset.id) }); },
  'contact-new': () => openContactForm('new'),
  'ct-close': () => closeContactForm(),
  'ct-submit': () => contactFormSubmit(),
  'me-open': () => openMe(),
  'me-close': () => closeMe(),
  'me-save': () => meSave(),
  'me-user-save': () => meUserSave(),
  'me-photo-del': () => mePhotoDelete(),
  'me-privacy': () => { if (!S.me) return; S.me.view = 'privacy'; renderMe(); if (!S.privacy) loadPrivacy(); },
  'me-back': () => { if (S.me) { S.me.view = 'main'; renderMe(); } },
  'priv-set': (a) => privacySet(a.dataset.k, a.dataset.v),
});
// Действия с сообщениями
Object.assign(ACT, {
  'msg-menu': (a) => { const r = a.getBoundingClientRect(); openMsgMenu(a.dataset.id, r.right, r.bottom + 4, true); },
  'msg-reply': (a) => { closeMenu(); quoteSet(a.dataset.id); },
  'msg-copy': (a) => {
    closeMenu();
    const sm = S.msgMenu, m = msgById(a.dataset.id);
    const t = sm && String(sm.mid) === String(a.dataset.id) && sm.sel ? sm.sel : String(m?.text || '');
    if (t.trim()) copyText(t);
  },
  'msg-edit': (a) => { closeMenu(); editStart(a.dataset.id); },
  'msg-edit-cancel': () => editEnd(),
  'msg-forward': (a) => { closeMenu(); openForward([a.dataset.id]); },
  'fwd-close': () => closeForward(),
  'fwd-go': () => fwdSend(),
  'quote-cancel': () => quoteDone(S.cur),
  'quote-jump': (a) => jumpTo(a.dataset.id),
  'msg-delete': (a) => { closeMenu(); msgDelete([a.dataset.id]); },
  'msg-pin': (a) => { closeMenu(); const m = msgById(a.dataset.id); if (m) (m.pinned ? unpinAsk : pinAsk)(a.dataset.id); },
  'msg-react': (a) => { closeMenu(); msgReact(a.dataset.id, a.dataset.e); },
  'react-chip': (a) => msgReact(a.dataset.id, a.dataset.e),
  'pin-step': () => {
    const p = S.pins[S.cur];
    if (!p || !p.list.length) return;
    const i = Math.min(p.i, p.list.length - 1);
    jumpTo(p.list[i].id);
    p.i = (i + 1) % p.list.length;
    renderPins();
  },
  'pin-x': () => {
    const p = S.pins[S.cur];
    if (!p || !p.list.length) return;
    const q = p.list[Math.min(p.i, p.list.length - 1)];
    if (S.view?.chat?.rights?.pin) unpinAsk(q.id);
    else { S.pinHide[S.cur] = p.list[0].id; renderPins(); }
  },
  'msg-select': (a) => { closeMenu(); pickStart(a.dataset.id); },
  'pick-forward': () => { const ids = pickMsgs().map((m) => m.id); if (ids.length) openForward(ids); },
  'pick-copy': () => {
    const list = pickMsgs();
    if (!list.length) return;
    const t = list.length === 1 ? String(list[0].text || '')
      : list.map((x) => `${x.out ? 'Ты' : (x.who || chatName(S.cur))}: ${x.text || mediaLabel(x.media, x.emoji)}`).join('\n');
    if (t.trim()) copyText(t);
    pickEnd();
  },
  'pick-delete': () => { const ids = pickMsgs().map((m) => m.id); if (ids.length) msgDelete(ids); },
  'pick-end': () => pickEnd(),
});
// Медиа
Object.assign(ACT, {
  'vp-toggle': (a) => playerToggle(a.dataset.id),
  'vp-seek': (a, e) => {
    const r = a.getBoundingClientRect();
    playerSeek(a.dataset.id, r.width ? Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) : 0);
  },
  'vp-rate': () => rateNext(),
  'round-toggle': (a) => playerToggle(a.dataset.id),
});
// Просмотр фото и видео
Object.assign(ACT, {
  'view-open': (a) => viewerOpen(a.dataset.id),
  'vw-prev': () => viewerGo(-1),
  'vw-next': () => viewerGo(1),
  'vw-close': () => viewerClose(),
  'vw-back': (a, e) => { if (e && e.target === a) viewerClose(); },
  'vw-zoom': (a, e) => vwClick(e),
  'vw-jump': () => { const id = S.viewer && S.viewer.id; viewerClose(); if (id) jumpTo(id); },
  'vw-forward': () => { const id = S.viewer && S.viewer.id; viewerClose(); if (id) openForward([id]); },
});
// Скачать
Object.assign(ACT, {
  'msg-save': (a) => { closeMenu(); mediaSave(a.dataset.id); },
  'media-save': (a) => mediaSave(a.dataset.id),
  'dl-cancel': (a) => dlCancel(a.dataset.id),
  'dl-show': (a) => run(() => api('/api/open-folder', { path: a.dataset.path })),
  'downloads-open': () => run(() => api('/api/open-folder', {})),
});
// Лимиты Claude от Anthropic
Object.assign(ACT, {
  'limits-refresh': async () => {
    if (S.limLive) return;
    S.limLive = true;
    renderLimits();
    await limReload(true);
    S.limLive = false;
    renderLimits();
  },
});
// Опросы и боты
Object.assign(ACT, {
  'poll-vote': (a) => pollVote(a.dataset.id, [Number(a.dataset.i)]),
  'poll-go': (a) => pollVote(a.dataset.id, [...(S.pollPick[pollKey(S.cur, a.dataset.id)] || [])].sort((x, y) => x - y)),
  'msg-retract': (a) => { closeMenu(); pollRetract(a.dataset.id); },
  'attach-file': () => { closeMenu(); $('#attach-in')?.click(); },
  'poll-new': () => { closeMenu(); openPollForm(); },
  'poll-close': () => pollFormClose(),
  'pf-add': () => { const f = S.pollForm; if (!f || f.opts.length >= 10) return; f.opts.push(''); renderPollForm(); $(`[data-pf-opt="${f.opts.length - 1}"]`)?.focus(); },
  'pf-rm': (a) => {
    const f = S.pollForm, i = Number(a.dataset.i);
    if (!f || f.opts.length <= 2) return;
    f.opts.splice(i, 1);
    if (f.right === i) f.right = null; else if (f.right > i) f.right -= 1;
    renderPollForm();
  },
  'pf-send': () => pollFormSend(),
  'kbtn-press': (a) => botPress(a),
  'kbtn-copy': (a) => { const b = botBtnOf(a); if (b?.copy) copyText(b.copy); },
  'kbtn-other': () => toast(BUTTON_PHONE),
  'rk-press': async (a) => {
    const kb = S.view?.chat?.keyboard, b = kb?.rows?.[Number(a.dataset.r)]?.[Number(a.dataset.c)];
    if (!b) return;
    if (b.kind !== 'text') { toast(BUTTON_PHONE); return; }
    const cid = S.cur;
    const ok = await sendMessages([String(b.text ?? '')], replyToNow());
    if (ok && S.cur === cid && kb.once && !kb.persistent) S.kbd[cid] = { mid: kb.mid, open: false };
    botKbdSync();
  },
  'rk-toggle': () => {
    const kb = S.view?.chat?.keyboard;
    if (!kb?.rows?.length) return;
    S.kbd[S.cur] = { mid: kb.mid, open: !botKbdOpen(S.cur, kb) };
    botKbdSync();
  },
  'bot-start': () => sendMessages(['/start']),
  'cmd-pick': (a) => cmdPick(Number(a.dataset.i), true),
});
// Панель закрывается щелчком мимо (поле ввода — не мимо: можно печатать и вставлять эмодзи) и по Esc
document.addEventListener('click', (e) => {
  if (!S.panel || e.target.closest?.('#epanel, [data-act="panel"], #compose')) return;
  S.panel = null;
  renderPanel();
}, true);

document.addEventListener('click', (e) => {
  const sel = S.shot || S.pick;
  if (sel) {  // скриншот и выбор: щелчок по сообщению — выбрать / снять
    const b = e.target.closest('#msgs .b[data-mid]');
    if (b && !e.target.closest('button, a, textarea, input')) {
      const id = b.dataset.mid;
      if (S.pick && (b.classList.contains('filtered') || b.classList.contains('del'))) return;
      if (sel.has(id)) sel.delete(id);
      else if (S.pick && sel.size >= PICK_MAX) { toast(`За раз — не больше ${PICK_MAX} сообщений`); return; }
      else sel.add(id);
      if (S.pick && !sel.size) { pickEnd(); return; }
      b.classList.toggle('sel', sel.has(id));
      renderCbar();
      return;
    }
  }
  // Ссылки и кнопки из переписки — раньше общего правила ниже: опасные открываются только через предупреждение
  const ml = e.target.closest('#msgs a.mlink, #msgs a.kbtn');
  if (ml) { e.preventDefault(); openMsgLink(ml); return; }
  const link = e.target.closest('a[href]');
  if (link && NATIVE() && typeof window.dvOpen === 'function' && /^https?:/i.test(link.href)
      && new URL(link.href).origin !== location.origin) {
    e.preventDefault();
    window.dvOpen(link.href);
    return;
  }
  const a = e.target.closest('[data-act]');
  if (!a || a.disabled) return;
  const fn = ACT[a.dataset.act];
  if (!fn) return;
  if (a.tagName === 'A' || a.tagName === 'BUTTON') e.preventDefault();
  fn(a, e);
});
// Средняя кнопка по ссылке из переписки — тем же путём, что и щелчок: предупреждение не обойти
document.addEventListener('auxclick', (e) => {
  const ml = e.button === 1 && e.target.closest?.('#msgs a.mlink, #msgs a.kbtn');
  if (!ml) return;
  e.preventDefault();
  openMsgLink(ml);
});

// Переписка прокручена вниз — картинки, которые догружаются, не сдвигают её вверх
let msgsAtBottom = true;
document.addEventListener('scroll', (e) => {
  const el = e.target;
  if (el && el.id === 'msgs') {
    msgsAtBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
    if (el.scrollTop < 200 && !S.loadingOlder && S.view && S.view.more !== false && S.view.messages.length >= 20) loadOlder();
  }
}, true);
document.addEventListener('load', (e) => {
  const t = e.target;
  if (t && t.tagName === 'IMG' && t.hasAttribute('data-photo') && msgsAtBottom && !S.view?.jumped) {
    const box = t.closest('#msgs');
    if (box) box.scrollTop = box.scrollHeight;
  }
}, true);

// Фото не скачалось (нет связи с Telegram, сообщение удалили) — просто убираем картинку, подпись «[фото]» остаётся
document.addEventListener('error', (e) => {
  const t = e.target;
  if (t && t.tagName === 'IMG' && (t.hasAttribute('data-photo') || t.hasAttribute('data-ava'))) t.remove();
}, true);

// <details> «Что видел ИИ»: событие toggle не всплывает — ловим на погружении
document.addEventListener('toggle', (e) => {
  const t = e.target;
  if (t && t.classList && t.classList.contains('prompt-box')) togglePrompt(t);
}, true);

document.addEventListener('change', (e) => {
  const t = e.target;
  if (t.dataset.set) { saveSetting(t.dataset.set, t.type === 'checkbox' ? t.checked : t.value); return; }
  if (t.id === 'tone-sel') { setChatField('tone', t.value); return; }
  if (t.id === 'wall-file') { uploadWall(t.files && t.files[0]); t.value = ''; return; }
  if (t.id === 'ui-scale') { saveSetting('ui_scale', Number(t.value), true); return; }
  if (t.id === 'chat-note') { setChatField('note', t.value); return; }
  if (t.id === 'reply-to') { S.replyTo[S.cur] = t.value; return; }
  if (t.id === 'demo-chaos') {
    const name = t.value;
    t.value = '';
    if (name) run(async () => { const r = await api('/api/demo/scenario', { name, chat_id: S.cur || '' }); toast(r.message, '', 9000); });
    return;
  }
  if (t.dataset.toneField) { saveToneRow(t.closest('.tone')); return; }
  if (t.dataset.learn !== undefined) {
    if (t.checked) S.learnSel.add(t.dataset.learn); else S.learnSel.delete(t.dataset.learn);
    const b = $('[data-act="learn-go"]');
    if (b) { b.disabled = !S.learnSel.size; b.textContent = `Выучить: ${S.learnSel.size} ${plural(S.learnSel.size, 'чат', 'чата', 'чатов')}`; }
    return;
  }
  if (t.id === 'learn-limit') { S.learnLimit = +t.value; return; }
  if (t.id === 'sb-person') {
    const prev = (S.people || []).find((p) => p.key === S.sb.person);
    const p = (S.people || []).find((x) => x.key === t.value);
    S.sb.person = t.value;
    const who = $('#sb-who'), note = $('#sb-note');
    if (p) {
      if (who && (!who.value.trim() || who.value === S.sb.who || (prev && who.value === prev.name))) who.value = p.name;
      if (note && (!note.value.trim() || (prev && note.value === prev.note))) note.value = p.note || '';
    }
    readSandboxForm();
    return;
  }
  if (t.id === 'restore-in') {
    const file = t.files[0];
    t.value = '';
    if (file) { S.restore = { file, name: file.name }; renderStyle(); $('.restore-ask [data-act="restore-go"]')?.focus(); }
    return;
  }
  if (t.id === 'file-in') { uploadFiles([...t.files]); t.value = ''; }
});

document.addEventListener('input', (e) => {
  const t = e.target;
  if (t.id === 'ui-scale') {
    const v = $('#ui-scale-v');
    if (v) v.textContent = t.value + '%';
    return;
  }
  if (t.dataset.live) {
    document.documentElement.style.setProperty(t.dataset.live, t.value + 'px');
    const v = document.getElementById('v-' + t.dataset.set);
    if (v) v.textContent = t.value + ' px';
    return;
  }
  if (t.id === 'csearch-q') { chatSearchInput(t.value); return; }
  if (t.id === 'chat-q') { S.q = t.value; renderChatList(); }
  else if (t.id === 'arch-q') { S.archQ = t.value; clearTimeout(S.archTimer); S.archTimer = setTimeout(loadDeleted, 250); }
  else if (t.id === 'compose') autoGrow(t);
  else if (t.id === 'portrait') t.dataset.dirty = '1';
  else if (t.id === 'person-card' && S.person) S.person.draft = t.value;
});

document.addEventListener('keydown', (e) => {
  const t = e.target;
  if (e.key === 'Enter' && !e.isComposing) {
    if (t.id === 'compose' && !e.shiftKey) {
      e.preventDefault();
      if (S.msgEdit) { editSave(); return; }
      const ctrl = e.ctrlKey || e.metaKey, sendOnEnter = S.state.settings.ui_enter === 'send';
      ACT[ctrl !== sendOnEnter ? 'send-raw' : 'suggest-hint']();
      return;
    }
    if (t.id === 'tg-phone') { ACT['tg-code'](); return; }
    if (t.id === 'tg-code') { ACT['tg-signin'](); return; }
    if (t.id === 'tg-pass') { ACT['tg-password'](); return; }
    if (t.classList?.contains('citem')) { ACT['open-chat'](t); return; }
    if (t.classList?.contains('fcard')) { ACT['fc-open'](t); return; }
  }
  if (e.key === 'ArrowUp' && t.id === 'compose' && !t.value && !S.msgEdit && !e.shiftKey && !e.ctrlKey && !e.altKey && !e.metaKey && editLast()) { e.preventDefault(); return; }
  if (e.key === 'Escape' && S.askDone) { S.askDone(false); return; }
  if (e.key === 'Escape' && $('#dgrmodal:not(.closing)')) { ACT['dgr-no'](); return; }
  if (e.key === 'Escape' && $('#ctxmenu')) { closeMenu(); return; }
  if (e.key === 'Escape' && S.protOpen) { closeProtect(); return; }
  if (e.key === 'Escape' && $('#fcmodal')) { ACT['fc-close'](); return; }
  if (e.key === 'Escape' && S.limOpen) { ACT['limits-close'](); return; }
  if (e.key === 'Escape' && $('#profmodal')) { closeModal($('#profmodal')); return; }
  if (e.key === 'Escape' && S.csearch) { S.csearch = null; renderChatHead(); return; }
  if (e.key === 'Escape' && S.page === 'settings' && !S.editing) { ACT['settings-close'](); return; }
  if (e.key === 'Escape' && S.pick) { pickEnd(); return; }
  if (e.key === 'Escape' && S.msgEdit) { editEnd(); return; }
  if (e.key === 'Escape' && S.page === 'chats' && quoteFor(S.cur)) { quoteDone(S.cur); return; }
  if (e.key === 'Escape' && S.editing) { S.editing = null; renderDouble(); }
});

document.addEventListener('dragover', (e) => {
  const d = e.target.closest?.('#drop');
  if (d) { e.preventDefault(); d.classList.add('over'); }
});
document.addEventListener('dragleave', (e) => { e.target.closest?.('#drop')?.classList.remove('over'); });
// Файл перетащили в окно (не в поле загрузки стиля): на открытый чат или на окно «Отправить N файлов» — отправить
// туда (в окно — добавить к выбранным), иначе — проверить на вирусы
const dropToChat = (e) => (!!e.target.closest?.('#chat') || (!!S.sendSheet && !!e.target.closest?.('#sendmodal'))) && canSendHere();
document.addEventListener('dragover', (e) => {
  if (e.target.closest?.('#drop') || ![...(e.dataTransfer?.types || [])].includes('Files')) return;
  e.preventDefault();
  const toChat = dropToChat(e);
  document.body.classList.toggle('send-dragging', toChat);
  document.body.classList.toggle('fc-dragging', !toChat);
});
document.addEventListener('dragleave', (e) => {
  if (!e.relatedTarget) document.body.classList.remove('fc-dragging', 'send-dragging');
});
document.addEventListener('drop', (e) => {
  document.body.classList.remove('fc-dragging', 'send-dragging');
  if (e.target.closest?.('#drop') || !e.dataTransfer?.files?.length) return;
  e.preventDefault();
  if (dropToChat(e)) openSendSheet([...e.dataTransfer.files]);
  else fcCheckFiles([...e.dataTransfer.files]);
});
// Окно «Отправить N файлов»: выбор файлов, «сжать», подпись, Enter и Esc; картинка из буфера — Ctrl+V в поле
document.addEventListener('change', (e) => {
  const t = e.target;
  if (t.id === 'attach-in') { const files = [...(t.files || [])]; t.value = ''; openSendSheet(files); }
  else if (t.id === 'sheet-compress' && S.sendSheet) { S.sendSheet.compress = t.checked; renderSendSheet(); }
});
document.addEventListener('input', (e) => {
  if (e.target.id === 'sheet-cap' && S.sendSheet) S.sendSheet.caption = e.target.value;
  else if (e.target.id === 'compose') syncSendMic();
});
setInterval(syncSendMic, 400); // поле меняют и подсказки, и отправка — проверяем и так
window.addEventListener('beforeunload', () => { if (S.rec) releaseRec(S.rec); });
// Поверх чата открыто что-то своё (проверка файла, профиль, настройки, лимиты, поиск в переписке) — Esc его
const overlayOnTop = () => !!($('.setmodal:not(#sendmodal):not(.closing)') || $('#ctxmenu') || S.limOpen || S.csearch || S.page === 'settings');
const recBarShown = () => { const b = $('#recbar'); return !!(b && b.offsetParent !== null); };
// Esc по порядку: окно «Отправить N файлов» → то, что поверх, закрывает себя само (обработчик ниже) → панель
// эмодзи → запись голосового (только если её полоска на виду)
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    if (S.sendSheet && $('#sendmodal')) { e.preventDefault(); e.stopPropagation(); closeSendSheet(); return; }
    if (overlayOnTop()) return;
    if (S.panel && $('#epanel')) { e.preventDefault(); e.stopPropagation(); S.panel = null; renderPanel(); return; }
    if (S.rec && recBarShown()) { e.preventDefault(); e.stopPropagation(); cancelRecording(); }
    return;
  }
  if (e.key === 'Enter' && S.sendSheet && $('#sendmodal') && !e.shiftKey && !e.isComposing && e.target.id === 'sheet-cap') {
    e.preventDefault(); e.stopPropagation(); sheetSend();
  }
}, true);
document.addEventListener('paste', (e) => {
  if (e.target.id !== 'compose') return;
  // ячейки Excel, кусок страницы — это текст (картинка к нему — довесок): вставляем текст как обычно
  if ((e.clipboardData?.getData('text/plain') || '').trim()) return;
  const files = [...(e.clipboardData?.files || [])];
  if (!files.length) return;
  e.preventDefault();
  openSendSheet(files);
});
document.addEventListener('drop', (e) => {
  const d = e.target.closest?.('#drop');
  if (!d) return;
  e.preventDefault();
  d.classList.remove('over');
  uploadFiles([...e.dataTransfer.files]);
});

window.dvOpenChat = (id) => { if (id) openChat(String(id)); };

(async function boot() {
  try {
    setState(await api('/api/state'));
  } catch (e) {
    $('#main').innerHTML = `<div class="loading">${esc(e.message)}</div>`;
  }
  connect();
  setInterval(tick, 250);
})();
