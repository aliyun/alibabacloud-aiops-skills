# Package Maintenance Commands

Run these commands from the Skill root. For a tool's runtime commands, select that tool in the root catalog and use its command table. Do not run a tool against the Skill repository unless the repository is explicitly the intended application target.

| Operation | Command |
|---|---|
| Check package layout, publishing rules, and local links | `python3 -B -m unittest discover -s tests -v` |
| Run SQL tracing helper tests | `python3 -B -m unittest discover -s tests/das-sql-trace -v` |

The current SQL tracing workflow does not call Alibaba Cloud OpenAPI.