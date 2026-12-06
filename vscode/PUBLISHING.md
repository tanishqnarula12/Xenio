# Publishing XENIO Code's extension

These are for the maintainer. Both stores publish under an account that only you can create, so each token stays with you. Type it into your own terminal, never into a chat.

## Build
```sh
cd vscode && npm ci && npm run package        # → xenio-code.vsix (checks types, bundles, packages)
```
Raise `version` in `package.json` (and `__version__` in `app/code/__init__.py`), then add a line to `CHANGELOG.md`.

## GitHub release (what `install.sh` downloads)
```sh
gh release create code-v0.2.0 vscode/xenio-code.vsix --title "XENIO Code 0.2.0" --notes-file vscode/CHANGELOG.md
```

## Visual Studio Marketplace (VS Code)
1. Sign in at https://marketplace.visualstudio.com/manage and create a publisher. Its ID must match `"publisher"` in package.json (currently `xenio`; if that ID is taken, pick another and change package.json).
2. At https://dev.azure.com, create a Personal Access Token with **Marketplace → Manage**, for "All accessible organizations".
3. Run `npx vsce login <publisher>` and paste the token when asked.
4. Run `npx vsce publish` (or `npx vsce publish --packagePath xenio-code.vsix`).

## Open VSX (Cursor, Antigravity, Windsurf, VSCodium)
1. Sign in at https://open-vsx.org with GitHub, sign the publisher agreement, and create an access token under Settings → Access Tokens.
2. Run `npx ovsx create-namespace <publisher> -p <token>` (once).
3. Run `npx ovsx publish xenio-code.vsix -p <token>`.
