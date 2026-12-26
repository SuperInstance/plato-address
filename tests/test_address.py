"""Tests for the plato-address package."""
import time

import pytest

from plato_address import AddressBook, NavHistory, RoomAddress


@pytest.fixture
def book():
    """An address book with a three-level room hierarchy."""
    book = AddressBook()
    book.add_room("root", domain="general")
    book.add_room("alpha", domain="general", parent="root")
    book.add_room("alpha-1", domain="general", parent="alpha")
    book.add_room("beta", domain="special", parent="root")
    return book


# --------------------------------------------------------------------- #
# Room management
# --------------------------------------------------------------------- #


def test_add_room_returns_the_address():
    book = AddressBook()

    addr = book.add_room("root", domain="general", tag="primary")

    assert isinstance(addr, RoomAddress)
    assert addr.name == "root"
    assert addr.domain == "general"
    assert addr.metadata == {"tag": "primary"}
    assert addr.children == []


def test_add_room_registers_the_child_on_its_parent(book):
    assert "alpha" in book.children_of("root")
    assert "alpha-1" in book.children_of("alpha")


def test_add_room_rejects_a_duplicate_name(book):
    with pytest.raises(ValueError):
        book.add_room("root")


def test_add_rooms_bulk_registers(book):
    added = book.add_rooms([
        {"name": "gamma", "domain": "general"},
        {"name": "delta", "domain": "general", "parent": "root"},
    ])

    assert [a.name for a in added] == ["gamma", "delta"]
    assert book.room_exists("gamma")
    assert "delta" in book.children_of("root")


def test_get_room_and_get_rooms(book):
    assert book.get_room("root").domain == "general"
    assert book.get_room("missing") is None
    assert book.get_rooms(["root", "missing"]) == {
        "root": book.get_room("root"),
        "missing": None,
    }


def test_remove_room_drops_the_room_and_its_children_link(book):
    assert book.remove_room("alpha") is True

    assert book.room_exists("alpha") is False
    assert "alpha" not in book.children_of("root")


def test_remove_room_also_deregisters_its_services(book):
    book.register_service("svc", "alpha")

    book.remove_room("alpha")

    assert book.service_exists("svc") is False
    assert book.services_in_room("alpha") == []


def test_remove_room_returns_false_for_an_unknown_room(book):
    assert book.remove_room("missing") is False


def test_path_to_walks_up_to_the_root(book):
    assert book.path_to("alpha-1") == ["root", "alpha", "alpha-1"]
    assert book.path_to("root") == ["root"]


def test_search_matches_names_and_domains(book):
    names = {r.name for r in book.search("alpha")}
    assert names == {"alpha", "alpha-1"}

    domains = {r.name for r in book.search("special")}
    assert domains == {"beta"}


# --------------------------------------------------------------------- #
# Address resolution
# --------------------------------------------------------------------- #


def test_resolve_matches_an_exact_path(book):
    assert [r.name for r in book.resolve("root.alpha")] == ["alpha"]


def test_resolve_expands_a_wildcard_segment(book):
    assert {r.name for r in book.resolve("root.*")} == {"alpha", "beta"}


def test_resolve_requires_the_same_depth(book):
    # "root.alpha.alpha-1" is three levels deep, so a two-part pattern
    # cannot match it.
    assert book.resolve("root.alpha") == [book.get_room("alpha")]
    assert [r.name for r in book.resolve("root.alpha.alpha-1")] == ["alpha-1"]


def test_resolve_of_an_unknown_path_is_empty(book):
    assert book.resolve("nope.*") == []


# --------------------------------------------------------------------- #
# Heartbeats
# --------------------------------------------------------------------- #


def test_heartbeat_room_refreshes_the_timestamp(book):
    room = book.get_room("root")
    room.last_heartbeat = time.time() - 1000

    assert book.heartbeat_room("root") is True
    assert room.is_healthy is True


def test_heartbeat_room_returns_false_for_an_unknown_room(book):
    assert book.heartbeat_room("missing") is False


def test_heartbeat_service_refreshes_the_timestamp(book):
    svc = book.register_service("svc", "root")
    svc.last_heartbeat = time.time() - 1000

    assert book.heartbeat_service("svc") is True
    assert svc.is_healthy is True


def test_heartbeat_service_returns_false_for_an_unknown_service(book):
    assert book.heartbeat_service("missing") is False


def test_rooms_are_split_into_healthy_and_unhealthy(book):
    room = book.get_room("root")
    room.last_heartbeat = time.time() - 1000

    assert [r.name for r in book.unhealthy_rooms()] == ["root"]
    assert "root" not in [r.name for r in book.healthy_rooms()]


