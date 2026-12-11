"""Small, bounded email-address shape validation for public intake forms."""


def is_valid_email_address(value: str) -> bool:
    """Check a simple email shape without a backtracking regular expression.

    This does not verify mailbox existence or implement the full RFC grammar.
    """
    if not isinstance(value, str) or not value or len(value) > 254:
        return False
    if any(character.isspace() for character in value) or value.count("@") != 1:
        return False
    local, domain = value.rsplit("@", 1)
    if not local or not domain:
        return False
    first_dot = domain.find(".")
    return first_dot > 0 and first_dot < len(domain) - 1
