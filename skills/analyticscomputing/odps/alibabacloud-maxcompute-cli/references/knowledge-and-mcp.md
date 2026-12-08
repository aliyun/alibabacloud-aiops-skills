# Knowledge base and MCP

## Look up product guidance

Use `kb search` to find documentation passages by keyword and `kb ask` for cited answers to a specific MaxCompute question. Use an existing authorized identity and `mcp.enabled: true`. Send public function names, syntax terms, error codes, or a generalized question. Keep internal SQL, data values, and credentials local.

An explicit `--config` replaces the default config. When using a separate file with environment-provided STS, set the verified `auth.project` and `auth.endpoint`. `default_project` sets the session default. Continue to obtain credentials through the approved provider.

Cite the actual `data.search.matches[].uri` or `data.citations[].uri` and describe the scope and gaps of the supporting evidence. Verify table structure and values through the appropriate metadata or query commands. [Metadata and permissions](command-patterns.md)

## Connect an MCP client

At the user's request, use `mcp serve` to expose the tools available to the active identity over stdio. Standard output is JSON-RPC. Check tool visibility, permissions, and possible MaxAgent Credits charges. Configure the client's confirmation for writes and job cancellation according to their effects. Verify initialization and the tool list before reporting the connection ready.
