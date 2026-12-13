# Tool server security

A tool server should authenticate every caller and authorize every tool invocation. Scoped permissions keep a read-only agent from creating tickets or deleting records.

Validate tool arguments against a schema before execution. Reject unknown properties, missing required fields, invalid enums, and out-of-range values. Do not rely on the model to provide safe input.

Write an audit event for every call: actor, method, tool, arguments, result or error, whether permission was granted, and latency. Audit logs make it possible to investigate misuse and to reproduce failures.
