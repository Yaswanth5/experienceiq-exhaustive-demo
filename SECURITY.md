# Security Policy

ExperienceIQ is an educational demonstration that runs on one computer. The API listens on `127.0.0.1` only, accepts events only from local origins, and stores simulated data in local SQLite files. It is not designed or tested for deployment on a public network.

## Supported version

Only the latest commit on the `main` branch is supported.

## Reporting a vulnerability

Please report security problems privately through GitHub's **Report a vulnerability** form on this repository's **Security** tab (private vulnerability reporting). Do not open a public issue for a security problem.

Include what you found, how to reproduce it, and what it could affect. Never include real secrets, credentials or personal data in a report.

## Scope

In scope: the event intake API and its checks, run tokens, the browser tracker, the leak guards, the separation that keeps hidden simulation data away from agent task bundles, and the integrity checks of stored agent outputs.

Out of scope: problems that need an attacker who already controls the local computer. The project documents that the operator and the machine are part of its trust boundary ([docs/precomputed_agent_outputs.md](docs/precomputed_agent_outputs.md)). Claude Code permission settings in task bundles reduce accidental access but are not a security sandbox.

More detail: [docs/security_and_privacy.md](docs/security_and_privacy.md).
