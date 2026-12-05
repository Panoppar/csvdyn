# sample_data/

Test fixtures only. `appointmentlist.csv` here has fixed, known values
that several tests assert against directly (`tests/test_controller.py`,
`tests/test_security_*`, `tests/test_gui_dnd_parsing.py`) -- don't edit
its contents without checking those tests.

For large, realistic multi-month mock hospital data covering every file
type (for manual testing, demos, or a downstream analytics/dashboard),
see [`mock_data/`](../mock_data/) instead -- kept deliberately separate
so test fixtures never get overwritten by a mock-data regeneration, and
vice versa.
