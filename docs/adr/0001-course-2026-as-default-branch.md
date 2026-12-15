# `course-2026` becomes the default branch for the semester

> **Status: no longer in force since December 2026.** `main` is the default branch again, and
> contributions target `main`. The `course-2026*` branches stay frozen for the course that used
> them: nothing is merged into them any more. What the course built, the dev sign-in and the
> per-role seed included, came back to `main` through the `dev-cws-2026` branch, with `main`'s
> own changes. The rest of this page is the decision as taken at the start of the semester.

For the 2026–27 *Complex Web Services* course, about twenty students were to fork OcéEns and
fork the default branch: `course-2026` therefore became the repository's default branch, the
branch forks started from and the branch pull requests targeted (including the dev sign-in,
#82, and the per-role seed, #84). Later in the semester, `course-2026-fallback-posthog`, which
continues it, took its place as the default. `main` was to be left untouched during the
semester, to give students a stable base and to keep course-specific code out of it; no
`main` → `course-2026` synchronisation was planned before the end of the semester.
