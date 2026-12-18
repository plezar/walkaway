# Walkaway plugin distribution plan

Design notes from the plugin distribution interview. The implementation spec is
tracked in [GitHub issue #35](https://github.com/plezar/walkaway/issues/35) and
[Claude Code support issue #40](https://github.com/plezar/walkaway/issues/40).
Use those issues as the authoritative implementation scope.

## Distribution and setup

Distribute Codex and Claude Code plugins from this repository using their
respective root manifests and GitHub marketplace definitions. Both plugins
share the root Walkaway and Rendezvous policy skills and one version tag with
the CLI. The supported platforms are Codex CLI and Claude Code CLI on macOS.
Additional operating systems and Agent hosts are future work.

The user installs the plugin and asks the agent to set up Walkaway. The agent
installs a specific compatible CLI release from GitHub into a persistent tool
environment, checks compatibility, and registers the shared background monitor.
The Claude Code plugin also supplies a SessionStart hook to record the current process and deliver pending Wake-ups.
Setup asks bypass-permissions users whether to enable cross-session inbound
acceptance, explains that other programs running as their user could then
start turns, and changes user settings only with explicit consent. The
installed command is available as `walkaway` without a maintained checkout.
PyPI publication is deferred.

Verify the supported plugin manifest and distribution mechanism during
implementation; marketplace listing is a separate distribution step.

## Compatibility and fallback

Publish tested Codex and Claude Code versions. A newer or untested version
can delegate when the capability checks pass. Use checks of the capabilities required for monitoring and
Wake-up delivery. Known incompatibilities and failed checks produce actionable
errors before launching new work.

The agent should continue ordinary execution and polling when compatibility
prevents a launch. It should not require the user to interrupt or restart the
agent session to keep working, and should leave host version changes to the user.
The agent must follow applicable scheduler and resource rules during fallback.

Preserve existing job and Wake-up recovery behavior. An ambiguous submission
requires reconciliation before retrying; fallback must not duplicate work.
Delivery problems must not cancel running jobs. Claude Code Wake-ups stay
pending with a macOS notification when the conversation is closed without
backgrounding; resume delivers the pending Wake-up. A conversation moved with
`/bg` can receive the Wake-up while the user is away. Preserve saved evidence and
pending or uncertain Wake-ups for recovery. An unavailable delivery channel
cannot guarantee an immediate warning to an idle conversation.

Assess existing checks and extend them where needed. Test installation from a
built package outside the checkout and exercise end-to-end Wake-up delivery.
Automate compatibility checks for new stable Codex and Claude Code releases,
including real Wake-up delivery and Claude Code background forks. An Agent host
release alone does not require a Walkaway release.

## Runtime updates

The plugin specifies compatible CLI releases. The agent automatically installs
a newer CLI only when required by the plugin or needed for compatibility repair.
An Agent host version change alone does not trigger an upgrade.

Defer runtime replacement while jobs or Wake-ups remain outstanding. Keep using
the installed runtime if compatible; otherwise use ordinary execution and
polling for new work. Runtime upgrades must account for the persistent monitor,
not just replace package files.

## Scheduler integration

Local delegation works without scheduler or SSH configuration. Scheduler access
and resource policy remain the user's or agent's responsibility.

Use the existing rendezvous-policy skill to configure workload evidence and
Wake-up conditions for scheduler integration. Preserve that skill's existing
behavior; do not add a separate approval system or mandatory per-job user
confirmation.

## Implementation boundaries

Inspect the existing implementation before introducing new lifecycle or policy
mechanisms. Submission reconciliation, detached job execution, and Wake-up
recovery already exist. Packaging, installation, diagnostics, and skill
instructions should build on those mechanisms.

Determine exact tested versions and platform prerequisites through inspection
and testing rather than asking the user to select technical version numbers.
The glossary defines Agent host, Conversation, and Wake-up for both plugins.
