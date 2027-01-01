"""Pick one YouTube lesson for a task, using the free YouTube Data API."""

import json
import logging
import re
import ssl
import urllib.parse
import urllib.request

import truststore
from django.conf import settings

from . import ai

logger = logging.getLogger(__name__)

# Teachers to choose first when they have a matching lesson. Use the channel's
# name as YouTube shows it.
FAVOURITE_CHANNELS = [
    "Corey Schafer",
    "freeCodeCamp.org",
    "Khan Academy",
    "Jenny's Lectures CS IT",
    "Amigoscode",
    "Nicholas Renotte",
    "Python Programmer",
    "Syntax",
]


MEN_ONLY = (
    "Only choose a workout for men, shown by a male trainer. Never choose one "
    "made for women or shown by a woman."
)


def find_video(query, language, men_only=False):
    """The id of a trustworthy lesson, or None if there is none to show.

    Looks at the most relevant videos of 4 to 20 minutes (so no short clips),
    then picks the one that best teaches the topic, favourite channels first.
    """
    try:
        found = _get(
            "search",
            part="snippet",
            type="video",
            videoDuration="medium",
            videoEmbeddable="true",
            # Only videos that are allowed to play outside youtube.com.
            videoSyndicated="true",
            safeSearch="strict",
            maxResults=25,
            relevanceLanguage=language,
            q=f"{query} for men" if men_only else query,
        )
        ids = [item["id"]["videoId"] for item in found]
        if not ids:
            return None
        videos = _get("videos", part="snippet,statistics", id=",".join(ids))
        chosen = choose(query, videos, ids[:8], MEN_ONLY if men_only else "")
        if not chosen:
            return None
        video = chosen["id"]
    except (OSError, ValueError, LookupError):
        logger.exception("YouTube search failed")
        return None
    return video if re.fullmatch(r"[\w-]{5,20}", video) else None


def choose(query, videos, closest, rule=""):
    """Let the AI read the titles. Without it, go by channel and popularity."""
    descriptions = []
    for video in videos:
        snippet = video.get("snippet", {})
        views = video.get("statistics", {}).get("viewCount", "?")
        mark = " | favourite teacher" if is_favourite(video) else ""
        descriptions.append(
            f"{snippet.get('title')} | {snippet.get('channelTitle')} | {views} views{mark}"
        )
    try:
        number = ai.pick_video(query, descriptions, rule)
        return None if number is None else videos[number]
    except ai.AIError:
        logger.warning("The AI could not choose a video", exc_info=True)
    if rule:  # Popularity alone cannot tell whether a video follows the rule.
        return None
    return max(
        videos,
        key=lambda video: (is_favourite(video) and video["id"] in closest, score(video)),
    )


def is_favourite(video):
    channel = video.get("snippet", {}).get("channelTitle", "")
    return channel.casefold() in {name.casefold() for name in FAVOURITE_CHANNELS}


def score(video):
    """Views, counted for more when a larger share of viewers liked the video."""
    numbers = video.get("statistics", {})
    views = int(numbers.get("viewCount", 0))
    likes = int(numbers.get("likeCount", 0))
    # 3 likes in 100 views is already very good, so stop rewarding beyond that.
    return views * min(likes / views, 0.03) if views else 0


def _get(resource, **params):
    request = urllib.request.Request(
        f"https://www.googleapis.com/youtube/v3/{resource}?"
        + urllib.parse.urlencode(params),
        headers={"x-goog-api-key": settings.YOUTUBE_API_KEY},
    )
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    with urllib.request.urlopen(request, timeout=20, context=context) as response:
        return json.load(response)["items"]
