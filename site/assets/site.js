(function () {
  var root = document.body.getAttribute('data-root') || '';

  var menu = document.getElementById('menu-button');
  if (menu) menu.addEventListener('click', function () { document.body.classList.toggle('menu-open'); });

  // Copy buttons on code blocks (and on the landing page's install box).
  function copy(text, button) {
    var done = function () { var old = button.textContent; button.textContent = 'Copied'; setTimeout(function () { button.textContent = old; }, 1200); };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, done);
  }
  document.querySelectorAll('.markdown pre').forEach(function (pre) {
    var b = document.createElement('button');
    b.className = 'copy-code'; b.textContent = 'Copy';
    b.addEventListener('click', function () { copy(pre.innerText.replace(/\n$/, ''), b); });
    pre.appendChild(b);
  });
  document.querySelectorAll('[data-copy-target]').forEach(function (b) {
    b.addEventListener('click', function () { copy(document.getElementById(b.getAttribute('data-copy-target')).innerText.trim(), b); });
  });

  // Highlight the section being read in "On this page".
  var links = Array.prototype.slice.call(document.querySelectorAll('.toc a'));
  if (links.length && 'IntersectionObserver' in window) {
    var byId = {};
    links.forEach(function (a) { byId[a.getAttribute('href').slice(1)] = a; });
    var obs = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (e.isIntersecting) { links.forEach(function (a) { a.classList.remove('on'); }); var a = byId[e.target.id]; if (a) a.classList.add('on'); }
      });
    }, { rootMargin: '-70px 0px -70% 0px' });
    Object.keys(byId).forEach(function (id) { var el = document.getElementById(id); if (el) obs.observe(el); });
  }

  // Search over search.json (one entry per section), loaded on first use.
  var input = document.getElementById('search'), box = document.getElementById('search-results');
  if (!input) return;
  var index = null, sel = -1;
  function load(cb) {
    if (index) return cb();
    fetch(root + 'search.json').then(function (r) { return r.json(); }).then(function (j) { index = j; cb(); }).catch(function () { box.hidden = false; box.innerHTML = '<div class="none">Search needs the page served over http(s), not opened as a file.</div>'; });
  }
  function esc(s) { return s.replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function run() {
    var q = input.value.trim().toLowerCase();
    if (!q) { box.hidden = true; return; }
    var words = q.split(/\s+/);
    var scored = [];
    index.forEach(function (e) {
      var head = e.heading.toLowerCase(), title = e.title.toLowerCase(), score = 0;
      for (var i = 0; i < words.length; i++) {
        var w = words[i], s = 0;
        if (head.indexOf(w) >= 0) s += 8;
        if (title.indexOf(w) >= 0) s += 3;
        if (e.body.indexOf(w) >= 0) s += 1;
        if (!s) { score = 0; break; }
        score += s;
      }
      if (score) scored.push([score, e]);
    });
    scored.sort(function (a, b) { return b[0] - a[0]; });
    scored = scored.slice(0, 12);
    sel = -1;
    box.hidden = false;
    box.innerHTML = scored.length ? scored.map(function (p) {
      var e = p[1];
      return '<a href="' + root + 'docs/' + e.page + '.html' + e.anchor + '"><div class="r-title">' + esc(e.title) + '</div><div class="r-head">' + esc(e.heading) + '</div><div class="r-text">' + esc(e.text.slice(0, 110)) + '</div></a>';
    }).join('') : '<div class="none">Nothing found for "' + esc(q) + '"</div>';
  }
  input.addEventListener('input', function () { load(run); });
  input.addEventListener('focus', function () { if (input.value) load(run); });
  input.addEventListener('keydown', function (e) {
    var items = box.querySelectorAll('a');
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (!items.length) return;
      sel = (sel + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
      items.forEach(function (a, i) { a.classList.toggle('sel', i === sel); });
    } else if (e.key === 'Enter' && items.length) { items[Math.max(sel, 0)].click(); }
    else if (e.key === 'Escape') { box.hidden = true; input.blur(); }
  });
  document.addEventListener('click', function (e) { if (!box.contains(e.target) && e.target !== input) box.hidden = true; });
  document.addEventListener('keydown', function (e) {
    if ((e.key === '/' || (e.key === 'k' && (e.ctrlKey || e.metaKey))) && document.activeElement !== input) { e.preventDefault(); input.focus(); }
  });
})();
