from .github import GitHubSource
from .hn import HackerNewsSource
from .producthunt import ProductHuntSource
from .reddit import RedditSource
from .yc import YCSource

SOURCES = {
    "hn": HackerNewsSource,
    "github": GitHubSource,
    "yc": YCSource,
    "reddit": RedditSource,
    "producthunt": ProductHuntSource,
}
