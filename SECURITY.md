# Security Policy

## Supported Versions

Briefline is currently in its `v0.1.x` early release. Security fixes are applied to the latest release on `main`.

| Version | Supported |
| :--- | :--- |
| `0.1.x` (`main`) | Yes |

## Reporting a Vulnerability

Please **do not** report security vulnerabilities through public GitHub issues.

Instead, report them privately using GitHub's built-in **Private Vulnerability Reporting** on this repository:

- Go to the [Security Advisories](https://github.com/theTanvirCodes/briefline/security/advisories/new) page and click **Report a vulnerability**.

Include as much detail as possible to help reproduce the issue (steps, affected route or configuration, and potential impact). You can expect an initial acknowledgment within 72 hours.

## Production Deployment Notes

Before exposing Briefline on a public domain, follow the [Production Checklist](README.md#production-checklist) in the README—especially setting an external `SECRET_KEY`, `COOKIE_SECURE=true`, `APP_BASE_URL`, `ALLOWED_HOSTS`, and a trusted `FORWARDED_ALLOW_IPS` range for your reverse proxy.
