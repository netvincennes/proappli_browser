from __future__ import annotations

"""Nostr/I2P identity core (local MVP).

- Multi-account local identity management (Nostr + paired local I2P account record).
- Nostr keys are local placeholders for now (real NIP-07 signing can replace this).
- I2P account creation is local-first: we always create a local account record and
  generate a local destination placeholder; if i2pd/i2cp tools are present later,
  this can be upgraded to real key generation.
"""

from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import List, Optional
import json
import secrets
import time
import hashlib

from core import secret_box


@dataclass
class Identity:
    id: str
    name: str
    role: str = ""
    # Nostr
    npub: str = ""
    nsec: str = ""  # local only
    lud16: str = ""  # Lightning address for zaps (public, optional)
    # I2P (local account record / pairing)
    i2p_name: str = ""
    i2p_destination: str = ""  # placeholder/base64-like local identifier until real i2pd integration
    i2p_created: bool = False
    # Avatar
    avatar_style: str = "office-portraits"
    avatar_path: str = ""
    created_at: str = ""
    backup_done_at: str = ""
    # Clé privée encore chiffrée (trousseau verrouillé ou absent) : gardée telle quelle à l'enregistrement.
    nsec_locked: str = field(default="", repr=False)

    @property
    def label(self) -> str:
        role = f" ({self.role})" if self.role else ""
        return f"{self.name}{role}".strip() or self.id

    @property
    def has_nostr_key(self) -> bool:
        return bool(self.npub or self.nsec or self.nsec_locked)


@dataclass
class IdentityStore:
    active_id: str = ""
    identities: List[Identity] = field(default_factory=list)


def identities_path(base_dir: Path) -> Path:
    return base_dir / "profiles" / "default" / "identities.json"


def legacy_identity_path(base_dir: Path) -> Path:
    return base_dir / "profiles" / "default" / "nostr.json"


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _new_id() -> str:
    return secrets.token_hex(8)


def _is_real_nsec(value: str) -> bool:
    v = (value or "").strip()
    if not v.lower().startswith('nsec1'):
        return False
    try:
        from core.nostr_nip import privhex_from_nsec
        privhex_from_nsec(v)
        return True
    except Exception:
        return False

def _is_real_npub(value: str) -> bool:
    v = (value or "").strip()
    if not v.lower().startswith('npub1'):
        return False
    try:
        from core.nostr_nip import pubhex_from_npub
        pubhex_from_npub(v)
        return True
    except Exception:
        return False

def _placeholder_nostr(name: str) -> tuple[str, str]:
    # Real local Nostr keypair (NIP-19 bech32 + secp256k1) for NIP-07 signing.
    try:
        from core.nostr_nip import keypair_nip19
        nsec, npub, _sk, _pk = keypair_nip19()
        return npub, nsec
    except Exception:
        # Fallback: placeholder (cannot sign)
        seed = secrets.token_bytes(16)
        pub = hashlib.sha256(seed + name.encode("utf-8")).hexdigest()
        sec = hashlib.sha256(seed + b"nsec" + name.encode("utf-8")).hexdigest()
        npub = "npub_placeholder_" + pub[:32]
        nsec = "nsec_placeholder_" + sec[:32]
        return npub, nsec

def ensure_real_nostr_keys(ident: Identity) -> bool:
    """Upgrade placeholder/missing keys to real keys. Returns True if changed."""
    try:
        from core.nostr_nip import ensure_nostr_keys
    except Exception:
        return False
    if ident.nsec_locked and not ident.nsec:
        return False    # clé illisible pour l'instant : surtout ne pas en créer une autre
    npub = (ident.npub or '').strip()
    nsec = (ident.nsec or '').strip()
    # keep existing real keys
    if _is_real_nsec(nsec) or _is_real_npub(npub):
        try:
            npub2, nsec2, _sk, _pk = ensure_nostr_keys(npub, nsec)
            changed = (npub2 != ident.npub) or (nsec2 != ident.nsec)
            ident.npub, ident.nsec = npub2, nsec2
            return changed
        except Exception:
            return False
    # placeholder or empty -> generate real
    try:
        npub2, nsec2, _sk, _pk = ensure_nostr_keys('', '')
        ident.npub, ident.nsec = npub2, nsec2
        return True
    except Exception:
        return False


