"""Zepto search crawler package.

  config.py    what to crawl (addresses, keywords), API endpoints, file locations
  api/         talking to Zepto: the HTTP client and setting the delivery location
  crawling/    the crawl loop and saving raw responses
  importers/   loading data recorded in a browser (console-script download or HAR)
  parsing/     turning raw responses into the CSV, plus sanity checks
"""
