# The application brings its own database up to date at startup

OcéENS runs on one SQLite file per deployment, with no migration tool. Creating the missing tables does not change an existing one, so a column added to a model breaks every query on a database already in service.

At each start the application therefore creates the missing tables, then adds the missing columns from a list kept in the code. It compares with the real schema first, so a restart changes nothing. It then seeds in two ways:

- **Reference data, always:** the programs are reloaded from their CSV file; the default LLM provider, the exchange rate and the known prices are added when missing and never rewritten, since an administrator may have corrected them.
- **Demo data, on an empty database only:** its users hold real permissions on real programs, which must not be granted on a database in service.

## Consequences

- A new column on an existing table must also be added to that list, and must accept NULL or have a default.
- Renaming or removing a column, or changing its type, is not covered: that needs a migration written for it, or a migration tool.
- Changing the `DEFAULT_PROVIDER_*` variables has no effect once the provider exists.