def _placeholder_i2p_destination(name: str) -> str:
    # Local placeholder destination identifier. Real I2P destination requires router/crypto keys.
    seed = secrets.token_bytes(24)
    digest = hashlib.sha256(seed + name.encode("utf-8")).digest()
    # base32-like readable token
    alphabet = "abcdefghijklmnopqrstuvwxyz234567"
    val = int.from_bytes(digest, "big")
    chars = []
    for _ in range(52):
        chars.append(alphabet[val % 32])
        val //= 32
    return "".join(chars) + ".i2p.local"


def create_identity(name: str, role: str = "", avatar_style: str = "office-portraits") -> Identity:
    name = (name or "").strip() or "anonymous"
    role = (role or "").strip()
    ident = Identity(
        id=_new_id(),
        name=name,
        role=role,
        created_at=_now_iso(),
        avatar_style=avatar_style or "office-portraits",
    )
    ident.npub, ident.nsec = _placeholder_nostr(name)
    # "Simultaneously create the computer's I2P account" => paired local I2P account record.
    ident.i2p_name = name
    ident.i2p_destination = _placeholder_i2p_destination(name)
    ident.i2p_created = True
    return ident


def _identity_from_dict(d: dict) -> Optional[Identity]:
    if not isinstance(d, dict):
        return None
    try:
        return Identity(
            id=str(d.get("id") or _new_id()),
            name=str(d.get("name") or "anonymous"),
            role=str(d.get("role") or ""),
            npub=str(d.get("npub") or ""),
            nsec=str(d.get("nsec") or ""),
            lud16=str(d.get("lud16") or ""),
            i2p_name=str(d.get("i2p_name") or ""),
            i2p_destination=str(d.get("i2p_destination") or ""),
            i2p_created=bool(d.get("i2p_created", False)),
            avatar_style="office-portraits",
            avatar_path=str(d.get("avatar_path") or ""),
            created_at=str(d.get("created_at") or ""),
            backup_done_at=str(d.get("backup_done_at") or ""),
        )
    except Exception:
        return None


def _unlock(profile: Path, ident: Identity) -> None:
    """Déchiffre la clé privée ; si c'est impossible, la garde chiffrée dans nsec_locked."""
    value = ident.nsec or ident.nsec_locked
    try:
        ident.nsec, ident.nsec_locked = secret_box.decrypt(profile, value, 'nsec:' + ident.id), ''
    except secret_box.SecretError:
        ident.nsec, ident.nsec_locked = '', value


def unlock_identity(base_dir: Path, ident: Identity) -> bool:
    """Nouvel essai (trousseau déverrouillé entre-temps). Vrai si la clé privée est utilisable."""
    if ident.nsec_locked and not ident.nsec:
        _unlock(identities_path(base_dir).parent, ident)
    return bool(ident.nsec)


def _row(profile: Path, ident: Identity) -> dict:
    """Identité à enregistrer : la clé privée n'est jamais écrite en clair."""
    d = asdict(ident)
    locked = d.pop('nsec_locked', '')
    if ident.nsec:
        d['nsec'] = secret_box.encrypt(profile, ident.nsec, 'nsec:' + ident.id)
        if secret_box.decrypt(profile, d['nsec'], 'nsec:' + ident.id) != ident.nsec:
            raise RuntimeError('Vérification du chiffrement impossible')
    else:
        d['nsec'] = locked
    return d


