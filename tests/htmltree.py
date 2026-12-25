"""Helpers for checking a page by its structure, as a browser would read it."""

from html.parser import HTMLParser
from xml.etree.ElementTree import TreeBuilder

VOID_TAGS = {"br", "hr", "img", "input", "link", "meta", "source"}


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.builder = TreeBuilder()
        self.started = False

    def handle_starttag(self, tag, attrs):
        self.started = True
        self.builder.start(tag, {name: value or "" for name, value in attrs})
        if tag in VOID_TAGS:
            self.builder.end(tag)

    def handle_endtag(self, tag):
        if tag not in VOID_TAGS:
            self.builder.end(tag)

    def handle_data(self, data):
        # TreeBuilder can't take the whitespace that comes before <html>.
        if self.started:
            self.builder.data(data)


def parse(response):
    """Return the response's HTML as an ElementTree element, with entities decoded."""
    parser = _Parser()
    parser.feed(response.get_data(as_text=True))
    parser.close()
    return parser.builder.close()


def text_of(element):
    """Return all the text inside an element, with whitespace collapsed."""
    return " ".join("".join(element.itertext()).split())


def by_class(page, name):
    """Return every element that has this CSS class."""
    return [element for element in page.iter() if name in element.get("class", "").split()]


def texts_by_class(page, name):
    return [text_of(element) for element in by_class(page, name)]


def field(page, name):
    """Return the form input with this name."""
    return page.find(f".//input[@name='{name}']")
