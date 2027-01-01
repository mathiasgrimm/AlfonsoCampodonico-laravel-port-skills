<?php
// Send one request with a token to the PHP app, in-process. Use it to prove a token the
// Go app issued is accepted by PHP (and so survives a rollback).
// Usage: php -d display_errors=stderr token_check.php <php-app-dir> <token> [uri] [method]
//   uri defaults to /api/user, method to GET. Prints "<status> <body>".
// Env: PARITY_ENV and PARITY_AUTH_SCHEME, as for replay.php. Point the DB at a copy of the
// database that holds the token's user.

[$_, $appDir, $token] = $argv;
$uri = $argv[3] ?? '/api/user';
$method = $argv[4] ?? 'GET';

foreach (array_filter(explode(',', getenv('PARITY_ENV') ?: '')) as $pair) {
    putenv($pair);
}
// A cached config would ignore every variable above.
putenv('APP_CONFIG_CACHE=' . __DIR__ . '/no-cached-config.php');
$defaults = ['APP_DEBUG=false', 'LOG_CHANNEL=stderr', 'SESSION_DRIVER=array'];
// A DB_URL in .env would beat DB_DATABASE.
if (getenv('DB_DATABASE') !== false) $defaults[] = 'DB_URL=';
foreach ($defaults as $default) {
    [$k] = explode('=', $default, 2);
    if (getenv($k) === false) putenv($default);
}

require "$appDir/vendor/autoload.php";
// Needed in any ad-hoc script on newer PHP, or the first session start can 500.
@class_exists(Illuminate\Session\ArraySessionHandler::class);
error_reporting(E_ALL & ~E_DEPRECATED);

$scheme = getenv('PARITY_AUTH_SCHEME') ?: 'Bearer';
$app = require "$appDir/bootstrap/app.php";
$kernel = $app->make(Illuminate\Contracts\Http\Kernel::class);
$request = Illuminate\Http\Request::create($uri, $method, [], [], [], [
    'HTTP_AUTHORIZATION' => "$scheme $token",
    'HTTP_ACCEPT' => 'application/json',
]);
$response = $kernel->handle($request);
echo $response->getStatusCode(), ' ', $response->getContent(), "\n";
$kernel->terminate($request, $response);
