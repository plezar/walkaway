## Agent skills

### Issue tracker

Issues and specs live in GitHub Issues; use the `gh` CLI. See `docs/agents/issue-tracker.md`.

When asked to implement a GitHub issue, finish the issue closeout in the same turn.
Once the acceptance criteria have been verified and code review findings addressed,
post a short summary of the changes and verification on the issue and close it as
completed. The implementation request authorizes that comment and closure.
If required work is still pending or the user asks to keep the issue open,
report the reason in the final response.

### Version control

Commit work directly to `main`. This repo has no CI and no collaborators, so changes land without pull requests.
Push `main` before closing an issue, so a closed issue always points at code on GitHub.

### Domain docs

Single-context layout: read `GLOSSARY.md` and relevant ADRs in `docs/adr/`. See `docs/agents/domain.md`.
