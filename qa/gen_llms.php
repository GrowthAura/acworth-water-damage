<?php
// Acworth rebuild 2026-11-12 — regenerate llms.txt with all 37 pages.
// Run: php qa/gen_llms.php. Labels are the tab H1s (verbatim); URLs use
// SITE['url'] (the Pages URL until a real domain lands).
$ROOT = dirname(__DIR__);
require $ROOT . '/data/pages.php';
require $ROOT . '/data/pages-full.php';
require $ROOT . '/includes/functions.php';

$PAGES = build_pages();
$all = array_merge(['/' => ['h1' => 'Home']], $PAGES);
$lines = [];
$lines[] = '# Acworth Water Damage Restoration';
$lines[] = '';
$lines[] = '> 24/7 water damage help in Acworth, GA 30101 and 30102: (470) 672-2095';
$lines[] = '';
$lines[] = '## Pages';
$lines[] = '';
foreach ($all as $slug => $p) {
    $label = ($slug === '/') ? 'Home' : $p['h1'];
    $lines[] = '- [' . $label . '](' . site_url($slug) . ')';
}
file_put_contents($ROOT . '/llms.txt', implode("\n", $lines) . "\n");
echo 'wrote llms.txt — ' . count($all) . " pages\n";
