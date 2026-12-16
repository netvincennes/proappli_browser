#!/usr/bin/env python3
"""Mesure les performances de Private Browser, pour repérer toute dégradation.

Mesures, avec un profil vide et temporaire (le vrai profil n'est jamais touché) :
  - démarrage : chargement du code, construction de la fenêtre, première page affichée ;
  - ouverture de pages internes pb:// qui ne demandent pas Internet ;
  - mémoire (PSS) du navigateur et de ses processus WebKit, après ces pages ;
  - activité au repos (CPU), pour voir si quelque chose tourne pour rien.

Usage, depuis la racine du dépôt :
  python3 tools/mesure_perf.py                  # 5 passages, comparés à la référence
  python3 tools/mesure_perf.py --reference      # enregistre ces chiffres comme référence
  python3 tools/mesure_perf.py --passages 3 --ecran-reel

Résultats : perf/historique.jsonl (chaque mesure) et perf/reference.json (le point de comparaison).
Par défaut, le navigateur s'ouvre dans un écran virtuel (Xephyr) pour ne pas gêner la session.
"""
import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DOSSIER = RACINE / "perf"
PAGES = ["pb://home", "pb://about", "pb://play", "pb://music", "pb://videos",
         "pb://contacts", "pb://backup", "pb://mail", "pb://donate"]
SEUIL = 0.15  # dégradation signalée au-delà de +15 %
REPOS = 5.0   # secondes d'observation au repos


# --------------------------------------------------------------------------------------------
# Côté enfant : tourne dans le processus du navigateur et écrit ses mesures en JSON.
# --------------------------------------------------------------------------------------------
def _arbre(pid):
    """pid et tous ses descendants (processus WebKit)."""
    enfants = {}
    for d in Path("/proc").iterdir():
        if d.name.isdigit():
            try:
                ppid = int((d / "stat").read_text().rsplit(")", 1)[1].split()[1])
                enfants.setdefault(ppid, []).append(int(d.name))
            except (OSError, IndexError, ValueError):
                pass
    tous, pile = [], [pid]
    while pile:
        p = pile.pop()
        tous.append(p)
        pile.extend(enfants.get(p, []))
    return tous


def _memoire_mo(pid):
    total = 0
    for p in _arbre(pid):
        try:
            for ligne in Path(f"/proc/{p}/smaps_rollup").read_text().splitlines():
                if ligne.startswith("Pss:"):
                    total += int(ligne.split()[1])
        except OSError:
            pass
    return round(total / 1024, 1)


def _cpu_par_processus(pid):
    """{nom du processus: secondes CPU consommées depuis son lancement}."""
    tic = os.sysconf("SC_CLK_TCK")
    r = {}
    for p in _arbre(pid):
        try:
            stat = Path(f"/proc/{p}/stat").read_text()
            nom = "navigateur" if p == pid else stat.split("(", 1)[1].rsplit(")", 1)[0]
            champs = stat.rsplit(")", 1)[1].split()
            r[nom] = r.get(nom, 0) + (int(champs[11]) + int(champs[12])) / tic  # utime + stime
        except (OSError, IndexError, ValueError):
            pass
    return r


def _cpu_s(pid):
    return sum(_cpu_par_processus(pid).values())


