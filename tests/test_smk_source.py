"""Fork: the SMK (National Gallery of Denmark) museum source, with a recorded API shape."""

import pytest

from art_frames import sources

ROW = {
    "object_number": "KMS1",
    "public_domain": True,
    "has_image": True,
    "titles": [{"title": "The Fall of the Titans"}],
    "production": [{"creator": "Cornelis Cornelisz. van Haarlem"}],
    "production_date": [{"period": "1588-1590"}],
    "image_iiif_id": "https://iip.smk.dk/iiif/jp2/KMS1.tif.jp2",
    "image_thumbnail": "https://iip-thumb.smk.dk/iiif/jp2/KMS1.tif.jp2/full/!1024,/0/default.jpg",
}


def test_a_public_domain_record_becomes_an_artwork():
    item = sources._smk(ROW)
    assert item["source"] == "smk" and item["source_id"] == "KMS1"
    assert item["image"] == "https://iip.smk.dk/iiif/jp2/KMS1.tif.jp2/full/!3840,3840/0/default.jpg"
    assert item["artist"].startswith("Cornelis") and item["year"] == "1588-1590"


@pytest.mark.parametrize("change", [{"public_domain": False}, {"has_image": False},
                                    {"image_iiif_id": "https://evil.example/x", "image_native": "https://evil.example/y"},
                                    {"object_number": "../../etc"}])
def test_records_without_a_free_approved_image_are_refused(change):
    with pytest.raises(ValueError):
        sources._smk({**ROW, **change})


def test_search_and_lookup_use_only_the_smk_hosts(monkeypatch):
    seen = []

    def fake(url, *, hosts):
        seen.append((url, hosts))
        return {"found": 30, "items": [ROW]}

    monkeypatch.setattr(sources, "get_json", fake)
    page = sources.search("smk", "Haarlem", 1)
    assert [item["source_id"] for item in page.items] == ["KMS1"] and page.has_more
    assert sources.artwork("smk", "KMS1")["title"] == "The Fall of the Titans"
    assert all(url.startswith("https://api.smk.dk/api/v1/art/") and hosts == sources.SMK_HOSTS for url, hosts in seen)
