# Glossary

## Survey Exports

- **Short Version (PDF)**: A generated PDF report of survey results where all question/section details are collapsed, providing a high-level summary.
- **Expanded Version (PDF)**: A generated PDF report of survey results where all question/section details are expanded, providing full visibility into charts and verbatims. This is controlled by the `expanded=true` query parameter on the visualization route.

## Core Components

- **Survey Visualization Route**: The web endpoint (`/surveys/{survey_id}/visualisation`) responsible for rendering the interactive dashboard containing survey responses, charts, and metadata.
- **Playwright**: An automation library used by the `export-pdf` service to programmatically navigate to the visualization route, ensure all dynamic content (like Highcharts) is loaded, and capture the page as a PDF document.
- **PDF Export Modal**: The UI component (`part_modal_pdf_choice.html`) that allows users to select between different PDF export formats (Short vs. Expanded).
- **Chart Queue (`__chartQueue`)**: A JavaScript queue used during PDF generation to track and wait for Highcharts instances to finish rendering, preventing incomplete charts in the exported document.
