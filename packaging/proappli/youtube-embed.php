<?php
// Minimal YouTube embed wrapper hosted on proappli.com.
// YouTube refuses to play in local/about:blank parents (error 153); this page
// provides a normal https://proappli.com origin for the nested player.
$id = $_GET['id'] ?? '';
$id = preg_replace('/[^A-Za-z0-9_-]/', '', $id);
if (!$id) { http_response_code(400); exit('missing id'); }
?>
<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><style>html,body{margin:0;height:100%;background:#000}iframe{width:100%;height:100%;border:0}</style></head><body>
<iframe src="https://www.youtube-nocookie.com/embed/<?=htmlspecialchars($id, ENT_QUOTES, 'UTF-8')?>?autoplay=1&rel=0" allow="autoplay; fullscreen; encrypted-media; picture-in-picture" allowfullscreen referrerpolicy="origin"></iframe>
</body></html>