def load_identity_store(base_dir: Path) -> IdentityStore:
    path = identities_path(base_dir)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            ids = []
            to_encrypt = False
            for row in data.get("identities", []) or []:
                ident = _identity_from_dict(row)
                if ident:
                    if secret_box.is_encrypted(ident.nsec):
                        _unlock(path.parent, ident)
                    elif ident.nsec:
                        to_encrypt = True
                    ids.append(ident)
            store = IdentityStore(active_id=str(data.get("active_id") or ""), identities=ids)
            if store.identities and store.active_id not in {i.id for i in store.identities} | {ANON_ID}:
                store.active_id = store.identities[0].id
            if to_encrypt:      # profil d'une version précédente : clé enregistrée en clair
                try:
                    save_identity_store(base_dir, store)
                    # Copie (clés chiffrées) : une version plus ancienne effacerait une clé qu'elle ne sait pas lire.
                    secret_box.write_private(path.with_name('identities.backup.json'), path.read_bytes())
                except Exception:
                    pass        # le fichier d'origine reste intact
            return store
        except Exception:
            pass

    # migrate legacy single identity
    legacy = legacy_identity_path(base_dir)
    if legacy.exists():
        try:
            data = json.loads(legacy.read_text(encoding="utf-8"))
            npub = str(data.get("npub") or "")
            nsec = str(data.get("nsec") or "")
            if npub or nsec:
                ident = Identity(
                    id=_new_id(),
                    name="default",
                    role="migrated",
                    npub=npub,
                    nsec=nsec,
                    i2p_name="default",
                    i2p_destination=_placeholder_i2p_destination("default"),
                    i2p_created=True,
                    avatar_style="office-portraits",
                    created_at=_now_iso(),
                )
                store = IdentityStore(active_id=ident.id, identities=[ident])
                save_identity_store(base_dir, store)
                return store
        except Exception:
            pass

    return IdentityStore()


def save_identity_store(base_dir: Path, store: IdentityStore) -> None:
    path = identities_path(base_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "active_id": store.active_id,
        "identities": [_row(path.parent, i) for i in store.identities],
    }
    _keep_replaced_keys(path, data)
    # Contains nsec (private key): write with restrictive permissions.
    import os
    tmp = path.with_suffix('.json.tmp')
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(tmp), str(path))
        try:
            os.chmod(str(path), 0o600)
        except Exception:
            pass
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            pass


# Mode anonyme : aucun profil Nostr utilisé, ni par le navigateur ni pour les sites (aucune clé exposée).
ANON_ID = "anon"


def is_anonymous(store: IdentityStore) -> bool:
    return store.active_id == ANON_ID


def get_active_identity(store: IdentityStore) -> Optional[Identity]:
    if store.active_id == ANON_ID:
        return None
    for ident in store.identities:
        if ident.id == store.active_id:
            return ident
    return store.identities[0] if store.identities else None


def set_active_identity(store: IdentityStore, ident_id: str) -> IdentityStore:
    if ident_id == ANON_ID or any(i.id == ident_id for i in store.identities):
        store.active_id = ident_id
    return store


def upsert_identity(store: IdentityStore, ident: Identity) -> IdentityStore:
    for idx, existing in enumerate(store.identities):
        if existing.id == ident.id:
            store.identities[idx] = ident
            break
    else:
        store.identities.append(ident)
    if not store.active_id:
        store.active_id = ident.id
    return store


def import_identity(store: IdentityStore, nsec: str, name: str = "") -> tuple[Identity, bool]:
    """Ajoute un compte à partir de sa clé privée, sans jamais toucher aux autres comptes.

    Renvoie (compte, nouveau). Si ce compte est déjà là, il est renvoyé tel quel."""
    from core.nostr_nip import ensure_nostr_keys
    value = "".join((nsec or "").split())
    if value.lower().startswith("nostr:"):
        value = value[6:]
    if not _is_real_nsec(value):
        raise ValueError("nsec")
    npub, nsec, _sk, _pk = ensure_nostr_keys("", value)
    for existing in store.identities:
        if existing.npub == npub:
            existing.nsec, existing.nsec_locked = nsec, ""
            return existing, False
    ident = create_identity(" ".join((name or "").split())[:60] or npub[:12])
    ident.npub, ident.nsec = npub, nsec
    upsert_identity(store, ident)
    return ident, True


