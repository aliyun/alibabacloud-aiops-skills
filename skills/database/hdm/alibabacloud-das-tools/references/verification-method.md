# Package Verification

From the Skill root, run the package checks, then run each tool's test suite in a separate process so that test module names do not collide:

```bash
python3 -B -m unittest discover -s tests -v && (
  for tool_tests in tests/*/; do
    python3 -B -m unittest discover -s "$tool_tests" -v || exit 1
  done
)
```

- Package tests check the layout, disallowed characters in the description, leftover untranslated Chinese text, direct catalog links, and shared CLI guide and manifest. These checks complement the publisher's validator; run that validator before release.
- In a client with the Skill installed, test a clear tool request and a nonmatching request. Only the matching request should load the workflow. Static checks do not prove client routing.
- Check runtime commands, user confirmation, application behavior, and rollback using the selected tool's verification entry in the root catalog. Do not report unperformed checks as passed.
- If a future tool calls Alibaba Cloud OpenAPI, verify its actual API calls and CLI parameters against the dependency inventory, authentication requirements, and RAM permissions. No current tool calls those APIs.