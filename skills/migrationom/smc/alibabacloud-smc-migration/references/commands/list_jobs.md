# `list_jobs` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: List migration jobs in a target region
- Parameters: `region_id:string*`<br>`source_id:string`<br>`status:Ready|Running|Stopped|InError|Finished|Waiting|Expired|Deleting|TestRunning|TestSucceed|TestNotPass`<br>`page_size:integer`<br>`locked_language:zh-CN|en-US*`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=read; registry_effect=none; availability=available
- Example args: `{"region_id":"cn-hangzhou","locked_language":"zh-CN"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Pass an exact confirmed target `region_id`; omission returns a code-owned user-input boundary and never falls back to a default region.
- Omit status for all states; Running means formal migration in progress and TestRunning means a test run in progress. Unsupported status values return INVALID_JOB_STATUS before any cloud query; never interpret an invalid filter as no jobs.
- The command checks region identity and filters source_id/status across at most 100 API pages. page_size (1–50, default 50) controls each request, not the result limit. Incomplete or inconsistent pages return JOB_LIST_INCOMPLETE without partial rows; never interpret that error as no jobs or paginate with extra launcher calls.
- For a user-visible list, render the returned terminal `message` verbatim; the command owns rows, missing values, and the empty-list result.
