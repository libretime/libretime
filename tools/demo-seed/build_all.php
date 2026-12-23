<?php

/**
 * KLBI-LT helper: build autoplaylists for ALL not-yet-finished instances.
 *
 * The platform builder (AutoPlaylistManager::buildAutoPlaylist) intentionally
 * only fills instances starting within general.autoload_lead_time - a demo
 * seeded in one shot must not wait days for each window to roll around. Same
 * loop body, wider query: every instance that has not ended yet, including
 * the one already on air (playout clamps cues that started in the past).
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

// make our own instances first: the platform populates them only from
// legacy web requests (RabbitMqPlugin::dispatchLoopShutdown) or inside the
// lead-time-gated task - a one-shot seeder cannot wait for either
try {
    $m = new ReflectionMethod('AutoPlaylistManager', 'populateUpcomingShowInstances');
    $m->setAccessible(true);
    $m->invoke(null);
} catch (Throwable $e) {
    fwrite(STDERR, "populate skipped: " . $e->getMessage() . "\n");
}

$now = new DateTime('now', new DateTimeZone('UTC'));
$targets = CcShowInstancesQuery::create()
    ->filterByDbModifiedInstance(false)
    ->filterByDbEnds($now, Criteria::GREATER_THAN)
    ->useCcShowQuery('a', 'left join')
    ->filterByDbHasAutoPlaylist(true)
    ->endUse()
    ->filterByDbAutoPlaylistBuilt(false)
    ->find();

$built = 0;
foreach ($targets as $row) {
    $si = new Application_Model_ShowInstance($row->getDbId());
    $playlistid = $si->GetAutoPlaylistId();
    $sid = $si->getShowId();
    $show = new Application_Model_Show($sid);
    $intro = $show->getHasOverrideIntroPlaylist() ? $show->getIntroPlaylistId()
                                                  : Application_Model_Preference::GetIntroPlaylist();
    $outro = $show->getHasOverrideOutroPlaylist() ? $show->getOutroPlaylistId()
                                                  : Application_Model_Preference::GetOutroPlaylist();
    if ($intro != null) {
        $si->addPlaylistToShowStart($intro, false);
    }
    $full = false;
    $lastPercent = 0;
    while (!$full) {
        if ($playlistid == null) {
            break;
        }
        $si->addPlaylistToShow($playlistid, false);
        $ps = $si->getPercentScheduled();
        if ($ps > 100 || $lastPercent == $ps) {
            $full = true;
        } elseif (!$show->getAutoPlaylistRepeat()) {
            break;
        }
        $lastPercent = $ps;
    }
    if ($outro != null) {
        $si->addPlaylistToShow($outro, false);
    }
    $si->setAutoPlaylistBuilt(true);
    if (Application_Model_Preference::getScheduleTrimOverbooked()) {
        $si->trimOverbooked();
    }
    $built++;
}
printf("instances built: %d\n", $built);
