from app.main import decode_page_pair_key, encode_page_pair_key


def test_encode_page_pair_key_is_stable_and_sorted() -> None:
    encoded = encode_page_pair_key("/b", "/a")

    assert encoded == "/a||/b"
    assert decode_page_pair_key(encoded) == ("/a", "/b")
