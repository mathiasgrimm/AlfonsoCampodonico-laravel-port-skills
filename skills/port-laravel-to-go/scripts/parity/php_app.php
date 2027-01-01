<?php
// Loaded by replay.php and token_check.php: sets up the PHP app in $appDir, and stops unless it
// uses the database that PARITY_ENV names.

$env = [
    // A cached config would ignore every variable here.
    'APP_CONFIG_CACHE' => __DIR__ . '/no-cached-config.php',
    'APP_DEBUG' => 'false',
    'LOG_CHANNEL' => 'stderr',
    'SESSION_DRIVER' => 'array',
    // No jobs on the live queue, no mail or broadcasts to real people, no writes to the live
    // cache. Laravel 10 and older read CACHE_DRIVER and BROADCAST_DRIVER.
    'QUEUE_CONNECTION' => 'sync',
    'MAIL_MAILER' => 'array',
    'BROADCAST_CONNECTION' => 'log',
    'BROADCAST_DRIVER' => 'log',
    'CACHE_STORE' => 'array',
    'CACHE_DRIVER' => 'array',
    // A URL beats DB_DATABASE. Laravel 10 and older read DATABASE_URL.
    'DB_URL' => '',
    'DATABASE_URL' => '',
];
foreach (array_filter(explode(',', getenv('PARITY_ENV') ?: '')) as $pair) {
    [$k, $v] = explode('=', $pair, 2) + [1 => ''];
    $env[trim($k)] = $v;
}
if (($env['DB_DATABASE'] ?? '') === '') {
    fwrite(STDERR, "PARITY_ENV must set DB_DATABASE to a copy of the database.\n");
    exit(1);
}
// Laravel reads $_SERVER and $_ENV before getenv().
foreach ($env as $k => $v) {
    putenv("$k=$v");
    $_SERVER[$k] = $_ENV[$k] = $v;
}

require "$appDir/vendor/autoload.php";
// Newer PHP deprecations inside the first session start can kill a request; load it early.
@class_exists(Illuminate\Session\ArraySessionHandler::class);
error_reporting(E_ALL & ~E_DEPRECATED);

// The console kernel: with the HTTP kernel, a provider that uses URLs fails without a request.
$app = require "$appDir/bootstrap/app.php";
$app->make(Illuminate\Contracts\Console\Kernel::class)->bootstrap();
$db = $app->make('db')->connection();
$host = implode(',', (array) $db->getConfig('host'));
if ($db->getDatabaseName() !== $env['DB_DATABASE'] || ($host !== '' && $host !== ($env['DB_HOST'] ?? ''))) {
    fwrite(STDERR, "The app would use the database {$db->getDatabaseName()}" . ($host === '' ? '' : " on $host")
        . ", not the copy in PARITY_ENV (DB_DATABASE, and DB_HOST on a server).\n");
    exit(1);
}
