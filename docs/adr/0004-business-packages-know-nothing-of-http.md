# Business packages know nothing of HTTP

The rules on accounts, surveys, survey templates, questionnaires, dashboards and the LLM catalog (prompts, providers, prices) live in one package each, `accounts`, `surveys`, `survey_templates`, `questionnaires`, `dashboards` and `llm_catalog`, which a router calls with a database session. A package never sees a request, a status code or a signed-in user's roles. When it refuses, it raises its own exception, whose `reason` names the rule that failed; the router turns that reason into a status and a French message. So the rules are tested without a server, and two routes can answer the same refusal differently.

## Consequences

- Each router maps reasons to answers, in a table or with conditions. Some have a default answer, or ignore the reason: a new reason would get a wrong message there without any error, so check each router that calls the package when adding one.
- Who may see or change what is decided by the router, which passes the programs in scope. A package called without that check applies none.
- A function that writes commits its own work: two of them do not make one transaction.
