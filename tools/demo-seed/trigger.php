<?php

/**
 * KLBI-LT scenario helper: run the due scheduled tasks (auto-playlist
 * builds etc.) exactly the way the legacy TaskManager runs them on API
 * piggyback — without needing API auth in the demo stack.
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
    '/var/www/html/application/services', '/var/www/html/application/controllers',
    '/var/www/html/application/controllers/plugins',
] as $inc) {
    set_include_path(implode(PATH_SEPARATOR, [get_include_path(), realpath($inc)]));
}

$application = new Zend_Application(APPLICATION_ENV, CONFIG_PATH . '/application.ini');
$application->bootstrap();

$t0 = microtime(true);
TaskManager::getInstance()->runTasks();
printf("runTasks completed in %.2fs\n", microtime(true) - $t0);
