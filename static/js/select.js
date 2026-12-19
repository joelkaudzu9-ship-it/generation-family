/* Custom dropdowns: replaces native <select> menus with a styled list (a bottom sheet on phones).
   The real <select> stays in the page, so forms, validation and change handlers keep working. */
(function () {
    'use strict';
    var open = null;

    function textOf(opt) { return (opt.textContent || '').trim(); }

    function enhance(sel) {
        if (sel.dataset.dd || sel.multiple || sel.size > 1 || sel.hasAttribute('data-native')) return;
        sel.dataset.dd = '1';

        var wrap = document.createElement('span');
        wrap.className = 'dd';
        var cs = getComputedStyle(sel);
        var block = cs.display === 'block' || (sel.parentElement && sel.offsetWidth >= sel.parentElement.clientWidth - 4);
        if (block) wrap.classList.add('dd-block');
        if (sel.className) wrap.setAttribute('data-dd-class', sel.className);
        sel.parentNode.insertBefore(wrap, sel);
        wrap.appendChild(sel);
        sel.classList.add('dd-native');
        sel.tabIndex = -1;
        sel.setAttribute('aria-hidden', 'true');

        var btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'dd-btn';
        btn.setAttribute('aria-haspopup', 'listbox');
        btn.setAttribute('aria-expanded', 'false');
        var aria = sel.getAttribute('aria-label');
        if (aria) btn.setAttribute('aria-label', aria);
        else if (sel.id) {
            var lab = document.querySelector('label[for="' + sel.id + '"]');
            if (lab) btn.setAttribute('aria-label', lab.textContent.trim());
        }
        btn.innerHTML = '<span class="dd-label"></span><svg class="dd-chev" viewBox="0 0 12 8" width="12" height="8" aria-hidden="true"><path d="M1 1.5l5 5 5-5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';
        wrap.appendChild(btn);
        var label = btn.querySelector('.dd-label');

        function sync() {
            var o = sel.options[sel.selectedIndex];
            var t = o ? textOf(o) : '';
            var placeholder = !o || o.value === '';
            label.textContent = t || 'Choose';
            btn.classList.toggle('is-placeholder', placeholder);
            btn.disabled = sel.disabled;
        }
        sync();
        sel.addEventListener('change', sync);
        if (sel.form) sel.form.addEventListener('reset', function () { setTimeout(sync, 0); });

        btn.addEventListener('click', function () { open && open.sel === sel ? close() : openList(sel, btn, sync); });
        btn.addEventListener('keydown', function (e) {
            if (!open && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) { e.preventDefault(); openList(sel, btn, sync); }
        });
        sel.addEventListener('invalid', function () { btn.classList.add('is-invalid'); });
        sel.addEventListener('change', function () { btn.classList.remove('is-invalid'); });
    }

    function close() {
        if (!open) return;
        open.list.remove();
        if (open.scrim) open.scrim.remove();
        open.btn.setAttribute('aria-expanded', 'false');
        document.documentElement.classList.remove('dd-lock');
        document.removeEventListener('keydown', open.key, true);
        document.removeEventListener('mousedown', open.out, true);
        window.removeEventListener('resize', close);
        window.removeEventListener('scroll', open.scroll, true);
        var b = open.btn; open = null; b.focus({ preventScroll: true });
    }

    function openList(sel, btn, sync) {
        if (open) close();
        var phone = window.matchMedia('(max-width: 640px)').matches;
        var list = document.createElement('div');
        list.className = 'dd-list' + (phone ? ' dd-sheet' : '');
        list.setAttribute('role', 'listbox');
        var items = [];
        var title = null;
        if (phone) {
            var l = sel.id && document.querySelector('label[for="' + sel.id + '"]');
            var t = (btn.getAttribute('aria-label') || (l && l.textContent) || '').trim();
            if (t) { title = document.createElement('div'); title.className = 'dd-title'; title.textContent = t; list.appendChild(title); }
        }
        var scroller = document.createElement('div'); scroller.className = 'dd-scroll'; list.appendChild(scroller);
        Array.prototype.forEach.call(sel.options, function (o, i) {
            if (o.hidden) return;
            var it = document.createElement('div');
            it.className = 'dd-opt' + (o.value === '' ? ' is-placeholder' : '');
            it.setAttribute('role', 'option');
            it.dataset.i = i;
            it.setAttribute('aria-selected', o.selected ? 'true' : 'false');
            if (o.disabled) it.setAttribute('aria-disabled', 'true');
            it.innerHTML = '<span></span><svg viewBox="0 0 14 11" width="14" height="11" aria-hidden="true"><path d="M1 5.5l4 4 8-8.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
            it.firstChild.textContent = textOf(o);
            if (!o.disabled) it.addEventListener('click', function () { choose(i); });
            scroller.appendChild(it); items.push(it);
        });
        var scrim = null;
        if (phone) { scrim = document.createElement('div'); scrim.className = 'dd-scrim'; scrim.addEventListener('click', close); document.body.appendChild(scrim); document.documentElement.classList.add('dd-lock'); }
        document.body.appendChild(list);

        if (!phone) {
            var r = btn.getBoundingClientRect();
            list.style.minWidth = r.width + 'px';
            var h = Math.min(list.offsetHeight, 280);
            var below = window.innerHeight - r.bottom, up = below < h + 12 && r.top > below;
            list.style.left = Math.max(8, Math.min(r.left, window.innerWidth - list.offsetWidth - 8)) + 'px';
            list.style.top = (up ? Math.max(8, r.top - h - 6) : r.bottom + 6) + 'px';
        }
        btn.setAttribute('aria-expanded', 'true');

        var active = Math.max(0, items.findIndex(function (x) { return x.getAttribute('aria-selected') === 'true'; }));
        function mark(n) {
            active = Math.max(0, Math.min(items.length - 1, n));
            items.forEach(function (x, k) { x.classList.toggle('is-active', k === active); });
            items[active] && items[active].scrollIntoView({ block: 'nearest' });
        }
        function choose(i) {
            if (sel.selectedIndex !== i) { sel.selectedIndex = i; sel.dispatchEvent(new Event('input', { bubbles: true })); sel.dispatchEvent(new Event('change', { bubbles: true })); }
            sync(); close();
        }
        mark(active);
        var typed = '', timer;
        var key = function (e) {
            if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
            else if (e.key === 'ArrowDown') { e.preventDefault(); mark(active + 1); }
            else if (e.key === 'ArrowUp') { e.preventDefault(); mark(active - 1); }
            else if (e.key === 'Home') { e.preventDefault(); mark(0); }
            else if (e.key === 'End') { e.preventDefault(); mark(items.length - 1); }
            else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); items[active] && choose(+items[active].dataset.i); }
            else if (e.key === 'Tab') { close(); }
            else if (e.key.length === 1) {
                typed += e.key.toLowerCase(); clearTimeout(timer); timer = setTimeout(function () { typed = ''; }, 600);
                var n = items.findIndex(function (x) { return x.textContent.trim().toLowerCase().indexOf(typed) === 0; });
                if (n >= 0) mark(n);
            }
        };
        var out = function (e) { if (!list.contains(e.target) && !btn.contains(e.target)) close(); };
        var scroll = function (e) { if (!list.contains(e.target)) close(); };
        document.addEventListener('keydown', key, true);
        document.addEventListener('mousedown', out, true);
        window.addEventListener('resize', close);
        if (!phone) window.addEventListener('scroll', scroll, true);
        open = { sel: sel, btn: btn, list: list, scrim: scrim, key: key, out: out, scroll: scroll };
    }

    function init(root) { Array.prototype.forEach.call((root || document).querySelectorAll('select'), enhance); }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { init(); });
    else init();
    new MutationObserver(function (m) {
        m.forEach(function (r) { r.addedNodes.forEach(function (n) { if (n.nodeType === 1) { if (n.tagName === 'SELECT') enhance(n); else init(n); } }); });
    }).observe(document.documentElement, { childList: true, subtree: true });
})();
