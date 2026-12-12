# GitHub

## Pull Requests

- Name systems in PRs and issues according to [Systems](../design/systems.md).
- Run one simplification pass after a batch of related PRs merges.
- Attach screenshots directly to the PR using only synthetic data.

## Issues

- Group multi-issue themes under an `epic` parent via native sub-issues. Record dependencies with native blocked-by links.
- Label open design questions `design` and close them once `docs/design/` records the decision.
- Name each milestone for a release or delivery outcome and define completion in its description. Assign only issues needed to reach it, including blocked issues that gate delivery.

## Project

Add maintainer-selected issues to `hakulab`'s `Assistant Bench` project when needed. Check blockers, linked PRs, and active worktrees or sessions before claiming work or marking it `Ready`. Without project access, include the status change in the handoff.

| Status        | Use                                                                                   |
| ------------- | ------------------------------------------------------------------------------------- |
| `Ready`       | Unblocked, unclaimed work, or a handoff someone else can continue                     |
| `In Progress` | Active work                                                                           |
| `Todo`        | Blocked handoff, with blocker recorded on the issue                                   |
| `Done`        | Acceptance criteria met (closing sets `Done`, and setting `Done` can close the issue) |
