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
const PREFS_KEY = 'rds.display';

const store = {
    lang: 'es',
    catalog: {},
    meta: null,
    intake: null,
    token: sessionStorage.getItem(TOKEN_KEY) || '',
    code: sessionStorage.getItem(CODE_KEY) || '',
    match: null, // the slots on screen, to redraw them in another language
    appointment: null, // the one on screen, for the calendar file and the language switch
};

const $ = (id) => document.getElementById(id);

/* ---------------------------------------------------------------- i18n --- */
function t(key, params) {
    const template = store.catalog[key];
    if (template === undefined) return key; // visible failure, never a guess
    if (!params) return template;
    // Digits allowed: {last4} used to be left untouched in the message.
    return template.replace(/\{([a-z0-9_]+)\}/g, (match, name) =>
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
    // Accessible names that are not visible text (e.g. the progress bar).
    document.querySelectorAll('[data-i18n-label]').forEach((node) => {
        node.setAttribute('aria-label', t(node.dataset.i18nLabel));
    });
    $('version').textContent = store.meta ? t('footer.version', { version: store.meta.version }) : '';
    if (store.meta) {
        // Re-translate the "choose an option" entry, keeping the current choice.
        renderSelectOptions('city', store.meta.cities);
        renderSelectOptions('specialty', store.meta.specialties);
    }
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
    // The language buttons are rebuilt below: without this, keyboard focus would
    // fall back to the top of the page after every switch (WCAG 2.4.3).
    const hadFocus = $('langs').contains(document.activeElement);
    await loadLang(lang);
    applyI18n();
    if (hadFocus) {
        const pressed = $('langs').querySelector('button[aria-pressed="true"]');
        if (pressed) pressed.focus();
    }
    clearBanner();
    // Slots, review and appointment are built with t() and fmtDate(); rebuild
    // the one on screen in the new language, without moving the focus.
    if (store.match && !$('view-slots').hidden) fillSlots(store.match);
    if (store.selected && !$('view-confirm').hidden) renderConfirmDetails(store.selected);
    if (store.appointment && !$('view-done').hidden) fillAppointment(store.appointment);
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
        // WCAG 1.3.1: the current step is announced, not only coloured.
        if (step === index) node.setAttribute('aria-current', 'step');
        else node.removeAttribute('aria-current');
    });
}

// Set to true at the end of boot(): restoring a session on page load must not
// steal the focus; every later change of view moves it (WCAG 2.4.3).
let focusOnShow = false;

function show(view) {
    ['view-form', 'view-slots', 'view-confirm', 'view-done'].forEach((id) => {
        const node = $(id);
        if (node) node.hidden = id !== view;
    });
    if (focusOnShow) {
        const heading = document.querySelector(`#${view} h2`);
        if (heading) heading.focus();
    }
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
    clearFieldErrors();
    $('status').textContent = '';
}

// WCAG 4.1.3: a success is announced (role="status") and not styled as an error.
function showStatus(text) {
    $('status').textContent = text;
}

// Errors that belong to one form field even when the server does not say so.
const FIELD_BY_CODE = {
    INVALID_POLICY_FORMAT: 'insurance',
    UNKNOWN_POLICY: 'insurance', // most likely a typo in the number
    POLICY_NOT_ACTIVE: 'insurance', // another policy may be the way out
    SPECIALTY_NOT_COVERED: 'specialty',
    NO_SLOTS_AVAILABLE: 'window_days', // the message suggests a wider window
    ALIAS_TAKEN: 'alias',
};
const FORM_FIELDS = ['alias', 'birth_year', 'city', 'specialty', 'insurance', 'window_days'];

function clearFieldErrors() {
    FORM_FIELDS.forEach((id) => {
        const field = $(id);
        if (!field) return;
        field.removeAttribute('aria-invalid');
        field.removeAttribute('aria-describedby');
    });
}

// The mark disappears as soon as the patient edits that field.
function clearFieldError(event) {
    const field = event.target;
    if (!field || !field.hasAttribute('aria-invalid')) return;
    field.removeAttribute('aria-invalid');
    field.removeAttribute('aria-describedby');
}

