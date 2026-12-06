import pathlib
import re
from html.parser import HTMLParser

html = pathlib.Path("index.html").read_text()


class P(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.inputs, self.links, self.text = [], [], [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.append(tag)
        if tag == "input":
            self.inputs.append(a)
        if tag == "link":
            self.links.append(a.get("href", ""))

    def handle_data(self, data):
        self.text.append(data)


p = P()
p.feed(html)
text = " ".join(p.text)
assert "Fresh Bakes" in text and ("header" in p.tags or "h1" in p.tags)
assert len(re.findall(r"[$₹€£]\s?\d", text)) >= 3, "three prices"
assert "form" in p.tags and any(i.get("type") == "email" for i in p.inputs)
assert any((i.get("name") or i.get("id") or "").lower().startswith("name") for i in p.inputs) or "name" in html.lower()
assert "button" in p.tags or any(i.get("type") == "submit" for i in p.inputs)
assert any("style.css" in h for h in p.links) and pathlib.Path("style.css").stat().st_size > 50
