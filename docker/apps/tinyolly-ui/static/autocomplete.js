/**
 * The PromQL box's dropdown: metric names while typing, sample queries when the box is empty.
 */
import { availableExamples } from './examples.js';

const MAX_SUGGESTIONS = 12;
const REFRESH_MS = 30000;

/** The metric name being typed at the cursor, or null where a metric name cannot go. */
export function wordAt(text, cursor) {
    const before = text.slice(0, cursor);
    const typed = before.match(/[A-Za-z_:][A-Za-z0-9_:.]*$/);
    if (!typed || /[0-9$]/.test(before[typed.index - 1] || '')) return null;
    // Blank out strings, then see whether the cursor sits in a string, comment, matcher, range or label list.
    const code = before.slice(0, typed.index).replace(/"(\\.|[^"\\])*"|'(\\.|[^'\\])*'|`[^`]*`/g, '""');
    if (/["'`](?!")[^"'`]*$/.test(code.replace(/""/g, '')) || /#[^\n]*$/.test(code)) return null;
    if (code.lastIndexOf('{') > code.lastIndexOf('}') || code.lastIndexOf('[') > code.lastIndexOf(']')) return null;
    if (/\b(by|without|on|ignoring|group_left|group_right)\s*\([^()]*$/.test(code)) return null;
    const rest = text.slice(cursor).match(/^[A-Za-z0-9_:.]*/)[0];
    return { start: typed.index, end: cursor + rest.length, word: typed[0] };
}

export function matchNames(names, word, limit = MAX_SUGGESTIONS) {
    const wanted = word.toLowerCase().replaceAll('.', '_');  // stored names have dots, PromQL has underscores
    const starts = [];
    const contains = [];
    for (const name of names) {
        const at = name.toLowerCase().indexOf(wanted);
        if (at === 0) starts.push(name);
        else if (at > 0) contains.push(name);
    }
    const found = [...starts, ...contains];
    return found.length === 1 && found[0] === word ? [] : found.slice(0, limit);
}

function option(...parts) {
    const item = document.createElement('li');
    item.setAttribute('role', 'option');
    for (const [className, text] of parts) {
        const span = document.createElement('span');
        span.className = className;
        span.textContent = text;
        item.append(span);
    }
    return item;
}

/** `run` is called when a sample query is chosen with Enter or a click. Returns a function that opens the samples. */
export function attachAutocomplete(input, list, run) {
    let names = [];
    let loadedAt = 0;
    let target = null;
    let selected = 0;
    let choices = [];
    let samples = false;  // the list shows sample queries rather than metric names

    async function load() {
        if (Date.now() - loadedAt < REFRESH_MS) return;
        loadedAt = Date.now();
        try {
            const body = await (await fetch('/api/v1/label/__name__/values')).json();
            names = body.data || [];
            if (document.activeElement !== input || list.hidden && samples) return;
            if (samples && !list.hidden) showExamples();
            else update();
        } catch (error) {
            loadedAt = 0;
            console.warn('Could not load metric names:', error);
        }
    }

    function close() {
        list.hidden = true;
        input.setAttribute('aria-expanded', 'false');
        input.removeAttribute('aria-activedescendant');
    }

    function highlight(index) {
        selected = (index + choices.length) % choices.length;
        [...list.children].forEach((item, i) => item.setAttribute('aria-selected', String(i === selected)));
        input.setAttribute('aria-activedescendant', list.children[selected].id);
        list.children[selected].scrollIntoView({ block: 'nearest' });
    }

    /** Put the choice in the box; a sample query replaces everything and can be run straight away. */
    function accept(index, andRun) {
        if (samples) input.value = choices[index];
        else input.setRangeText(choices[index], target.start, target.end, 'end');
        close();
        input.focus();
        if (samples && andRun) run();
    }

    function open(items, values, label) {
        choices = values;
        selected = -1;
        list.setAttribute('aria-label', label);
        list.replaceChildren(...items.map((item, i) => {
            item.id = `${list.id}-${i}`;
            item.setAttribute('aria-selected', 'false');
            item.addEventListener('mousedown', event => {
                event.preventDefault();  // keep the focus in the box
                accept(i, true);
            });
            return item;
        }));
        list.hidden = false;
        list.scrollTop = 0;
        input.setAttribute('aria-expanded', 'true');
        input.removeAttribute('aria-activedescendant');
    }

    /** Nothing is preselected, so Tab still leaves an empty box until an arrow key picks a sample. */
    function showExamples() {
        const found = availableExamples(names);
        samples = true;
        if (!found.length) {
            close();
            return;
        }
        open(found.map(e => option(['suggest-title', e.title], ['suggest-query', e.query])),
            found.map(e => e.query), 'Sample queries');
    }

    function update() {
        if (!input.value.trim()) {
            showExamples();
            return;
        }
        samples = false;
        target = input.selectionStart === input.selectionEnd ? wordAt(input.value, input.selectionStart) : null;
        const found = target ? matchNames(names, target.word) : [];
        if (!found.length) {
            close();
            return;
        }
        open(found.map(name => option(['suggest-name', name])), found, 'Metric names');
        highlight(0);
    }

    function openIfEmpty() {
        if (!input.value.trim()) showExamples();
    }

    input.addEventListener('focus', () => {
        openIfEmpty();
        load();
    });
    input.addEventListener('input', () => {
        load();
        update();
    });
    input.addEventListener('click', () => (input.value.trim() ? close() : showExamples()));
    input.addEventListener('blur', close);
    input.addEventListener('keydown', event => {
        if (event.isComposing) return;
        if (list.hidden) {
            if (event.key !== 'ArrowDown' || input.value.trim()) return;
            showExamples();
            if (!list.hidden) highlight(0);
        } else if (event.key === 'ArrowDown') highlight(selected + 1);
        else if (event.key === 'ArrowUp') highlight(selected < 0 ? choices.length - 1 : selected - 1);
        else if (event.key === 'Escape') close();
        else if (selected >= 0 && event.key === 'Tab' && !event.shiftKey) accept(selected, false);
        else if (selected >= 0 && event.key === 'Enter' && !event.shiftKey) accept(selected, true);
        else {
            if (['ArrowLeft', 'ArrowRight', 'Home', 'End', 'Enter', 'Tab'].includes(event.key)) close();
            return;
        }
        event.preventDefault();
        event.stopImmediatePropagation();  // an open list takes Enter before the query box runs
    });

    return () => {
        input.focus();
        showExamples();
        load();
    };
}
