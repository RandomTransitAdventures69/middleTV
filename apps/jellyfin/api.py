"""Jellyfin REST helpers and item mapping.

This module is deliberately presentation-independent.  It builds Jellyfin
URLs, maps API objects to the shared TV media model, and resolves playback
URLs.  The coordinator in :mod:`apps.jellyfin.app` owns authentication and
network callbacks; the widgets in :mod:`apps.jellyfin.ui` never call Jellyfin.
"""

from __future__ import annotations

from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from core.tv_ui import MediaItem, format_duration

JELLYFIN_ACCENT = "#00A4DC"
UNKNOWN = "Unknown"

# Jellyfin's ``CollectionType`` identifies the shape of a library.  The value
# is used to choose sensible default filters when browsing.
LIBRARY_TYPES = {
    "movies": ("Movies", "Movie"),
    "tvshows": ("TV Shows", "Series"),
    "music": ("Music", "MusicAlbum"),
    "musicvideos": ("Music Videos", "MusicVideo"),
    "boxsets": ("Collections", "BoxSet"),
    "homevideos": ("Home Videos", "Video"),
    "photos": ("Photos", "Photo"),
}

TYPE_MAP = {
    "Movie": "movie",
    "Series": "series",
    "Season": "season",
    "Episode": "episode",
    "Audio": "track",
    "MusicAlbum": "album",
    "MusicArtist": "artist",
    "MusicVideo": "video",
    "Video": "video",
    "BoxSet": "collection",
    "CollectionFolder": "library",
    "Folder": "folder",
    "TvChannel": "channel",
    "LiveTvProgram": "program",
    "Photo": "photo",
    "PhotoAlbum": "photoalbum",
    "Book": "book",
    "Person": "person",
}

PLAYABLE_TYPES = {"movie", "episode", "track", "video", "program", "channel"}


class JellyfinError(RuntimeError):
    """A user-facing Jellyfin request or data error."""


def normalize_base_url(value: str) -> str:
    """Return a clean HTTP(S) base URL with no trailing slash."""
    url = str(value or "").strip()
    if not url:
        raise JellyfinError("Enter a Jellyfin server address.")
    if "://" not in url:
        url = "http://" + url
    parsed = urlsplit(url)
    try:
        _ = parsed.port
    except ValueError as error:
        raise JellyfinError(f"Invalid Jellyfin server address: {error}") from error
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise JellyfinError("Use an HTTP(S) Jellyfin server address.")
    if parsed.username or parsed.password:
        raise JellyfinError("Remove credentials from the server address.")
    if any(character.isspace() for character in url):
        raise JellyfinError("The server address cannot contain spaces.")
    return urlunsplit(
        (parsed.scheme.lower(), parsed.netloc, parsed.path.rstrip("/"), parsed.query, "")
    )


def api_url(base_url: str, path: str = "", params=None) -> str:
    """Build a Jellyfin URL from separate path and query parts."""
    base = normalize_base_url(base_url)
    segment = str(path or "").strip().lstrip("/")
    url = base + ("/" + segment if segment else "")
    if any(character.isspace() for character in url):
        raise JellyfinError("The Jellyfin URL contains whitespace.")
    if params:
        query = urlencode(params, doseq=True)
        if query:
            url += ("&" if "?" in url else "?") + query
    return url


def absolute_url(base_url: str, value: str) -> str:
    """Turn a relative Jellyfin URL returned by PlaybackInfo into a full URL."""
    url = str(value or "").strip()
    if not url:
        return ""
    if url.startswith(("http://", "https://")):
        return url
    return normalize_base_url(base_url) + "/" + url.lstrip("/")


def authorization_header(device_id: str, token: str = "", user_id: str = "") -> str:
    """Return the ``X-Emby-Authorization`` value expected by Jellyfin."""
    values = [
        ("Client", "MiddleTV"),
        ("Device", "MiddleTV TV"),
        ("DeviceId", str(device_id or "middletv")),
        ("Version", "1.0.0"),
    ]
    if token:
        values.append(("Token", str(token)))
    if user_id:
        values.append(("UserId", str(user_id)))
    return "MediaBrowser " + ", ".join(f'{key}="{value}"' for key, value in values)


