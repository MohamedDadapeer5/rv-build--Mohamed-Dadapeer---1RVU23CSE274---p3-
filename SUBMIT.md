# How to run

Install dependencies with `python -m pip install -r requirements.txt`, then run `python -m streamlit run app.py`. Open http://localhost:8501.

# My first prompt

I have a coding challenge for a campus hiring process at Shadowfax. I need you to build a complete, working web application based on the following problem statement. — Tool: Copilot SDK in VS Code.

# Assumptions I made

- As the user confirmed, the report includes deliveries through 23:59:59 on 8 December 2026.
- As the user confirmed, only dates listed for a hub are non-delivery holidays; move a deadline to the next date not listed for that hub and preserve its time.
- As the user confirmed, a delivery exactly at the adjusted deadline is late.
- As the user confirmed, SF4103 is included as on-time despite its promise predating creation, and the inconsistency is surfaced.
- Blank delivery timestamps mean undelivered. A delivery after the report cutoff is treated as undelivered at the cutoff.
- Duplicate shipment-ID rows are counted as separate source rows and flagged because they may inflate totals. Rows with missing required identifiers/dates, invalid non-empty dates, or other promise-before-creation anomalies remain visible in data quality and are excluded from metrics when they cannot be reliably classified. Blank delivery dates are not considered invalid.
- Only shipments with an adjusted deadline at or before the report cutoff count as due.

# One thing the AI got wrong and how I caught it

The AI initially described the mixed-date parser as a risk to ISO dates, but checking SF4101 in the report showed its delivery time was parsed correctly as 4 December 2026 at 18:30. That was not the actual issue; the `pd.NA` error I caught during testing is described in “One bug I hit and how I fixed it.”

# One bug I hit and how I fixed it

The first test run failed because a pandas missing-value (`pd.NA`) was compared using tuple membership, which raised an ambiguous-boolean error. I changed the check to explicit missing/empty tests and reran the full test suite successfully. The shell also did not resolve the `streamlit` executable, so I verified the app using `python -m streamlit`.

# What I would do with more time

Add a small upload/preview flow for refreshed source files and test the report against a larger dataset with more malformed rows and holiday edge cases.
