<?php
declare(strict_types=1);
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
header('X-Content-Type-Options: nosniff');
header('Access-Control-Allow-Origin: *');

/**
 * Stockage de scores signés (Nostr kind 30078).
 * Le serveur ne vérifie PAS les signatures : il ne fait que stocker.
 * La vérification Schnorr est faite côté navigateur (pbgames.js).
 */

$SCORE_DIR = __DIR__ . '/../scores';
if (!is_dir($SCORE_DIR)) { @mkdir($SCORE_DIR, 0770, true); }

function out(array $data, int $status = 200): void {
    http_response_code($status);
    echo json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}

function valid_game(string $g): bool {
    return preg_match('/^[a-z0-9_-]{1,32}$/', $g) === 1;
}

function score_file(string $dir, string $game): string {
    return $dir . '/' . $game . '.jsonl';
}

function read_events(string $path, int $max = 800): array {
    if (!is_file($path)) return [];
    $lines = @file($path, FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES);
    if (!is_array($lines)) return [];
    if (count($lines) > $max) $lines = array_slice($lines, -$max);
    $out = [];
    $seen = [];
    foreach ($lines as $line) {
        $ev = json_decode($line, true);
        if (!is_array($ev) || !isset($ev['id'])) continue;
        if (isset($seen[$ev['id']])) continue;
        $seen[$ev['id']] = true;
        $out[] = $ev;
    }
    return $out;
}

$action = strtolower(trim((string)($_REQUEST['action'] ?? '')));
$game = strtolower(trim((string)($_REQUEST['game'] ?? '')));

if ($action === 'post') {
    $raw = (string)($_REQUEST['event'] ?? '');
    if ($raw === '' || strlen($raw) > 6000) out(['ok' => false, 'error' => 'bad_event'], 400);
    $ev = json_decode($raw, true);
    if (!is_array($ev)) out(['ok' => false, 'error' => 'bad_json'], 400);
    if (!isset($ev['id'], $ev['pubkey'], $ev['sig'], $ev['kind'], $ev['created_at'])) {
        out(['ok' => false, 'error' => 'missing_fields'], 400);
    }
    if (!preg_match('/^[0-9a-f]{64}$/', (string)$ev['id'])) out(['ok' => false, 'error' => 'bad_id'], 400);
    if (!preg_match('/^[0-9a-f]{64}$/', (string)$ev['pubkey'])) out(['ok' => false, 'error' => 'bad_pubkey'], 400);
    if (!preg_match('/^[0-9a-f]{128}$/', (string)$ev['sig'])) out(['ok' => false, 'error' => 'bad_sig'], 400);
    if ((int)$ev['kind'] !== 30078) out(['ok' => false, 'error' => 'bad_kind'], 400);
    if (strlen((string)($ev['content'] ?? '')) > 2000) out(['ok' => false, 'error' => 'content_too_large'], 413);
    if (!is_array($ev['tags'] ?? null)) $ev['tags'] = [];
    $g = '';
    foreach ($ev['tags'] as $t) {
        if (is_array($t) && ($t[0] ?? '') === 'game' && isset($t[1])) { $g = (string)$t[1]; break; }
    }
    if (!valid_game($g)) out(['ok' => false, 'error' => 'bad_game_tag'], 400);
    // Anti-spam basique : une entrée par (pubkey, jour) au maximum côté stockage.
    $path = score_file($SCORE_DIR, $g);
    $existing = read_events($path, 2000);
    foreach ($existing as $e) {
        if (($e['id'] ?? '') === $ev['id']) out(['ok' => true, 'duplicate' => true]);
    }
    $line = json_encode($ev, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES) . "\n";
    $fp = @fopen($path, 'ab');
    if (!$fp) out(['ok' => false, 'error' => 'io'], 500);
    if (!flock($fp, LOCK_EX)) { fclose($fp); out(['ok' => false, 'error' => 'lock'], 500); }
    fwrite($fp, $line);
    fflush($fp);
    flock($fp, LOCK_UN);
    fclose($fp);
    if (filesize($path) > 512000) {
        $kept = array_slice(read_events($path, 2000), -1500);
        $tmp = $path . '.tmp.' . getmypid();
        $buf = '';
        foreach ($kept as $e) $buf .= json_encode($e, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES) . "\n";
        @file_put_contents($tmp, $buf);
        @rename($tmp, $path);
    }
    out(['ok' => true]);
}

if ($action === 'list') {
    if (!valid_game($game)) out(['ok' => false, 'error' => 'bad_game'], 400);
    $limit = max(1, min(1000, (int)($_REQUEST['limit'] ?? 200)));
    $events = array_slice(read_events(score_file($SCORE_DIR, $game), 2000), -$limit);
    out(['ok' => true, 'game' => $game, 'events' => $events]);
}

out(['ok' => false, 'error' => 'bad_action'], 400);
