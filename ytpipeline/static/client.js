'use strict';

const $ = (id) => document.getElementById(id);
const store = {
    get: (k) => localStorage.getItem('ytp.' + k),
    set: (k, v) => localStorage.setItem('ytp.' + k, v),
};

const LANGUAGES = ['en', 'ja', 'zh-Hant'];
let messages = {};
let destinations = [];
let originalTitle = '';      // YouTube title of the loaded video
let infoRequest = 0;         // drops responses for a URL that is no longer shown
let folderRequest = 0;
let pollTimer = null;

const apiError = (data) => Object.assign(new Error(data.error), { data });

async function api(path, { method = 'GET', body } = {}) {
    const headers = { Authorization: 'Bearer ' + (store.get('token') || '') };
    if (body) headers['Content-Type'] = 'application/json';
    let response;
    try {
        response = await fetch('/api' + path, { method, headers, body: body && JSON.stringify(body) });
    } catch {
        throw apiError({ error: 'Could not reach the server', error_code: 'offline' });
    }
    const data = await response.json().catch(() => ({}));
    if (response.status === 401) showLogin();
    if (!response.ok) throw apiError(data.error ? data : { error: `HTTP ${response.status}` });
    return data;
}

// --- language ----------------------------------------------------------

function t(key, params = {}) {
    return (messages[key] ?? key).replace(/\{(\w+)\}/g, (match, name) => {
        const value = params[name];
        if (value === undefined) return match;
        return value?.error ? errorText(value) : value;
    });
}

// Accepts anything with the server's {error, error_code, error_params}.
function errorText({ error, error_code: code, error_params: params }) {
    return code && messages['error.' + code] ? t('error.' + code, params) : error;
}

const errorData = (e) => e.data ?? { error: e.message };

// Remembers key and params on the element, so that it can be translated again.
function setText(el, key, params = {}) {
    if (key) {
        el.dataset.i18n = key;
        el.dataset.i18nParams = JSON.stringify(params);
    } else {
        delete el.dataset.i18n;
    }
    el.textContent = key ? t(key, params) : '';
}

const setError = (el, e) => setText(el, 'error_text', { error: errorData(e) });

function detectLanguage() {
    if (LANGUAGES.includes(store.get('language'))) return store.get('language');
    for (const tag of navigator.languages) {
        const primary = tag.toLowerCase().split('-')[0];
        if (primary === 'zh') return 'zh-Hant';
        if (LANGUAGES.includes(primary)) return primary;
    }
    return 'en';
}

