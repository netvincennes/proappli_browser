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

function valid_code(string $c): bool {
    return preg_match('/^[A-Z0-9]{6}$/', $c) === 1;
}

function room_file(string $dir, string $code): string {
    return $dir . '/' . $code . '.json';
}

function load_room(string $path): ?array {
    if (!is_file($path)) return null;
    $raw = @file_get_contents($path);
    if ($raw === false || $raw === '') return null;
    $data = json_decode($raw, true);
    return is_array($data) ? $data : null;
}

function save_room(string $path, array $data): void {
    $tmp = $path . '.tmp.' . getmypid();
    @file_put_contents($tmp, json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES));
    @rename($tmp, $path);
}

function with_room(string $path, callable $fn) {
    $fp = @fopen($path, 'c+');
    if (!$fp) out(['ok' => false, 'error' => 'room_io'], 500);
    if (!flock($fp, LOCK_EX)) { fclose($fp); out(['ok' => false, 'error' => 'room_lock'], 500); }
    $raw = stream_get_contents($fp);
    $data = $raw ? json_decode($raw, true) : null;
    if (!is_array($data)) $data = [];
    $result = $fn($data);
    ftruncate($fp, 0);
    rewind($fp);
    fwrite($fp, json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES));
    fflush($fp);
    flock($fp, LOCK_UN);
    fclose($fp);
    return $result;
}

function next_id(array &$arr): int {
    $id = 1;
    foreach ($arr as $item) {
        if (is_array($item) && isset($item['id']) && (int)$item['id'] >= $id) {
            $id = (int)$item['id'] + 1;
        }
    }
    return $id;
}

// Best-effort cleanup of stale rooms.
if (random_int(1, 20) === 1) {
    foreach (glob($ROOM_DIR . '/*.json') ?: [] as $f) {
        if (@filemtime($f) < time() - 3600) @unlink($f);
    }
}

$action = strtolower(trim((string)($_REQUEST['action'] ?? '')));
$code = strtoupper((string)preg_replace('/[^A-Za-z0-9]/', '', (string)($_REQUEST['room'] ?? '')));
$role = strtolower(trim((string)($_REQUEST['role'] ?? '')));
$type = strtolower(trim((string)($_REQUEST['type'] ?? '')));
$dataRaw = (string)($_REQUEST['data'] ?? '');
if (strlen($dataRaw) > 20000) out(['ok' => false, 'error' => 'data_too_large'], 413);
$data = null;
if ($dataRaw !== '') {
    $data = json_decode($dataRaw, true);
    if ($data === null && json_last_error() !== JSON_ERROR_NONE) {
        $data = $dataRaw;
    }
}

if ($action === 'create') {
    for ($i = 0; $i < 20; $i++) {
        $candidate = '';
        $chars = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
        for ($j = 0; $j < 6; $j++) $candidate .= $chars[random_int(0, strlen($chars) - 1)];
        $path = room_file($ROOM_DIR, $candidate);
        if (is_file($path)) continue;
        $room = [
            'created' => time(),
            'host' => ['seen' => time(), 'offer' => null, 'answer' => null, 'candidates' => []],
            'guest' => ['seen' => 0, 'offer' => null, 'answer' => null, 'candidates' => []],
        ];
        save_room($path, $room);
        out(['ok' => true, 'room' => $candidate]);
    }
    out(['ok' => false, 'error' => 'no_room_code'], 500);
}

if (!valid_code($code)) out(['ok' => false, 'error' => 'bad_room'], 400);
$path = room_file($ROOM_DIR, $code);

if ($action === 'join') {
    $room = load_room($path);
    if (!$room) out(['ok' => false, 'error' => 'not_found'], 404);
    with_room($path, function (array &$r) {
        $r['guest']['seen'] = time();
        return true;
    });
    out(['ok' => true, 'room' => $code, 'offer' => $room['host']['offer'] ?? null]);
}

if ($action === 'post') {
    if (!in_array($role, ['host', 'guest'], true)) out(['ok' => false, 'error' => 'bad_role'], 400);
    if (!in_array($type, ['offer', 'answer', 'candidate'], true)) out(['ok' => false, 'error' => 'bad_type'], 400);
    $exists = with_room($path, function (array &$r) use ($role, $type, $data) {
        if (!$r) $r = ['created' => time(), 'host' => ['seen' => 0, 'offer' => null, 'candidates' => []], 'guest' => ['seen' => 0, 'offer' => null, 'candidates' => []]];
        $r[$role]['seen'] = time();
        if ($type === 'candidate') {
            $r[$role]['candidates'][] = ['id' => next_id($r[$role]['candidates']), 'data' => $data];
        } else {
            $r[$role][$type] = $data;
        }
        return true;
    });
    out(['ok' => true]);
}

if ($action === 'poll') {
    if (!in_array($role, ['host', 'guest'], true)) out(['ok' => false, 'error' => 'bad_role'], 400);
    $room = load_room($path);
    if (!$room) out(['ok' => false, 'error' => 'not_found'], 404);
    with_room($path, function (array &$r) use ($role) {
        $r[$role]['seen'] = time();
        return true;
    });
    $peer = $role === 'host' ? 'guest' : 'host';
    out([
        'ok' => true,
        'offer' => $room['host']['offer'] ?? null,
        'answer' => $room['guest']['answer'] ?? null,
        'candidates' => $room[$peer]['candidates'] ?? [],
        'peer_seen' => (int)($room[$peer]['seen'] ?? 0),
    ]);
}

if ($action === 'leave') {
    @unlink($path);
    out(['ok' => true]);
}

out(['ok' => false, 'error' => 'bad_action'], 400);
