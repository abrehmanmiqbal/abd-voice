from datetime import date, timedelta

from app import validation as v


def test_phone_normalisation_and_nanp_rules():
    assert v.normalize_phone("+1 (404) 555-0100") == "4045550100"
    assert v.normalize_phone("14045550100") == "4045550100"
    assert v.normalize_phone("123") == ""
    assert v._phone("p")("1235550100") is not None  # area code cannot start with 1
    assert v._phone("p")("4045550100") is None


def test_dob_rules():
    assert v._dob((date.today() + timedelta(days=1)).isoformat())
    assert v._dob("1800-01-01")
    assert v._dob("not-a-date")
    assert v._dob("1990-03-15") is None


def test_names_allow_unicode_and_punctuation_but_not_digits_or_markup():
    for ok in ("José", "Mary-Anne", "O'Neil", "de la Cruz", "Muñoz"):
        assert v._name(ok, "n") is None, ok
    for bad in ("", "Bob3", "<script>", "-", "x" * 51):
        assert v._name(bad, "n") is not None, bad


def test_state_accepts_names_and_codes():
    assert v.normalize_state("Georgia") == "GA"
    assert v.normalize_state("ga") == "GA"
    assert v._state("Atlantis") is not None


def test_zip_email_sex():
    assert v._zip("1234") and v._zip("30301") is None and v._zip("30301-1234") is None
    assert v._email("nope") and v._email("a@b.co") is None and v._email("") is None
    assert v._sex("Female") is None and v._sex("f") is None and v._sex("robot")


def test_missing_required_and_partial():
    errs = v.validate_patient_payload({"first_name": "X"})
    for f in v.REQUIRED_FIELDS[1:]:
        assert f in errs
    assert v.validate_patient_payload({"city": "Atlanta"}, partial=True) == {}
    assert "state" in v.validate_patient_payload({"state": "ZZ"}, partial=True)
