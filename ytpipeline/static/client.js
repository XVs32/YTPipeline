'use strict';

const $ = (id) => document.getElementById(id);
const store = {
    get: (k) => localStorage.getItem('ytp.' + k),
    set: (k, v) => localStorage.setItem('ytp.' + k, v),
};

const STATUS = {
    queued: '等待中', running: '處理中', downloading: '下載中', uploading: '上傳中',
    done: '完成', partial: '部分完成', failed: '失敗', cancelled: '已取消',
};

let destinations = [];
let originalTitle = '';      // YouTube title of the loaded video
let infoRequest = 0;         // drops responses for a URL that is no longer shown
let folderRequest = 0;
let pollTimer = null;

async function api(path, { method = 'GET', body } = {}) {
    const headers = { Authorization: 'Bearer ' + (store.get('token') || '') };
    if (body) headers['Content-Type'] = 'application/json';
    let response;
    try {
        response = await fetch('/api' + path, { method, headers, body: body && JSON.stringify(body) });
    } catch {
        throw new Error('無法連線到 server');
    }
    const data = await response.json().catch(() => ({}));
    if (response.status === 401) showLogin();
    if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
    return data;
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
    audio.label = '音訊';
    audio.append(...formats.audio.map((f) => option(f)));
    const video = document.createElement('optgroup');
    video.label = '影片';
    video.append(...formats.video.map((f) => option(f)));
    $('format').replaceChildren(audio, video);
    if ([...formats.audio, ...formats.video].includes(store.get('format'))) $('format').value = store.get('format');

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
    loadInfo();
}

async function loadInfo() {
    const request = ++infoRequest;
    const playlist = mode() === 'playlist';
    originalTitle = '';
    $('filename').value = '';
    $('playlist-items').replaceChildren();
    $('single-name').hidden = playlist;
    $('playlist-names').hidden = true;
    $('submit-error').textContent = '';
    updatePreview();
    if (!$('url').value || !$('url').validity.valid) { $('info-status').textContent = ''; return; }

    $('info-status').textContent = '讀取影片資訊…（可直接送出，不必等待）';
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
            $('info-status').textContent = `${info.title}：${info.entries.length} 部影片`;
        } else {
            originalTitle = info.title;
            if (!$('filename').value) $('filename').value = originalTitle;
            $('info-status').textContent = '';
            updatePreview();
        }
    } catch (e) {
        if (request === infoRequest) $('info-status').textContent = '無法讀取影片資訊：' + e.message;
    }
}

let previewRequest = 0;
async function updatePreview() {
    const request = ++previewRequest;
    const name = $('filename').value.trim();
    let text = '';
    if (name) {
        try {
            const { filename } = await api('/filename', { method: 'POST', body: { name, normalize: $('normalize').checked } });
            if (filename !== name) text = '實際檔名：' + filename;
        } catch { /* the preview is optional */ }
    }
    if (request === previewRequest) $('filename-preview').textContent = text;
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
    if (request) $('folder-status').textContent = '讀取資料夾…';
    try {
        const { folders } = await api(`/destinations/${encodeURIComponent(dest)}/folders?` + new URLSearchParams({ path }));
        if (stale()) return;
        $(listId).replaceChildren(...folders.map((f) => option(f)));
        if (request) $('folder-status').textContent = `根目錄下有 ${folders.length} 個資料夾`;
    } catch (e) {
        if (request && !stale()) $('folder-status').textContent = e.message;
    }
}

async function createFolder() {
    const folder = $('folder').value.trim();
    if (!folder) { $('folder-status').textContent = '請先輸入資料夾名稱'; $('folder').focus(); return; }
    $('create-folder').disabled = true;
    $('folder-status').textContent = '建立中…';
    try {
        const { path } = await api(`/destinations/${encodeURIComponent($('destination').value)}/folders`,
            { method: 'POST', body: { root: $('root').value, folder } });
        await loadFolders($('root').value, 'folder-list');
        $('folder-status').textContent = `已建立 ${path}`;
    } catch (e) {
        $('folder-status').textContent = '建立失敗：' + e.message;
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
    $('submit-error').textContent = '';
    try {
        await api('/jobs', { method: 'POST', body });
        store.set('format', body.format);
        store.set('destination', dest);
        store.set('root.' + dest, body.root);
        store.set('folder.' + dest, body.folder);
        pollJobs();
    } catch (e) {
        $('submit-error').textContent = e.message;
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
        const cancel = text('button', '', '取消');
        cancel.type = 'button';
        cancel.addEventListener('click', async () => {
            cancel.disabled = true;
            await api('/jobs/' + job.id, { method: 'DELETE' }).catch(() => {});
            pollJobs();
        });
        head.append(cancel);
    }
    li.append(head);

    const current = job.items.find((i) => i.status === 'downloading' || i.status === 'uploading');
    const parts = [STATUS[current && job.status === 'running' ? current.status : job.status]];
    if (current?.status === 'downloading') parts.push(current.progress);
    if (job.items.length > 1) {
        const done = job.items.filter((i) => i.status === 'done').length;
        parts.push(`${done} / ${job.items.length}`);
    }
    parts.push(job.format, `${job.destination}:${job.folder}`);
    li.append(text('p', 'hint', parts.filter(Boolean).join(' · ')));
    if (job.error) li.append(text('p', 'error', job.error));
    for (const item of job.items) {
        if (item.error) li.append(text('p', 'error', `${item.title}：${item.error}`));
    }
    return li;
}

// --- yt-dlp ------------------------------------------------------------

async function ytdlp(update) {
    const buttons = [$('ytdlp-check'), $('ytdlp-update')];
    buttons.forEach((b) => { b.disabled = true; });
    $('ytdlp-status').textContent = update ? '更新中…' : '檢查中…';
    try {
        if (update) {
            const result = await api('/ytdlp/update', { method: 'POST' });
            $('ytdlp-status').textContent = `yt-dlp ${result.installed}（${result.updated ? '已更新' : '已是最新版'}）`;
            $('ytdlp-update').hidden = true;
        } else {
            const s = await api('/ytdlp');
            $('ytdlp-status').textContent = `yt-dlp ${s.installed}` + (s.update_available ? `，可更新至 ${s.latest}` : '（已是最新版）');
            $('ytdlp-update').hidden = !s.update_available;
        }
    } catch (e) {
        $('ytdlp-status').textContent = e.message;
    } finally {
        buttons.forEach((b) => { b.disabled = false; });
    }
}

// --- events ------------------------------------------------------------

$('login').addEventListener('submit', async (event) => {
    event.preventDefault();
    store.set('token', $('token').value.trim());
    $('login-error').textContent = '';
    try { await start(); } catch (e) { $('login-error').textContent = e.message; }
});
$('download').addEventListener('submit', submitJob);
$('url').addEventListener('change', urlChanged);
$('mode').addEventListener('change', loadInfo);
$('filename').addEventListener('input', debounce(updatePreview, 250));
$('normalize').addEventListener('change', updatePreview);
$('destination').addEventListener('change', restoreFolders);
$('root').addEventListener('change', () => loadFolders($('root').value, 'folder-list'));
$('create-folder').addEventListener('click', createFolder);
$('ytdlp-check').addEventListener('click', () => ytdlp(false));
$('ytdlp-update').addEventListener('click', () => ytdlp(true));
// The Enhancer button reuses this window, which only changes the hash.
window.addEventListener('hashchange', () => { if (!$('download').hidden) loadFromHash(); });

if (store.get('token')) {
    start().catch((e) => { showLogin(); $('login-error').textContent = e.message; });
} else {
    showLogin();
}
