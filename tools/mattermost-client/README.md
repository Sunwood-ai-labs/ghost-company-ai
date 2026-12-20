# Ghost preferences browser helper

Use Node 24.15.0 and npm 11.12.1 in this directory.

    npm ci --ignore-scripts --no-audit --no-fund
    npm run build
    npm test

The lock pins the official npm CommonJS releases @mattermost/client and
@mattermost/types 10.11.0, both declared MIT in their package.json.
https://registry.npmjs.org/@mattermost/client/10.11.0
https://registry.npmjs.org/@mattermost/types/10.11.0

Only the compiled npm Client4 entry and its direct runtime dependencies
are bundled. esbuild 0.25.12 is build-only. No WebSocket entry or SDK
source patch. The complete Client4 class retains unrelated methods.

Insert ../../src/ghostco/browser/vendor/ghost-client.js verbatim inside the plugin IIFE. Preserve its MIT
header in the distributed JS or ship LICENSES.txt alongside the plugin.
No other runtime files. Pass the trusted same-origin site root including
any deployment subpath, without trailing slash or /api/v4. Reuse one client.

    const client = ghostPreferencesClient(baseURL);
    const rows = await client.getUserPreferences(userId);
    await client.savePreferences(userId, [{user_id:userId,category,name,value}]);

Use the current user's actual ID and string values. The SDK uses fetch
credentials include and reads MMCSRF internally for non-GET requests.
The test runs the final bundle in an isolated VM with fake document and
fetch, no Node bindings inside the bundle, and no actual server requests.
