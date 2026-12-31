<?php

/**
 * KLBI-LT demo seeder — smart blocks + per-show playlists + autoplaylists.
 *
 * Runs INSIDE the legacy container (demo_seed.py docker-cps it there),
 * because criteria rows must be written through the exact UI code path
 * (Application_Model_Block::saveSmartBlockCriteria) — hand-rolled
 * criteria rows drift from what the UI produces, and drift is how demo
 * data stops being representative.
 *
 * Inputs (all in /tmp):
 *   blocks_spec.json   [{name, purpose, criteria:[{name,value}...]}]
 *   show_blocks.json   {show name: [purposes in order]}
 *   station_ids.json   {show name: show id}
 *
 * Criteria field vocabulary is the DB one (see cc_blockcriteria):
 * genre / artist_name / album_title / track_title / length, modifiers
 * is / is not / contains / starts with / is greater than / is less than,
 * sort: random / newest / oldest.
 */

if (PHP_SAPI !== 'cli') {
    exit("cli only\n");
}

putenv('AIRTIME_UNIT_TEST=1');  // silence task-piggyback during bootstrap

require '/var/www/html/application/preload.php';

foreach ([
    '/var/www/html/library',
    '/var/www/html/vendor',
    '/var/www/html/vendor/zf1s/zend-loader/library',
    '/var/www/html/vendor/libretime/propel1/runtime/lib',
    '/var/www/html/application/common',
    '/var/www/html/application/models',
    '/var/www/html/application/services',
    '/var/www/html/application/controllers',
    '/var/www/html/application/controllers/plugins',
] as $inc) {
    set_include_path(implode(PATH_SEPARATOR, [get_include_path(), realpath($inc)]));
}

$application = new Zend_Application(APPLICATION_ENV, CONFIG_PATH . '/application.ini');
$application->bootstrap();

$spec = json_decode(file_get_contents('/tmp/blocks_spec.json'), true);
$showBlocks = json_decode(file_get_contents('/tmp/show_blocks.json'), true);
$showIds = json_decode(file_get_contents('/tmp/station_ids.json'), true);

$existingBlocks = [];
foreach (CcBlockQuery::create()->find() as $b) {
    $existingBlocks[$b->getDbName()] = $b->getDbId();
}
$existingPls = [];
foreach (CcPlaylistQuery::create()->find() as $p) {
    $existingPls[$p->getDbName()] = $p->getDbId();
}

$blocks = [];
foreach ($spec as $s) {
    if (isset($existingBlocks[$s['name']])) {
        $blocks[$s['purpose']] = $existingBlocks[$s['name']];
        continue;
    }
    $block = new Application_Model_Block();          // persists an empty block
    $block->setName($s['name']);
    $blockId = $block->getId();
    // playlists JOIN blocks on creator — a block without one is invisible
    Propel::getConnection(CcBlockPeer::DATABASE_NAME)
        ->exec("UPDATE cc_block SET creator_id = 1 WHERE id = $blockId");
    $block->saveSmartBlockCriteria($s['criteria']);  // sp_type 0 => dynamic
    $blocks[$s['purpose']] = $blockId;
}

$con = Propel::getConnection(CcPlaylistPeer::DATABASE_NAME);
$playlists = [];
foreach ($showBlocks as $showname => $purposes) {
    $plname = 'PL: ' . $showname;
    if (isset($existingPls[$plname])) {
        $playlists[$showname] = $existingPls[$plname];
    } else {
        $playlist = new CcPlaylist();
        $playlist->setDbName($plname)
            ->setDbCreatorId(1)
            ->setDbDescription('KLBI-LT show format')
            ->setDbMtime(new DateTime('now', new DateTimeZone('UTC')))
            ->setDbUtime(new DateTime('now', new DateTimeZone('UTC')))
            ->save($con);
        $playlists[$showname] = $playlist->getDbId();
    }
    if (!isset($showIds[$showname])) {
        continue;
    }
    $show = CcShowQuery::create()->findPK($showIds[$showname]);
    if ($show !== null) {
        $show->setDbHasAutoPlaylist(true)
            ->setDbAutoPlaylistId($playlists[$showname])
            // count-mode for SCN shows: the hang recipe needs
            // showLimit + repeat + no-overflow together
            ->setDbAutoPlaylistRepeat(strpos($showname, 'SCN:') === 0 ? false : true)
            ->save($con);
    }
}

echo json_encode(['blocks' => $blocks, 'playlists' => $playlists], JSON_PRETTY_PRINT), "\n";
