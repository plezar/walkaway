# Walkaway

Walk away from long-running work. When it finishes or meets a condition you set, Walkaway resumes the same Codex or Claude Code CLI conversation so your agent can pick up where it left off.

## Get started

These installation commands require the v0.3.0 release.

You'll need macOS, an authenticated Codex or Claude Code CLI, uv, and Python 3.12 or newer. Install Python if needed, then choose the plugin for your Agent host.

**Codex CLI**

```sh
uv python install 3.12
codex plugin marketplace add plezar/walkaway --ref v0.3.0
codex plugin add walkaway@walkaway
```

**Claude Code CLI**

```sh
claude plugin marketplace add plezar/walkaway
claude plugin install walkaway@walkaway
```

Open your agent in your project and ask (the same setup works for both hosts):

> Use the Walkaway skill to set up Walkaway on this Mac.

Claude Code needs cross-session messaging (introduced in v2.1.224). Use `/bg` before leaving if you want Claude to act on a Wake-up while you are away. If you close the conversation without backgrounding it, Walkaway keeps the Wake-up pending, posts a macOS notification, and delivers it when you resume.

To try a Wake-up, ask your agent to use Walkaway to run a 30-second job that prints `walkaway-demo`, end its turn, and show you the output when it resumes.

## Try it on real work

**Run a long test suite**

> Run the full test suite with Walkaway. When it finishes, inspect the output and fix any failures.

**Watch CI that’s already running**

> Use the Rendezvous policy skill to watch the required GitHub Actions checks for PR #123. Pin the watch to the current head commit. Wake up when all required checks pass, a required check fails or is cancelled, the head commit changes, or 30 minutes pass. If a check fails, show me the first actionable error and link to the log. If all checks pass, review the diff for regressions. Ask before editing files.

A Rendezvous policy tells Walkaway when to resume. Describe the condition in plain language and let your agent handle the check.

[Setup, commands, and scheduler examples](docs/usage.md)
