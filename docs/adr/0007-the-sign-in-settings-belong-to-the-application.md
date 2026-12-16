# The sign-in settings belong to the application

`create_app` takes the sign-in settings and keeps them in `app.state`. The routes and the site header read them from the request's application, and a business package that needs one, such as the accepted e-mail domains, gets it as an argument. So one process can hold several applications with different settings, and the sign-in tests build one each.

`oceens.main` still builds `app` when it is imported, from the environment and `.env`: `uvicorn oceens.main:app` imports it, and an invalid configuration must stop it there with code 1.

The database stays outside these settings. Its engine is created when `oceens.core.database` is imported, from `LOCAL_DATABASE_DIR`, and every application of a process shares it. Nothing needs two databases in one process, and the startup, the seed, the summaries daemon and the Excel importer all use that engine.

## Consequences

- The tests still set `LOCAL_DATABASE_DIR` before they import the application, in `tests/conftest.py`.
- The summaries daemon signs nobody in, but reads the sign-in settings when it starts, so an invalid configuration stops it as it stops the application.
- The PostHog settings are still read from the environment by `production_signals`.
