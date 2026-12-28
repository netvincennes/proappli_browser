"""Page pb://passwords, actions internes et script de saisie des mots de passe.

Partagé par la version GTK (ui_linux.app) et la version Qt (ui_qt.app) : aucune dépendance à GTK.
L'interface fournit quatre méthodes : _message, _ui_pick_file, _ui_confirm, _ui_clipboard.
"""
from __future__ import annotations

import html
import json
from pathlib import Path
from urllib.parse import quote

from core.passwords import PasswordStore, origin_of, password_store_for

# Script injecté dans la page principale des sites (pas dans les cadres) : propose d'enregistrer
# l'identifiant à l'envoi d'un formulaire de connexion et remplit les champs vides.
PASSWORDS_JS = r"""
(function(){
  if (window.__pbPwInit || !/^https?:$/.test(location.protocol)) return;
  window.__pbPwInit = true;
  // WebKitGTK : canal de messages ; Qt WebEngine : message de console lu par le navigateur.
  function post(m){ try { const h = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.pbPasswords;
    if (h) h.postMessage(JSON.stringify(m)); else console.debug('__pbPw:' + JSON.stringify(m)); } catch(e) {} }
  function visible(el){ const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden'; }
  function pwFields(root){ return Array.from((root || document).querySelectorAll('input[type=password]')).filter(visible); }
  function userFieldFor(pw){
    const scope = pw.form || document;
    const inputs = Array.from(scope.querySelectorAll('input')).filter(i => visible(i) && /^(text|email|tel|)$/i.test(i.type || ''));
    const tagged = inputs.find(i => /username|email/i.test(i.autocomplete || ''));
    if (tagged) return tagged;
    let best = null;
    for (const i of inputs) { if (i.compareDocumentPosition(pw) & Node.DOCUMENT_POSITION_FOLLOWING) best = i; }
    return best;
  }
  let last = '';
  function capture(root){
    const pws = pwFields(root).filter(p => p.value);
    if (!pws.length) return;
    // Plusieurs champs : le nouveau mot de passe est celui balisé « new-password », sinon le dernier
    // (ancien + nouveau, ancien + nouveau + confirmation, ou nouveau + confirmation).
    const tag = p => p.autocomplete || '';
    const other = pws.filter(p => !/current-password/i.test(tag(p)));
    const pw = pws.find(p => /new-password/i.test(tag(p))) || other[other.length - 1] || pws[0];
    const old = pws.find(p => p !== pw && p.value !== pw.value);
    const uf = userFieldFor(pws[0]);
    const msg = { t: 'save', u: uf ? uf.value.trim() : '', p: pw.value, o: old ? old.value : '', a: (pw.form && pw.form.action) || '' };
    const key = msg.u + '\n' + msg.p;
    if (key === last) return;
    last = key;
    post(msg);
  }
  document.addEventListener('submit', e => capture(e.target), true);
  document.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target && e.target.type === 'password') setTimeout(() => capture(e.target.form || document), 0); }, true);
  document.addEventListener('click', e => {
    const b = e.target && e.target.closest && e.target.closest('button,input[type=submit],[role=button]');
    if (b && pwFields(b.form || document).some(p => p.value)) setTimeout(() => capture(b.form || document), 0);
  }, true);

  let logins = [];
  function setVal(el, v){
    const proto = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');
    proto.set.call(el, v);
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  }
  function fill(){
    if (!logins.length) return;
    const all = pwFields();
    for (const pw of all) {
      // Champs non balisés d'une inscription ou d'un changement : ne pas remplir « nouveau » ni « confirmation ».
      const group = all.filter(p => p.form === pw.form);
      if (group.length > 1 && !/current-password/i.test(pw.autocomplete || '') && !(group.length > 2 && pw === group[0])) continue;
      if (pw.value || /new-password/i.test(pw.autocomplete || '')) continue;
      const uf = userFieldFor(pw);
      let l = logins[0];
      if (uf && uf.value) { l = logins.find(x => x.u === uf.value.trim()); if (!l) continue; }
      else if (uf && l.u) setVal(uf, l.u);
      setVal(pw, l.p);
      if (uf && !uf.__pbPw) {
        uf.__pbPw = true;
        uf.addEventListener('change', () => { const m = logins.find(x => x.u === uf.value.trim()); if (m) setVal(pw, m.p); });
      }
    }
  }
  const origin = location.origin;
  Object.defineProperty(window, '__pbPwFill', { value: function(o, list){ if (o !== origin) return; logins = list || []; fill(); } });
  let asked = false, tries = 0;
  function ask(){ if (!asked && pwFields().length) { asked = true; post({ t: 'query' }); } }
  document.addEventListener('DOMContentLoaded', ask);
  const iv = setInterval(() => { ask(); if (asked) fill(); if (++tries > 20) clearInterval(iv); }, 500);
})();
"""


