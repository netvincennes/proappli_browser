<?php
declare(strict_types=1);
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
header('X-Content-Type-Options: nosniff');
header('Access-Control-Allow-Origin: *');

/**
 * Rooms + relais pour les petits jeux (polling PHP, sans WebSocket).
 *
 * Un seul fichier par room : rooms/<CODE>.json
 *   { created, max, players: { pid: {seen, name, pubkey} }, messages: [...] }
 *
 * Actions (POST, x-www-form-urlencoded) :
 *   create  pid, name            -> { ok, code, max }
 *   join    code, pid, name      -> { ok, players, host, max }
 *   poll    code, pid, since     -> { ok, messages, players, host, max, last }
 *   post    code, pid, data      -> { ok, id }
 *   leave   code, pid            -> { ok }
 *   list                         -> { ok, rooms: [{code, players, max, created, names}] }
 */

const MAX_PLAYERS = 4;      // 4 joueurs par room (Riichi)
const STALE_SEC   = 30;     // un joueur sans nouvelles depuis 30 s est retiré
const ROOM_TTL    = 21600;  // une room vide est supprimée après 6 h
const MAX_MESSAGES = 60;
const MAX_DATA    = 8000;

$ROOM_DIR = __DIR__ . '/rooms';
if (!is_dir($ROOM_DIR)) { @mkdir($ROOM_DIR, 0770, true); }

function out(array $data, int $status = 200): void {
    http_response_code($status);
    echo json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}

function clean_code(string $c): string {
    $c = strtoupper((string)preg_replace('/[^A-Za-z0-9]/', '', $c));
    return preg_match('/^[A-Z0-9]{6}$/', $c) ? $c : '';
}

function clean_pid(string $p): string {
    $p = strtolower((string)preg_replace('/[^a-f0-9]/i', '', $p));
    return preg_match('/^[a-f0-9]{6,32}$/', $p) ? $p : '';
}

function clean_pubkey(string $p): string {
    $p = strtolower(trim($p));
    return preg_match('/^[a-f0-9]{64}$/', $p) ? $p : '';
}

function clean_picture(string $u): string {
    $u = trim($u);
    if (strlen($u) > 300) $u = substr($u, 0, 300);
    return preg_match('#^https?://#i', $u) ? $u : '';
}

function clean_name(string $n): string {
    $n = trim((string)preg_replace('/\s+/u', ' ', $n));
    if (function_exists('mb_substr')) $n = mb_substr($n, 0, 24, 'UTF-8');
    else $n = substr($n, 0, 24);
    return $n;
}

function room_path(string $dir, string $code): string {
    return $dir . '/' . $code . '.json';
}

function load_room(string $path): ?array {
    if (!is_file($path)) return null;
    $raw = @file_get_contents($path);
    if ($raw === false || $raw === '') return null;
    $d = json_decode($raw, true);
    if (!is_array($d)) return null;
    if (!isset($d['players']) || !is_array($d['players'])) $d['players'] = [];
    if (!isset($d['messages']) || !is_array($d['messages'])) $d['messages'] = [];
    if (!isset($d['max'])) $d['max'] = MAX_PLAYERS;
    if (!isset($d['created'])) $d['created'] = time();
    return $d;
}

function save_room(string $path, array $data): void {
    $tmp = $path . '.tmp.' . getmypid() . '.' . bin2hex(random_bytes(3));
    @file_put_contents($tmp, json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES));
    @rename($tmp, $path);
}

/** Lecture + modification atomique. */
function mutate_room(string $path, callable $fn) {
    $fp = @fopen($path, 'c+');
    if (!$fp) out(['ok' => false, 'error' => 'room_io'], 500);
    if (!flock($fp, LOCK_EX)) { fclose($fp); out(['ok' => false, 'error' => 'room_lock'], 500); }
    $raw = stream_get_contents($fp);
    $data = $raw ? json_decode($raw, true) : null;
    if (!is_array($data)) $data = ['created' => time(), 'max' => MAX_PLAYERS, 'players' => [], 'messages' => []];
    $result = $fn($data);
    ftruncate($fp, 0);
    rewind($fp);
    fwrite($fp, json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES));
    fflush($fp);
    flock($fp, LOCK_UN);
    fclose($fp);
    return $result;
}

function prune_players(array &$room): void {
    $limit = time() - STALE_SEC;
    foreach ($room['players'] as $pid => $p) {
        if ((int)($p['seen'] ?? 0) < $limit) unset($room['players'][$pid]);
    }
}