def enfant(sortie, pages):
    t0 = time.perf_counter()
    sys.path.insert(0, str(RACINE))
    sys.argv = [sys.argv[0]]
    import ui_linux.app as appmod  # noqa: E402 (le chargement fait partie de la mesure)
    from gi.repository import GLib, Gtk, WebKit2
    t_import = time.perf_counter()
    win = appmod.PrivateBrowser()
    win.connect("destroy", lambda *_: Gtk.main_quit())
    win.show_all()
    t_fenetre = time.perf_counter()
    r = {"import_s": t_import - t0, "fenetre_s": t_fenetre - t_import, "pages_ms": {}}
    onglet = win.current_tab()
    etat = {"page": None, "debut": 0.0, "reste": list(pages)}

    def fin():
        r["memoire_mo"] = _memoire_mo(os.getpid())
        # Repos mesuré sur une page vide : seul compte ce qui tourne dans le navigateur lui-même,
        # pas les animations de la dernière page.
        onglet.webview.disconnect_by_func(charge)
        onglet.load("about:blank")

        def debut_repos():
            c0 = _cpu_par_processus(os.getpid())

            def repos():
                c1 = _cpu_par_processus(os.getpid())
                detail = {n: round((c1[n] - c0.get(n, 0)) / REPOS * 100, 1) for n in c1}
                r["repos_cpu_pct"] = round(sum(detail.values()), 2)
                r["repos_detail"] = {n: v for n, v in detail.items() if v >= .5}
                r["processus"] = len(_arbre(os.getpid()))
                Path(sortie).write_text(json.dumps(r))
                win.destroy()
                return False
            GLib.timeout_add(int(REPOS * 1000), repos)
            return False
        GLib.timeout_add(1500, debut_repos)

    def suivante():
        if not etat["reste"]:
            fin()
            return False
        etat["page"] = etat["reste"].pop(0)
        etat["debut"] = time.perf_counter()
        onglet.load(etat["page"])
        return False

    def charge(_vue, evenement):
        if evenement != WebKit2.LoadEvent.FINISHED:
            return
        maintenant = time.perf_counter()
        if etat["page"] is None:  # première page, ouverte par le navigateur lui-même
            r["premiere_page_s"] = maintenant - t0
            r["premiere_page"] = onglet.uri if hasattr(onglet, "uri") else ""
        else:
            r["pages_ms"][etat["page"]] = round((maintenant - etat["debut"]) * 1000, 1)
        GLib.timeout_add(300, suivante)  # laisse la page se poser avant la suivante

    onglet.webview.connect("load-changed", charge)

    def securite():  # une page qui ne finit jamais : on note et on arrête
        r["erreur"] = f"délai dépassé sur {etat['page']}"
        Path(sortie).write_text(json.dumps(r))
        Gtk.main_quit()
        return False
    GLib.timeout_add_seconds(120, securite)
    Gtk.main()


