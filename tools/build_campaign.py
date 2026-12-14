#!/usr/bin/env python3
"""Construit la page campagne à partir du moteur du jeu local et du pack de niveaux.

    python3 tools/build_campaign.py

Entrées :
    data/games/play-minitanks.html      moteur d'origine (graphismes, explosions, IA, sons)
    data/games/levels/world1.json       niveaux (format du pack 158)

Sortie :
    packaging/proappli/_play/minitanks/campaign.html

Le script applique des remplacements exacts et échoue si l'un d'eux ne s'applique pas,
pour éviter de produire silencieusement une page cassée.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / 'data/games/play-minitanks.html'
LEVELS = ROOT / 'data/games/levels/tank_levels.fixed.json'
WORLD1_FALLBACK = ROOT / 'data/games/levels/world1.json'
OUT = ROOT / 'packaging/proappli/_play/minitanks/campaign.html'

THEMES = {
    'Anneaux géométriques': 'usine',
    'Village': 'ville',
    'Forêt': 'foret',
    'Couloirs piégés': 'usine',
    'Diamant': 'banquise',
    'Rivière et ponts': 'desert',
    'Forteresse (clé, interrupteur)': 'ville',
    'Salle des miroirs': 'usine',
    'Boss : le Colosse': 'ville',
}

# Caractère du pack -> type d'ennemi du moteur (n char, s éclaireur, h lourd, a artilleur)
ENEMY_TYPE = {
    '1': 'n', '2': 's', '3': 'h', '4': 'a', '5': 'h', '6': 'a',
    '7': 'a', '8': 's', '9': 'h', 'm': 'n', 'g': 's', 'a': 'a', 'b': 'h',
}

EXTRA_JS = r'''
/* ===== TERRAIN, PIÈGES ET OBJECTIFS (pack 158 niveaux) ===== */
function terrainSpeed(t){
 const c=tileAt(Math.floor(t.x/T),Math.floor(t.y/T));
 if(c===MUD)return .62;
 if(c===ICE)return 1.18;
 return 1;
}

function hurt(d){
 if(player.invulnerable>0)return;
 health-=d;
 player.invulnerable=.25;
 shake=Math.max(shake,3);
 sound(120,.12,"square",.05,.5);
 if(health<=0)endGame();
}

function openDoors(){
 if(!doors.length)return;
 for(const i of doors)grid[i]=FLOOR;
 doors=[];fieldDirty=true;
 sound(320,.25,"triangle",.05);
 ring(player.x,player.y,"#9ad8ff",60);
}

function updateHazards(dt){
 const px=player.x,py=player.y;
 const ci=idx(Math.floor(px/T),Math.floor(py/T));
 const ct=grid[ci];
 if(ct===LAVA)hurt(16*dt);
 if(ct===FRAGILE){grid[ci]=WATER;fieldDirty=true;burst(px,py,"#8a6a45",10,110);}

 for(const h of hazards){
  if(!h.alive)continue;
  if(h.type==="mine"){
   if(Math.hypot(px-h.x,py-h.y)<h.r+player.r*.55){
    h.alive=false;
    burst(h.x,h.y,"#ffb347",26,240);ring(h.x,h.y,"#ffe0a0",60);
    shake=Math.max(shake,10);sound(85,.4,"sawtooth",.06,.3);
    player.invulnerable=0;hurt(24);
   }
  }else if(h.type==="fire"){
   h.phase=(h.phase+dt*.5)%1;
   if(h.phase<.45&&Math.hypot(px-h.x,py-h.y)<T*.72)hurt(16*dt);
  }else if(h.type==="fence"){
   if(Math.hypot(px-h.x,py-h.y)<T*.6)hurt(12*dt);
  }
 }

 for(let i=keyItems.length-1;i>=0;i--){
  const k=keyItems[i];
  if(Math.hypot(px-k.x,py-k.y)<T*.55){
   keyItems.splice(i,1);
   burst(k.x,k.y,"#ffe066",12,130);
   sound(880,.12,"sine",.05);
   if(!keyItems.length)openDoors();
  }
 }

 for(let i=switches.length-1;i>=0;i--){
  const s=switches[i];
  const hit=bullets.find(b=>b.owner==="player"&&Math.hypot(b.x-s.x,b.y-s.y)<14);
  if(hit){
   hit.life=0;
   switches.splice(i,1);
   burst(s.x,s.y,"#5ad0a0",12,140);
   openDoors();
  }
 }
}

function escS(v){
 return String(v==null?"":v).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
}

function renderTopScores(){
 const el=document.getElementById("scorepanel");
 if(!el||!window.PBGames)return;
 PBGames.Scores.top("minitanks",{best:5}).then(rows=>{
  if(!rows.length){el.innerHTML='<div style="color:#8fa0ab;font-size:12px">Aucun score signé pour l’instant.</div>';return}
  el.innerHTML='<div style="font-size:11px;letter-spacing:.06em;color:#8fa0ab;text-transform:uppercase;margin-bottom:6px">Meilleurs scores</div>'
   +rows.map((r,i)=>'<div style="display:flex;align-items:center;gap:8px;padding:3px 0;justify-content:center">'
     +'<span style="width:14px;color:#8fa0ab;font-size:12px">'+(i+1)+'</span>'
     +PBGames.avatarHtml(r.pubkey,{picture:r.picture||"",size:24})
     +'<span style="display:flex;flex-direction:column;line-height:1.1;text-align:left;min-width:110px">'
       +'<b style="font-size:13px">'+escS(r.name||"Joueur")+'</b>'
       +'<span style="font-size:10px;color:#8fa0ab;font-family:ui-monospace,monospace">'+escS(PBGames.npubShort(r.npub))+'</span>'
     +'</span>'
     +'<b style="margin-left:auto;font-variant-numeric:tabular-nums">'+r.score+'</b>'
   +'</div>').join('');
 }).catch(()=>{});
}

function drawExtra(){
 for(let r=0;r<ROWS;r++)for(let c=0;c<COLS;c++){
  const t=grid[idx(c,r)],x=c*T,y=r*T;
  if(t===MUD){
   ctx.fillStyle="#4b3a24";ctx.fillRect(x,y,T,T);
   ctx.fillStyle="rgba(130,102,64,.5)";ctx.fillRect(x+4,y+7,T-8,4);ctx.fillRect(x+9,y+20,T-18,4);
  }else if(t===ICE){
   ctx.fillStyle="#bfe3f2";ctx.fillRect(x,y,T,T);
   ctx.fillStyle="rgba(255,255,255,.65)";ctx.fillRect(x+3,y+3,T-6,3);
   ctx.fillStyle="rgba(120,180,210,.35)";ctx.fillRect(x+6,y+16,T-12,3);
  }else if(t===LAVA){
   ctx.fillStyle="#b8391a";ctx.fillRect(x,y,T,T);
   ctx.fillStyle="rgba(255,"+(150+40*Math.sin(clock*4+c))+",60,.75)";
   ctx.fillRect(x+2,y+5,T-4,6);ctx.fillRect(x+7,y+21,T-14,6);
  }else if(t===FRAGILE){
   ctx.fillStyle="#8a6a45";ctx.fillRect(x,y,T,T);
   ctx.strokeStyle="#5b4430";ctx.lineWidth=3;
   for(let k=6;k<T;k+=11){ctx.beginPath();ctx.moveTo(x+k,y+2);ctx.lineTo(x+k,y+T-2);ctx.stroke()}
  }else if(t===DOOR){
   ctx.fillStyle="#4c525a";ctx.fillRect(x,y,T,T);
   ctx.fillStyle="#8d949c";ctx.fillRect(x+4,y+4,T-8,T-8);
   ctx.fillStyle="#ffd166";ctx.beginPath();ctx.arc(x+T/2,y+T/2,4,0,TAU);ctx.fill();
  }
 }
 for(const h of hazards){
  if(!h.alive)continue;
  if(h.type==="mine"){
   ctx.fillStyle="#22262a";ctx.beginPath();ctx.arc(h.x,h.y,7,0,TAU);ctx.fill();
   ctx.fillStyle=(Math.floor(clock*4)%2)?"#ff5a3c":"#ffb347";
   ctx.beginPath();ctx.arc(h.x,h.y,3,0,TAU);ctx.fill();
  }else if(h.type==="fire"){
   const on=h.phase<.45;
   ctx.fillStyle=on?"rgba(255,140,50,.85)":"rgba(120,50,20,.35)";
   ctx.beginPath();ctx.arc(h.x,h.y,T*.42,0,TAU);ctx.fill();
   if(on){ctx.fillStyle="rgba(255,225,140,.85)";ctx.beginPath();ctx.arc(h.x,h.y,T*.2,0,TAU);ctx.fill()}
  }else if(h.type==="fence"){
   ctx.fillStyle="rgba(220,60,50,.7)";
   ctx.fillRect(h.x-3,h.y-T*.42,6,T*.84);ctx.fillRect(h.x-T*.42,h.y-3,T*.84,6);
  }
 }
 for(const k of keyItems){
  ctx.fillStyle="#ffd166";ctx.beginPath();ctx.arc(k.x,k.y-2,6,0,TAU);ctx.fill();
  ctx.fillStyle="#8a6a00";ctx.fillRect(k.x-1.5,k.y+2,3,8);
 }
 for(const s of switches){
  ctx.fillStyle="#5ad0a0";ctx.fillRect(s.x-8,s.y-8,16,16);
  ctx.fillStyle="#0d3b2a";ctx.fillRect(s.x-3,s.y-3,6,6);
 }
}
'''


def js_level(lvl: dict) -> str:
    scene = lvl.get('scene', 'Niveau')
    theme = THEMES.get(scene, 'usine')
    enemies = ''.join(ENEMY_TYPE[c] for row in lvl['grille'] for c in row if c in ENEMY_TYPE)
    name = f"{lvl.get('id','?')} · {scene}"
    rows = ',\n'.join('"%s"' % r.replace('\\', '\\\\').replace('"', '\\"') for r in lvl['grille'])
    return ('{name:"%s",theme:"%s",enemies:"%s",hint:"%s",map:[\n%s]}'
            % (name, theme, enemies, lvl.get('indice', '').replace('"', "'"), rows))


def replace_once(text: str, old: str, new: str, label: str) -> str:
    if old not in text:
        raise SystemExit(f'patch introuvable : {label}')
    if text.count(old) != 1:
        raise SystemExit(f'patch ambigu ({text.count(old)} occurrences) : {label}')
    return text.replace(old, new, 1)


def main() -> int:
    html = SRC.read_text(encoding='utf-8')
    src_levels = LEVELS if LEVELS.exists() else WORLD1_FALLBACK
    data = json.loads(src_levels.read_text(encoding='utf-8'))
    levels = [l for l in data['niveaux'] if l.get('mode') == 'Campagne']
    levels.sort(key=lambda l: l.get('id', ''))

    html = replace_once(
        html,
        '<script>\n(()=>{',
        '<script src="../sdk/pbgames.js?v=1.3.0"></script>\n<script>\n(()=>{',
        'SDK des scores')

    html = replace_once(
        html,
        'const T=40, COLS=20, ROWS=13, WW=COLS*T, WH=ROWS*T;   // carte fixe 20x13 tuiles',
        'const T=38, COLS=21, ROWS=13, WW=COLS*T, WH=ROWS*T;   // pack 158 niveaux : 21x13 tuiles',
        'dimensions')

    # Difficulté réglable (facile / normal / difficile)
    html = replace_once(
        html,
        'const AIM_ASSIST=true;     // la tourelle se verrouille sur l\'ennemi visible le plus proche dans l\'axe\n'
        'const ASSIST_CONE=0.5;     // demi-angle du cône de verrouillage en mouvement (rad, ~28°)\n'
        'const AUTO_TARGET_IDLE=true; // à l\'arrêt, la tourelle vise d\'elle-même l\'ennemi visible le plus proche',
        '''let AIM_ASSIST=true;
let ASSIST_CONE=0.5;
let AUTO_TARGET_IDLE=true;

/* ===== DIFFICULTÉ ===== */
const DIFFS={
 facile:   {label:"Facile",   dmg:.8, cd:1.10, spawn:1.1, maxBase:2, maxStep:3,   heal:25, invuln:.45, cone:.50, idle:true,  bspd:.95, ehp:1    },
 normal:   {label:"Normal",   dmg:1.4, cd:0.80, spawn:.8,  maxBase:3, maxStep:2.5, heal:18, invuln:.30, cone:.38, idle:true,  bspd:1.05, ehp:1    },
 difficile:{label:"Difficile",dmg:2.0, cd:0.62, spawn:.55, maxBase:4, maxStep:2,   heal:10, invuln:.18, cone:.26, idle:false, bspd:1.15, ehp:1.15 }
};
let D=DIFFS.normal, difficulty="normal";
let DMG_MUL=D.dmg, INVULN=D.invuln, CD_MUL=D.cd, SPAWN_GAP=D.spawn, BSPD=D.bspd, EHP=D.ehp;
function setDifficulty(k){
 difficulty=DIFFS[k]?k:"normal"; D=DIFFS[difficulty];
 DMG_MUL=D.dmg; INVULN=D.invuln; CD_MUL=D.cd; SPAWN_GAP=D.spawn; BSPD=D.bspd; EHP=D.ehp;
 ASSIST_CONE=D.cone; AUTO_TARGET_IDLE=D.idle;
 try{localStorage.setItem("minitanks.difficulty",difficulty)}catch(e){}
}
try{setDifficulty(localStorage.getItem("minitanks.difficulty")||"normal")}catch(e){setDifficulty("normal")}''',
        'difficulté')

    html = replace_once(
        html,
        'const FLOOR=0,BRICK=1,STEEL=2,WATER=3,BUSH=4;\n'
        'const CHARS={".":FLOOR,"#":BRICK,"X":STEEL,"~":WATER,"B":BUSH,"E":FLOOR,"P":FLOOR};',
        'const FLOOR=0,BRICK=1,STEEL=2,WATER=3,BUSH=4,MUD=5,ICE=6,LAVA=7,FRAGILE=8,DOOR=9;\n'
        'const CHARS={".":FLOOR,"#":STEEL,"B":BRICK,"W":WATER,"G":BUSH,"M":MUD,"I":ICE,"L":LAVA,\n'
        ' "P":FRAGILE,"O":FLOOR,"F":FLOOR,"R":FLOOR,"U":STEEL,"D":DOOR,"K":FLOOR,"S":FLOOR,\n'
        ' "X":BRICK,"Z":STEEL,"T":FLOOR,"Y":FLOOR,"/":STEEL,"\\\\":STEEL,"H":STEEL,"C":FLOOR,\n'
        ' "N":FLOOR,"@":FLOOR,"&":FLOOR};',
        'tuiles')

    html = replace_once(
        html,
        'const tankSolid=t=>t===BRICK||t===STEEL||t===WATER;\n'
        'const shotSolid=t=>t===BRICK||t===STEEL;',
        'const tankSolid=t=>t===BRICK||t===STEEL||t===WATER||t===DOOR;\n'
        'const shotSolid=t=>t===BRICK||t===STEEL||t===DOOR;',
        'collisions')

    html = replace_once(
        html,
        'let spawns=[],queue=[],spawnTimer=0,theme=THEMES.foret,levelDef=null;',
        'let spawns=[],queue=[],spawnTimer=0,theme=THEMES.foret,levelDef=null;\n'
        'let hazards=[],doors=[],switches=[],keyItems=[];',
        'globals')

    old_load = '''function loadMap(def){
 const rows=expandRows(def.map);
 grid.fill(STEEL);brickHp.fill(0);spawns=[];
 const ps=[];
 for(let r=0;r<11;r++)for(let c=0;c<18;c++){
  const ch=rows[r][c],C=c+1,R=r+1,t=CHARS[ch]??FLOOR;
  grid[idx(C,R)]=t;
  if(t===BRICK)brickHp[idx(C,R)]=BRICK_HP;
  if(ch==="E")spawns.push(idx(C,R));
  if(ch==="P")ps.push(center(idx(C,R)));
 }
 theme=THEMES[def.theme]||THEMES.foret;
 const px=ps.reduce((s,p)=>s+p.x,0)/ps.length,py=ps.reduce((s,p)=>s+p.y,0)/ps.length;
 return {x:px,y:py};
}'''
    new_load = '''function loadMap(def){
 grid.fill(STEEL);brickHp.fill(0);spawns=[];hazards=[];doors=[];switches=[];keyItems=[];
 const ps=[];
 for(let r=0;r<ROWS;r++)for(let c=0;c<COLS;c++){
  const ch=(def.map[r]||"")[c]||".";
  let t=CHARS[ch]??FLOOR;
  if(ch==="X")t=BRICK;
  const i=idx(c,r);
  grid[i]=t;
  if(t===BRICK)brickHp[i]=BRICK_HP;
  if(t===DOOR)doors.push(i);
  if(ch==="O")hazards.push({type:"mine",x:(c+.5)*T,y:(r+.5)*T,r:13,alive:true});
  if(ch==="F")hazards.push({type:"fire",x:(c+.5)*T,y:(r+.5)*T,phase:Math.random(),alive:true});
  if(ch==="R")hazards.push({type:"fence",x:(c+.5)*T,y:(r+.5)*T,alive:true});
  if(ch==="K")keyItems.push({x:(c+.5)*T,y:(r+.5)*T});
  if(ch==="S")switches.push({x:(c+.5)*T,y:(r+.5)*T});
  if("123456789mgab".includes(ch)||ch==="E")spawns.push(i);
  if(ch==="@"||ch==="&")ps.push(center(i));
 }
 theme=THEMES[def.theme]||THEMES.foret;
 const px=ps.length?ps.reduce((s,p)=>s+p.x,0)/ps.length:WW/2;
 const py=ps.length?ps.reduce((s,p)=>s+p.y,0)/ps.length:WH-T;
 return {x:px,y:py};
}'''
    html = replace_once(html, old_load, new_load, 'loadMap')

    html = replace_once(
        html,
        'const step=PLAYER_SPEED*dt,ox=player.x,oy=player.y;',
        'const step=PLAYER_SPEED*terrainSpeed(player)*dt,ox=player.x,oy=player.y;',
        'vitesse selon terrain')

    html = replace_once(
        html,
        ' health-=dmg;player.invulnerable=.45;shake=Math.max(shake,7);',
        ' health-=dmg*DMG_MUL;player.invulnerable=INVULN;shake=Math.max(shake,7);',
        'dégâts subis')

    html = replace_once(
        html,
        'function maxActive(){return Math.min(5,2+Math.floor(level/3))}',
        'function maxActive(){return Math.min(8,Math.round(D.maxBase+level/D.maxStep))}',
        'ennemis simultanés')

    html = replace_once(
        html,
        '  speed:tp.speed*(1+Math.min(.35,lv*.03)),\n  cdMul:Math.max(.55,1-lv*.035),',
        '  speed:tp.speed*(1+Math.min(.35,lv*.03)),\n  hp:Math.max(1,Math.round(tp.hp*EHP)),\n  cdMul:Math.max(.5,1-lv*.035)*CD_MUL,',
        'stats ennemies')

    html = replace_once(html, 'spawnTimer=1;else spawnTimer=.3', 'spawnTimer=SPAWN_GAP;else spawnTimer=.3', 'cadence de spawn')
    html = replace_once(html, 'health=Math.min(100,health+25);', 'health=Math.min(100,health+D.heal);', 'soin entre niveaux')
    html = replace_once(html, 'sp=isPlayer?460:tp.bs', 'sp=isPlayer?460:tp.bs*BSPD', 'vitesse des obus ennemis')

    html = replace_once(
        html,
        '/* ================== BOUCLE ================== */',
        EXTRA_JS + '\n/* ================== BOUCLE ================== */',
        'ajout du code terrain')

    html = replace_once(
        html,
        ' updatePlayer(dt);\n if(!running)return;',
        ' updatePlayer(dt);\n if(!running)return;\n updateHazards(dt);\n if(!running)return;',
        'appel updateHazards')

    html = replace_once(html, ' drawTiles();\n', ' drawTiles();drawExtra();\n', 'appel drawExtra')

    html = replace_once(
        html,
        ''' const done=levelDef.name;
 level++;
 health=Math.min(100,health+D.heal);
 updateHud();
 showIntro(`<p>« ${done} » nettoyé ! Bonus +${bonus}</p>`);''',
        ''' const done=levelDef.name;
 level++;
 health=Math.min(100,health+D.heal);
 saveProgress(level);
 updateHud();
 if(level>LEVELS.length){
  inGame=false;
  showMessage(`<h1>MONDE 1 TERMINÉ</h1><p>Tous les niveaux de cette série sont nettoyés.<br>Bonus +${bonus}</p>`,"REJOUER",()=>{level=1;startGame()});
  return;
 }
 showIntro(`<p>« ${done} » nettoyé ! Bonus +${bonus}</p>`);''',
        'fin de série')

    html = replace_once(
        html,
        ' level=1;score=0;health=100;keys={};inGame=true;paused=false;',
        ' level=savedLevel();score=0;health=100;keys={};inGame=true;paused=false;',
        'reprise de progression')

    # Progression locale
    html = replace_once(
        html,
        'function getLevelDef(n){return n<=LEVELS.length?LEVELS[n-1]:generateLevel(n)}',
        '''function saveProgress(n){try{localStorage.setItem("minitanks.campaign",String(n))}catch(e){}}
function savedLevel(){
 try{return Math.max(1,Math.min(LEVELS.length,+localStorage.getItem("minitanks.campaign")||1))}catch(e){return 1}
}
function getLevelDef(n){return LEVELS[Math.max(0,Math.min(LEVELS.length-1,n-1))]}''',
        'sauvegarde')

    # Injection des niveaux
    start = html.index('/*LEVELS*/')
    end = html.index('\n];', start) + len('\n];')
    body = '/*LEVELS*/\nconst LEVELS=[\n' + ',\n'.join(js_level(l) for l in levels) + '\n];'
    html = html[:start] + body + html[end:]

    html = replace_once(
        html,
        ' <p style="font-size:13px;color:#aaa">Meilleur score : ${best}</p>',
        ' <div class="diffrow"><label for="diffsel">Difficulté</label>'
        '<select id="diffsel">'
        '<option value="facile">Facile</option>'
        '<option value="normal">Normal</option>'
        '<option value="difficile">Difficile</option>'
        '</select></div>'
        ' <div id="scorepanel" style="margin:10px auto 0;max-width:320px"></div>'
        ' <p style="font-size:13px;color:#aaa">Meilleur score : ${best}</p>',
        'sélecteur de difficulté')

    html = replace_once(
        html,
        '${rotateHint()}`,"JOUER",startGame);',
        '${rotateHint()}`,"JOUER",startGame);\n'
        '(function(){const s=$("diffsel");if(s){s.value=difficulty;s.addEventListener("change",()=>setDifficulty(s.value))}})();\n'
        'setTimeout(renderTopScores,30);',
        'liaison du sélecteur')

    html = replace_once(
        html,
        ' showMessage(`<h1>NIVEAU ${level}</h1><h2>${levelDef.name}</h2>${extra}<div class="legend">${enemySummary(levelDef.enemies)}</div>${rotateHint()}`,',
        ' showMessage(`<h1>NIVEAU ${level}</h1><h2>${levelDef.name}</h2>'
        '${levelDef.hint?`<p style="font-size:13px;color:#b9c6cf;max-width:520px;margin:6px auto 10px">${levelDef.hint}</p>`:""}'
        '${extra}<div class="legend">${enemySummary(levelDef.enemies)}</div>'
        '<p style="font-size:12px;color:#8fa0ab;margin-top:8px">Difficulté : ${D.label}</p>'
        '<div id="scorepanel" style="margin:10px auto 0;max-width:320px"></div>${rotateHint()}`,',
        'intro : indice et difficulté')

    html = replace_once(
        html,
        '  "GO !",()=>{running=true;lastTime=performance.now();sound(500,.12,"sine",.05)});',
        '  "GO !",()=>{running=true;lastTime=performance.now();sound(500,.12,"sine",.05)});\n'
        ' setTimeout(renderTopScores,30);',
        'intro : mur des scores')

    # Accroche de diagnostic (tests et dépannage, comme __mt côté multijoueur)
    html = replace_once(
        html,
        'requestAnimationFrame(loop);\n})();',
        '''requestAnimationFrame(loop);

window.__campaign={
 get level(){return level}, get levelDef(){return levelDef}, get enemies(){return enemies},
 get player(){return player}, get health(){return health}, get running(){return running},
 get hazards(){return hazards}, get doors(){return doors}, get keyItems(){return keyItems},
 get switches(){return switches}, get grid(){return grid}, get bullets(){return bullets},
 get levels(){return LEVELS.length},
 newLevel, startGame, fire, updateHazards, idx, center, COLS, ROWS, MUD, ICE, LAVA, FRAGILE, DOOR, WATER,
 play(){ if(msgAction) msgAction(); },
 setLevel(n){ level=n; newLevel(); },
 setDifficulty, damagePlayer, maxActive,
 get difficulty(){ return difficulty; },
 get dmg(){ return DMG_MUL; },
 get invuln(){ return INVULN; },
 get cone(){ return ASSIST_CONE; }
};
})();''',
        'accroche de diagnostic')

    # Titre + mention
    html = html.replace('<title>Mini Tanks — 10 niveaux, 10 armes, 2 joueurs</title>',
                        '<title>Mini Tanks — campagne (monde 1)</title>', 1)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(html, encoding='utf-8')
    print(f'{OUT.relative_to(ROOT)} : {len(levels)} niveaux, {len(html)//1024} Ko')
    return 0


if __name__ == '__main__':
    sys.exit(main())
