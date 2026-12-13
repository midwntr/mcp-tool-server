# Tool reliability

Remote tools fail. A tool server should set a timeout for every call and retry only transient failures such as rate limits or temporary upstream errors. Validation errors and permission failures should not be retried.

Use bounded retries with a small backoff. Return a clear error to the client when the retry budget is exhausted. Do not let one slow tool block the entire server.

Expose tool latency in the audit log. Track timeout rate, retry rate, and error rate by tool so a regression is visible before it affects users.
