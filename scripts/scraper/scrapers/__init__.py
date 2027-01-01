"""Scraper implementations, one module per manufacturer.

Each module is named ``_<manufacturer>.py`` and exposes a ``Scraper`` class.
``scripts.scraper.lib.scraper_list`` discovers them by globbing this directory,
so adding a scraper is a matter of dropping a file in — nothing here needs to
change. The base classes every scraper builds on live in ``scripts.scraper.lib``.
"""
