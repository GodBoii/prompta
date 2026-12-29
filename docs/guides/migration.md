# Updating an existing checkout

Run commands from the repository root. The npm script names are unchanged.

| Previous entry point | Current entry point |
| --- | --- |
| desktop/app.py | python3 apps/desktop/app.py |
| pipeline/cli.ts | npm run pipeline -- "your request" |
| mcp/server.ts | apps/mcp/server.ts |
| desktop/build_app.sh | ./scripts/build/build-app.sh |
| desktop/build_standalone.sh | ./scripts/build/build-standalone.sh |
| catalog/validate.py | python3 scripts/maintenance/validate.py |

For a source-based MCP installation, change the path in the client configuration to the absolute path of [server.ts](../../apps/mcp/server.ts) and restart the client. For an installation managed by the desktop app, reinstall the integration from Settings after rebuilding.

Rebuild local launchers after updating. If a local providers.local.json remains in the old desktop folder, move it to apps/desktop/providers.local.json without overwriting existing settings. Keep both copies out of Git. The macOS Application Support directory and Keychain service are unchanged.
