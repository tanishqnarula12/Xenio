def unique_tags(posts):
    """All tags used across posts, each once."""
    seen = set()
    for post in posts:
        for tag in post.get("tags", []):
            seen.add(tag.strip().lower())
    return sorted(seen)
