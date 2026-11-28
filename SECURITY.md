# Security and private configuration

Keep provider keys in environment variables or private files outside the checkout. Do not paste them into agent prompts, screenshots, logs, issues or model receipts. Runtime journals, browser profiles, OAuth tokens and generated projects are private data. The ignore rules are a convenience; inspect staged files before committing.

If a credential is exposed, revoke or rotate it immediately, then remove it from Git history and downstream copies. Deleting the latest file alone does not remove history. Report vulnerabilities through GitHub private vulnerability reporting when enabled; otherwise open a minimal issue requesting a private channel, without exploit credentials or personal data.

Web pages and model outputs are untrusted. Tech generated code requires Bubblewrap isolation. Keep the router on loopback. Publishing must use your own account configuration and explicit authorization, with current QA receipts. This source distribution carries no standing publication permission.

No scanner can prove the absence of every secret. Review every staged change and enable GitHub secret scanning/push protection where available.
