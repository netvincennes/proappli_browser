#!/bin/bash
# Vraie frappe au clavier (événements de macOS) dans la barre d'adresse et dans une page.
#   test_clavier.sh APPLICATION DOSSIER_DES_CAPTURES
app=$1; shots=$2; mkdir -p "$shots"; work=$(mktemp -d); cd "$work" || exit 2
echo '<title>Essai</title><body style="margin:0"><input id=i autofocus style="font-size:40px;width:95%;height:300px" oninput="fetch(`/tape?`+encodeURIComponent(this.value))">' > page.html
# http:// explicite : sans lui, le navigateur choisit https
python3 -u -c "import http.server, socket; socket.getfqdn = lambda n='': n; http.server.ThreadingHTTPServer(('127.0.0.1', 8124), http.server.SimpleHTTPRequestHandler).serve_forever()" > web.log 2>&1 &
srv=$!
key() { osascript -e "tell application \"System Events\" to $1" || echo "osascript refusé : $1"; }
bad=0
seen() { for _ in $(seq 20); do grep -qF "$1" web.log && { echo "OK $2"; return; }; sleep 0.5; done; echo "ECHEC $2"; bad=1; screencapture -x "$shots/$3.png"; }
until curl -s -o /dev/null http://127.0.0.1:8124/pret; do sleep 0.3; done
open -a "$app" "http://127.0.0.1:8124/page.html"
for _ in $(seq 60); do grep -q "GET /page.html" web.log && break; sleep 0.5; done
sleep 4
front=$(osascript -e 'tell application "System Events" to get name of first process whose frontmost is true')
if [ "$front" = PrivateBrowser ]; then echo "OK au premier plan dès l'ouverture"; else echo "ECHEC au premier plan : $front"; bad=1; fi
key 'keystroke "l" using command down'; sleep 0.5
key 'keystroke "http://127.0.0.1:8124/adresse"'; sleep 0.5; key 'key code 36'
seen 'GET /adresse' "frappe dans la barre d'adresse" adresse
printf 'http://127.0.0.1:8124/page.html?2' | pbcopy
key 'keystroke "l" using command down'; sleep 0.5; key 'keystroke "v" using command down'; sleep 0.5; key 'key code 36'
seen 'GET /page.html?2' 'collage dans la barre d’adresse' collage
sleep 2
key 'keystroke "bonjour"'
seen 'GET /tape?bonjour' 'frappe dans un champ de page' page
screencapture -x "$shots/fin.png"
grep -E "tape|adresse" web.log | tail -5
pkill -x PrivateBrowser; kill $srv
exit $bad
