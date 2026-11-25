'use strict';

/* RDS patient UI - vanilla JS, no dependencies, no inline handlers (the page
 * is served with a Content-Security-Policy that would block them anyway).
 *
 * Language rule: the browser NEVER composes user-facing text from server data.
 * The server sends `{code, params}` for errors and locale-neutral facts for
 * appointments; this file renders both through the active catalog, so switching
 * language never needs a reload or a server round trip.
 */

const LOCALES = { es: 'es-ES', en: 'en-GB', zh: 'zh-CN' };
const TOKEN_KEY = 'rds.token';
const CODE_KEY = 'rds.code';
const LANG_KEY = 'rds.lang';

const store = {
    lang: 'es',
    catalog: {},
    meta: null,
    intake: null,
    token: sessionStorage.getItem(TOKEN_KEY) || '',
    code: sessionStorage.getItem(CODE_KEY) || '',
};

const $ = (id) => document.getElementById(id);

/* ---------------------------------------------------------------- i18n --- */
function t(key, params) {
    const template = store.catalog[key];
    if (template === undefined) return key; // visible failure, never a guess
    if (!params) return template;
    return template.replace(/\{([a-z_]+)\}/g, (match, name) =>
        params[name] === undefined || params[name] === null ? match : String(params[name])
    );
}

function fmtDate(iso) {
    if (!iso) return '—';
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return iso;
    return new Intl.DateTimeFormat(LOCALES[store.lang] || 'es-ES', {
        dateStyle: 'full',
        timeStyle: 'short',
    }).format(date);
}

function applyI18n() {
    document.documentElement.lang = store.lang;
    document.title = t('app.title');
    document.querySelectorAll('[data-i18n]').forEach((node) => {
        node.textContent = t(node.dataset.i18n);
    });
    $('version').textContent = store.meta ? t('footer.version', { version: store.meta.version }) : '';
    renderWindowOptions();
    renderLangs();
}

async function loadLang(lang) {
    const response = await fetch(`/i18n/${lang}.json`, { headers: { Accept: 'application/json' } });
    if (!response.ok) throw new Error(`catalog ${lang} unavailable`);
    store.catalog = await response.json();
    store.lang = lang;
    localStorage.setItem(LANG_KEY, lang);
}

async function switchLang(lang) {
    if (lang === store.lang) return;
    await loadLang(lang);
    applyI18n();
    clearBanner();
}

function renderLangs() {
    if (!store.meta) return;
    const box = $('langs');
    box.querySelectorAll('button').forEach((node) => node.remove());
    store.meta.locales.forEach((locale) => {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = locale.label;
        button.lang = locale.code;
        button.setAttribute('aria-pressed', String(locale.code === store.lang));
        button.addEventListener('click', () => switchLang(locale.code));
        box.appendChild(button);
    });
}

/* --------------------------------------------------------------- state --- */
function setPhase(index) {
    document.querySelectorAll('#steps li').forEach((node) => {
        const step = Number(node.dataset.step);
        node.classList.toggle('done', step < index);
        node.classList.toggle('active', step === index);
    });
}

function show(view) {
    ['view-form', 'view-slots', 'view-done'].forEach((id) => {
        const node = $(id);
        if (node) node.hidden = id !== view;
    });
}

function showBanner(text) {
    const banner = $('banner');
    banner.textContent = text;
    banner.hidden = false;
}

function clearBanner() {
    const banner = $('banner');
    banner.hidden = true;
    banner.textContent = '';
}

function showError(code, params) {
    showBanner(t(`error.${code}`, params));
}

function busy(text) {
    $('busy-text').textContent = text;
    $('busy').hidden = false;
}

function idle() {
    $('busy').hidden = true;
}

function resetSession() {
    store.intake = null;
    store.token = '';
    store.code = '';
    sessionStorage.removeItem(TOKEN_KEY);
    sessionStorage.removeItem(CODE_KEY);
    $('form').reset();
    renderSelectOptions('city', store.meta.cities);
    renderSelectOptions('specialty', store.meta.specialties);
    clearBanner();
    idle();
    show('view-form');
    setPhase(1);
}

