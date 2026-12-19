# Contributing

Start a short-lived `feature/*` branch from `develop`. Keep commits focused, test each public entry point, and merge verified features back into `develop` without fast-forwarding. Stabilize releases on `release/*`. Merge accepted releases into `main`, tag there, then merge back into `develop`. Fix production incidents on `hotfix/*` from `main`.

Use synthetic inputs. Keep user configuration, login state, chat content, local traces, and real service credentials outside version control. Do not count a fixture run as live acceptance. Never publish private evidence in issues or pull requests.
