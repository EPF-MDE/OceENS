# OcéEns

EPF's teaching evaluation platform: surveys are created per program, students answer them,
and the answers are exported, visualised and summarised.

## Language boundary

The documentation, the code identifiers and the issues are in **English**. The **product**
is in French: the rendered pages, the survey questions, the seeded demo content and the
messages shown to a user stay in French, as do the route descriptions and log messages already
written in it. Quote a French label as-is rather than translating it in passing — a
translated label no longer matches what is on screen.

The code already names the domain in English; these are the same things under two names:

| In the product (French) | In the code and the docs (English) |
|---|---|
| sondage | survey (`Survey`) |
| synthèse | summary (`Summary`) |
| filière | program (`Program`, role scope) |
| animateur | facilitator |
| direction de campus | campus manager |
| responsable de programme | program manager |
| enseignant | teacher |
| verbatim | verbatim (unchanged) |

## Vocabulary

### Authentication

**Dev sign-in** (`AUTH_MODE=dev`):
Sign-in with no identity provider: you pick a user's mail address and are signed in as
them, with no proof of identity. It exists only when `AUTH_MODE=dev` and must never be
used in production.
_Avoid_: impersonation, spoofing, fake login

**Single-role user**:
A seeded user holding exactly one scoped role — `facilitator:<code>`,
`program_manager:<code>` or `campus_manager:<campus>` — and no other. They exist so that a
role's screens and its scope can be exercised through the dev sign-in: the other seeded
users either combine `admin` with a business role or hold no role at all. They are part of
the demo dataset, so they are seeded on an empty database only: a scoped role is a real
permission over a real program, not something to grant to a database already in service.
_Avoid_: test user, fake user (they are demo data, not fixtures)

**Role** and **scope**:
What a user may do, and on what. A role is stored as its name, then optionally `:` and its scopes separated by `;`: `program_manager:INFO;GEN`. A scope is a program code, or a campus for `campus_manager`. A signed-in user with no stored role is a `student`.
_Avoid_: permission, group

### Answers

**Submission**:
One student's complete set of answers to a survey. It holds no link to the user: only the **respondent** row, the invitation, records that this student has answered.
_Avoid_: response, copy

### Survey exports

- **Short Version (PDF)**: A generated PDF report of survey results where all question/section details are collapsed, providing a high-level summary.
- **Expanded Version (PDF)**: A generated PDF report of survey results where all question/section details are expanded, providing full visibility into charts and verbatims. This is controlled by the `expanded=true` query parameter on the visualization route.

### Core components

- **Survey Visualization Route**: The web endpoint (`/surveys/{survey_id}/visualisation`) responsible for rendering the interactive dashboard containing survey responses, charts, and metadata.
- **Playwright**: An automation library used by the `export-pdf` service to programmatically navigate to the visualization route, ensure all dynamic content (like Highcharts) is loaded, and capture the page as a PDF document.
- **PDF Export Modal**: The UI component (`part_modal_pdf_choice.html`) that allows users to select between different PDF export formats (Short vs. Expanded).
- **Chart Queue (`__chartQueue`)**: A JavaScript queue used during PDF generation to track and wait for Highcharts instances to finish rendering, preventing incomplete charts in the exported document.