def test_a_non_positive_heartbeat_interval_is_always_healthy():
    book = AddressBook()
    addr = book.add_room("root", heartbeat_interval=0)
    addr.last_heartbeat = time.time() - 1000

    assert addr.is_healthy is True


# --------------------------------------------------------------------- #
# Service discovery
# --------------------------------------------------------------------- #


def test_register_service_returns_the_record(book):
    svc = book.register_service("svc", "root", endpoint="http://svc", tier="web")

    assert svc.name == "svc"
    assert svc.room == "root"
    assert svc.endpoint == "http://svc"
    assert svc.metadata == {"tier": "web"}
    assert svc.is_healthy is True


def test_register_service_rejects_a_duplicate_name(book):
    book.register_service("svc", "root")

    with pytest.raises(ValueError):
        book.register_service("svc", "alpha")


def test_register_service_rejects_an_unknown_room(book):
    with pytest.raises(ValueError):
        book.register_service("svc", "missing")


def test_register_services_bulk_registers(book):
    added = book.register_services([
        {"name": "svc-a", "room": "root"},
        {"name": "svc-b", "room": "alpha"},
    ])

    assert [s.name for s in added] == ["svc-a", "svc-b"]
    assert [s.name for s in book.services_in_room("alpha")] == ["svc-b"]


def test_find_service_and_find_services(book):
    svc = book.register_service("svc", "root")

    assert book.find_service("svc") is svc
    assert book.find_service("missing") is None
    assert book.find_services(["svc", "missing"]) == {"svc": svc, "missing": None}


def test_deregister_service(book):
    book.register_service("svc", "root")

    assert book.deregister_service("svc") is True
    assert book.find_service("svc") is None
    assert book.services_in_room("root") == []


def test_deregister_service_returns_false_for_an_unknown_service(book):
    assert book.deregister_service("missing") is False


def test_discover_finds_services_by_room_pattern(book):
    book.register_service("svc-a", "alpha")
    book.register_service("svc-b", "beta")
    book.register_service("svc-c", "alpha-1")

    found = {s.name for s in book.discover("root.*")}

    assert found == {"svc-a", "svc-b"}


def test_services_are_split_into_healthy_and_unhealthy(book):
    svc = book.register_service("svc", "root")
    svc.last_heartbeat = time.time() - 1000

    assert [s.name for s in book.unhealthy_services()] == ["svc"]
    assert book.healthy_services() == []


# --------------------------------------------------------------------- #
# Conflicts and stats
# --------------------------------------------------------------------- #


def test_conflicts_reports_names_already_in_use(book):
    book.register_service("svc", "root")

    assert book.conflicts(room_name="root") == ["root"]
    assert book.conflicts(service_name="svc") == ["svc"]
    assert book.conflicts(room_name="root", service_name="svc") == ["root", "svc"]
    assert book.conflicts(room_name="missing", service_name="missing") == []


def test_stats_summarise_the_book(book):
    book.register_service("svc", "root")

    stats = book.stats

    assert stats["rooms"] == 4
    assert stats["roots"] == 1
    assert stats["services"] == 1
    assert stats["healthy_rooms"] == 4
    assert stats["healthy_services"] == 1


# --------------------------------------------------------------------- #
# Navigation history
# --------------------------------------------------------------------- #


def test_navigation_history_tracks_the_current_room():
    history = NavHistory()
    history.push("a")
    history.push("b")

    assert history.current() == "b"
    assert history.stats == {"entries": 2, "position": 1}


def test_navigation_history_walks_back_and_forward():
    history = NavHistory()
    history.push("a")
    history.push("b")
    history.push("c")

    assert history.back() == "b"
    assert history.back() == "a"
    assert history.back() is None
    assert history.forward() == "b"
    assert history.forward() == "c"
    assert history.forward() is None


def test_navigation_history_of_an_empty_trail():
    history = NavHistory()

    assert history.current() is None
    assert history.back() is None
    assert history.forward() is None
    assert history.breadcrumbs() == []


def test_navigation_history_breadcrumbs_return_the_tail():
    history = NavHistory()
    for room in ["a", "b", "c"]:
        history.push(room)

    assert history.breadcrumbs() == ["a", "b", "c"]
    assert history.breadcrumbs(n=2) == ["b", "c"]


def test_navigation_history_is_bounded_by_max_size():
    history = NavHistory(max_size=2)
    history.push("a")
    history.push("b")
    history.push("c")

    assert history.breadcrumbs() == ["b", "c"]
    assert history.stats["entries"] == 2
