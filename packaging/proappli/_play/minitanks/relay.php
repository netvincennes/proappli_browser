<?php
declare(strict_types=1);
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
header('X-Content-Type-Options: nosniff');

$ROOM_DIR = __DIR__ . '/rooms';
if (!is_dir($ROOM_DIR)) { @mkdir($ROOM_DIR, 0770, true); }

function out(array $data, int $status = 200): void {
    http_response_code($status);
    echo json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}
function valid_code(string $c): bool { return preg_match('/^[A-Z0-9]{6}$/', $c) === 1; }
function relay_file(string $dir, string $code): string { return $dir . '/' . $code . '.relay.json'; }
function load_relay(string $path): ?array {
    if (!is_file($path)) return null;
    $raw = @file_get_contents($path);
    if ($raw === false || $raw === '') return null;
    $d = json_decode($raw, true);
    return is_array($d) ? $d : null;
}
function save_relay(string $path, array $data): void {
    $tmp = $path . '.tmp.' . getmypid();
    @file_put_contents($tmp, json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES));
    @rename($tmp, $path);
}
function with_relay(string $path, callable $fn) {
    $fp = @fopen($path, 'c+');
    if (!$fp) out(['ok'=>false,'error'=>'room_io'], 500);
    if (!flock($fp, LOCK_EX)) { fclose($fp); out(['ok'=>false,'error'=>'room_lock'], 500); }
    $raw = stream_get_contents($fp);
    $data = $raw ? json_decode($raw, true) : null;
    if (!is_array($data)) $data = ['messages'=>[], 'host_seen'=>0, 'guest_seen'=>0];
    $result = $fn($data);
    ftruncate($fp, 0); rewind($fp);
    fwrite($fp, json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES));
    fflush($fp); flock($fp, LOCK_UN); fclose($fp);
    return $result;
}

if (random_int(1, 10) === 1) {
    foreach (glob($ROOM_DIR . '/*.relay.json') ?: [] as $f) {
        if (@filemtime($f) < time() - 3600) @unlink($f);
    }
}

$action = strtolower(trim((string)($_REQUEST['action'] ?? '')));
$code = strtoupper((string)preg_replace('/[^A-Za-z0-9]/', '', (string)($_REQUEST['room'] ?? '')));
$role = strtolower(trim((string)($_REQUEST['role'] ?? '')));
$since = max(0, (int)($_REQUEST['since'] ?? 0));
$data = (string)($_REQUEST['data'] ?? '');
if (strlen($data) > 20000) out(['ok'=>false,'error'=>'data_too_large'], 413);
if (!valid_code($code)) out(['ok'=>false,'error'=>'bad_room'], 400);
if (!in_array($role, ['host','guest'], true)) out(['ok'=>false,'error'=>'bad_role'], 400);
$path = relay_file($ROOM_DIR, $code);

if ($action === 'post') {
    $id = 0;
    with_relay($path, function (array &$r) use ($role, $data, &$id) {
        $r[$role . '_seen'] = time();
        $next = 1;
        foreach ($r['messages'] as $m) { if (($m['id'] ?? 0) >= $next) $next = (int)$m['id'] + 1; }
        $id = $next;
        $r['messages'][] = ['id'=>$next, 'role'=>$role, 'data'=>$data, 'ts'=>time()];
        if (count($r["messages"]) > 40) $r["messages"] = array_slice($r["messages"], -40);
    });
    out(['ok'=>true, 'id'=>$id]);
}

if ($action === 'poll') {
    $room = load_relay($path);
    if (!$room) {
        // Create on first poll so a host can open the room immediately.
        with_relay($path, function (array &$r) use ($role) {
            $r[$role . '_seen'] = time();
        });
        $room = ['messages'=>[], 'host_seen'=>0, 'guest_seen'=>0];
    } else {
        with_relay($path, function (array &$r) use ($role) {
            $r[$role . '_seen'] = time();
        });
    }
    $peer = $role === 'host' ? 'guest' : 'host';
    $msgs = [];
    $last = $since;
    foreach (($room['messages'] ?? []) as $m) {
        $mid = (int)($m['id'] ?? 0);
        if ($mid > $since) { $msgs[] = $m; }
        if ($mid > $last) $last = $mid;
    }
    out([
        'ok'=>true,
        'messages'=>$msgs,
        'last'=>$last,
        'peer_seen'=>(int)($room[$peer . '_seen'] ?? 0),
    ]);
}

if ($action === 'leave') {
    @unlink($path);
    out(['ok'=>true]);
}

out(['ok'=>false,'error'=>'bad_action'], 400);
