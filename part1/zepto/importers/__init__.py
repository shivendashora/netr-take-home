"""Loading data recorded in a browser into raw/, in the same format the crawler writes."""
from .browser_dump import import_browser
from .har import import_har, nearest_locality