/* ----------------------------------------------------------------- api --- */
async function api(path, options = {}) {
    const headers = Object.assign({ 'Content-Type': 'application/json' }, options.headers || {});
    if (store.token) headers.Authorization = `Bearer ${store.token}`;
    const response = await fetch(path, Object.assign({}, options, { headers }));
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
        const error = payload.error || { code: 'INTERNAL_ERROR', params: {} };
        const failure = new Error(error.code);
        failure.code = error.code;
        failure.params = error.params || {};
        throw failure;
    }
    return payload;
}

/* ---------------------------------------------------------------- form --- */
function renderSelectOptions(id, values) {
    const select = $(id);
    const previous = select.value;
    select.textContent = '';
    values.forEach((value) => {
        const option = document.createElement('option');
        option.value = value;
        option.textContent = value;
        select.appendChild(option);
    });
    if (previous && values.includes(previous)) select.value = previous;
}

function renderWindowOptions() {
    const select = $('window_days');
    if (!store.meta || !select) return;
    const previous = select.value;
    select.textContent = '';
    store.meta.windows.forEach((days) => {
        const option = document.createElement('option');
        option.value = String(days);
        option.textContent = t(`form.window.${days}`);
        select.appendChild(option);
    });
    if (previous) select.value = previous;
}

function readForm() {
    const intake = {
        alias: $('alias').value.trim(),
        birth_year: $('birth_year').value.trim(),
        city: $('city').value,
        specialty: $('specialty').value,
        insurance: $('insurance').value.trim(),
        window_days: $('window_days').value,
    };
    if (!intake.alias || !intake.birth_year || !intake.insurance) {
        showError('VALIDATION_ERROR');
        return null;
    }
    return intake;
}

/* --------------------------------------------------------------- slots --- */
function renderSlots(match) {
    const chips = $('eligibility');
    chips.textContent = '';
    const eligibility = match.eligibility || {};
    if (eligibility.provider) {
        const chip = document.createElement('span');
        chip.className = 'chip';
        chip.textContent = eligibility.provider;
        chips.appendChild(chip);
    }
    (eligibility.coverage || []).forEach((item) => {
        const chip = document.createElement('span');
        chip.className = 'chip';
        chip.textContent = item === '*' ? t('form.specialty') + ': *' : item;
        chips.appendChild(chip);
    });

    const refused = $('refused');
    if (match.refused_hospitals && match.refused_hospitals.length) {
        refused.textContent = t('empty.refused', {
            hospitals: match.refused_hospitals.join(', '),
        });
        refused.hidden = false;
    } else {
        refused.hidden = true;
    }

    const list = $('slots');
    list.textContent = '';
    (match.candidates || []).forEach((candidate) => {
        const item = document.createElement('li');
        const button = document.createElement('button');
        button.type = 'button';
        const when = document.createElement('span');
        when.className = 'when';
        when.textContent = fmtDate(candidate.start_at);
        const where = document.createElement('span');
        where.className = 'where';
        where.textContent = `${candidate.hospital_name} · ${candidate.city} · ${candidate.specialty}`;
        button.append(when, where);
        button.addEventListener('click', () => book(candidate));
        item.appendChild(button);
        list.appendChild(item);
    });

    show('view-slots');
    setPhase(3);
}

/* ---------------------------------------------------------------- flow --- */
async function submitIntake(event) {
    event.preventDefault();
    clearBanner();
    const intake = readForm();
    if (!intake) return;

    busy(t('state.verifying'));
    try {
        const match = await api('/api/match', { method: 'POST', body: JSON.stringify(intake) });
        store.intake = intake;
        renderSlots(match);
    } catch (failure) {
        showError(failure.code, failure.params);
    } finally {
        idle();
    }
}

