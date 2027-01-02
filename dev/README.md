# dev branch: mock data for csvdyn

This branch is `main` plus development-only material. **Never ship it to staff
PCs.** `main` is merged into `dev` (never the other way); new work goes to
`main` through a feature branch and pull request.

- `mock_data/`: made-up hospital exports, one per report type, to try the
  desktop app, kmch-admin's upload page and kmch-bi's hospital pipeline.
  No real patients.
- `.env.example`: settings the old web platform used; kept for reference.

kmch-bi's `dev` branch has `tools/load_mock_hospital_data.py`, which lands
these files (after csvdyn processes them) for demos.