def _api_key_url(url: str, token: str) -> str:
    """Add ``api_key`` to a media URL without disturbing existing parameters."""
    if not url or not token:
        return url
    parsed = urlsplit(url)
    query = parse_qsl(parsed.query, keep_blank_values=True)
    names = {key.lower() for key, _ in query}
    if "api_key" not in names:
        query.append(("api_key", str(token)))
    return urlunsplit(
        (parsed.scheme, parsed.netloc, parsed.path, urlencode(query, doseq=True), parsed.fragment)
    )


def image_url(
    base_url: str, item_id: str, image_type: str = "Primary", tag: str = "",
    max_width: int = 720, token: str = "",
) -> str:
    """Build a Jellyfin image URL, or ``""`` when the item has no image.

    Jellyfin protects images with the same token as its API.  The shared
    artwork loader uses a plain ``QNetworkRequest`` without custom headers, so
    the token is supplied as ``api_key`` for image requests only.
    """
    if not item_id:
        return ""
    params = {}
    if tag:
        params["tag"] = str(tag)
    if max_width:
        params["maxWidth"] = int(max_width)
        params["quality"] = 90
    if token:
        params["api_key"] = str(token)
    return api_url(
        base_url,
        f"Items/{quote(str(item_id), safe='')}/Images/{quote(str(image_type), safe='')}",
        params or None,
    )


def primary_image_url(
    base_url: str, raw: dict, max_width: int = 720, token: str = "",
) -> str:
    """Resolve the best poster/thumbnail for a Jellyfin item.

    Episodes and seasons often only expose their series image.  Backdrops are
    used as a final fallback so a real image is shown instead of invented art.
    """
    if not isinstance(raw, dict):
        return ""
    item_id = str(raw.get("Id") or "")
    tags = raw.get("ImageTags") if isinstance(raw.get("ImageTags"), dict) else {}
    if item_id and tags.get("Primary"):
        return image_url(base_url, item_id, "Primary", tags["Primary"], max_width, token)

    series_id = str(raw.get("SeriesId") or "")
    series_tag = str(raw.get("SeriesPrimaryImageTag") or "")
    if series_id and series_tag:
        return image_url(base_url, series_id, "Primary", series_tag, max_width, token)

    backdrop_id = str(raw.get("ParentBackdropItemId") or item_id)
    backdrop_tags = raw.get("ParentBackdropImageTags") or raw.get("BackdropImageTags") or []
    if backdrop_id and isinstance(backdrop_tags, (list, tuple)) and backdrop_tags:
        return image_url(base_url, backdrop_id, "Backdrop", backdrop_tags[0], max_width, token)
    return ""


def _text(value, fallback: str = "") -> str:
    text = str(value or "").strip()
    return text or fallback


