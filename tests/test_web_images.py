"""Pictures from the web for answers (app.ui.webimages): only what Commons found, only from Wikimedia, relevant or none."""

import httpx
import pytest

from app.ui.webimages import WebImageError, WebImages, relevance

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def page(index, title, thumb, mime="image/svg+xml", license="Public domain"):
    return {"index": index, "title": f"File:{title}", "imageinfo": [{
        "url": thumb.replace("/thumb", ""), "thumburl": thumb, "thumbwidth": 960, "thumbheight": 540, "mime": mime,
        "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{title}",
        "extmetadata": {"LicenseShortName": {"value": license}, "Artist": {"value": "<a href='x'>Someone</a>"}}}]}


PAGES = {"query": {"pages": {
    "1": page(1, "AES-SubBytes-ar.svg", "https://upload.wikimedia.org/wikipedia/commons/thumb/7/7f/AES-SubBytes-ar.svg/960px-a.png"),
    "2": page(2, "AES-SubBytes.svg", "https://upload.wikimedia.org/wikipedia/commons/thumb/a/a4/AES-SubBytes.svg/960px-b.png"),
    "3": page(3, "Roman military diploma160.jpg", "https://upload.wikimedia.org/x/Roman.jpg", "image/jpeg"),
    "4": page(4, "AES SubBytes evil.png", "https://evil.example/aes.png", "image/png"),
    "6": page(6, "AES SubBytes in Greek.png", "https://upload.wikimedia.org/x/greek.png", "image/png"),
    "7": page(7, "AES SubBytes autopsy.png", "https://upload.wikimedia.org/x/graphic.png", "image/png"),
    "5": page(5, "AES SubBytes step.png", "http://upload.wikimedia.org/x/plain-http.png", "image/png"),
}}}


def make(handler):
    seen = []

    def wrapped(request):
        seen.append(str(request.url))
        return handler(request)

    return WebImages(client=httpx.Client(transport=httpx.MockTransport(wrapped))), seen


def commons(request):
    if request.url.host == "commons.wikimedia.org":
        return httpx.Response(200, json=PAGES)
    if request.url.host == "upload.wikimedia.org":
        return httpx.Response(200, content=PNG, headers={"Content-Type": "image/png"})
    return httpx.Response(500)


def test_only_relevant_english_pictures_on_wikimedia_over_https_are_kept():
    web, _ = make(commons)
    found = web.search("AES SubBytes diagram")
    assert [f["title"] for f in found] == ["AES-SubBytes"]
    assert found[0]["license"] == "Public domain" and found[0]["author"] == "Someone"
    assert found[0]["source"].startswith("https://commons.wikimedia.org/wiki/")
    assert "address" not in found[0]  # the page never learns, or chooses, an address


def test_a_picture_is_fetched_only_by_the_id_a_search_gave():
    web, seen = make(commons)
    pid = web.search("AES SubBytes")[0]["id"]
    assert web.picture(pid) == (PNG, "image/png")
    assert web.picture(pid) == (PNG, "image/png")  # kept: fetched once
    assert sum("upload.wikimedia.org" in u for u in seen) == 1
    with pytest.raises(WebImageError) as caught:
        web.picture("wi_" + "0" * 20)
    assert caught.value.status == 404


def test_a_search_is_asked_once_and_an_empty_query_asks_nothing():
    web, seen = make(commons)
    web.search("AES SubBytes")
    web.search("aes subbytes")
    assert web.search("the diagram of") == []
    assert sum("commons.wikimedia.org" in u for u in seen) == 1 and sum("api.openverse.org" in u for u in seen) == 1 and len(seen) == 2  # each source once


def test_not_a_picture_or_too_large_is_refused():
    def html(request):
        if request.url.host == "commons.wikimedia.org":
            return httpx.Response(200, json=PAGES)
        return httpx.Response(200, content=b"<html>", headers={"Content-Type": "text/html"})

    web, _ = make(html)
    with pytest.raises(WebImageError) as caught:
        web.picture(web.search("AES SubBytes")[0]["id"])
    assert caught.value.status == 415


def test_commons_down_is_an_error_not_a_crash():
    web, _ = make(lambda request: httpx.Response(503))
    with pytest.raises(WebImageError):
        web.search("AES SubBytes")