async function book(candidate) {
    clearBanner();
    busy(t('state.confirming'));
    try {
        const result = await api('/api/appointments', {
            method: 'POST',
            body: JSON.stringify(Object.assign({}, store.intake, { slot_ref: candidate.slot_ref })),
        });
        store.token = result.access_token;
        store.code = result.appointment.code;
        sessionStorage.setItem(TOKEN_KEY, store.token);
        sessionStorage.setItem(CODE_KEY, store.code);
        renderAppointment(result.appointment);
    } catch (failure) {
        showError(failure.code, failure.params);
        if (failure.code === 'SLOT_TAKEN' || failure.code === 'HOLD_EXPIRED') {
            await refreshCandidates();
        }
    } finally {
        idle();
    }
}

async function refreshCandidates() {
    if (!store.intake) return;
    try {
        const match = await api('/api/match', { method: 'POST', body: JSON.stringify(store.intake) });
        renderSlots(match);
    } catch (failure) {
        showError(failure.code, failure.params);
    }
}

function renderAppointment(appointment) {
    $('code').textContent = appointment.code;
    const details = $('details');
    details.textContent = '';
    const rows = [
        ['result.when', fmtDate(appointment.start_at)],
        ['result.hospital', appointment.hospital_name],
        ['result.city', appointment.city],
        ['result.specialty', appointment.specialty],
        ['result.patient', appointment.patient_alias],
    ];
    rows.forEach(([key, value]) => {
        if (!value) return;
        const dt = document.createElement('dt');
        dt.textContent = t(key);
        const dd = document.createElement('dd');
        dd.textContent = value;
        details.append(dt, dd);
    });

    const cancelled = appointment.status === 'CANCELLED';
    // Cancelling twice is a no-op on the server, but the button has no reason
    // to stay clickable once the appointment is already cancelled.
    $('cancel-appt').disabled = cancelled;
    show('view-done');
    setPhase(5);
}

async function cancelAppointment() {
    if (!store.code) return;
    clearBanner();
    try {
        const result = await api(`/api/appointments/${encodeURIComponent(store.code)}/cancel`, {
            method: 'POST',
        });
        renderAppointment(result);
    } catch (failure) {
        showError(failure.code, failure.params);
    }
}

async function deleteData() {
    if (!store.token) return;
    if (!window.confirm(t('button.delete_data') + '?')) return;
    clearBanner();
    try {
        await api('/api/me', { method: 'DELETE' });
        resetSession();
        showBanner(t('button.delete_data') + ' ✓');
    } catch (failure) {
        showError(failure.code, failure.params);
    }
}

/* ---------------------------------------------------------------- boot --- */
async function boot() {
    try {
        store.meta = await api('/api/catalog');
        const saved = localStorage.getItem(LANG_KEY);
        const initial = saved && store.meta.locales.some((item) => item.code === saved)
            ? saved
            : store.meta.default_locale || 'es';
        await loadLang(initial);
        applyI18n();
        renderSelectOptions('city', store.meta.cities);
        renderSelectOptions('specialty', store.meta.specialties);
        setPhase(1);

        $('form').addEventListener('submit', submitIntake);
        $('back-to-form').addEventListener('click', () => {
            show('view-form');
            setPhase(1);
        });
        $('cancel-appt').addEventListener('click', cancelAppointment);
        $('delete-data').addEventListener('click', deleteData);
        $('restart').addEventListener('click', resetSession);

        if (store.token && store.code) {
            try {
                const appointment = await api(`/api/appointments/${encodeURIComponent(store.code)}`);
                renderAppointment(appointment);
            } catch (failure) {
                sessionStorage.removeItem(TOKEN_KEY);
                sessionStorage.removeItem(CODE_KEY);
                store.token = '';
                store.code = '';
            }
        }
    } catch (failure) {
        showBanner(t('error.INTERNAL_ERROR'));
        if (window.console) console.error(failure);
    }
}

document.addEventListener('DOMContentLoaded', boot);
