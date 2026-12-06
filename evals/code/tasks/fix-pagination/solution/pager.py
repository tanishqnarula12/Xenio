def paginate(items, page, size):
    """Items on a 1-based page of the given size."""
    if page < 1 or size < 1:
        raise ValueError("page and size start at 1")
    start = (page - 1) * size
    return items[start:start + size]


def page_count(items, size):
    return (len(items) + size - 1) // size
