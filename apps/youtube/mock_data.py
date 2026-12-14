"""Preview-only content for the YouTube TV interface.

This module is used solely to make the signed-out UI browsable. It is never
consulted by ``core.api`` or by the YouTube search path.
"""

from core.tv_ui import MediaItem

RED = "#FF3B30"


def _item(video_id, title, channel, duration, category="", accent=RED):
    return MediaItem(
        uri=f"youtube://video/{video_id}",
        type="video",
        title=title,
        subtitle=f"{channel} · {duration}",
        description=f"{channel} · {category}" if category else channel,
        image_url=f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
        accent=accent,
        glyph="▶",
        artist=channel,
        duration=duration,
        extra={"Channel": channel},
        source="preview",
        raw={"id": video_id, "channel": channel},
    )


def preview_shelves():
    """Return distinct shelves with recognizable, non-fabricated preview rows."""
    return [
        {
            "key": "trending",
            "title": "Trending Now",
            "subtitle": "Popular with TV viewers",
            "items": [
                _item("dQw4w9WgXcQ", "Rick Astley - Never Gonna Give You Up", "Rick Astley", "3:33", "Music"),
                _item("kJQP7kiw5Fk", "Despacito", "Luis Fonsi", "3:37", "Music"),
                _item("9bZkp7q19f0", "GANGNAM STYLE", "PSY", "4:12", "Music"),
                _item("JGwWNGJdvx8", "Shape of You", "Ed Sheeran", "4:00", "Music"),
                _item("OPf0YbXqDm0", "Uptown Funk", "Mark Ronson", "4:30", "Music"),
            ],
        },
        {
            "key": "music",
            "title": "Music Mixes",
            "subtitle": "Songs and live sessions",
            "items": [
                _item("fJ9rUzIMcZQ", "Bohemian Rhapsody", "Queen", "5:55", "Classic rock"),
                _item("hT_nvWreIhg", "Counting Stars", "OneRepublic", "4:11", "Pop"),
                _item("YQHsXMglC9A", "Hello", "Adele", "5:08", "Pop"),
                _item("CevxZvSJLk8", "Roar", "Katy Perry", "4:03", "Pop"),
            ],
        },
        {
            "key": "explore",
            "title": "Explore",
            "subtitle": "Ideas, clips and moments",
            "items": [
                _item("aqz-KE-bpKQ", "Big Buck Bunny", "Blender Foundation", "10:34", "Animation"),
                _item("ScMzIvxBSi4", "Funny Cats Compilation", "Comedy Central", "8:14", "Comedy"),
                _item("jfKfPfyJRdk", "lofi hip hop radio", "Lofi Girl", "Live", "Chill"),
            ],
        },
    ]


def featured():
    shelves = preview_shelves()
    return shelves[0]["items"][0]
