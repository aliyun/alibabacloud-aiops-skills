# Package Acceptance Criteria

| Check | Correct | Incorrect |
|---|---|---|
| Skill entry | Register `alibabacloud-das-tools` once, at the root | Register a separate Skill for each tool |
| Routing | Match supported intent and load only the selected workflow and necessary resources | Run SQL tracing by default on unrelated or ambiguous requests |
| Publishing format | Use an English description without angle brackets, English Markdown, and the standard package directories | Use a folded description marker, ship a top-level tools directory, or leave untranslated documentation |
| Direct references | Link all tool and shared guides from `SKILL.md`; keep references independent | Link one reference from another or require a link chain to find the workflow |
| Tool isolation | Use the tool ID to namespace documentation, helpers, and tests | Depend on machine-specific paths, the source repository, or another tool's private files |
| Cloud access | Require only the selected tool's actual permissions; local SQL tracing requires none | Require cloud CLI credentials or RAM access for the local workflow |

Package checks are separate from tool regression and application verification. Run the verification steps in the corresponding entries of the root catalog.