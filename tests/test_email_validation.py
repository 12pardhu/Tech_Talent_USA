import pytest

from email_validation import is_valid_email_address


@pytest.mark.parametrize("address", [
    "candidate@example.com", "first.last+tag@example.co.in", "name@sub.example.org",
])
def test_accepts_basic_email_addresses(address):
    assert is_valid_email_address(address)


@pytest.mark.parametrize("address", [
    "", "plain-text", "@example.com", "candidate@", "candidate@example",
    "candidate@@example.com", "candidate @example.com",
    "candidate@example.com ", "a" * 255 + "@example.com",
])
def test_rejects_malformed_or_oversized_email_addresses(address):
    assert not is_valid_email_address(address)
