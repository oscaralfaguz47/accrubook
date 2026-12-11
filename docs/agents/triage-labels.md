# Triage labels

The engineering skills speak in terms of five canonical triage roles. This file maps those roles
to the label strings used in this repository's issue tracker.

| Role              | Label in this tracker | Meaning                                              |
| ----------------- | --------------------- | ---------------------------------------------------- |
| `needs-triage`    | `needs-triage`        | The maintainer needs to evaluate this issue          |
| `needs-info`      | `needs-info`          | Waiting on the reporter for more information         |
| `ready-for-agent` | `ready-for-agent`     | Fully specified, ready for a coding agent to build   |
| `ready-for-human` | `ready-for-human`     | Needs the maintainer (settings, secrets, approvals)  |
| `wontfix`         | `wontfix`             | Will not be actioned                                 |

When a skill mentions a role (for example "apply the AFK-ready triage label"), use the matching
label from this table. `ready-for-human` covers everything reserved for the maintainer in
CONTRIBUTING: repository settings, rulesets, environments, secrets and deployment approvals.
