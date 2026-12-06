# Spec: Expand/Collapse All functionality for Survey Visualisation

## Problem Statement

When viewing survey results on the visualization page, users must manually click to expand each individual question or section to see the detailed data (charts, verbatims, etc.). This is tedious for large surveys with many questions and sections. Additionally, there is no way to share a link that opens the page in an already-expanded state.

## Solution

Introduce a global "Expand All" / "Collapse All" toggle button on the visualization page and implement logic to automatically expand all sections if the `expanded=true` query parameter is present in the URL.

## User Stories

1. As an administrator, I want an "Expand All" button so that I can quickly view all survey details without clicking each question manually.
2. As an administrator, I want a "Collapse All" button so that I can quickly return to the summary view.
3. As a user sharing a link via email or notification, I want to include an `expanded=true` parameter in the URL so that the recipient sees all results immediately upon landing on the page.

## Implementation Decisions

- **UI Component**: Add a button group or a single toggle button within the `.teacher-filter-bar` or near the KPI banner in `templates/dashboard/visualisation.html`.
- **JavaScript Logic**: 
    - Implement (or complete) the `toggleAllSections(expand: boolean)` function in the `<script>` block of `templates/dashboard/visualisation.html`.
    - Update the `DOMContentLoaded` event listener to check `URLSearchParams` for the `expanded` key. If `expanded === 'true'`, execute `toggleAllSections(true)`.
- **CSS**: Ensure that the new button matches the existing styling of the dashboard (using classes like `.btn-show-verbatim` or similar).

## Testing Decisions

- **Manual Functional Testing**: 
    - Verify that clicking "Expand All" expands all `.detailled-section` elements.
    - Verify that clicking "Collapse All" collapses them.
    - Verify that navigating to `.../visualisation?expanded=true` results in all sections being expanded on page load.
    - Verify that navigating to `.../visualisation` (without parameter) results in the default collapsed state.
- **Regression Testing**: Ensure the existing teacher filtering functionality still works correctly when expanding/collapsing all.

## Out of Scope

- Implementing a "Collapse All" button if only "Expand All" is provided (the requirement implies a toggle or both).
- Changing the underlying data structure for survey results.

## Further Notes

The implementation relies on the `expanded` parameter being passed from the FastAPI router to the Jinja2 template context, which has already been implemented in `routers/surveys.py`.
