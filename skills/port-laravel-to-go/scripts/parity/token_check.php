<?php
// Send one request with a token to the PHP app, in-process. Use it to prove a token the
// Go app issued is accepted by PHP (and so survives a rollback).
// Usage: php -d display_errors=stderr token_check.php <php-app-dir> <token> [uri] [method]
//   uri defaults to /api/user, method to GET. Prints "<status> <body>".
// Env: PARITY_ENV and PARITY_AUTH_SCHEME, as for replay.php. The database has to
// be a copy of the one that holds the token's user.

[$_, $appDir, $token] = $argv;
$uri = $argv[3] ?? '/api/user';
$method = $argv[4] ?? 'GET';

require __DIR__ . '/php_app.php';

$scheme = getenv('PARITY_AUTH_SCHEME') ?: 'Bearer';
$app = require "$appDir/bootstrap/app.php";
$request = Illuminate\Http\Request::create($uri, $method, [], [], [], [
    'HTTP_AUTHORIZATION' => "$scheme $token",
    'HTTP_ACCEPT' => 'application/json',
]);
$kernel = bootOnCopy($app, $request, $env);
$response = $kernel->handle($request);
echo $response->getStatusCode(), ' ', $response->getContent(), "\n";
$kernel->terminate($request, $response);
