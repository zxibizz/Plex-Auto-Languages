"""Track selection cache of the 'playing' alert. Mocks only, no Plex server required."""
from unittest.mock import MagicMock

import pytest
from plexapi.video import Episode

from plex_auto_languages.alerts import PlexPlaying

WIFE, OWNER = (1, "wife"), (2, "owner")


@pytest.fixture()
def server():
    plex = MagicMock()
    plex.cache.user_clients = {}
    plex.cache.session_states = {}
    plex.cache.default_streams = {}
    plex.should_ignore_show.return_value = False
    episode = MagicMock(spec=Episode)
    episode.key = "/library/metadata/1"
    plex.get_plex_instance_of_user.return_value.fetch_item.return_value = episode
    return plex


def play(plex, user, subtitle_id):
    """A new session of `user` with the given subtitles; returns True if the tracks were propagated"""
    session = str(play.counter)
    play.counter += 1
    plex.cache.user_clients[session] = user
    subtitle = None if subtitle_id is None else MagicMock(id=subtitle_id)
    plex.get_selected_streams.return_value = (MagicMock(id=9), subtitle)
    plex.change_tracks.reset_mock()
    PlexPlaying({"clientIdentifier": session, "key": "/library/metadata/1",
                 "sessionKey": session, "state": "playing"}).process(plex)
    return plex.change_tracks.called


play.counter = 0


def test_switching_back_is_propagated(server):
    assert play(server, WIFE, None)
    assert play(server, WIFE, 5)
    assert play(server, WIFE, None)
    assert not play(server, WIFE, None)


def test_selection_is_per_user(server):
    assert play(server, OWNER, None)
    assert play(server, WIFE, 5)
    assert not play(server, OWNER, None)
    assert play(server, WIFE, None)


def test_failed_update_is_retried(server):
    server.change_tracks.side_effect = RuntimeError("timeout")
    with pytest.raises(RuntimeError):
        play(server, WIFE, None)
    server.change_tracks.side_effect = None
    assert play(server, WIFE, None)
    assert not play(server, WIFE, None)