function showError(code, params) {
    const fieldId = (params && params.field) || FIELD_BY_CODE[code];
    // WCAG 3.3.3: say which field is wrong and how to fix it ("year of birth:
    // 4 digits…") instead of the generic "check the highlighted fields".
    const specific = code === 'VALIDATION_ERROR' && fieldId ? `error.field.${fieldId}` : null;
    showBanner(specific && store.catalog[specific] ? t(specific) : t(`error.${code}`, params));
    // WCAG 3.3.1: mark the field at fault, link it to the message and move the
    // focus there, so a keyboard or screen-reader user lands on what to fix.
    const field = fieldId && FORM_FIELDS.includes(fieldId) ? $(fieldId) : null;
    if (field && !$('view-form').hidden) {
        field.setAttribute('aria-invalid', 'true');
        field.setAttribute('aria-describedby', 'banner');
        field.focus();
    }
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
    store.selected = null;
    store.match = null;
    store.appointment = null;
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
    // No silent default: a patient who does not touch the list must not end up
    // booking in the first city of the alphabet.
    const placeholder = document.createElement('option');
    placeholder.value = '';
    placeholder.textContent = t('form.choose');
    select.appendChild(placeholder);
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
    const missing = ['alias', 'birth_year', 'city', 'specialty', 'insurance'].find((id) => !intake[id]);
    if (missing) {
        showError('VALIDATION_ERROR', { field: missing });
        return null;
    }
    return intake;
}

/* --------------------------------------------------------------- slots --- */
function renderSlots(match) {
    store.match = match;
    fillSlots(match);
    show('view-slots');
    setPhase(3);
}

function fillSlots(match) {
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
        button.addEventListener('click', () => selectSlot(candidate));
        item.appendChild(button);
        list.appendChild(item);
    });
}

/* ---------------------------------------------------------------- flow --- */
async function submitIntake(event) {
    event.preventDefault();
    clearBanner();
    const intake = readForm();
    if (!intake) return;

    busy(t('state.verifying'));
    setPhase(2);
    try {
        const match = await api('/api/match', { method: 'POST', body: JSON.stringify(intake) });
        store.intake = intake;
        renderSlots(match);
    } catch (failure) {
        setPhase(1);
        showError(failure.code, failure.params);
    } finally {
        idle();
    }
}

/* ------------------------------------------------------------- review --- */
// Choosing a slot books nothing: the patient reviews the summary first and
// only "Confirm appointment" calls the server (WCAG 3.3.4, error prevention).
function renderConfirmDetails(candidate) {
    const insurance = ((store.intake && store.intake.insurance) || '').replace(/\s+/g, '');
    renderRows($('confirm-details'), [
        ['result.when', fmtDate(candidate.start_at)],
        ['result.hospital', candidate.hospital_name],
        ['result.city', candidate.city],
        ['result.specialty', candidate.specialty],
        ['result.patient', store.intake && store.intake.alias],
        ['confirm.policy', insurance ? `····${insurance.slice(-4)}` : ''],
    ]);
}

function selectSlot(candidate) {
    clearBanner();
    store.selected = candidate;
    renderConfirmDetails(candidate);
    show('view-confirm');
    setPhase(4);
}

