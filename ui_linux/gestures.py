"""Gestes de la bague VigiRing pour Private Browser (option désactivée par défaut).

Le démon VigiRing publie des événements JSON sur une socket Unix locale :
  {"gesture": "tap"|"rotate"|"swipe", "label": "CLIC", ...}
Private Browser s'y connecte et applique les actions dans la page active :
  CLIC (tap)    -> Espace (lecture/pause, activer, défiler)
  ROTATION      -> Tab (élément suivant)
  GRAND GESTE   -> Maj+Tab (élément précédent)
"""
from __future__ import annotations

import json
import os
import socket
import threading
import time
from typing import Callable

GESTURES_JS = r"""
(function () {
  if (window.__pbGesture) return;
  try {
    var style = document.createElement('style');
    style.textContent = '.pb-gesture-focus{outline:3px solid #1a73e8 !important;outline-offset:2px !important;box-shadow:0 0 0 5px #fff !important;}';
    (document.head || document.documentElement).appendChild(style);
  } catch (e) {}
  var lastFocus = null;
  function focusables() {
    var sel = 'a[href], button, input, select, textarea, audio[controls], video[controls], summary, [contenteditable="true"], [tabindex]:not([tabindex="-1"])';
    return Array.prototype.filter.call(document.querySelectorAll(sel), function (el) {
      if (el.disabled || el.getAttribute('aria-disabled') === 'true') return false;
      if (el.tabIndex < 0) return false;
      var r = el.getBoundingClientRect();
      return r.width > 0 || r.height > 0;
    });
  }
  function mark(el) {
    try {
      if (lastFocus && lastFocus.classList) lastFocus.classList.remove('pb-gesture-focus');
      lastFocus = el;
      if (el && el.classList) el.classList.add('pb-gesture-focus');
    } catch (e) {}
  }
  function toast(msg) {
    try {
      var id = '__pb_gesture_toast';
      var d = document.getElementById(id);
      if (!d) {
        d = document.createElement('div');
        d.id = id;
        d.style.cssText = 'position:fixed;left:50%;bottom:24px;transform:translateX(-50%);background:rgba(20,24,22,.92);color:#fff;padding:8px 16px;border-radius:20px;font:600 14px sans-serif;z-index:2147483647;pointer-events:none;transition:opacity .2s;';
        document.documentElement.appendChild(d);
      }
      d.textContent = msg;
      d.style.opacity = '1';
      clearTimeout(d.__pbTimer);
      d.__pbTimer = setTimeout(function () { d.style.opacity = '0'; }, 1200);
    } catch (e) {}
  }
  window.__pbGesture = function (action) {
    if (action === 'next' || action === 'prev') {
      var list = focusables();
      if (!list.length) { toast('Aucun élément'); return; }
      var cur = document.activeElement;
      var dir = (action === 'next') ? 1 : -1;
      var idx = list.indexOf(cur);
      var nxt = null;
      if (idx >= 0) {
        nxt = list[(idx + dir + list.length) % list.length];
      } else if (cur && cur !== document.body && cur !== document.documentElement && cur.compareDocumentPosition) {
        // Le focus clavier est sur un élément hors liste (ou dans un shadow DOM) :
        // on repart de sa position réelle dans le document, comme le ferait Tab.
        if (dir > 0) {
          for (var i = 0; i < list.length; i++) {
            if (cur.compareDocumentPosition(list[i]) & Node.DOCUMENT_POSITION_FOLLOWING) { nxt = list[i]; break; }
          }
          if (!nxt) nxt = list[0];
        } else {
          for (var j = 0; j < list.length; j++) {
            if (cur.compareDocumentPosition(list[j]) & Node.DOCUMENT_POSITION_PRECEDING) { nxt = list[j]; }
          }
          if (!nxt) nxt = list[list.length - 1];
        }
      } else {
        nxt = dir > 0 ? list[0] : list[list.length - 1];
      }
      try { nxt.focus({preventScroll: true}); } catch (e) { try { nxt.focus(); } catch (e2) {} }
      try { nxt.scrollIntoView({block: 'nearest', inline: 'nearest'}); } catch (e) {}
      mark(nxt);
      toast(action === 'next' ? 'ROTATION — Suivant' : 'GRAND GESTE — Précédent');
      return;
    }
    if (action === 'space') {
      var el = document.activeElement;
      if (!el || el === document.body || el === document.documentElement) {
        window.scrollBy(0, Math.round(window.innerHeight * 0.85));
        toast('CLIC — Défiler');
        return;
      }
      var tag = (el.tagName || '').toLowerCase();
      if (el.getAttribute && el.getAttribute('data-pb-toggle-audio') === '1') {
        var player = el.querySelector('audio, video');
        if (player) {
          try {
            if (player.paused) { player.play(); toast('CLIC — Lecture'); }
            else { player.pause(); toast('CLIC — Pause'); }
          } catch (e) {}
        }
        return;
      }
      if (tag === 'audio' || tag === 'video') {
        try {
          if (el.paused) { el.play(); toast('CLIC — Lecture'); }
          else { el.pause(); toast('CLIC — Pause'); }
        } catch (e) {}
        return;
      }
      if (tag === 'button' || tag === 'summary' || el.getAttribute('role') === 'button' ||
          (tag === 'input' && ['checkbox', 'radio', 'submit', 'button', 'reset'].indexOf((el.type || '').toLowerCase()) >= 0)) {
        try { el.click(); toast('CLIC — Activer'); } catch (e) {}
        return;
      }
      window.scrollBy(0, Math.round(window.innerHeight * 0.85));
      toast('CLIC — Défiler');
    }
  };
})();
"""


def gesture_socket_path() -> str:
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if runtime:
        return os.path.join(runtime, "vigiring-gestures.sock")
    return os.path.join("/tmp", f"vigiring-gestures-{os.getuid()}.sock")


class GestureClient:
    """Client socket du démon VigiRing (thread en arrière-plan, reconnexion auto)."""

    def __init__(self, on_event: Callable[[dict], None], socket_path: str | None = None) -> None:
        self.on_event = on_event
        self.socket_path = socket_path or gesture_socket_path()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._sock: socket.socket | None = None

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="pb-vigiring-gestures", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        sock = self._sock
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass
        thread = self._thread
        if thread is not None:
            thread.join(timeout=1.5)
        self._thread = None
        self._sock = None

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                sock.settimeout(3.0)
                sock.connect(self.socket_path)
                sock.settimeout(0.5)
                self._sock = sock
                buf = b""
                while not self._stop.is_set():
                    try:
                        chunk = sock.recv(4096)
                    except socket.timeout:
                        continue
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        if not line.strip():
                            continue
                        try:
                            event = json.loads(line.decode("utf-8"))
                        except Exception:
                            continue
                        if isinstance(event, dict):
                            try:
                                self.on_event(event)
                            except Exception:
                                pass
                try:
                    sock.close()
                except Exception:
                    pass
            except Exception:
                pass
            finally:
                self._sock = None
            if not self._stop.is_set():
                time.sleep(2.0)
