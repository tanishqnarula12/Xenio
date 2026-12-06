def render(summary):
    return "\n".join([f"Students: {summary['count']}", f"Mean score: {summary['mean']:.1f}", f"Best: {summary['best']}"])