def _keep_replaced_keys(path: Path, data: dict) -> None:
    """Une clé remplacée dans un compte existant ne se retrouve pas : on garde l'ancien fichier (chiffré)."""
    try:
        old = {i.get("id"): i.get("npub") for i in json.loads(path.read_text(encoding="utf-8")).get("identities", [])}
    except (OSError, ValueError, AttributeError):
        return
    new = {i["id"]: i.get("npub") for i in data["identities"]}
    if any(_is_real_npub(npub or "") and key in new and new[key] != npub for key, npub in old.items()):
        from datetime import datetime, timezone
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
        secret_box.write_private(path.with_name(f"identities.backup-{stamp}.json"), path.read_bytes())


def remove_identity(store: IdentityStore, ident_id: str) -> IdentityStore:
    store.identities = [i for i in store.identities if i.id != ident_id]
    if store.active_id == ident_id:
        store.active_id = store.identities[0].id if store.identities else ""
    return store


# Compatibility helpers (old API used by UI)
def load_identity(base_dir: Path):
    store = load_identity_store(base_dir)
    ident = get_active_identity(store)
    if not ident:
        # return empty-like object with expected attrs
        return Identity(id="", name="", role="")
    return ident


def save_identity(base_dir: Path, ident: Identity) -> None:
    store = load_identity_store(base_dir)
    if not ident.id:
        ident.id = _new_id()
    upsert_identity(store, ident)
    save_identity_store(base_dir, store)


def generate_placeholder_identity() -> Identity:
    # old behavior: generate a single default identity
    return create_identity("default", role="local")


NIP07_STUB_JS = r"""
(function() {
  if (window.nostr && !window.nostr._isPrivateBrowserStub) return;
  const pubkey = window.__pb_nostr_pubkey_hex || null;
  const canSign = !!window.__pb_nostr_can_sign;
  const pending = new Map();
  window.__pb_nostr_resolve = function(id, payload) {
    const p = pending.get(id);
    if (!p) return;
    pending.delete(id);
    try { p.resolve(typeof payload === 'string' ? JSON.parse(payload) : payload); }
    catch(e) { p.resolve(payload); }
  };
  window.__pb_nostr_reject = function(id, err) {
    const p = pending.get(id);
    if (!p) return;
    pending.delete(id);
    p.reject(new Error(String(err || 'Nostr signing failed')));
  };
  function callNative(method, params) {
    return new Promise((resolve, reject) => {
      try {
        const id = Math.random().toString(36).slice(2) + Date.now().toString(36);
        pending.set(id, {resolve, reject});
        const msg = JSON.stringify({id, method, params: params || {}});
        if (window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.pbNostr) {
          window.webkit.messageHandlers.pbNostr.postMessage(msg);
        } else {
          // Version Qt WebEngine (Windows) : message lu par le navigateur.
          console.debug('__pbNostr:' + msg);
        }
      } catch (e) {
        reject(e);
      }
    });
  }
  window.nostr = {
    _isPrivateBrowser: true,
    async getPublicKey() {
      // Sites de confiance : clé fournie. Autres sites : demande d'autorisation au navigateur.
      if (pubkey) return pubkey;
      return await callNative('getPublicKey', {});
    },
    async signEvent(event) {
      if (!canSign) throw new Error('Nostr private key not available in Private Browser');
      const ev = Object.assign({}, event || {});
      // NIP-07: pubkey is set by the signer (le navigateur la remplace par la clé active)
      ev.pubkey = pubkey || '';
      if (!ev.created_at) ev.created_at = Math.floor(Date.now() / 1000);
      if (!ev.tags) ev.tags = [];
      if (typeof ev.content !== 'string') ev.content = String(ev.content ?? '');
      const signed = await callNative('signEvent', {event: ev});
      return signed;
    },
    async getRelays() { return {}; },
    nip04: {
      async encrypt(pubkey, plaintext) { return await callNative('nip04.encrypt', {pubkey, plaintext}); },
      async decrypt(pubkey, ciphertext) { return await callNative('nip04.decrypt', {pubkey, ciphertext}); }
    },
    nip44: {
      async encrypt(pubkey, plaintext) { return await callNative('nip44.encrypt', {pubkey, plaintext}); },
      async decrypt(pubkey, ciphertext) { return await callNative('nip44.decrypt', {pubkey, ciphertext}); }
    }
  };
})();
"""
