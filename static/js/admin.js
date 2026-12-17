// Shared page layout for admin screens: title bar, "Add" button that reveals the form, and list search.
(function () {
    var main = document.querySelector('.admin-main');
    if (!main) return;
    function make(tag, cls, html) {
        var el = document.createElement(tag);
        if (cls) el.className = cls;
        if (html) el.innerHTML = html;
        return el;
    }

    var h1 = main.querySelector(':scope > h1');
    var form = main.querySelector(':scope > form.admin-form');
    var divider = main.querySelector(':scope > hr.admin-divider');
    var h2 = divider && divider.nextElementSibling;
    if (h2 && h2.tagName !== 'H2') h2 = null;
    var current = document.querySelector('.sidebar .side-link.current');
    var adding = h1 && /^(add|new)\b/i.test(h1.textContent.trim());

    // Lists with an "add" form above them: show the list first
    if (form && divider && h2 && adding && current) {
        var label = h1.textContent.trim().replace(/^add new\b/i, 'Add').replace(/^new\b/i, 'Add');
        var count = (h2.textContent.match(/\((\d+)\)/) || [])[1];
        if (count === undefined) count = items().length;
        var bar = make('div', 'page-bar');
        var title = make('div');
        var name = make('h1');
        name.textContent = current.textContent.trim();
        var total = make('p', 'muted');
        total.textContent = count + (Number(count) === 1 ? ' item' : ' items');
        title.appendChild(name);
        title.appendChild(total);
        var button = make('button', 'btn-add');
        button.type = 'button';
        button.setAttribute('aria-expanded', 'false');
        bar.appendChild(title);
        bar.appendChild(button);
        main.insertBefore(bar, h1);
        var draw = function (open) {
            form.hidden = !open;
            button.setAttribute('aria-expanded', String(open));
            button.classList.toggle('open', open);
            button.innerHTML = open ? '<i class="fas fa-times"></i> Close' : '<i class="fas fa-plus"></i> ';
            if (!open) button.appendChild(document.createTextNode(label));
        };
        button.addEventListener('click', function () {
            draw(form.hidden);
            if (!form.hidden) {
                var first = form.querySelector('input:not([type=hidden]), select, textarea');
                if (first) first.focus({ preventScroll: true });
            }
        });
        h1.remove();
        h2.remove();
        divider.remove();
        draw(false);
    }

    function items() {
        return Array.prototype.slice.call(main.querySelectorAll(
            '.admin-table tbody tr, .admin-grid > *, .messages-list > .message-card'));
    }

    // Search box above longer lists
    var rows = items();
    var list = main.querySelector('.admin-table-wrapper, .admin-grid, .messages-list');
    if (list && rows.length > 2 && list.parentElement === main) {
        var box = make('label', 'list-search', '<i class="fas fa-search"></i>');
        var input = make('input');
        input.type = 'search';
        input.placeholder = 'Search this list';
        input.setAttribute('aria-label', 'Search this list');
        box.appendChild(input);
        var none = make('p', 'empty-state');
        none.textContent = 'Nothing matches that search.';
        none.hidden = true;
        main.insertBefore(box, list);
        main.insertBefore(none, list.nextSibling);
        var chips = main.querySelector('.filter-chips');
        var unreadOnly = false;
        var apply = function () {
            var q = input.value.trim().toLowerCase();
            var shown = 0;
            rows.forEach(function (row) {
                var hit = row.textContent.toLowerCase().indexOf(q) > -1 && (!unreadOnly || row.classList.contains('unread'));
                row.hidden = !hit;
                if (hit) shown++;
            });
            none.hidden = shown > 0;
        };
        input.addEventListener('input', apply);
        if (chips) chips.addEventListener('click', function (e) {
            var chip = e.target.closest('button');
            if (!chip) return;
            unreadOnly = chip.dataset.filter === 'unread';
            chips.querySelectorAll('button').forEach(function (b) { b.classList.toggle('on', b === chip); });
            apply();
        });
    }
})();
