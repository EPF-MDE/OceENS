## Problem Statement

Administrators currently lack a streamlined way to generate PDF exports of survey results with a choice between summary and detailed views. While CSV export is available, PDF reports are often used for sharing with stakeholders who require a formatted, readable document. Currently, the process for generating PDFs doesn't allow users to easily specify if they want all sections expanded or just a summary view.

## Solution

Introduce an "Export PDF" button in the survey management interface. This button will trigger a selection modal asking the user whether they prefer a "short" (collapsed) or "expanded" version of the report. The backend export route will be updated to accept this preference and pass it as a query parameter to the Playwright-driven visualization engine, ensuring the generated PDF matches the user's requested level of detail.

## User Stories

1. As an administrator, I want an "Export PDF" button in the survey list, so that I can quickly generate a formal PDF report for stakeholders.
2. As an administrator, I want to choose between a "short" and "expanded" version of the PDF, so that I can provide concise summaries or detailed reports depending on the recipient's needs.
3. As a stakeholder receiving a PDF, I want the content to be professionally formatted and easy to read, even without access to the web application.
4. As a user navigating the dashboard, I want the Export PDF button to look consistent with the existing CSV export button and adapt to both light and dark themes.

## Implementation Decisions

- **Backend Route Update**: The `/surveys/{survey_id}/export-pdf` route in `routers/surveys.py` will be modified to accept an optional `expanded` boolean query parameter.
- **URL Construction**: If the `expanded` parameter is true, the backend will append `?expanded=true` to the `pdf_url` used by the Playwright service.
- **UI Component (Button)**: A new button will be added to `templates/template_parts/part_show_surveys.html`, positioned immediately to the left of the existing "Export CSV" button.
- **Iconography**: The button will use an inline SVG icon representing a PDF document, utilizing `currentColor` to ensure it remains visible and aesthetically pleasing in both light and dark modes.
- **User Interface (Modal)**: A Bootstrap modal will be implemented to intercept the export process. This modal will present two clear options: "Short Version" and "Expanded Version".
- **Frontend Logic**: The modal's action buttons will execute a JavaScript redirection to the updated `export-pdf` endpoint, appending the appropriate `expanded` query parameter based on the user's selection.

## Testing Decisions

- **Functional UI Testing**: Verify that the "Export PDF" button is visible and correctly positioned next to the CSV button.
- **Modal Flow Verification**: Ensure clicking the button opens the modal and that selecting an option correctly triggers a navigation/download event.
- **Theme Compatibility Check**: Confirm the PDF icon renders correctly in both light and dark themes of the dashboard.
- **Backend Parameter Integration**: Verify via network inspection or logs that the `expanded` parameter is correctly passed from the frontend to the backend route and subsequently included in the Playwright request URL.
- **End-to-End Content Verification**: 
    - Generate a "short" PDF and verify sections are collapsed.
    - Generate an "expanded" PDF and verify all sections are expanded.

## Out of Scope

- Implementing other export formats (e.g., Excel, Word).
- Modifying the underlying Playwright or PDF generation logic.
- Adding advanced PDF customization options (e.g., custom headers/footers).

## Further Notes

The implementation relies on the existing `expanded` parameter logic already implemented in the visualization route.