def _t(lang, fr, en):
    return en if lang == 'en' else fr


class PasswordsMixin:
    """Méthodes ajoutées à la fenêtre principale (GTK ou Qt)."""

    # --- coffre ---
    def _passwords(self) -> PasswordStore:
        store = getattr(self, '_pw_store', None)
        if store is None:
            store = password_store_for(self.base_dir)
            self._pw_store = store
        return store

    def passwords_enabled(self) -> bool:
        return bool(getattr(self.settings, 'passwords_enabled', True))

    def passwords_for_page(self, page_url: str) -> list[dict]:
        """Identifiants à remplir pour la page affichée (https seulement, ou localhost)."""
        o = origin_of(page_url)
        if not o or not self.passwords_enabled():
            return []
        if not (o.startswith('https://') or o.startswith(('http://localhost', 'http://127.0.0.1'))):
            return []
        return [{'u': x.username, 'p': x.password} for x in self._passwords().for_origin(o)]

    def passwords_fill_js(self, page_url: str) -> str:
        rows = self.passwords_for_page(page_url)
        if not rows:
            return ''
        return f"window.__pbPwFill && window.__pbPwFill({json.dumps(origin_of(page_url))}, {json.dumps(rows)});"

    def passwords_on_submit(self, page_url: str, username: str, password: str, form_action: str = '') -> str | None:
        """Renvoie 'new', 'update' ou None (rien à proposer)."""
        o = origin_of(page_url)
        if not o or not password or not self.passwords_enabled():
            return None
        store = self._passwords()
        if store.is_never(o):
            return None
        for x in store.for_origin(o):
            if x.username == (username or ''):
                if x.password == password:
                    store.mark_used(x.guid)
                    store.save()
                    return None
                return 'update'
        return 'new'

    def passwords_resolve_user(self, page_url: str, username: str, password: str, old: str = '') -> str:
        """Formulaire sans champ identifiant (changement de mot de passe) : retrouve l'identifiant connu."""
        if username:
            return username
        rows = self._passwords().for_origin(page_url)
        match = [x for x in rows if x.password in (password, old)] if old else [x for x in rows if x.password == password]
        if not match and old and len(rows) == 1:
            match = rows
        return match[0].username if match else ''

    def passwords_save(self, page_url: str, username: str, password: str, form_action: str = '') -> None:
        store = self._passwords()
        store.upsert(page_url, username, password, form_action=form_action)
        store.save()

    def passwords_never(self, page_url: str) -> None:
        store = self._passwords()
        store.add_never(page_url)
        store.save()

    # --- actions pb://action/pw-* ---
    def handle_passwords_action(self, action: str, qs: dict) -> bool:
        if not action.startswith('pw-'):
            return False
        lang = self._effective_lang()
        q = lambda k: (qs.get(k, [''])[0] or '')  # noqa: E731
        store = self._passwords()
        if action == 'pw-import':
            path = self._ui_pick_file(False, _t(lang, 'Importer des mots de passe (CSV)', 'Import passwords (CSV)'), '')
            if path:
                try:
                    res = store.import_csv(Path(path))
                    self._message(_t(lang, 'Mots de passe', 'Passwords'), res.summary_fr() + '\n\n' + _t(
                        lang, 'Pensez à supprimer le fichier CSV : il contient vos mots de passe en clair.',
                        'Remember to delete the CSV file: it contains your passwords in plain text.'))
                except Exception as exc:
                    self._message(_t(lang, 'Import impossible', 'Import failed'), str(exc))
        elif action == 'pw-export':
            fmt = 'chrome' if q('fmt') == 'chrome' else 'firefox'
            if not store.logins:
                self._message(_t(lang, 'Mots de passe', 'Passwords'), _t(lang, 'Aucun mot de passe à exporter.', 'No passwords to export.'))
            elif self._ui_confirm(_t(lang, 'Exporter les mots de passe ?', 'Export passwords?'), _t(
                    lang, 'Le fichier CSV contiendra tous vos mots de passe EN CLAIR. Gardez-le en lieu sûr et '
                    'supprimez-le après l’avoir importé ailleurs.',
                    'The CSV file will contain all your passwords in PLAIN TEXT. Keep it safe and delete it '
                    'once imported elsewhere.')):
                path = self._ui_pick_file(True, _t(lang, 'Exporter les mots de passe', 'Export passwords'),
                                          'mots-de-passe.csv' if lang != 'en' else 'passwords.csv')
                if path:
                    if not path.lower().endswith('.csv'):
                        path += '.csv'
                    try:
                        n = store.export_csv(Path(path), fmt)
                        self._message(_t(lang, 'Mots de passe', 'Passwords'),
                                      _t(lang, f'{n} identifiant(s) exporté(s) vers {path}', f'{n} login(s) exported to {path}'))
                    except Exception as exc:
                        self._message(_t(lang, 'Export impossible', 'Export failed'), str(exc))
        elif action == 'pw-copy':
            x = store.get(q('id'))
            if x:
                self._ui_clipboard(x.password if q('f') == 'p' else x.username)
                if q('f') == 'p':
                    store.mark_used(x.guid)
                    store.save()
        elif action == 'pw-qr':
            if store.get(q('id')):
                self.open_url('pb://passwords?qr=' + quote(q('id')))
                return True
        elif action == 'pw-delete':
            x = store.get(q('id'))
            if x and self._ui_confirm(_t(lang, 'Supprimer cet identifiant ?', 'Delete this login?'),
                                      f'{x.host} — {x.username or "(sans identifiant)"}'):
                store.delete(x.guid)
                store.save()
        elif action == 'pw-delete-all':
            if store.logins and self._ui_confirm(
                    _t(lang, 'Supprimer TOUS les mots de passe ?', 'Delete ALL passwords?'),
                    _t(lang, f'{len(store.logins)} identifiant(s) seront supprimés définitivement. Exportez-les avant si besoin.',
                       f'{len(store.logins)} login(s) will be permanently deleted. Export them first if needed.')):
                store.delete_all()
                store.save()
        elif action == 'pw-never-remove':
            store.remove_never(q('o'))
            store.save()
        elif action == 'pw-toggle':
            self.settings.passwords_enabled = not self.passwords_enabled()
            self._save_settings_quiet()
        back = 'pb://passwords'
        if q('back_q'):
            back += '?q=' + quote(q('back_q'))
        self.open_url(back)
        return True

    # --- page ---
    def render_passwords_page(self, lang: str = 'fr', query=None) -> str:
        lang = 'en' if lang == 'en' else 'fr'
        qs = query or {}
        q = (qs.get('q', [''])[0] if isinstance(qs, dict) else '') or ''
        show = (qs.get('show', [''])[0] if isinstance(qs, dict) else '') or ''
        tr = lambda fr, en: _t(lang, fr, en)  # noqa: E731
        e = html.escape
        try:
            store = self._passwords()
            rows = store.search(q)
            err = ''
        except Exception as exc:
            store, rows, err = None, [], str(exc)
        qr_login = store.get((qs.get('qr', [''])[0] if isinstance(qs, dict) else '') or '') if store else None
        qr_html = ''
        if qr_login:
            img = self._nostr_qr_data_uri(qr_login.password)
            body = (f"<img src='{img}' alt='{e(tr('QR code du mot de passe', 'Password QR code'))}' "
                    "style='width:280px;max-width:100%;background:#fff;padding:10px;border-radius:12px;image-rendering:pixelated'>"
                    if img else f"<p class='err'>{e(tr('Mot de passe trop long pour un QR code.', 'Password too long for a QR code.'))}</p>")
            qr_html = (
                f"<div class='card' id='pw-qr'><h2>{e(qr_login.host)} — {e(qr_login.username)}</h2>{body}"
                f"<p>{e(tr('Scannez ce code avec votre téléphone, puis collez le texte obtenu dans KeePassDX ou une autre application de mots de passe. Il disparaît après 30 secondes.', 'Scan this code with your phone, then paste the text into KeePassDX or another password app. It disappears after 30 seconds.'))}</p>"
                f"<p class='note'>{e(tr('Le code contient le mot de passe en clair : ne le montrez à personne, et videz le presse-papiers et l’historique du scanner ensuite.', 'The code contains the password in plain text: do not show it to anyone, then clear the clipboard and the scanner history.'))}</p>"
                f"<a class='btn' href='pb://passwords'>{e(tr('Masquer', 'Hide'))}</a></div>"
                "<script>setTimeout(function(){var c=document.getElementById('pw-qr');if(c)c.remove();"
                "location.replace('pb://passwords');},30000);</script>")
        enabled = self.passwords_enabled()
        back_q = ('&back_q=' + quote(q)) if q else ''

        lines = []
        for x in rows:
            gid = quote(x.guid)
            shown = (x.guid == show)
            pw_html = f"<code>{e(x.password)}</code>" if shown else "<span class='dots'>••••••••</span>"
            toggle_href = 'pb://passwords' + ('?q=' + quote(q) if q else '') if shown else \
                'pb://passwords?show=' + gid + ('&q=' + quote(q) if q else '')
            lines.append(
                "<tr>"
                f"<td><a href='{e(x.origin)}' target='_blank' rel='noopener'>{e(x.host)}</a></td>"
                f"<td>{e(x.username) or '<span class=muted>—</span>'}</td>"
                f"<td>{pw_html}</td>"
                "<td class='act'>"
                f"<a class='btn sm' href='{toggle_href}'>{e(tr('Masquer', 'Hide') if shown else tr('Afficher', 'Show'))}</a> "
                f"<a class='btn sm' href='pb://action/pw-copy?f=u&id={gid}{back_q}' title='{e(tr('Copier l’identifiant', 'Copy username'))}'>👤</a> "
                f"<a class='btn sm' href='pb://action/pw-copy?f=p&id={gid}{back_q}' title='{e(tr('Copier le mot de passe', 'Copy password'))}'>🔑</a> "
                f"<a class='btn sm' href='pb://action/pw-qr?id={gid}' title='{e(tr('Afficher en QR code pour le téléphone', 'Show as QR code for your phone'))}'>QR</a> "
                f"<a class='btn sm danger' href='pb://action/pw-delete?id={gid}{back_q}' title='{e(tr('Supprimer', 'Delete'))}'>✕</a>"
                "</td></tr>")
        if rows:
            table = ("<table><thead><tr>"
                     f"<th>{e(tr('Site', 'Site'))}</th><th>{e(tr('Identifiant', 'Username'))}</th>"
                     f"<th>{e(tr('Mot de passe', 'Password'))}</th><th></th></tr></thead><tbody>"
                     + ''.join(lines) + "</tbody></table>")
        elif q:
            table = f"<p class='muted'>{e(tr('Aucun résultat.', 'No results.'))}</p>"
        else:
            table = f"<p class='muted'>{e(tr('Aucun mot de passe enregistré pour l’instant. Importez ceux de Firefox ou Chrome ci-dessous, ou connectez-vous à un site : Private Browser vous proposera de l’enregistrer.', 'No saved passwords yet. Import them from Firefox or Chrome below, or sign in to a site: Private Browser will offer to save it.'))}</p>"

        never = store.never_save if store else []
        never_html = ''
        if never:
            items = ''.join(
                f"<li>{e(o)} <a class='btn sm' href='pb://action/pw-never-remove?o={quote(o)}'>{e(tr('Retirer', 'Remove'))}</a></li>"
                for o in sorted(never))
            never_html = (f"<div class='card'><h2>{e(tr('Sites jamais enregistrés', 'Never saved sites'))}</h2>"
                          f"<ul class='never'>{items}</ul></div>")

        count = len(store.logins) if store else 0
        title = tr('Mots de passe', 'Passwords')
        return f"""<!doctype html>
<html lang="{lang}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{e(title)}</title>
  {self._page_style()}
  <style>
    body{{margin:0;font-family:sans-serif;background:#f6f7fb;color:#1f2937}}
    .wrap{{max-width:980px;margin:0 auto;padding:24px}}
    .card{{background:#fff;border:1px solid #d9deea;border-radius:16px;padding:20px;box-shadow:0 6px 20px rgba(0,0,0,.04);margin-bottom:14px}}
    h1{{margin:0 0 8px;font-size:28px}} h2{{margin:0 0 10px;font-size:18px}}
    p,li{{line-height:1.55}} .muted{{color:#5b6472}} .note{{font-size:13px;color:#5b6472}}
    .btn{{display:inline-block;padding:9px 13px;border-radius:10px;border:1px solid #cfd6e4;background:#f8fafc;color:#1f2937;text-decoration:none;font-weight:600;cursor:pointer;font-size:14px}}
    .btn.primary{{background:#2563eb;border-color:#2563eb;color:#fff}}
    .btn.sm{{padding:4px 9px;font-size:13px;border-radius:8px}}
    .btn.danger{{color:#b91c1c;border-color:#f1c4c4}}
    .row{{display:flex;gap:10px;flex-wrap:wrap;align-items:center}}
    table{{width:100%;border-collapse:collapse;font-size:14px}}
    th,td{{text-align:left;padding:8px 6px;border-bottom:1px solid #eef1f6;vertical-align:middle;word-break:break-all}}
    td.act{{white-space:nowrap;word-break:normal;text-align:right}}
    .dots{{letter-spacing:2px;color:#5b6472}}
    code{{background:#f3f4f6;padding:3px 6px;border-radius:6px}}
    input[type=search]{{flex:1;min-width:200px;padding:9px 12px;border-radius:10px;border:1px solid #cfd6e4;font-size:14px}}
    .err{{color:#b91c1c}}
    ul.never{{margin:0;padding-left:18px}} ul.never li{{margin:4px 0}}
  </style>
</head>
<body>
<div class="wrap">
  {self._local_nav(lang)}
  <div class="card">
    <h1>🔑 {e(title)}</h1>
    <p class="muted">{e(tr(f'{count} identifiant(s). Ils sont chiffrés sur cet ordinateur et ne sont jamais envoyés sur Internet.', f'{count} login(s). They are encrypted on this computer and never sent over the Internet.'))}</p>
    <div class="row">
      <span>{e(tr('Proposer d’enregistrer et remplir automatiquement :', 'Offer to save and autofill:'))} <strong>{e(tr('activé', 'on') if enabled else tr('désactivé', 'off'))}</strong></span>
      <a class="btn sm" href="pb://action/pw-toggle">{e(tr('Désactiver', 'Turn off') if enabled else tr('Activer', 'Turn on'))}</a>
    </div>
    {f"<p class='err'>{e(err)}</p>" if err else ''}
  </div>

  {qr_html}

  <div class="card">
    <form class="row" method="get" action="pb://passwords">
      <input type="search" name="q" value="{e(q)}" placeholder="{e(tr('Rechercher un site ou un identifiant', 'Search a site or username'))}">
      <button class="btn" type="submit">{e(tr('Rechercher', 'Search'))}</button>
    </form>
    <div style="margin-top:12px">{table}</div>
  </div>

  <div class="card">
    <h2>{e(tr('Importer', 'Import'))}</h2>
    <p><a href="pb://import">{e(tr('Importer aussi les favoris d’un autre navigateur', 'Also import favourites from another browser'))}</a></p>
    <p>{e(tr('Fichier CSV exporté depuis Firefox, Chrome, Edge, Brave, Bitwarden ou KeePassXC. Un identifiant déjà présent (même site, même nom) est mis à jour.', 'CSV file exported from Firefox, Chrome, Edge, Brave, Bitwarden or KeePassXC. An existing login (same site and username) is updated.'))}</p>
    <ul class="note">
      <li>{e(tr('Firefox : menu ☰ → Mots de passe → ⋯ → Exporter les identifiants.', 'Firefox: ☰ menu → Passwords → ⋯ → Export logins.'))}</li>
      <li>{e(tr('Chrome, Edge, Brave : Paramètres → Mots de passe → Exporter les mots de passe.', 'Chrome, Edge, Brave: Settings → Passwords → Export passwords.'))}</li>
    </ul>
    <p><a class="btn primary" href="pb://action/pw-import">{e(tr('Importer un fichier CSV…', 'Import a CSV file…'))}</a></p>
  </div>

  <div class="card">
    <h2>{e(tr('Exporter', 'Export'))}</h2>
    <p>{e(tr('Le fichier contient vos mots de passe en clair : supprimez-le après usage.', 'The file contains your passwords in plain text: delete it after use.'))}</p>
    <div class="row">
      <a class="btn" href="pb://action/pw-export?fmt=firefox">{e(tr('Exporter (format Firefox)', 'Export (Firefox format)'))}</a>
      <a class="btn" href="pb://action/pw-export?fmt=chrome">{e(tr('Exporter (format Chrome)', 'Export (Chrome format)'))}</a>
    </div>
  </div>

  {never_html}

  <div class="card">
    <h2>{e(tr('Tout supprimer', 'Delete everything'))}</h2>
    <p class="note">{e(tr('Supprime définitivement tous les identifiants enregistrés dans Private Browser.', 'Permanently deletes all logins saved in Private Browser.'))}</p>
    <a class="btn danger" href="pb://action/pw-delete-all">{e(tr('Supprimer tous les mots de passe…', 'Delete all passwords…'))}</a>
  </div>
  {self._local_footer(lang)}
</div>
</body>
</html>"""
