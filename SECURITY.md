# Security Policy

## Supported Versions

HullGuard is pre-1.0. Security fixes apply to `main` and the latest minor/patch release:

| Version | Supported |
| :--- | :--- |
| `0.0.5` / `main` | Yes |
| `< 0.0.5` | No (please upgrade) |

## Reporting a Vulnerability

**Do not report security vulnerabilities in public GitHub issues or pull requests.**

Please report vulnerabilities privately through [GitHub Security Advisories](https://github.com/GCheung55/HullGuard/security/advisories/new). Include:

1. A clear description of the issue and potential impact.
2. Affected module(s) (for example: `.3mf` / G-code parser, CLI file handling, `orca_plugin`, or `assets/config_ui.html`).
3. Minimal reproduction steps or sample input/payload.

We aim to acknowledge reports within 5 business days and coordinate a fix and release before public disclosure.

## Threat Scope Notes

Because HullGuard parses untrusted G-code / `.3mf` files and renders a local HTML WebView dialog, security reports involving the following are in scope:

- Path traversal or unsafe temporary/output file writes
- Zip-bomb / malformed `.3mf` archive handling or uncontrolled memory growth
- HTML/script injection (`</script>` breakout or DOM XSS) inside `src/hullguard/config_ui.py` or `src/hullguard/assets/config_ui.html`
- Unintended external network requests from the offline plugin or Config UI
