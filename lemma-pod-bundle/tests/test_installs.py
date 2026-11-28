from lemma_pod_bundle.installs import bundle_key, bundle_version


def test_bundle_key_is_a_slug_of_the_name() -> None:
    assert bundle_key({"name": "Support Inbox!"}) == "support-inbox"
    assert bundle_key({"name": "  audit  "}) == "audit"


def test_bundle_key_is_none_without_a_usable_name() -> None:
    assert bundle_key({}) is None
    assert bundle_key({"name": 3}) is None
    assert bundle_key({"name": "!!!"}) is None


def test_bundle_key_is_bounded() -> None:
    key = bundle_key({"name": "a" * 300})
    assert key is not None and len(key) == 100


def test_bundle_version_reads_text_only() -> None:
    assert bundle_version({"version": " 1.2.0 "}) == "1.2.0"
    assert bundle_version({"version": 2}) is None
    assert bundle_version({}) is None
