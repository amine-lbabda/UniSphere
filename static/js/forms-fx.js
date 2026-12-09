/* UniSphere — formulaires dynamiques.
 *
 * Améliore automatiquement les formulaires de création / modification :
 *   - une icône colorée par champ (déduite du nom, du type ou du libellé) ;
 *   - un compagnon animé selon l'espace : étudiant, tuteur (enseignant)
 *     ou administrateur, qui suit le champ actif, réagit aux erreurs et
 *     à l'envoi ;
 *   - une jauge de remplissage et des effets 3D légers.
 *
 * Un formulaire est concerné s'il est en POST et compte au moins 3 champs
 * visibles, ou s'il porte data-fx-form. data-fx="off" (sur le formulaire)
 * ou data-fx-skip (sur un parent) le désactive.
 * Aucune donnée n'est inventée : les messages reprennent les libellés et
 * les aides déjà présents dans le formulaire.
 */
(function () {
  'use strict';

  var script = document.currentScript;
  var SPRITE = (script && script.dataset.icons) || '/static/img/icons.svg';
  var SPACE = (script && script.dataset.space) || document.body.getAttribute('data-space') || 'student';
  if (['student', 'teacher', 'admin'].indexOf(SPACE) < 0) SPACE = 'student';

  var CONTROL = 'input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=reset])' +
    ':not([type=image]):not([type=checkbox]):not([type=radio]):not([type=range]):not([type=color]), select, textarea';
  var ERROR_SEL = '.errorlist, .invalid-feedback, .feature-error, .form-error, .field-error, .errors, .text-danger.small';

  function reduced() {
    return document.body.getAttribute('data-motion') === 'reduce' ||
      (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  }

  function visible(el) {
    if (el.disabled || el.closest('[hidden], template')) return false;
    var cs = window.getComputedStyle(el);
    return cs.display !== 'none' && cs.visibility !== 'hidden' && el.getClientRects().length > 0;
  }

  /* ---------- icônes ---------- */
  var RULES = [
    [/pass|mot.?de.?passe/, 'lock'],
    [/e.?mail|courriel/, 'send'],
    [/phone|t[ée]l[ée]phone|tel\b/, 'chat'],
    [/url|link|lien|site|meet/, 'link'],
    [/file|fichier|cover|couverture|image|photo|avatar|logo|upload|piece|attach|document_file/, 'upload'],
    [/deadline|due|[ée]ch[ée]ance|limite/, 'deadline'],
    [/date|jour|start|end|d[ée]but|fin\b|scheduled|when/, 'calendar'],
    [/hour|heure|dur[ée]e|duration|minute|time|temps/, 'history'],
    [/lieu|location|place|adresse|address|salle|room|latitude|longitude/, 'milestone'],
    [/quiz|question|r[ée]ponse|answer|choice|choix/, 'quiz'],
    [/score|grade|note\b|bar[èe]me|points?\b|weight|coef|mark/, 'result'],
    [/code|key|cl[ée]|matricule|identifiant|username/, 'key'],
    [/member|membre|user|utilisateur|participant|assign|leader|student|[ée]tudiant|teacher|enseignant|tuteur|invit|group|[ée]quipe|team|board/, 'users'],
    [/project|projet/, 'folder'],
    [/course|module|chapitre|chapter|lesson|le[çc]on|prereq|pr[ée]requis/, 'book'],
    [/categ|tag|type|kind|genre|level|niveau|classe|department|d[ée]partement|role|r[ôo]le/, 'tag'],
    [/priorit|status|statut|state/, 'star'],
    [/capacit|max|budget|price|prix|nombre|count|limit|quota/, 'chart'],
    [/title|titre|name|nom|subject|sujet|intitul/, 'edit'],
    [/desc|content|contenu|body|message|texte|text|comment|bio|summary|r[ée]sum[ée]|notes?|objecti|consigne|instruction|detail/, 'document'],
    [/announce|annonce/, 'announcement'],
    [/idea|id[ée]e/, 'idea'],
    [/club|event|[ée]v[ée]nement/, 'sparkle']
  ];

  function labelFor(el) {
    var lab = el.id ? document.querySelector('label[for="' + CSS.escape(el.id) + '"]') : null;
    if (!lab) lab = el.closest('label');
    var txt = lab ? lab.textContent : (el.getAttribute('aria-label') || el.placeholder || el.name || '');
    return txt.replace(/\*/g, '').replace(/\s+/g, ' ').trim();
  }

  function iconFor(el, label) {
    var hay = [el.name, el.id, label].join(' ').toLowerCase();
    var type = (el.getAttribute('type') || el.tagName).toLowerCase();
    if (type === 'password') return 'lock';
    if (type === 'email') return 'send';
    if (type === 'file') return 'upload';
    if (type === 'url') return 'link';
    if (type === 'time') return 'history';
    for (var i = 0; i < RULES.length; i++) if (RULES[i][0].test(hay)) return RULES[i][1];
    if (type === 'date' || type === 'datetime-local') return 'calendar';
    if (type === 'number') return 'chart';
    if (type === 'textarea') return 'document';
    if (type === 'select') return el.multiple ? 'users' : 'tag';
    return 'edit';
  }

  function svgIcon(name) {
    return '<svg class="us-ico" aria-hidden="true" focusable="false"><use href="' + SPRITE + '#' + name + '"></use></svg>';
  }

  /* ---------- compagnon ---------- */
  var FACE =
    '<ellipse class="fx-m-shadow" cx="60" cy="125" rx="26" ry="4.5"/>' +
    '<path class="fx-m-body" d="M28 122 Q28 86 60 86 Q92 86 92 122 Z"/>' +
    '<circle class="fx-m-head" cx="60" cy="60" r="26"/>' +
    '<circle class="fx-m-cheek" cx="43" cy="68" r="4"/><circle class="fx-m-cheek" cx="77" cy="68" r="4"/>' +
    '<g class="fx-m-eyes"><ellipse cx="50" cy="60" rx="3.2" ry="4"/><ellipse cx="70" cy="60" rx="3.2" ry="4"/></g>' +
    '<path class="fx-m-mouth fx-m-smile" d="M52 71 Q60 78 68 71"/>' +
    '<path class="fx-m-mouth fx-m-sad" d="M52 75 Q60 69 68 75"/>' +
    '<ellipse class="fx-m-mouth fx-m-open" cx="60" cy="73" rx="6" ry="4.5"/>';

  var HANDS = '<g class="fx-m-hands"><rect x="38" y="52" width="20" height="13" rx="6.5"/><rect x="62" y="52" width="20" height="13" rx="6.5"/></g>';

  var ROLES = {
    student: {
      name: 'Étudiant',
      art:
        '<g class="fx-m-pack"><rect x="34" y="94" width="5" height="26" rx="2.5"/><rect x="81" y="94" width="5" height="26" rx="2.5"/></g>' +
        FACE +
        '<g class="fx-m-cap"><rect x="44" y="31" width="32" height="9" rx="3"/><polygon points="60,18 94,30 60,42 26,30"/>' +
        '<g class="fx-m-tassel"><path d="M60 30 L88 33 L88 45" fill="none"/><circle cx="88" cy="47" r="3"/></g></g>' +
        '<g class="fx-m-arm"><rect x="84" y="90" width="9" height="26" rx="4.5"/><circle cx="88.5" cy="88" r="6"/></g>' +
        HANDS,
      hello: 'Salut ! Je t’accompagne pour remplir ce formulaire.',
      cheer: ['Parfait !', 'Bien joué !', 'Top, on continue.', 'Noté !'],
      ready: 'Tout est rempli : tu peux enregistrer !',
      send: 'C’est parti, j’envoie !',
      oops: 'Oups, quelques champs sont à revoir — je les ai surlignés.'
    },
    teacher: {
      name: 'Tuteur',
      art:
        FACE +
        '<path class="fx-m-hair" d="M35 52 Q38 30 60 30 Q82 30 85 52 Q78 40 60 40 Q42 40 35 52 Z"/>' +
        '<g class="fx-m-glasses"><circle cx="50" cy="60" r="7.5"/><circle cx="70" cy="60" r="7.5"/><path d="M57.5 60 H62.5"/></g>' +
        '<g class="fx-m-tie"><polygon points="60,90 50,85 50,95"/><polygon points="60,90 70,85 70,95"/><circle cx="60" cy="90" r="2.4"/></g>' +
        '<g class="fx-m-arm"><path class="fx-m-pointer" d="M89 88 L108 58"/><rect x="84" y="90" width="9" height="26" rx="4.5"/><circle cx="88.5" cy="88" r="6"/></g>' +
        HANDS,
      hello: 'Bonjour ! Je vous guide pas à pas dans ce formulaire.',
      cheer: ['Parfait.', 'Très bien.', 'C’est noté.', 'Excellent.'],
      ready: 'Tout est complet : vous pouvez enregistrer.',
      send: 'Enregistrement en cours…',
      oops: 'Quelques champs demandent votre attention — ils sont surlignés.'
    },
    admin: {
      name: 'Administrateur',
      art:
        FACE +
        '<g class="fx-m-headset"><path d="M33 60 Q33 30 60 30 Q87 30 87 60" fill="none"/><rect x="28" y="54" width="9" height="15" rx="4"/>' +
        '<rect x="83" y="54" width="9" height="15" rx="4"/><path d="M33 68 Q36 80 50 79" fill="none"/><circle cx="51" cy="79" r="2.6"/></g>' +
        '<g class="fx-m-badge"><path d="M60 94 L71 98 V106 Q71 114 60 118 Q49 114 49 106 V98 Z"/><path class="fx-m-check" d="M55 106 L59 110 L66 101" fill="none"/></g>' +
        '<g class="fx-m-arm"><rect x="84" y="90" width="9" height="26" rx="4.5"/><circle cx="88.5" cy="88" r="6"/></g>' +
        HANDS,
      hello: 'Bonjour ! Je vérifie chaque champ avec vous.',
      cheer: ['Validé.', 'Parfait.', 'C’est bon.', 'Enregistré dans le brouillon.'],
      ready: 'Tous les champs sont prêts : vous pouvez enregistrer.',
      send: 'Envoi en cours…',
      oops: 'Certains champs sont à corriger — ils sont surlignés.'
    }
  };

  var TYPE_TIP = {
    date: 'Choisissez une date dans le calendrier.',
    'datetime-local': 'Choisissez la date puis l’heure.',
    time: 'Indiquez l’heure.',
    file: 'Parcourez vos fichiers pour joindre un document.',
    number: 'Saisissez un nombre.',
    email: 'Une adresse e-mail valide, par ex. nom@domaine.tn',
    url: 'Collez un lien complet (https://…).',
    password: 'Je ne regarde pas, promis !',
    select: 'Choisissez dans la liste.',
    multiple: 'Ctrl / Cmd + clic pour en choisir plusieurs.',
    textarea: 'Prenez la place qu’il vous faut.'
  };

  var ICON_TIP = {
    calendar: 'Indiquez la date au format attendu (jj/mm/aaaa).',
    deadline: 'La date limite : gardez un peu de marge !',
    history: 'Une durée ou une heure.',
    users: 'Choisissez les personnes concernées.',
    folder: 'Rattachez-le au bon projet.',
    book: 'Choisissez le module concerné.',
    tag: 'Choisissez la catégorie qui convient.',
    star: 'Fixez le niveau qui convient.',
    edit: 'Un intitulé court et clair.',
    document: 'Quelques phrases suffisent.',
    link: 'Collez un lien complet (https://…).',
    milestone: 'Où cela se passe-t-il ?',
    upload: 'Parcourez vos fichiers pour joindre un document.',
    key: 'Un code court et unique.',
    chart: 'Saisissez un nombre.',
    result: 'Saisissez une note ou un nombre de points.',
    quiz: 'Formulez-la simplement.'
  };

  function filled(el) {
    if (el.type === 'file') return el.files && el.files.length > 0;
    if (el.multiple) return el.selectedOptions && el.selectedOptions.length > 0;
    return String(el.value || '').trim() !== '';
  }

  function fieldBox(el) {
    return el.closest('.form-group, .feature-field, .mb-3, .mb-4, .field, .form-field, p, li') || el.parentElement;
  }

  function enhanceControl(form, el, index) {
    if (el.dataset.fxDone || el.closest('.input-group, [data-fx-skip]')) return;
    el.dataset.fxDone = '1';
    var label = labelFor(el);
    var icon = iconFor(el, label);
    el.dataset.fxIcon = icon;
    var wrap = document.createElement('span');
    var type = el.tagName === 'SELECT' ? (el.multiple ? 'multiple' : 'select') :
      el.tagName === 'TEXTAREA' ? 'textarea' : (el.getAttribute('type') || 'text');
    wrap.className = 'fx-field fx-t-' + type + ' fx-tone-' + (index % 6);
    el.parentNode.insertBefore(wrap, el);
    var ico = document.createElement('span');
    ico.className = 'fx-ico';
    ico.innerHTML = svgIcon(icon);
    wrap.appendChild(ico);
    wrap.appendChild(el);
    var box = fieldBox(wrap);
    if (box && box.querySelector(ERROR_SEL) && box.querySelector(ERROR_SEL).textContent.trim()) wrap.classList.add('is-error');
    if (filled(el)) wrap.classList.add('is-filled');
  }

  function companion(role) {
    var c = document.createElement('div');
    c.className = 'fx-companion fx-role-' + SPACE + ' is-hello';
    c.innerHTML =
      '<div class="fx-mascot" aria-hidden="true"><svg viewBox="0 0 120 130" focusable="false">' + role.art + '</svg></div>' +
      '<div class="fx-bubble" aria-hidden="true"><span class="fx-who">' + role.name + '</span><strong class="fx-say"></strong><span class="fx-hint"></span></div>' +
      '<div class="fx-meter" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-label="Remplissage du formulaire">' +
      '<svg viewBox="0 0 44 44" aria-hidden="true"><circle class="fx-meter-bg" cx="22" cy="22" r="18"/><circle class="fx-meter-fg" cx="22" cy="22" r="18" pathLength="100"/></svg>' +
      '<span class="fx-meter-txt"></span></div>' +
      '<span class="fx-sr" role="status" aria-live="polite"></span>';
    return c;
  }

  function enhanceForm(form) {
    if (form.dataset.fxReady) return;
    var controls = Array.prototype.filter.call(form.querySelectorAll(CONTROL), visible);
    var forced = form.hasAttribute('data-fx-form');
    if (!forced) {
      if (form.dataset.fx === 'off' || form.closest('[data-fx-skip]')) return;
      if ((form.getAttribute('method') || 'get').toLowerCase() !== 'post') return;
      if (form.getAttribute('role') === 'search' || controls.length < 3) return;
    }
    form.dataset.fxReady = '1';
    form.classList.add('fx-form');
    controls.forEach(function (el, i) { enhanceControl(form, el, i); });

    var role = ROLES[SPACE];
    var comp = companion(role);
    var first = form.firstElementChild;
    while (first && (first.tagName === 'INPUT' && first.type === 'hidden')) first = first.nextElementSibling;
    if (first && (/^(HEADER|H1|H2)$/.test(first.tagName) || first.classList.contains('feature-heading'))) first.after(comp);
    else form.insertBefore(comp, form.firstChild);

    var say = comp.querySelector('.fx-say');
    var hint = comp.querySelector('.fx-hint');
    var eyes = comp.querySelector('.fx-m-eyes');
    var meter = comp.querySelector('.fx-meter');
    var meterFg = comp.querySelector('.fx-meter-fg');
    var meterTxt = comp.querySelector('.fx-meter-txt');
    var live = comp.querySelector('.fx-sr');
    var mood = null;
    var timer = null;

    function setMood(m, ms) {
      ['is-hello', 'is-look', 'is-happy', 'is-worried', 'is-cheer', 'is-shy'].forEach(function (k) { comp.classList.remove(k); });
      if (m) comp.classList.add(m);
      mood = m;
      clearTimeout(timer);
      if (ms) timer = setTimeout(function () { if (mood === m) setMood('is-look'); }, ms);
    }
    function speak(a, b) { say.textContent = a || ''; hint.textContent = b || ''; }

    function current() { return Array.prototype.filter.call(form.querySelectorAll(CONTROL), visible); }

    function progress() {
      var list = current();
      var req = list.filter(function (el) { return el.required; });
      var base = req.length ? req : list;
      var done = base.filter(filled).length;
      var pct = base.length ? Math.round(done * 100 / base.length) : 0;
      meterFg.style.strokeDasharray = pct + ' 100';
      meterTxt.textContent = done + '/' + base.length;
      meter.setAttribute('aria-valuenow', pct);
      meter.title = (req.length ? 'Champs obligatoires remplis : ' : 'Champs remplis : ') + done + ' sur ' + base.length;
      form.classList.toggle('fx-ready', base.length > 0 && done === base.length);
      return pct;
    }

    function look(el) {
      var m = comp.querySelector('.fx-mascot').getBoundingClientRect();
      var r = el.getBoundingClientRect();
      var dx = (r.left + r.width / 2) - (m.left + m.width / 2);
      var dy = (r.top + r.height / 2) - (m.top + m.height / 2);
      var d = Math.max(1, Math.hypot(dx, dy));
      eyes.style.setProperty('--lx', (dx / d * 3).toFixed(2) + 'px');
      eyes.style.setProperty('--ly', (dy / d * 3).toFixed(2) + 'px');
    }

    var errors = form.querySelectorAll('.fx-field.is-error').length ||
      Array.prototype.some.call(form.querySelectorAll(ERROR_SEL), function (e) { return e.textContent.trim(); });
    if (errors) { setMood('is-worried'); speak(role.oops, ''); live.textContent = role.oops; }
    else { setMood('is-hello', 2400); speak(role.hello, 'Je remplis la jauge à mesure que vous avancez.'); }
    progress();

    form.addEventListener('focusin', function (e) {
      var el = e.target;
      if (!el.matches || !el.matches(CONTROL)) return;
      var lab = labelFor(el) || 'ce champ';
      var w = el.closest('.fx-field');
      var help = '';
      var box = w && fieldBox(w);
      var helpEl = box && box.querySelector('.help, .feature-help, .form-text, .helptext, .studio-form-hint');
      if (helpEl) help = helpEl.textContent.trim();
      var type = el.tagName === 'SELECT' ? (el.multiple ? 'multiple' : 'select') : el.tagName === 'TEXTAREA' ? 'textarea' : el.type;
      speak('« ' + lab + ' »' + (el.required ? ' · obligatoire' : ''), help || el.placeholder || TYPE_TIP[type] || ICON_TIP[el.dataset.fxIcon] || 'Je vous écoute…');
      look(el);
      setMood(el.type === 'password' ? 'is-shy' : 'is-look');
    });

    form.addEventListener('input', function (e) {
      var w = e.target.closest && e.target.closest('.fx-field');
      if (w) { w.classList.toggle('is-filled', filled(e.target)); w.classList.remove('is-error'); }
      progress();
    });

    form.addEventListener('change', function (e) {
      var el = e.target;
      var w = el.closest && el.closest('.fx-field');
      if (!w) return;
      w.classList.toggle('is-filled', filled(el));
      var pct = progress();
      if (el.checkValidity && !el.checkValidity()) {
        w.classList.add('is-error');
        setMood('is-worried', 2200);
        speak('Hmm, « ' + labelFor(el) + ' » n’est pas valide.', el.validationMessage);
      } else if (filled(el)) {
        w.classList.remove('is-error');
        if (pct === 100) { setMood('is-cheer', 1800); speak(role.ready, ''); }
        else { setMood('is-happy', 1400); speak(role.cheer[Math.floor(Math.random() * role.cheer.length)], ''); }
      }
    });

    form.addEventListener('focusout', function (e) {
      if (e.target.type === 'password' && mood === 'is-shy') setMood('is-look');
    });

    form.addEventListener('invalid', function (e) {
      var w = e.target.closest && e.target.closest('.fx-field');
      if (w) w.classList.add('is-error');
      setMood('is-worried', 2600);
      speak(role.oops, e.target.validationMessage || '');
    }, true);

    form.addEventListener('submit', function () {
      setMood('is-cheer');
      speak(role.send, '');
      live.textContent = role.send;
      form.classList.add('fx-sending');
    });

    /* mise en page compacte dans les cartes étroites */
    if (window.ResizeObserver) {
      /* On mesure le formulaire (dont la largeur ne dépend pas de .is-compact) et non
         le compagnon : mesurer le compagnon créait une boucle (la classe change son
         padding → sa largeur → la classe…) qui faisait « vibrer » l'écran.
         Seuils distincts (hystérésis) + un seul changement par image. */
      var host = comp.parentElement || form, frame = 0;
      var syncCompact = function () {
        frame = 0;
        var w = host.clientWidth, on = comp.classList.contains('is-compact');
        if (!on && w < 500) comp.classList.add('is-compact');
        else if (on && w > 540) comp.classList.remove('is-compact');
      };
      new ResizeObserver(function () {
        if (!frame) frame = requestAnimationFrame(syncCompact);
      }).observe(host);
      syncCompact();
    }

    /* inclinaison 3D légère du compagnon */
    comp.addEventListener('pointermove', function (e) {
      if (reduced()) return;
      var r = comp.getBoundingClientRect();
      var x = (e.clientX - r.left) / r.width - 0.5;
      var y = (e.clientY - r.top) / r.height - 0.5;
      comp.style.setProperty('--rx', (-y * 6).toFixed(2) + 'deg');
      comp.style.setProperty('--ry', (x * 8).toFixed(2) + 'deg');
    });
    comp.addEventListener('pointerleave', function () {
      comp.style.setProperty('--rx', '0deg');
      comp.style.setProperty('--ry', '0deg');
    });

    /* lignes ajoutées dynamiquement (formsets) */
    var pending = null;
    new MutationObserver(function (records) {
      var relevant = records.some(function (r) {
        return !comp.contains(r.target) && Array.prototype.some.call(r.addedNodes, function (n) {
          return n.nodeType === 1 && !(n.classList && n.classList.contains('fx-field'));
        });
      });
      if (!relevant) return;
      clearTimeout(pending);
      pending = setTimeout(function () {
        var list = current();
        list.forEach(function (el, i) { enhanceControl(form, el, i); });
        progress();
      }, 60);
    }).observe(form, { childList: true, subtree: true });
  }

  function init() {
    Array.prototype.forEach.call(document.querySelectorAll('form'), enhanceForm);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
  window.UniSphereFormsFx = { enhance: enhanceForm };
})();
