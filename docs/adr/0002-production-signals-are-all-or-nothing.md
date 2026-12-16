# Production signals are all or nothing, carry no query string, and name who sent them

Errors and logs go to PostHog, a third party. What has been sent cannot be taken back, and a badly labelled signal misleads without any visible failure.

- **All three settings, or none.** Without a project token, nothing is sent and the service runs as usual. With a token but no host or environment, the application and the daemon refuse to start. Starting anyway would keep the service up, but would mix staging's errors with production's.
- **No query string leaves the server.** The Microsoft sign-in callback carries a sign-in code in its URL. Query strings are removed from every log record and every error report at the point of export, not in one logger, so that a new logger is covered too.
- **No stored value in a database error.** The text of a database error normally holds the values of the failed statement: students' answers, summaries, other people's addresses. The engine hides them, so neither a log nor an error report carries them.
- **No provider key in an error.** The HTTP client quotes the whole header when it refuses one. A key is therefore stripped, and refused if it still holds a control character, before it becomes a header; the refusal names the variable, not its value.
- **No invented identity.** A request is identified by the signed-in user's mail address, or by nobody. The summaries daemon works for no user and signs with its own fixed name: a random id per event would count one error as many users.
- **A handled provider failure is still reported.** The daemon records the failure on the summary and carries on, so nothing else would send it to error tracking. It reports the provider, the model, the HTTP status and the kind of error, never the reply: some providers repeat in it the prompt, which holds the students' answers. The start of the reply's message is kept on the summary, where an administrator reads it.

## Consequences

- Signals start when a process starts, never at import: Uvicorn sets up logging after the import and would remove the handler.
- Each process flushes its queue when it stops, so a redeployment does not lose the last signals.
- Debugging a request from its logs works without its query parameters.
