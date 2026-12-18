# Security

## Reporting a vulnerability

Please report vulnerabilities privately through GitHub: **Security > Report a vulnerability** on this repository. Do not open a public issue for security problems.

## How Mizan keeps keys safe

Mizan needs no API key to run. Every optional key stays on a server you control and never reaches the website or the repository.

| Key | Where it lives | Never in |
|---|---|---|
| `MIZAN_LLM__OPENAI_API_KEY` (optional) | Your local `.env` | The repo, logs, reports (stored as a secret value that prints as `**********`) |
| `HF_TOKEN` | GitHub Actions secret, and Hugging Face Space secret | The website, `config.js`, reports, logs |
| `LANGFUSE_*` (optional) | Your local `.env` | The repo |

Safeguards in place:

- `.env` and every `.env.*` file except `.env.example` are git-ignored. `.env.example` holds no values.
- Every push and pull request is scanned for leaked keys with [gitleaks](https://github.com/gitleaks/gitleaks), across the full history.
- Workflows run with read-only repository permissions, do not keep the checkout token, and pin each third-party action to a commit.
- The website is static. Its `config.js` holds only public names (dataset and Space ids). A Content-Security-Policy blocks inline and third-party scripts and limits network calls to Hugging Face.
- Everything shown on the website from reports, news or models is escaped before it reaches the page, and only `http(s)` links are rendered.
- The live-analysis Space returns short, sanitized error messages without paths or stack traces. Its token can only write to the reports dataset.
- Dependabot proposes weekly dependency and action updates.

## Recommended repository settings

In **Settings > Code security**, turn on **Secret Protection** (secret scanning and push protection), **Dependabot alerts** and **Private vulnerability reporting**. All three are free for public repositories.

On Hugging Face, create a **fine-grained** token with write access to only the Mizan dataset and website Space.
