from lemma_pod_bundle.installs import bundle_key, bundle_version, part_origin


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


def test_a_part_the_pod_had_is_the_bundles_only_when_its_install_made_it() -> None:
    assert part_origin(existed=False, recorded_origin=None) == "created"
    assert part_origin(existed=False, recorded_origin="adopted") == "created"
    assert part_origin(existed=True, recorded_origin="created") == "created"
    # The pod's own part, rewritten or not, is never the bundle's to delete.
    assert part_origin(existed=True, recorded_origin=None) == "adopted"
    assert part_origin(existed=True, recorded_origin="adopted") == "adopted"
