<?php
// Loaded by replay.php and token_check.php: sets the variables for the PHP app in $appDir, and
// bootOnCopy() stops unless the app uses the database that PARITY_ENV names.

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
    // A URL beats the other DB_ variables, and a socket beats the host. Laravel 10 and older read
    // DATABASE_URL.
    'DB_URL' => '',
    'DATABASE_URL' => '',
    'DB_SOCKET' => '',
];
foreach (array_filter(explode(',', getenv('PARITY_ENV') ?: '')) as $pair) {
    [$k, $v] = explode('=', $pair, 2) + [1 => ''];
    $env[trim($k)] = $v;
}
// Before the app loads: a provider can already write while it boots.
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

/** Stops unless this connection's settings are those of the copy in PARITY_ENV. */
function mustBeCopy(array $connection, array $env)
{
    foreach (['database' => 'DB_DATABASE', 'host' => 'DB_HOST', 'port' => 'DB_PORT', 'unix_socket' => 'DB_SOCKET'] as $key => $name) {
        $used = implode(',', (array) ($connection["connect_via_$key"] ?? $connection[$key] ?? ''));
        $wanted = $env[$name] ?? '';
        if ($used !== $wanted) {
            fwrite(STDERR, "The app would use the $key '$used', but PARITY_ENV has $name='$wanted'. Set it to the copy's.\n");
            exit(1);
        }
    }
}

/** Boots the app for this request, as the kernel's handle() does, and checks its database. */
function bootOnCopy($app, $request, array $env)
{
    $app->instance('request', $request);
    // Before the providers, which can already write.
    $app->afterBootstrapping(Illuminate\Foundation\Bootstrap\LoadConfiguration::class, function ($app) use ($env) {
        $database = $app['config']['database'];
        $default = Illuminate\Support\Arr::get($database['connections'], $database['default']);
        if ($default === null) return; // A provider defines it.
        if (isset($default['read']) || isset($default['write'])) {
            fwrite(STDERR, "The app's database connection has a read or write block: remove it from config/database.php in a copy of the app.\n");
            exit(1);
        }
        mustBeCopy((new Illuminate\Support\ConfigurationUrlParser)->parseConfiguration($default), $env);
    });
    $kernel = $app->make(Illuminate\Contracts\Http\Kernel::class);
    $kernel->bootstrap();
    // Again: a provider can choose another database.
    mustBeCopy($app->make('db')->connection()->getConfig(), $env);
    return $kernel;
}
