"""History part of the scheduled analysis. Mocks only, no Plex server required."""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import schedule
from plexapi.exceptions import NotFound
from plexapi.video import Episode

from plex_auto_languages.constants import EventType
from plex_auto_languages.plex_server import PlexServer
from plex_auto_languages.utils.scheduler import Scheduler

OWNER, WIFE = 1, 2


def viewed(account_id, show):
    """ A real history item only has the show in 'grandparentKey', 'grandparentRatingKey' is None """
    media = MagicMock(spec=Episode)
    media.accountID, media.grandparentKey, media.grandparentRatingKey = account_id, show, None
    media.reload.side_effect = NotImplementedError("History objects cannot be reloaded.")
    return media


class PartialEpisode:
    """ Like plexapi, reading an attribute that is None triggers a request """

    def __init__(self, name, last_viewed_at):
        self.name = name
        self.lastViewedAt = last_viewed_at
        self.reload = MagicMock()

    def __getattribute__(self, attr):
        value = super().__getattribute__(attr)
        assert value is not None, f"'{attr}' would reload the episode"
        return value


def played(name, hour):
    return PartialEpisode(name, None if hour is None else datetime(2026, 1, 1, hour))


@pytest.fixture()
def server():
    plex = PlexServer.__new__(PlexServer)
    plex._plex = MagicMock()
    plex.cache = MagicMock()
    plex.cache.refresh_library_cache.return_value = ([], [])
    names = {OWNER: "owner", WIFE: "wife"}
    plex.get_user_by_id = lambda i: SimpleNamespace(name=names[i]) if i in names else None
    plex.should_ignore_show = lambda show: False
    plex.shows = {}  # (user_id, show_key): episodes as seen by this user

    def instance(user_id):
        def fetch(key):
            assert key is not None
            episodes = plex.shows.get((user_id, key))
            return None if episodes is None else SimpleNamespace(episodes=lambda: episodes)
        return SimpleNamespace(fetch_item=fetch)
    plex.get_plex_instance_of_user = instance
    plex.change_tracks = MagicMock()
    return plex


def analyse(plex, history):
    plex._plex.history.return_value = history
    plex.start_deep_analysis()
    plex.cache.refresh_library_cache.assert_called_once()
    return [(c.args[0], c.args[1].name) for c in plex.change_tracks.call_args_list]


def test_show_is_fetched_as_the_viewer(server):
    server.shows = {(WIFE, 10): [played("wife-e1", 1)], (OWNER, 10): [played("owner-e1", 1)]}
    assert analyse(server, [viewed(WIFE, 10), viewed(OWNER, 10)]) == [("wife", "wife-e1"), ("owner", "owner-e1")]
    assert server.change_tracks.call_args.args[2] == EventType.SCHEDULER


def test_episode_in_progress_wins_over_the_finished_one(server):
    # Only e1 is in the history, e2 was started later and is not finished yet
    server.shows[(WIFE, 10)] = [played("e1", 11), played("e2", 20), played("e3", None)]
    assert analyse(server, [viewed(WIFE, 10)]) == [("wife", "e2")]


def test_each_show_is_processed_once_per_user(server):
    server.shows = {(WIFE, 10): [played("a1", 1), played("a2", 2)], (WIFE, 20): [played("b1", 1)]}
    calls = analyse(server, [viewed(WIFE, 10), viewed(WIFE, 10), viewed(WIFE, 20)])
    assert calls == [("wife", "a2"), ("wife", "b1")]


def test_deleted_media_and_unknown_user_are_skipped(server):
    server.shows[(WIFE, 10)] = [played("e1", 1)]
    calls = analyse(server, [viewed(99, 10), viewed(WIFE, None), viewed(WIFE, 30), viewed(WIFE, 10)])
    assert calls == [("wife", "e1")]


def test_one_failure_does_not_stop_the_analysis(server):
    server.shows = {(WIFE, 10): [played("e1", 1)], (OWNER, 10): [played("e1", 1)]}
    server.change_tracks.side_effect = [NotFound("boom"), None]
    assert analyse(server, [viewed(WIFE, 10), viewed(OWNER, 10)]) == [("wife", "e1"), ("owner", "e1")]


def test_scheduler_survives_a_failing_callback():
    schedule.clear()
    callback = MagicMock(side_effect=RuntimeError("boom"))
    Scheduler("02:00", callback)
    schedule.run_all()
    schedule.run_all()
    assert callback.call_count == 2
    schedule.clear()