async function book(candidate) {
    clearBanner();
    busy(t('state.confirming'));
    $('confirm-booking').disabled = true; // a double click must not book twice
    try {
        const result = await api('/api/appointments', {
            method: 'POST',
            body: JSON.stringify(Object.assign({}, store.intake, { slot_ref: candidate.slot_ref })),
        });
        store.token = result.access_token;
        store.code = result.appointment.code;
        sessionStorage.setItem(TOKEN_KEY, store.token);
        sessionStorage.setItem(CODE_KEY, store.code);
        store.selected = null;
        renderAppointment(result.appointment);
    } catch (failure) {
        if (failure.code === 'ALIAS_TAKEN') {
            // The server only checks the alias when it creates the patient, i.e.
            // on "Confirm appointment". Take the patient back to the form, on the
            // field to change, instead of leaving the error on the review screen.
            store.selected = null;
            show('view-form');
            setPhase(1);
        }
        showError(failure.code, failure.params);
        if (failure.code === 'SLOT_TAKEN' || failure.code === 'HOLD_EXPIRED') {
            store.selected = null;
            await refreshCandidates();
        }
    } finally {
        $('confirm-booking').disabled = false;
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

function renderRows(list, rows) {
    list.textContent = '';
    rows.forEach(([key, value]) => {
        if (!value) return;
        const dt = document.createElement('dt');
        dt.textContent = t(key);
        const dd = document.createElement('dd');
        dd.textContent = value;
        list.append(dt, dd);
    });
}

/* ----------------------------------------------------------- calendar --- */
// The .ics is built in the browser from what the page already shows: nothing is
// asked from the server and nothing leaves the device. No alias and no policy
// number in it, because calendars are often synced and shared.
function icsEscape(value) {
    return String(value || '')
        .replace(/\\/g, '\\\\')
        .replace(/;/g, '\\;')
        .replace(/,/g, '\\,')
        .replace(/\r?\n/g, '\\n');
}

// "2026-12-15T09:30" (local time, as the API sends it) -> "20261215T093000".
// Floating time: the calendar shows it at that hour wherever the phone is.
function icsLocalTime(iso) {
    const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso || '');
    return match ? `${match[1]}${match[2]}${match[3]}T${match[4]}${match[5]}00` : null;
}

// RFC 5545: lines of at most 75 bytes, continued with CRLF + one space.
function icsFold(line) {
    const encoder = new TextEncoder();
    const parts = [];
    let current = '';
    let size = 0;
    for (const char of line) {
        const bytes = encoder.encode(char).length;
        if (size + bytes > (parts.length ? 74 : 75)) {
            parts.push(current);
            current = '';
            size = 0;
        }
        current += char;
        size += bytes;
    }
    parts.push(current);
    return parts.join('\r\n ');
}

function buildIcs(appointment) {
    const start = icsLocalTime(appointment.start_at);
    if (!start) return null;
    const stamp = new Date().toISOString().replace(/[-:]/g, '').replace(/\.\d+Z$/, 'Z');
    const place = [appointment.hospital_name, appointment.city].filter(Boolean).join(', ');
    const notes = `${t('result.code')}: ${appointment.code}\n${t('result.bring')}: ${t('result.bring.items')}`;
    return [
        'BEGIN:VCALENDAR',
        'VERSION:2.0',
        'PRODID:-//RDS//Cita previa//ES',
        'CALSCALE:GREGORIAN',
        'BEGIN:VEVENT',
        `UID:${appointment.code}@rds-cita-previa`,
        `DTSTAMP:${stamp}`,
        `DTSTART:${start}`,
        `SUMMARY:${icsEscape([appointment.specialty, appointment.hospital_name].filter(Boolean).join(' · '))}`,
        `LOCATION:${icsEscape(place)}`,
        `DESCRIPTION:${icsEscape(notes)}`,
        'END:VEVENT',
        'END:VCALENDAR',
    ].map(icsFold).join('\r\n') + '\r\n';
}

function downloadCalendar() {
    const appointment = store.appointment;
    const text = appointment && buildIcs(appointment);
    if (!text) return;
    const url = URL.createObjectURL(new Blob([text], { type: 'text/calendar;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `cita-${appointment.code}.ics`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    showStatus(t('status.calendar')); // a download makes no visible change: say so (WCAG 4.1.3)
}

function renderAppointment(appointment) {
    store.appointment = appointment;
    fillAppointment(appointment);
    show('view-done');
    setPhase(5);
}

function fillAppointment(appointment) {
    $('code').textContent = appointment.code;
    renderRows($('details'), [
        ['result.when', fmtDate(appointment.start_at)],
        ['result.hospital', appointment.hospital_name],
        ['result.city', appointment.city],
        ['result.specialty', appointment.specialty],
        ['result.patient', appointment.patient_alias],
    ]);

    const cancelled = appointment.status === 'CANCELLED';
    // The title must say what happened: "Appointment cancelled", not "confirmed".
    const heading = $('done-heading');
    heading.dataset.i18n = cancelled ? 'result.heading_cancelled' : 'result.heading';
    heading.textContent = t(heading.dataset.i18n);
    // Cancelling twice is a no-op on the server, but the button has no reason
    // to stay clickable once the appointment is already cancelled.
    $('cancel-appt').disabled = cancelled;
    $('add-calendar').disabled = cancelled; // a cancelled appointment is not an event
}

async function cancelAppointment() {
    if (!store.code) return;
    clearBanner();
    try {
        const result = await api(`/api/appointments/${encodeURIComponent(store.code)}/cancel`, {
            method: 'POST',
        });
        renderAppointment(result);
        showStatus(t('status.cancelled'));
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
        showStatus(t('status.deleted'));
    } catch (failure) {
        showError(failure.code, failure.params);
    }
}

/* ------------------------------------------------------------- display --- */
// Display preferences (Accessibility button): text size, theme, high contrast
// and reduced motion. Native, no third-party overlay. Each choice becomes a
// data-* attribute on <html> that style.css reacts to; it is remembered in
// this browser only (localStorage), like the language.
const PREF_DEFAULTS = { text: '', theme: '', contrast: false, motion: false };

function loadPrefs() {
    try {
        const saved = JSON.parse(localStorage.getItem(PREFS_KEY) || '{}');
        return Object.assign({}, PREF_DEFAULTS, saved);
    } catch (error) {
        return Object.assign({}, PREF_DEFAULTS);
    }
}

function savePrefs(prefs) {
    try {
        localStorage.setItem(PREFS_KEY, JSON.stringify(prefs));
    } catch (error) {
        // Storage disabled (private mode): the choice still applies to this visit.
    }
}

function applyPrefs(prefs) {
    const root = document.documentElement;
    const set = (name, value) => (value ? root.setAttribute(`data-${name}`, value) : root.removeAttribute(`data-${name}`));
    set('text', ['lg', 'xl'].includes(prefs.text) ? prefs.text : '');
    set('theme', ['light', 'dark'].includes(prefs.theme) ? prefs.theme : '');
    set('contrast', prefs.contrast ? 'high' : '');
    set('motion', prefs.motion ? 'reduce' : '');
}

function syncPrefsForm(prefs) {
    document.querySelectorAll('input[name="a11y-text"]').forEach((input) => {
        input.checked = input.value === (prefs.text || '');
    });
    document.querySelectorAll('input[name="a11y-theme"]').forEach((input) => {
        input.checked = input.value === (prefs.theme || '');
    });
    $('a11y-contrast').checked = Boolean(prefs.contrast);
    $('a11y-motion').checked = Boolean(prefs.motion);
}

function readPrefsForm() {
    const checked = (name) => {
        const input = document.querySelector(`input[name="${name}"]:checked`);
        return input ? input.value : '';
    };
    return {
        text: checked('a11y-text'),
        theme: checked('a11y-theme'),
        contrast: $('a11y-contrast').checked,
        motion: $('a11y-motion').checked,
    };
}

function openA11yPanel(open) {
    $('a11y-panel').hidden = !open;
    $('a11y-toggle').setAttribute('aria-expanded', String(open));
    // Opening moves to the panel title; closing returns to the button.
    (open ? $('a11y-title') : $('a11y-toggle')).focus();
}

function initPrefs() {
    syncPrefsForm(loadPrefs());
    $('a11y-toggle').addEventListener('click', () => openA11yPanel($('a11y-panel').hidden));
    $('a11y-close').addEventListener('click', () => openA11yPanel(false));
    $('a11y-panel').addEventListener('keydown', (event) => {
        if (event.key === 'Escape') openA11yPanel(false);
    });
    $('a11y-panel').addEventListener('change', () => {
        const prefs = readPrefsForm();
        applyPrefs(prefs);
        savePrefs(prefs);
    });
    $('a11y-reset').addEventListener('click', () => {
        syncPrefsForm(PREF_DEFAULTS);
        applyPrefs(PREF_DEFAULTS);
        savePrefs(PREF_DEFAULTS);
    });
}

// As early as possible, so the page does not flash in the default look.
applyPrefs(loadPrefs());

/* ---------------------------------------------------------------- boot --- */
async function boot() {
    initPrefs();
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
        $('birth_year').max = String(new Date().getFullYear()); // not a fixed 2026
        setPhase(1);

        $('form').addEventListener('submit', submitIntake);
        $('form').addEventListener('input', clearFieldError);
        $('form').addEventListener('change', clearFieldError);
        $('back-to-form').addEventListener('click', () => {
            show('view-form');
            setPhase(1);
        });
        $('confirm-booking').addEventListener('click', () => {
            if (store.selected) book(store.selected);
        });
        $('other-slot').addEventListener('click', () => {
            clearBanner();
            store.selected = null;
            show('view-slots');
            setPhase(3);
        });
        $('add-calendar').addEventListener('click', downloadCalendar);
        $('print-appt').addEventListener('click', () => window.print());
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
    focusOnShow = true;
}

document.addEventListener('DOMContentLoaded', boot);