async function setLanguage(language) {
    const response = await fetch(`/static/i18n/${language}.json`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const loaded = await response.json();
    if ($('language').value !== language) return;   // changed again meanwhile
    messages = loaded;
    document.documentElement.lang = language;
    for (const el of document.querySelectorAll('[data-i18n]')) {
        el.textContent = t(el.dataset.i18n, JSON.parse(el.dataset.i18nParams || '{}'));
    }
    for (const el of document.querySelectorAll('[data-i18n-placeholder]')) {
        el.placeholder = t(el.dataset.i18nPlaceholder);
    }
    for (const el of document.querySelectorAll('[data-i18n-title]')) {
        el.title = t(el.dataset.i18nTitle);
    }
    for (const el of document.querySelectorAll('[data-i18n-label]')) {
        el.label = t(el.dataset.i18nLabel);
    }
    $('language').setAttribute('aria-label', t('language'));
}

const option = (value, label = value) => new Option(label, value);

function debounce(fn, ms) {
    let timer;
    return () => { clearTimeout(timer); timer = setTimeout(fn, ms); };
}

// --- login and start ---------------------------------------------------

function showLogin() {
    clearTimeout(pollTimer);
    for (const id of ['download', 'jobs-section', 'footer']) $(id).hidden = true;
    $('login').hidden = false;
    $('token').focus();
}

async function start() {
    const [formats, dests] = await Promise.all([api('/formats'), api('/destinations')]);
    destinations = dests.destinations;

    const audio = document.createElement('optgroup');
    audio.dataset.i18nLabel = 'audio';
    audio.label = t('audio');
    audio.append(...formats.audio.map((f) => option(f)));
    const video = document.createElement('optgroup');
    video.dataset.i18nLabel = 'video';
    video.label = t('video');
    video.append(...formats.video.map((f) => option(f)));
    $('format').replaceChildren(audio, video);
    if ([...formats.audio, ...formats.video].includes(store.get('format'))) $('format').value = store.get('format');
    formatChanged();

    $('destination').replaceChildren(...destinations.map((d) => option(d.id, d.label)));
    if (destinations.some((d) => d.id === store.get('destination'))) $('destination').value = store.get('destination');
    restoreFolders();

    $('login').hidden = true;
    for (const id of ['download', 'footer']) $(id).hidden = false;
    loadFromHash();
    pollJobs();
}

// --- video -------------------------------------------------------------

function loadFromHash() {
    const url = new URLSearchParams(location.hash.slice(1)).get('url');
    if (url) $('url').value = url;
    urlChanged();
}

const mode = () => document.querySelector('input[name=mode]:checked').value;

function urlChanged() {
    let hasVideo = false, hasList = false;
    try {
        const url = new URL($('url').value);
        hasList = url.searchParams.has('list');
        hasVideo = url.searchParams.has('v') || url.pathname !== '/playlist';
    } catch { /* incomplete input */ }
    $('mode').hidden = !(hasVideo && hasList);
    document.querySelector(`input[name=mode][value=${hasList && !hasVideo ? 'playlist' : 'video'}]`).checked = true;
    $('start').value = $('end').value = '';   // they belong to the previous video
    loadInfo();
}

async function loadInfo() {
    const request = ++infoRequest;
    const playlist = mode() === 'playlist';
    originalTitle = '';
    $('filename').value = '';
    $('playlist-items').replaceChildren();
    $('single-name').hidden = playlist;
    $('clip').hidden = playlist;
    $('playlist-names').hidden = true;
    setText($('submit-error'));
    updatePreview();
    if (!$('url').value || !$('url').validity.valid) { setText($('info-status')); return; }

    setText($('info-status'), 'info_loading');
    try {
        const info = await api('/info?' + new URLSearchParams({ url: $('url').value, mode: mode() }));
        if (request !== infoRequest) return;
        if (playlist) {
            $('playlist-items').replaceChildren(...info.entries.map((entry) => {
                const input = document.createElement('input');
                input.value = entry.title;
                input.dataset.id = entry.id;
                input.dataset.original = entry.title;
                input.setAttribute('aria-label', entry.title);
                return input;
            }));
            $('playlist-names').hidden = false;
            setText($('info-status'), 'playlist_info', { title: info.title, count: info.entries.length });
        } else {
            originalTitle = info.title;
            if (!$('filename').value) $('filename').value = originalTitle;
            setText($('info-status'));
            updatePreview();
        }
    } catch (e) {
        if (request === infoRequest) setText($('info-status'), 'info_failed', { error: errorData(e) });
    }
}

// The server parses the times. A playlist cannot be clipped.
const clip = () => (mode() === 'playlist' ? {} : { start: $('start').value, end: $('end').value });

// Empty for video formats, which cannot be changed.
function tweak() {
    if ($('tweak').disabled) return {};
    const number = (id, neutral) => ($(id).value === '' ? neutral : Number($(id).value));
    return { transpose: number('transpose', 0), pitch: number('pitch', 0), speed: number('speed', 1) };
}

function formatChanged() {
    const audio = $('format').selectedOptions[0]?.parentElement.dataset.i18nLabel === 'audio';
    $('tweak').hidden = !audio;
    $('tweak').disabled = !audio;   // or a hidden invalid number would block the form
    updatePreview();
}

let previewRequest = 0;
async function updatePreview() {
    const request = ++previewRequest;
    const name = $('filename').value.trim();
    let actual = null;
    if (name) {
        try {
            const { filename } = await api('/filename', { method: 'POST', body: { name, normalize: $('normalize').checked, ...clip(), ...tweak() } });
            if (filename !== name) actual = filename;
        } catch { /* the preview is optional */ }
    }
    if (request === previewRequest) setText($('filename-preview'), actual === null ? null : 'actual_filename', { filename: actual });
}

// --- folders -----------------------------------------------------------

function restoreFolders() {
    const dest = destinations.find((d) => d.id === $('destination').value);
    $('root').value = store.get('root.' + dest.id) ?? dest.default_root;
    $('folder').value = store.get('folder.' + dest.id) ?? '';
    loadFolders('', 'root-list');
    loadFolders($('root').value, 'folder-list');
}

async function loadFolders(path, listId) {
    const dest = $('destination').value;
    const request = listId === 'folder-list' ? ++folderRequest : 0;
    const stale = () => dest !== $('destination').value || (request && request !== folderRequest);
    $(listId).replaceChildren();
    if (request) setText($('folder-status'), 'folders_loading');
    try {
        const { folders } = await api(`/destinations/${encodeURIComponent(dest)}/folders?` + new URLSearchParams({ path }));
        if (stale()) return;
        $(listId).replaceChildren(...folders.map((f) => option(f)));
        if (request) setText($('folder-status'), 'folders_count', { count: folders.length });
    } catch (e) {
        if (request && !stale()) setError($('folder-status'), e);
    }
}

async function createFolder() {
    const folder = $('folder').value.trim();
    if (!folder) { setText($('folder-status'), 'folder_name_required'); $('folder').focus(); return; }
    $('create-folder').disabled = true;
    setText($('folder-status'), 'creating');
    try {
        const { path } = await api(`/destinations/${encodeURIComponent($('destination').value)}/folders`,
            { method: 'POST', body: { root: $('root').value, folder } });
        await loadFolders($('root').value, 'folder-list');
        setText($('folder-status'), 'folder_created', { path });
    } catch (e) {
        setText($('folder-status'), 'folder_failed', { error: errorData(e) });
    } finally {
        $('create-folder').disabled = false;
    }
}

// --- jobs --------------------------------------------------------------

async function submitJob(event) {
    event.preventDefault();
    const dest = $('destination').value;
    const body = {
        url: $('url').value, mode: mode(), format: $('format').value, destination: dest,
        root: $('root').value, folder: $('folder').value, normalize: $('normalize').checked,
        ...clip(), ...tweak(),
    };
    if (body.mode === 'playlist') {
        body.filenames = {};
        for (const input of $('playlist-items').children) {
            const name = input.value.trim();
            if (name && name !== input.dataset.original) body.filenames[input.dataset.id] = name;
        }
    } else {
        const name = $('filename').value.trim();
        if (name && name !== originalTitle) body.filename = name;
    }
    $('submit').disabled = true;
    setText($('submit-error'));
    try {
        await api('/jobs', { method: 'POST', body });
        store.set('format', body.format);
        store.set('destination', dest);
        store.set('root.' + dest, body.root);
        store.set('folder.' + dest, body.folder);
        pollJobs();
    } catch (e) {
        setError($('submit-error'), e);
    } finally {
        $('submit').disabled = false;
    }
}

async function pollJobs() {
    clearTimeout(pollTimer);
    let active = false;
    try {
        const { jobs } = await api('/jobs');
        active = jobs.some((j) => j.status === 'queued' || j.status === 'running');
        $('jobs').replaceChildren(...jobs.slice(0, 20).map(renderJob));
        $('jobs-section').hidden = !jobs.length;
    } catch {
        if (!$('login').hidden) return;
    }
    clearTimeout(pollTimer);
    pollTimer = setTimeout(pollJobs, active ? 1500 : 10000);
}

function text(tag, className, content) {
    const el = document.createElement(tag);
    el.className = className;
    el.textContent = content;
    return el;
}

function renderJob(job) {
    const li = document.createElement('li');
    const head = text('div', 'job-head', '');
    const single = job.items.length === 1 ? job.items[0] : null;
    head.append(text('span', 'job-title', single?.filename || job.title || job.url));
    if (job.status === 'queued' || job.status === 'running') {
        const cancel = text('button', '', t('cancel'));
        cancel.type = 'button';
        cancel.addEventListener('click', async () => {
            cancel.disabled = true;
            await api('/jobs/' + job.id, { method: 'DELETE' }).catch(() => {});
            pollJobs();
        });
        head.append(cancel);
    }
    li.append(head);

    const current = job.items.find((i) => ['downloading', 'converting', 'uploading'].includes(i.status));
    const parts = [t('status.' + (current && job.status === 'running' ? current.status : job.status))];
    if (current?.status === 'downloading') parts.push(current.progress);
    if (job.items.length > 1) {
        const done = job.items.filter((i) => i.status === 'done').length;
        parts.push(`${done} / ${job.items.length}`);
    }
    parts.push(job.format, `${job.destination}:${job.folder}`);
    li.append(text('p', 'hint', parts.filter(Boolean).join(' · ')));
    if (job.error) li.append(text('p', 'error', errorText(job)));
    for (const item of job.items) {
        if (item.error) li.append(text('p', 'error', t('item_error', { title: item.title, error: item })));
    }
    return li;
}

// --- yt-dlp ------------------------------------------------------------

async function ytdlp(update) {
    const buttons = [$('ytdlp-check'), $('ytdlp-update')];
    buttons.forEach((b) => { b.disabled = true; });
    setText($('ytdlp-status'), update ? 'ytdlp_updating' : 'ytdlp_checking');
    try {
        if (update) {
            const result = await api('/ytdlp/update', { method: 'POST' });
            setText($('ytdlp-status'), result.updated ? 'ytdlp_updated' : 'ytdlp_latest', result);
            $('ytdlp-update').hidden = true;
        } else {
            const s = await api('/ytdlp');
            setText($('ytdlp-status'), s.update_available ? 'ytdlp_available' : 'ytdlp_latest', s);
            $('ytdlp-update').hidden = !s.update_available;
        }
    } catch (e) {
        setError($('ytdlp-status'), e);
    } finally {
        buttons.forEach((b) => { b.disabled = false; });
    }
}

// --- events ------------------------------------------------------------

$('login').addEventListener('submit', async (event) => {
    event.preventDefault();
    store.set('token', $('token').value.trim());
    setText($('login-error'));
    try { await start(); } catch (e) { setError($('login-error'), e); }
});
$('download').addEventListener('submit', submitJob);
$('url').addEventListener('change', urlChanged);
$('mode').addEventListener('change', loadInfo);
$('filename').addEventListener('input', debounce(updatePreview, 250));
$('normalize').addEventListener('change', updatePreview);
$('format').addEventListener('change', formatChanged);
$('clip').addEventListener('input', debounce(updatePreview, 250));
$('tweak').addEventListener('input', debounce(updatePreview, 250));
$('destination').addEventListener('change', restoreFolders);
$('root').addEventListener('change', () => loadFolders($('root').value, 'folder-list'));
$('create-folder').addEventListener('click', createFolder);
$('ytdlp-check').addEventListener('click', () => ytdlp(false));
$('ytdlp-update').addEventListener('click', () => ytdlp(true));
// The Enhancer button reuses this window, which only changes the hash.
window.addEventListener('hashchange', () => { if (!$('download').hidden) loadFromHash(); });

$('language').addEventListener('change', async () => {
    const language = $('language').value;
    store.set('language', language);
    await setLanguage(language).catch(console.error);
    if (!$('download').hidden) pollJobs();   // jobs are rendered from scratch
});

(async () => {
    $('language').value = detectLanguage();
    await setLanguage($('language').value).catch(console.error);
    if (!store.get('token')) return showLogin();
    try { await start(); } catch (e) { showLogin(); setError($('login-error'), e); }
})();
