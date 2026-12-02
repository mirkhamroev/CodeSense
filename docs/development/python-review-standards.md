# Python pull request standards

These rules apply to Python application services and workers.

## Logging

Do not use print in application code. Use a module logger for operational events so the deployment can control their destination and verbosity.

Include the review or job ID when reporting a failure. Keep API keys, bearer tokens, and passwords out of log messages and exception details returned to clients.

## Error handling

Catch the specific exceptions an operation can recover from. When a worker exhausts its retries, record the failure so a caller polling the job can see its terminal state.

## Regression tests

For a bug fix, add or update a test that fails on the original behavior and passes with the fix. Assert the observable result, such as the returned value, recorded job state, or HTTP status.

## Approval

Require an explicit approval tied to the reviewed revision before exporting a summary, accepting a patch, or creating a Git branch. Cover the pending and rejected paths in tests.