def ticks_to_ms(value) -> int:
    try:
        return max(0, int(value or 0) // 10_000)
    except (TypeError, ValueError):
        return 0


def ms_to_ticks(value) -> int:
    try:
        return max(0, int(value or 0)) * 10_000
    except (TypeError, ValueError):
        return 0


def _year(value) -> str:
    text = _text(value)
    if len(text) >= 4 and text[:4].isdigit():
        return text[:4]
    return text


def _names(values) -> str:
    if not isinstance(values, (list, tuple)):
        return ""
    names = []
    for value in values:
        if isinstance(value, dict):
            name = _text(value.get("Name"))
        else:
            name = _text(value)
        if name:
            names.append(name)
    return ", ".join(names)


def _series_label(raw: dict) -> str:
    series = _text(raw.get("SeriesName"))
    season = raw.get("ParentIndexNumber")
    episode = raw.get("IndexNumber")
    if season is None and episode is None:
        return series
    parts = []
    if season is not None:
        try:
            parts.append(f"S{int(season):02d}")
        except (TypeError, ValueError):
            pass
    if episode is not None:
        try:
            if parts:
                parts[-1] += f"E{int(episode):02d}"
            else:
                parts.append(f"E{int(episode):02d}")
        except (TypeError, ValueError):
            pass
    label = "".join(parts)
    if series and label:
        return f"{series} · {label}"
    return series or label


def library_name(raw: dict) -> str:
    name = _text(raw.get("Name"), UNKNOWN)
    collection = _text(raw.get("CollectionType")).lower()
    if collection in LIBRARY_TYPES:
        return name or LIBRARY_TYPES[collection][0]
    return name


def user_data(raw: dict) -> dict:
    data = raw.get("UserData") if isinstance(raw, dict) else None
    return data if isinstance(data, dict) else {}


def resume_position_ms(raw: dict) -> int:
    return ticks_to_ms(user_data(raw).get("PlaybackPositionTicks"))


def is_played(raw: dict) -> bool:
    return bool(user_data(raw).get("Played"))


def to_media_item(
    base_url: str, raw: dict, *, library: str = "", token: str = "",
) -> MediaItem:
    """Map a Jellyfin item object to the shared ``MediaItem`` model."""
    if not isinstance(raw, dict):
        raw = {}
    raw_type = _text(raw.get("Type"))
    item_type = TYPE_MAP.get(raw_type, "media")
    title = _text(raw.get("Name"), UNKNOWN)
    duration_ms = ticks_to_ms(raw.get("RunTimeTicks"))
    duration = format_duration(duration_ms) if duration_ms else ""
    year = _year(raw.get("ProductionYear") or raw.get("PremiereDate"))
    artists = _names(raw.get("Artists"))
    album_artist = _text(raw.get("AlbumArtist"))
    album = _text(raw.get("Album"))
    genres = _names(raw.get("Genres"))
    official_rating = _text(raw.get("OfficialRating"))
    community = raw.get("CommunityRating")
    status = _text(raw.get("Status"))
    studios = _names(raw.get("Studios"))
    overview = _text(raw.get("Overview"))
    child_count = raw.get("ChildCount") or raw.get("RecursiveItemCount") or 0
    try:
        child_count = int(child_count)
    except (TypeError, ValueError):
        child_count = 0

    if item_type == "movie":
        subtitle_parts = [part for part in (year, duration) if part]
        subtitle = " · ".join(subtitle_parts)
        glyph = "▶"
    elif item_type == "series":
        subtitle_parts = [part for part in (year, status or "TV Series") if part]
        subtitle = " · ".join(subtitle_parts)
        glyph = "▤"
    elif item_type == "season":
        subtitle = _text(raw.get("SeriesName"))
        glyph = "▤"
    elif item_type == "episode":
        subtitle = _series_label(raw)
        glyph = "▶"
    elif item_type == "track":
        subtitle_parts = [part for part in (artists or album_artist, album) if part]
        subtitle = " · ".join(subtitle_parts)
        glyph = "♪"
    elif item_type == "album":
        subtitle_parts = [part for part in (album_artist or artists, year) if part]
        subtitle = " · ".join(subtitle_parts)
        glyph = "▤"
    elif item_type == "artist":
        subtitle = "Artist"
        glyph = "♪"
    elif item_type == "library":
        subtitle = library or _text(raw.get("CollectionType"), "Library").title()
        glyph = "▤"
    elif item_type == "collection":
        subtitle = "Collection"
        glyph = "▤"
    elif item_type == "folder":
        subtitle = "Folder"
        glyph = "▤"
    else:
        subtitle_parts = [part for part in (year, duration) if part]
        subtitle = " · ".join(subtitle_parts)
        glyph = "▶" if item_type in PLAYABLE_TYPES else "▤"

    extra = {}
    if official_rating:
        extra["Rating"] = official_rating
    if isinstance(community, (int, float)) and community > 0:
        extra["Community"] = f"{float(community):.1f}"
    if genres:
        extra["Genres"] = genres
    if studios:
        extra["Studio"] = studios
    if status and item_type != "series":
        extra["Status"] = status
    position = resume_position_ms(raw)
    if position:
        extra["Resume"] = format_duration(position)
    if is_played(raw):
        extra["Watched"] = "Yes"
    if child_count and item_type in {"series", "season", "album", "collection"}:
        extra["Items"] = str(child_count)

    return MediaItem(
        uri=f"jellyfin://{item_type}/{_text(raw.get('Id'))}",
        type=item_type,
        title=title,
        subtitle=subtitle,
        description=overview,
        image_url=primary_image_url(base_url, raw, token=token),
        accent=JELLYFIN_ACCENT,
        glyph=glyph,
        duration_ms=duration_ms,
        track_number=int(raw.get("IndexNumber") or 0),
        artist=artists or album_artist,
        album=album,
        duration=duration,
        release_date=_year(raw.get("PremiereDate")) or year,
        total_items=child_count,
        source="jellyfin",
        extra=extra,
        raw=raw,
    )


def library_item(base_url: str, raw: dict, token: str = "") -> MediaItem:
    """Map a user view (library) to a TV card."""
    raw = raw if isinstance(raw, dict) else {}
    collection = _text(raw.get("CollectionType")).lower()
    label = LIBRARY_TYPES.get(collection, (library_name(raw), ""))[0]
    return MediaItem(
        uri=f"jellyfin://library/{_text(raw.get('Id'))}",
        type="library",
        title=library_name(raw),
        subtitle=label,
        description=_text(raw.get("Overview")),
        image_url=primary_image_url(base_url, raw, 720, token),
        accent=JELLYFIN_ACCENT,
        glyph="▤",
        source="jellyfin",
        raw=raw,
    )


def items_from_response(
    base_url: str, data: dict, key: str = "Items", token: str = "",
) -> list[MediaItem]:
    if not isinstance(data, dict):
        return []
    values = data.get(key)
    if not isinstance(values, list):
        return []
    return [
        to_media_item(base_url, value, token=token)
        for value in values if isinstance(value, dict)
    ]


def include_types_for_library(collection_type: str) -> str:
    collection = str(collection_type or "").lower()
    if collection == "movies":
        return "Movie"
    if collection == "tvshows":
        return "Series"
    if collection == "music":
        return "MusicAlbum,MusicArtist"
    if collection == "musicvideos":
        return "MusicVideo"
    if collection == "boxsets":
        return "BoxSet"
    if collection == "homevideos":
        return "Video"
    if collection == "photos":
        return "Photo,PhotoAlbum"
    return "Movie,Series,Episode,MusicAlbum,Audio,MusicVideo,Video,BoxSet"


def latest_filter() -> str:
    return "Movie,Series,Episode,MusicAlbum,MusicVideo,Video,BoxSet"


def search_filter() -> str:
    return "Movie,Series,Episode,MusicAlbum,Audio,MusicVideo,Video,BoxSet"


def playback_url_from_info(base_url: str, raw: dict, info: dict, token: str = "") -> str:
    """Return a media URL from a Jellyfin ``PlaybackInfo`` response."""
    info = info if isinstance(info, dict) else {}
    sources = info.get("MediaSources")
    if not isinstance(sources, list) or not sources:
        raise JellyfinError("Jellyfin returned no playable media source for this item.")
    source = next((value for value in sources if isinstance(value, dict)), {})
    for key in ("TranscodingUrl", "DirectStreamUrl"):
        value = _text(source.get(key))
        if value:
            return _api_key_url(absolute_url(base_url, value), token)

    item_id = _text(source.get("Id") or raw.get("Id"))
    if not item_id:
        raise JellyfinError("The Jellyfin media source has no item identifier.")
    media_source_id = _text(source.get("Id"))
    item_type = _text(raw.get("Type")).lower()
    endpoint = "Audio" if item_type == "audio" else "Videos"
    params = {"static": "true"}
    if media_source_id:
        params["mediaSourceId"] = media_source_id
    if token:
        params["api_key"] = str(token)
    return api_url(base_url, f"{endpoint}/{quote(item_id, safe='')}/stream", params)


def playback_info_body(user_id: str, raw: dict, start_ticks: int = 0) -> dict:
    return {
        "UserId": str(user_id or ""),
        "StartTimeTicks": max(0, int(start_ticks or 0)),
        "IsPlayback": True,
        "AutoOpenLiveStream": True,
        "MaxStreamingBitrate": 140_000_000,
    }


def session_body(raw: dict, *, position_ticks: int = 0, paused: bool = False,
                 play_session_id: str = "", media_source_id: str = "") -> dict:
    body = {
        "ItemId": _text(raw.get("Id")),
        "PositionTicks": max(0, int(position_ticks or 0)),
        "IsPaused": bool(paused),
        "CanSeek": True,
        "PlayMethod": "Transcode",
    }
    if play_session_id:
        body["PlaySessionId"] = str(play_session_id)
    if media_source_id:
        body["MediaSourceId"] = str(media_source_id)
    return body
