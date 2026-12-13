# TripMate AI frontend audit

Baseline b8b3847. This code review and browser walkthrough covers planning, conversation, approval and history. No conversion or satisfaction improvement was measured.

## Ten findings

| Before | Change and verification |
| --- | --- |
| 1. The form skipped native validation and only checked four missing fields. | Reject past dates, identical cities, invalid counts and low budgets. Focus the problem field. Try 31 days. |
| 2. Failed requests discarded dates, destination and notes. | Retain the draft in memory. The browser test retries after an HTTP 503 with the original notes. |
| 3. Opening a saved trip left an unrelated conversation active. | Clear the thread and transcript so feedback cannot modify that other plan. Check the stored ID after reopening a trip. |
| 4. A late restore or saved-trip response could overwrite a newer request. | Discard stale responses and prevent switching while streaming. Test with a delayed state request. |
| 5. An interrupted stream could stop without explaining why. | Check for a final result or error event and report premature disconnects. |
| 6. Unavailable history looked like empty history. Missing trips failed silently. | Show distinct load and open errors and a retry control. Test with a failed trips endpoint. |
| 7. At 390 px, optional controls pushed the submit button below the fold. Chat and history came even later. | Pair fields, collapse preferences and provide a top-level drawer. At 390 × 844 the action fits on the first screen. |
| 8. Six idle workflow icons preceded the form. Phones hid their explanations. | Reserve progress for active plans. The conversation keeps the detailed step log. |
| 9. Numeric steppers lacked accessible input names. Group totals required mental division. | Name the inputs and show per-person cost. Check ₹50,000 for two travellers. |
| 10. The eight guide destinations were tucked inside a datalist. Chat examples sent immediately. | Select an illustrated postcard to populate an editable destination without sending anything. Test touch and keyboard navigation. |

## Research and visual decisions

[Baymard’s travel research](https://baymard.com/research-articles/travel-site-ux-best-practices) highlights personal preferences in accommodation decisions. The planner keeps interests and notes available alongside the core trip fields. [W3C form guidance](https://www.w3.org/WAI/tutorials/forms/notifications/) informed error feedback and focus. [W3C carousel guidance](https://www.w3.org/WAI/tutorials/carousels/) informed manual navigation. [W3C reduced motion](https://www.w3.org/WAI/WCAG22/Techniques/css/C39) informed the animation fallback.

Original style checks flagged thin dividers, small body copy, little imagery, weak focal emphasis and limited motion. The redesign borrows Indian rail tourism poster composition. The eight local guide destinations become selectable postcards. The AI-generated panorama and eight-panel illustration supply the teal and cream palette. Block-print motifs remain in the workflow. Local DM Sans and DM Serif Display files include their licenses.

The style inspector flags the floating form shadow, reads an optional field legend as a headline label and undercounts CSS sprite artwork and interaction-driven motion. The form deliberately overlaps the scene. The gallery scrolls within its own viewport without autoplay.

## Verification

Run python -m pytest -q in the project environment. Install the optional playwright Python package and Chrome to include tests/test_browser.py. Requests go through FastAPI TestClient with the repository’s scripted model, offline tools and temporary storage. All 19 tests passed, including 320, 390 and 1440 px browser flows. The existing API test checks actual PDF and calendar contents. Live AI and prices require configured services.