# --------------------------------------------------------------------------------------------
# Côté mesure : lance les passages, résume, compare et enregistre.
# --------------------------------------------------------------------------------------------
def ecran_virtuel():
    """Démarre Xephyr sur un numéro d'écran libre ; renvoie (processus, DISPLAY)."""
    if not shutil.which("Xephyr"):
        return None, None
    for n in range(90, 100):
        if not Path(f"/tmp/.X11-unix/X{n}").exists():
            p = subprocess.Popen(["Xephyr", f":{n}", "-screen", "1280x800", "-nolisten", "tcp",
                                  "-title", "Mesure Private Browser"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for _ in range(50):
                if Path(f"/tmp/.X11-unix/X{n}").exists():
                    return p, f":{n}"
                time.sleep(0.1)
            p.terminate()
    return None, None


def passage(profil, affichage, pages):
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
        sortie = f.name
    env = dict(os.environ, PRIVATE_BROWSER_HOME=str(profil), DISPLAY=affichage, NO_AT_BRIDGE="1")
    try:
        subprocess.run([sys.executable, __file__, "--enfant", sortie, "--pages", ",".join(pages)],
                       env=env, cwd=str(RACINE), timeout=240,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        texte = Path(sortie).read_text()
        return json.loads(texte) if texte else {"erreur": "aucune mesure (plantage ?)"}
    except subprocess.TimeoutExpired:
        return {"erreur": "le navigateur ne s'est pas fermé"}
    finally:
        Path(sortie).unlink(missing_ok=True)


def resumer(mesures):
    bons = [m for m in mesures if "erreur" not in m]
    if not bons:
        return {}
    med = lambda cle: round(statistics.median(m[cle] for m in bons), 3)
    pages = sorted({p for m in bons for p in m["pages_ms"]})
    r = {
        "demarrage_import_s": med("import_s"),
        "demarrage_fenetre_s": med("fenetre_s"),
        "demarrage_premiere_page_s": med("premiere_page_s"),
        "pages_ms": {p: round(statistics.median(m["pages_ms"][p] for m in bons if p in m["pages_ms"]), 1)
                     for p in pages},
        "memoire_mo": med("memoire_mo"),
        "repos_cpu_pct": med("repos_cpu_pct"),
        "processus": int(med("processus")),
    }
    r["pages_total_ms"] = round(sum(r["pages_ms"].values()), 1)
    return r


def comparer(actuel, ref):
    """Lignes (nom, référence, actuel, écart %, alerte)."""
    lignes = []

    def ajoute(nom, a, b, absolu=0.0):
        ecart = (b - a) / a if a else 0.0
        # écart minuscule en valeur absolue : pas d'alerte (bruit de mesure)
        lignes.append((nom, a, b, ecart * 100, ecart > SEUIL and (b - a) > absolu))
    for cle, absolu in (("demarrage_import_s", .05), ("demarrage_fenetre_s", .05),
                        ("demarrage_premiere_page_s", .1), ("pages_total_ms", 50),
                        ("memoire_mo", 15), ("repos_cpu_pct", .5)):
        if cle in ref and cle in actuel:
            ajoute(cle, ref[cle], actuel[cle], absolu)
    for p, v in actuel.get("pages_ms", {}).items():
        if p in ref.get("pages_ms", {}):
            ajoute(p, ref["pages_ms"][p], v, 30)
    return lignes


def version_git():
    try:
        h = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=RACINE,
                           capture_output=True, text=True).stdout.strip()
        sale = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=RACINE,
                              capture_output=True, text=True).stdout.strip()
        return h + ("+modifs" if sale else "")
    except OSError:
        return "?"


def principal():
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("--passages", type=int, default=5)
    a.add_argument("--reference", action="store_true", help="enregistrer comme référence")
    a.add_argument("--ecran-reel", action="store_true", help="ouvrir sur l'écran actuel")
    a.add_argument("--pages", default=",".join(PAGES))
    a.add_argument("--enfant", help=argparse.SUPPRESS)
    o = a.parse_args()
    pages = [p for p in o.pages.split(",") if p]
    if o.enfant:
        return enfant(o.enfant, pages)

    xephyr, affichage = (None, os.environ.get("DISPLAY", ":0")) if o.ecran_reel else ecran_virtuel()
    if not affichage:
        sys.exit("Xephyr introuvable : installe xserver-xephyr ou lance avec --ecran-reel")
    profil = Path(tempfile.mkdtemp(prefix="pb-mesure-"))
    mesures = []
    try:
        print(f"Profil temporaire : {profil}\nÉcran : {affichage}")
        print("Passage d'échauffement (profil neuf, non compté)…")
        echauffement = passage(profil, affichage, pages)
        if "erreur" in echauffement:
            print("  ⚠", echauffement["erreur"])
        for i in range(o.passages):
            m = passage(profil, affichage, pages)
            mesures.append(m)
            print(f"Passage {i + 1}/{o.passages} : " + (f"⚠ {m['erreur']}" if "erreur" in m else
                  f"démarrage {m['premiere_page_s']:.2f} s, mémoire {m['memoire_mo']} Mo"))
    finally:
        if xephyr:
            xephyr.terminate()
        shutil.rmtree(profil, ignore_errors=True)

    r = resumer(mesures)
    if not r:
        sys.exit("Aucune mesure valable.")
    r.update(date=datetime.now().isoformat(timespec="seconds"), version=version_git(),
             passages=len([m for m in mesures if "erreur" not in m]), pages_testees=pages)
    DOSSIER.mkdir(exist_ok=True)
    with open(DOSSIER / "historique.jsonl", "a") as f:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")

    print(f"\nRésultats (médianes de {r['passages']} passages) — version {r['version']}")
    print(f"  Chargement du code     {r['demarrage_import_s']:.2f} s")
    print(f"  Construction fenêtre   {r['demarrage_fenetre_s']:.2f} s")
    print(f"  Première page affichée {r['demarrage_premiere_page_s']:.2f} s")
    print(f"  Mémoire                {r['memoire_mo']} Mo ({r['processus']} processus)")
    print(f"  CPU au repos           {r['repos_cpu_pct']} %")
    detail = mesures[-1].get("repos_detail") or {}
    if detail:
        print("    dont " + ", ".join(f"{n} {v} %" for n, v in sorted(detail.items(), key=lambda x: -x[1])))
    print(f"  Pages internes         {r['pages_total_ms']:.0f} ms au total")
    for p, v in r["pages_ms"].items():
        print(f"    {p:16} {v:7.0f} ms")

    ref_f = DOSSIER / "reference.json"
    if o.reference:
        ref_f.write_text(json.dumps(r, ensure_ascii=False, indent=2))
        print(f"\nRéférence enregistrée : {ref_f}")
        return 0
    if not ref_f.exists():
        print("\nPas encore de référence : relance avec --reference pour en enregistrer une.")
        return 0
    ref = json.loads(ref_f.read_text())
    lignes = comparer(r, ref)
    print(f"\nComparaison avec la référence du {ref['date']} ({ref['version']}) :")
    alertes = 0
    for nom, avant, apres, ecart, alerte in lignes:
        alertes += alerte
        print(f"  {'⚠' if alerte else ' '} {nom:28} {avant:9.2f} → {apres:9.2f}  ({ecart:+.0f} %)")
    print(f"\n{alertes} dégradation(s) au-delà de +{SEUIL * 100:.0f} %." if alertes else
          "\nAucune dégradation notable.")
    return 1 if alertes else 0


if __name__ == "__main__":
    sys.exit(principal())
