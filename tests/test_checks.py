from sdd_core.checks import known_checks, mask_pii, run_check


def test_sensitive_content_detects_email():
    r = run_check("sensitive_content", "contato: alguem@exemplo.com")
    assert not r.passed


def test_sensitive_content_clean():
    assert run_check("sensitive_content", "# Doc\n\nsem pii").passed


def test_mask_pii_replaces_same_length():
    masked = mask_pii("mail joao@x.com fim")
    assert "joao@x.com" not in masked and "*" in masked


def test_language_requires_h1_start():
    assert run_check("language", "# Título\n\ncorpo").passed
    assert not run_check("language", "I'll fetch...\n\n# Título").passed


def test_unknown_check_passes_with_note():
    r = run_check("nope", "x")
    assert r.passed and "desconhecido" in r.detail


def test_known_checks_listed():
    assert {"sensitive_content", "language"} <= set(known_checks())