def test_relevance():
    assert relevance("AES SubBytes", "AES-SubBytes.svg") == 1.0
    assert relevance("DES Feistel function", "Data Encryption Standard InfoBox Diagram.png") < 0.5
    assert relevance("Feistel cipher", "Feistel cipher diagram en.svg") == 1.0
    assert relevance("mitochondrion", "Animal mitochondrion diagram en.svg") == 1.0


UUID = "4bc43a04-ef46-4544-a0c1-63c63f56e276"
OPENVERSE = {"result_count": 3, "results": [
    {"id": UUID, "title": "Jensen Huang at Computex", "creator": "Some Photographer", "license": "by-sa", "license_version": "2.0",
     "foreign_landing_url": "https://www.flickr.com/photos/x/1", "provider": "flickr", "source": "flickr", "width": 1024, "height": 683,
     "mature": False, "tags": [{"name": "keynote"}]},
    {"id": "11111111-2222-3333-4444-555555555555", "title": "Jensen Huang portrait", "source": "wikimedia", "provider": "wikimedia", "license": "by", "mature": False},
    {"id": "66666666-7777-8888-9999-000000000000", "title": "Jensen Huang mature", "source": "flickr", "license": "by", "mature": True},
]}


def both(request):
    if request.url.host == "api.openverse.org" and request.url.path == "/v1/images/":
        return httpx.Response(200, json=OPENVERSE)
    if request.url.host == "api.openverse.org":
        return httpx.Response(200, content=PNG, headers={"Content-Type": "image/jpeg"})
    if request.url.host == "commons.wikimedia.org":
        return httpx.Response(200, json={"query": {"pages": {}}})
    return httpx.Response(500)


def test_openverse_fills_in_what_commons_lacks_with_its_credit():
    web, seen = make(both)
    found = web.search("Jensen Huang")
    assert [f["title"] for f in found] == ["Jensen Huang at Computex"]  # Commons' own copies and mature pictures are left out
    assert found[0]["license"] == "CC BY-SA 2.0" and found[0]["author"] == "Some Photographer"
    assert found[0]["site"] == "Flickr via Openverse" and found[0]["source"] == "https://www.flickr.com/photos/x/1"
    assert "address" not in found[0]
    assert web.picture(found[0]["id"]) == (PNG, "image/jpeg")
    assert seen[-1] == f"https://api.openverse.org/v1/images/{UUID}/thumb/"  # Openverse's own copy, never the photo's own site


def test_one_source_down_still_gives_the_other():
    web, _ = make(lambda r: httpx.Response(504) if r.url.host == "api.openverse.org" else commons(r))
    assert [f["title"] for f in web.search("AES SubBytes")] == ["AES-SubBytes"]
    down, _ = make(lambda r: httpx.Response(504))
    with pytest.raises(WebImageError):
        down.search("AES SubBytes")


@pytest.mark.parametrize("address", [f"https://api.openverse.org/v1/images/{UUID}/", f"https://api.openverse.org/v1/images/{UUID}/thumb/?full_size=1",
                                     "https://api.openverse.org/v1/images/../admin/thumb/", f"http://api.openverse.org/v1/images/{UUID}/thumb/",
                                     "https://live.staticflickr.com/1/2.jpg"])
def test_only_openverse_thumbnails_may_be_fetched(address):
    assert not WebImages.allowed(address)


def test_commons_addresses_with_their_tracking_query_are_kept():
    assert WebImages.allowed("https://thumb.wikimedia.org/wikipedia/commons/thumb/b/b7/Paris.jpg/960px-Paris.jpg?utm_source=commons.wikimedia.org&utm_campaign=imageinfo")


def test_openverse_failing_is_left_alone_for_a_while():
    calls = []

    def handler(request):
        calls.append(request.url.host)
        return httpx.Response(504) if request.url.host == "api.openverse.org" else commons(request)

    now = [1000.0]
    web = WebImages(client=httpx.Client(transport=httpx.MockTransport(handler)), clock=lambda: now[0])
    web.search("AES SubBytes")
    web.search("AES SubBytes step")
    assert calls.count("api.openverse.org") == 1  # resting: Commons alone
    now[0] += 301
    web.search("AES SubBytes round")
    assert calls.count("api.openverse.org") == 2
