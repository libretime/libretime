<?php

/**
 * KLBI-LT helper: materialize dynamic (smart) blocks.
 *
 * In current LibreTime the criteria→contents resolution happens ONLY on the
 * UI's save-criteria action (PlaylistController -> Block::generateSmartBlock).
 * A smart block created through the API therefore has criteria rows and zero
 * contents forever: the AutoPlaylist task copies blocks but never resolves
 * them. This script does what the browser click would do, for every dynamic
 * block: resolve the stored criteria and fill the block.
 */

if (PHP_SAPI !== 'cli') {
    exit("cli only\n");
}

putenv('AIRTIME_UNIT_TEST=1');
require '/var/www/html/application/preload.php';
foreach ([
    '/var/www/html/library', '/var/www/html/vendor',
    '/var/www/html/vendor/zf1s/zend-loader/library',
    '/var/www/html/vendor/libretime/propel1/runtime/lib',
    '/var/www/html/application/common', '/var/www/html/application/models',
    '/var/www/html/application/services',
] as $inc) {
    set_include_path(implode(PATH_SEPARATOR, [get_include_path(), realpath($inc)]));
}

$application = new Zend_Application(APPLICATION_ENV, CONFIG_PATH . '/application.ini');
$application->bootstrap();

foreach (CcBlockQuery::create()->filterByDbType('dynamic')->find() as $blk) {
    $id = $blk->getDbId();
    $b = new Application_Model_Block($id);
    $files = $b->getListOfFilesUnderLimit();
    $b->deleteAllFilesFromBlock();
    $b->addAudioClips(array_values(array_map(fn($f) => $f['id'], $files)));
    $b->updateBlockLengthInAllPlaylist();
    printf("block %d filled with %d items\n", $id, count($files));
}