function ensure_host(array &$room): void {
    foreach ($room['players'] as $p) {
        if (!empty($p['host'])) return;
    }
    $first = array_key_first($room['players']);
    if ($first !== null) $room['players'][$first]['host'] = true;
}

function roster(array $room): array {
    $list = [];
    foreach ($room['players'] as $pid => $p) {
        $list[] = [
            'pid' => $pid,
            'name' => (string)($p['name'] ?? ''),
            'host' => !empty($p['host']),
            'verified' => !empty($p['pubkey']),
            'pubkey' => (string)($p['pubkey'] ?? ''),
            'picture' => (string)($p['picture'] ?? ''),
        ];
    }
    return $list;
}

function host_pid(array $room): string {
    foreach ($room['players'] as $pid => $p) {
        if (!empty($p['host'])) return $pid;
    }
    return '';
}

$action = strtolower(trim((string)($_REQUEST['action'] ?? '')));
$code   = clean_code((string)($_REQUEST['code'] ?? $_REQUEST['room'] ?? ''));
$pid    = clean_pid((string)($_REQUEST['pid'] ?? $_REQUEST['role'] ?? ''));
$name   = clean_name((string)($_REQUEST['name'] ?? ''));
$pubkey = clean_pubkey((string)($_REQUEST['pubkey'] ?? ''));
$picture = clean_picture((string)($_REQUEST['picture'] ?? ''));
$since  = max(0, (int)($_REQUEST['since'] ?? 0));
$mapId  = strtoupper((string)preg_replace('/[^A-Za-z0-9]/', '', (string)($_REQUEST['map'] ?? '')));
if ($mapId === '') $mapId = 'D01';

// Nettoyage occasionnel des vieilles rooms.
if (random_int(1, 25) === 1) {
    foreach (glob($ROOM_DIR . '/*.json') ?: [] as $f) {
        if (@filemtime($f) < time() - ROOM_TTL) @unlink($f);
    }
}

if ($action === 'list') {
    $rooms = [];
    foreach (glob($ROOM_DIR . '/*.json') ?: [] as $f) {
        $room = load_room($f);
        if (!$room) continue;
        $active = 0;
        $names = [];
        $limit = time() - STALE_SEC;
        foreach ($room['players'] as $p) {
            if ((int)($p['seen'] ?? 0) >= $limit) {
                $active++;
                if (!empty($p['name'])) $names[] = (string)$p['name'];
            }
        }
        if ($active === 0) {
            if (@filemtime($f) < time() - ROOM_TTL) @unlink($f);
            continue;
        }
        $rooms[] = [
            'code' => basename($f, '.json'),
            'players' => $active,
            'max' => (int)$room['max'],
            'created' => (int)$room['created'],
            'names' => array_slice($names, 0, MAX_PLAYERS),
        ];
    }
    usort($rooms, fn($a, $b) => $b['created'] <=> $a['created']);
    out(['ok' => true, 'rooms' => array_slice($rooms, 0, 40)]);
}

if ($action === 'create') {
    if ($pid === '') out(['ok' => false, 'error' => 'bad_pid'], 400);
    $chars = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
    for ($i = 0; $i < 25; $i++) {
        $candidate = '';
        for ($j = 0; $j < 6; $j++) $candidate .= $chars[random_int(0, strlen($chars) - 1)];
        $path = room_path($ROOM_DIR, $candidate);
        if (is_file($path)) continue;
        $room = [
            'created' => time(),
            'max' => MAX_PLAYERS,
            'map' => $mapId,
            'players' => [
                $pid => ['seen' => time(), 'name' => ($name !== '' ? $name : 'Joueur 1'), 'host' => true,
                         'pubkey' => $pubkey, 'picture' => $picture],
            ],
            'messages' => [],
        ];
        save_room($path, $room);
        out(['ok' => true, 'code' => $candidate, 'max' => MAX_PLAYERS, 'players' => roster($room), 'host' => $pid, 'map' => $mapId]);
    }
    out(['ok' => false, 'error' => 'no_code'], 500);
}

if ($code === '') out(['ok' => false, 'error' => 'bad_code'], 400);
$path = room_path($ROOM_DIR, $code);

