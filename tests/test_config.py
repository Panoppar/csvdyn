from csvdyn.config import load_ruleset


def test_load_ruleset_from_default_path():
    rs = load_ruleset()
    assert rs.policy.unknown_columns == "drop"
    assert len(rs.rules) >= 15
    appointment_list = next(r for r in rs.rules if r.name == "appointment_list")
    assert appointment_list.must_hash == ["hn"]


def test_match_appointment_list_header():
    rs = load_ruleset()
    header = ["no.", "date", "time", "hn", "gender", "age", "name", "phone", "nok phone", "nok name", "status", "comment"]
    rule = rs.match(header)
    assert rule is not None
    assert rule.name == "appointment_list"


def test_match_returns_none_for_unknown_header():
    rs = load_ruleset()
    assert rs.match(["foo", "bar"]) is None


def test_match_is_case_and_order_insensitive():
    rs = load_ruleset()
    header = ["COMMENT", "Status", "Nok Name", "NOK PHONE", "Phone", "Name", "Age", "Gender", "HN", "Time", "Date", "No."]
    rule = rs.match(header)
    assert rule is not None
    assert rule.name == "appointment_list"
