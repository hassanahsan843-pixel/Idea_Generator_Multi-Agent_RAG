from .github import GitHubSource
from .hn import HackerNewsComplaints, HackerNewsSource
from .producthunt import ProductHuntSource
from .reddit import RedditSource
from .yc import YCSource

SOURCES = {
    "hn": HackerNewsSource,
    "hn-complaints": HackerNewsComplaints,
    "github": GitHubSource,
    "yc": YCSource,
    "reddit": RedditSource,
    "producthunt": ProductHuntSource,
}