if ($action === 'join') {
    if ($pid === '') out(['ok' => false, 'error' => 'bad_pid'], 400);
    if (!is_file($path)) out(['ok' => false, 'error' => 'not_found'], 404);
    $res = mutate_room($path, function (array &$r) use ($pid, $name, $pubkey, $picture) {
        prune_players($r);
        if (!isset($r['players'][$pid])) {
            if (count($r['players']) >= (int)$r['max']) {
                return ['full' => true, 'players' => roster($r), 'max' => (int)$r['max']];
            }
            $r['players'][$pid] = ['seen' => time(), 'name' => ($name !== '' ? $name : 'Joueur'), 'host' => false,
                                   'pubkey' => $pubkey, 'picture' => $picture];
        } else {
            $r['players'][$pid]['seen'] = time();
            if ($name !== '') $r['players'][$pid]['name'] = $name;
            if ($pubkey !== '') $r['players'][$pid]['pubkey'] = $pubkey;
            if ($picture !== '') $r['players'][$pid]['picture'] = $picture;
        }
        ensure_host($r);
        return ['full' => false, 'players' => roster($r), 'host' => host_pid($r), 'max' => (int)$r['max'], 'map' => (string)($r['map'] ?? 'D01')];
    });
    if (!empty($res['full'])) {
        out(['ok' => false, 'error' => 'full', 'players' => $res['players'], 'max' => $res['max']], 409);
    }
    out(['ok' => true, 'code' => $code, 'players' => $res['players'], 'host' => $res['host'], 'max' => $res['max'], 'map' => $res['map']]);
}

if ($action === 'poll') {
    if ($pid === '') out(['ok' => false, 'error' => 'bad_pid'], 400);
    if (!is_file($path)) out(['ok' => false, 'error' => 'room_gone'], 404);
    $res = mutate_room($path, function (array &$r) use ($pid, $since) {
        if (isset($r['players'][$pid])) $r['players'][$pid]['seen'] = time();
        prune_players($r);
        ensure_host($r);
        $msgs = [];
        $last = $since;
        foreach ($r['messages'] as $m) {
            $mid = (int)($m['id'] ?? 0);
            if ($mid > $since && ($m['pid'] ?? '') !== $pid) $msgs[] = $m;
            if ($mid > $last) $last = $mid;
        }
        return ['messages' => $msgs, 'last' => $last, 'players' => roster($r), 'host' => host_pid($r), 'max' => (int)$r['max'], 'map' => (string)($r['map'] ?? 'D01')];
    });
    out(['ok' => true] + $res);
}

if ($action === 'post') {
    if ($pid === '') out(['ok' => false, 'error' => 'bad_pid'], 400);
    $data = (string)($_REQUEST['data'] ?? '');
    if (strlen($data) > MAX_DATA) out(['ok' => false, 'error' => 'data_too_large'], 413);
    if (!is_file($path)) out(['ok' => false, 'error' => 'room_gone'], 404);
    $id = mutate_room($path, function (array &$r) use ($pid, $data, $pubkey, $picture) {
        if (!isset($r['players'][$pid])) {
            // Un joueur peut poster juste après un join ; on le réinscrit s'il reste de la place.
            if (count($r['players']) >= (int)$r['max']) return 0;
            $r['players'][$pid] = ['seen' => time(), 'name' => '', 'host' => empty($r['players']),
                                   'pubkey' => $pubkey, 'picture' => $picture];
        }
        $r['players'][$pid]['seen'] = time();
        $next = 1;
        foreach ($r['messages'] as $m) {
            if ((int)($m['id'] ?? 0) >= $next) $next = (int)$m['id'] + 1;
        }
        $r['messages'][] = ['id' => $next, 'pid' => $pid, 'data' => $data, 'ts' => time()];
        if (count($r['messages']) > MAX_MESSAGES) {
            $r['messages'] = array_slice($r['messages'], -MAX_MESSAGES);
        }
        return $next;
    });
    if ($id === 0) out(['ok' => false, 'error' => 'full'], 409);
    out(['ok' => true, 'id' => $id]);
}

if ($action === 'leave') {
    if (!is_file($path)) out(['ok' => true]);
    $empty = mutate_room($path, function (array &$r) use ($pid) {
        unset($r['players'][$pid]);
        prune_players($r);
        if (empty($r['players'])) return true;
        ensure_host($r);
        return false;
    });
    if ($empty) @unlink($path);
    out(['ok' => true]);
}

out(['ok' => false, 'error' => 'bad_action'], 400);
