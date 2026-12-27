from utils import (
    convert_back_rating,
    convert_rating,
    encode_auth_headers,
    parse_query,
    parse_tags,
    parse_tags_str,
    strip_json_suffix,
    tags_str,
)


def test_strip_json_suffix():
    assert strip_json_suffix("123.json") == "123"
    assert strip_json_suffix("123") == "123"
    assert strip_json_suffix("alice.json") == "alice"


def test_convert_rating():
    assert convert_rating("s") == "safe"
    assert convert_rating("safe") == "safe"
    assert convert_rating("g") == "safe"
    assert convert_rating("general") == "safe"
    assert convert_rating("q") == "sketchy"
    assert convert_rating("questionable") == "sketchy"
    assert convert_rating("sensitive") == "sketchy"
    assert convert_rating("e") == "unsafe"
    assert convert_rating("explicit") == "unsafe"
    assert convert_rating("unsafe") == "unsafe"
    assert convert_rating("unknown_val") is None
    assert convert_rating(None) is None


def test_convert_back_rating():
    assert convert_back_rating("safe") == "s"
    assert convert_back_rating("sketchy") == "q"
    assert convert_back_rating("unsafe") == "e"
    assert convert_back_rating(None) == "g"


def test_parse_query_ratings():
    assert parse_query("rating:s") == "safety:safe"
    assert parse_query("rating:safe") == "safety:safe"
    assert parse_query("-rating:e") == "-safety:unsafe"
    assert parse_query("rating:questionable cat") == "safety:sketchy cat"


def test_parse_query_orders():
    assert parse_query("order:score") == "sort:score"
    assert parse_query("order:favcount") == "sort:favs"
    assert parse_query("order:id_desc") == "sort:id"
    assert parse_query("order:random") == "sort:random"
    assert parse_query("cat order:score dog") == "cat sort:score dog"


def test_parse_query_favorites_and_uploader():
    assert parse_query("ordfav:alice") == "fav:alice"
    assert parse_query("uploader:bob") == "user:bob"
    assert parse_query("-uploader:bob") == "-user:bob"


def test_parse_tags():
    assert parse_tags("tag1, tag2, [tag3]") == ["tag1", "tag2", "tag3"]
    assert parse_tags(["tag1", "", "tag2"]) == ["tag1", "tag2"]
    assert parse_tags("") == []
    assert parse_tags_str("tag1, 'tag2', \"tag3\"") == "tag1 tag2 tag3"


def test_tags_str():
    tags = [
        {"names": ["cat", "feline"], "category": "general"},
        {"names": ["hat"], "category": "general"},
        "raw_tag",
    ]
    assert tags_str(tags) == "cat hat raw_tag"


def test_encode_auth_headers():
    encoded = encode_auth_headers("user", "pass:word")
    assert encoded == "dXNlcjpwYXNzOndvcmQ="


def test_parse_query_extended_orders():
    assert parse_query("order:favcount_asc") == "sort:favs-asc"
    assert parse_query("order:fav_asc") == "sort:favs-asc"
    assert parse_query("order:tagcount_asc") == "sort:tag-count-asc"
    assert parse_query("order:tag_count_asc") == "sort:tag-count-asc"
    assert parse_query("order:date_asc") == "sort:creation-date-asc"


def test_parse_query_ranges():
    assert parse_query("score:>10") == "score:11.."
    assert parse_query("score:>=10") == "score:10.."
    assert parse_query("score:<5") == "score:..4"
    assert parse_query("score:<=5") == "score:..5"
    assert parse_query("score:5..10") == "score:5..10"
    assert parse_query("score:>abc") == "score:abc.."
    assert parse_query("score:<abc") == "score:..abc"
    assert parse_query("favcount:>5") == "fav-count:6.."
    assert parse_query("fav_count:>=2") == "fav-count:2.."
    assert parse_query("tagcount:>=3") == "tag-count:3.."
    assert parse_query("id:>100") == "id:101.."
    assert parse_query("-score:>=50") == "-score:50.."


def test_parse_query_filetype_and_status():
    assert parse_query("filetype:mp4") == "type:video"
    assert parse_query("filetype:gif") == "type:animation"
    assert parse_query("filetype:png") == "type:image"
    assert parse_query("ext:webm") == "type:video"
    assert parse_query("-filetype:mp4") == "-type:video"
    assert parse_query("cat status:any dog") == "cat dog"
    assert parse_query("status:all rating:s") == "safety:safe"
    assert parse_query("status:active") == ""
    assert parse_query("-status:any") == "-status:any"


def test_ttl_cache_expiry_and_lru(monkeypatch):
    from config import config
    from services.cache import TTLCache

    clock = {"now": 100.0}
    monkeypatch.setattr("services.cache.time.monotonic", lambda: clock["now"])
    monkeypatch.setattr(config, "CACHE_TTL", 10)

    cache = TTLCache(max_size=2)
    cache.set("a", 1)
    cache.set("b", 2)
    assert cache.get("a") == 1  # promotes "a" over "b"

    cache.set("c", 3)  # evicts LRU key "b"
    assert cache.get("b") is None
    assert cache.get("a") == 1
    assert cache.get("c") == 3

    clock["now"] += 11.0
    assert cache.get("a") is None
    assert cache.get("c") is None

    monkeypatch.setattr(config, "CACHE_TTL", 0)
    cache.set("d", 4)
    assert cache.get("d") is None


