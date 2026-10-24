// Mockup harness: URL params (?theme=light|dark, ?css=current), MathJax loader. Not for transplant.
(function () {
  var q = new URLSearchParams(location.search + '&' + location.hash.slice(1).replace(/&amp;/g, '&'));
  var root = document.documentElement;
  var t = q.get('theme');
  if (t === 'light' || t === 'dark') root.setAttribute('data-theme', t);
  if (q.get('css') === 'current') {
    // Keep original links (so helmet dedup still matches); disable them and append the old sheets once.
    var off = function () {
      document.querySelectorAll('link[rel="stylesheet"]').forEach(function (l) {
        var f = (l.getAttribute('href') || '').split('/').pop();
        if (f === 'tokens.css' || f === 'reader.css' || f === 'panel.css') l.disabled = true;
      });
    };
    off();
    new MutationObserver(off).observe(document.head, { childList: true });
    ['ref/global.css', 'ref/dag.css'].forEach(function (h) {
      if (document.querySelector('link[data-tg-old="' + h + '"]')) return;
      var l = document.createElement('link'); l.rel = 'stylesheet'; l.href = h; l.setAttribute('data-tg-old', h);
      var mk = document.querySelector('link[href$="mockup.css"]');
      document.head.insertBefore(l, mk || null);
    });
  }
  var ready;
  var p = new Promise(function (r) { ready = r; });
  window.MathJax = {
    tex: { inlineMath: [['\\(', '\\)']], displayMath: [['\\[', '\\]']] },
    options: { ignoreHtmlClass: 'tex-unknown' },
    startup: { typeset: false, ready: function () { MathJax.startup.defaultReady(); ready(); } }
  };
  var s = document.createElement('script');
  s.src = 'https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-chtml.js';
  s.async = true;
  document.head.appendChild(s);
  var chain = Promise.resolve();
  window.tg = {
    q: q,
    typeset: function (el) {
      chain = chain.then(function () { return p; }).then(function () {
        return MathJax.typesetPromise(el ? [el] : undefined);
      }).catch(function (e) { console.warn('typeset', e); });
      return chain;
    }
  };
})();
