"""Shared Shopify storefront plumbing for manufacturer scrapers.

A good many filament manufacturers sell through a Shopify storefront, and Shopify
publishes its whole catalog as ``products.json``. Walking that feed, finding the
page for a product handle and reading a product's option values back out of its
variants are the same for every one of them, so they live here. A Shopify
scraper is a ``BaseScraper`` that still supplies the two abstract methods, since
which of its products are filaments and what each one is made of is the part
only that manufacturer can answer.
"""

from collections.abc import Iterator

# The types and the error are re-exported here so that a Shopify scraper can
# import everything it needs about its own output from this module rather than
# reaching into lib for it.
from scripts.scraper.lib.Base import BaseScraper, FilamentEntry, ScrapedProduct  # noqa: F401
from scripts.scraper.lib.http_client import HTTPSession, ScrapingError, normalize_url  # noqa: F401


class ShopifyScraperBase(BaseScraper):
    """Base class for manufacturers whose storefront runs on Shopify."""

    # The vendor name the manufacturer files its own products under, when only
    # some of the storefront belongs to it. ``None`` means the whole storefront
    # is the manufacturer's and every product is wanted.
    shopify_vendor: str | None = None

    def __init__(self, session: HTTPSession | None = None, verbose: bool = False) -> None:
        """Take the session to scrape through, or open one of our own.

        Args:
            session: A session to scrape through. Its own verbosity is left
                alone, since the caller may be sharing it.
            verbose: Name every URL fetched, and report each step.
        """
        self.verbose = verbose
        if session is not None:
            self.session = session
        else:
            self.session = HTTPSession(verbose=verbose)

    def iter_products(
        self,
        collection: str | None = None,
        *,
        page_size: int = 250,
        vendor: str | None = None,
    ) -> Iterator[dict]:
        """Yield every product in the storefront's ``products.json`` feed.

        Args:
            collection: Handle of a collection to read the feed for, such as
                "filament". Without one the whole catalog is read.
            page_size: How many products to ask the feed for per page.
            vendor: Keep only the products this vendor sells, matched
                case-insensitively. Defaults to ``shopify_vendor``.

        The vendor is filtered here rather than with the feed's ``vendor=``
        query parameter: Shopify accepts that parameter and then ignores it, so
        asking for it in the request buys nothing and every product has to be
        read and discarded anyway.
        """
        wanted = vendor if vendor is not None else self.shopify_vendor
        feed = f"/collections/{collection}/products.json" if collection else "/products.json"

        page = 1
        while True:
            url = f"{normalize_url(self.base_url, feed)}?page={page}&limit={page_size}"
            products: list[dict] = self.session.get_json(url).get("products", [])

            page_matches = 0
            for product in products:
                if wanted is None or (product.get("vendor") or "").lower() == wanted.lower():
                    page_matches += 1
                    yield product

            scope = f"vendor {wanted}" if wanted else "any vendor"
            self.log(f"  - Page {page}: {len(products)} products, {page_matches} from {scope}")

            # An empty page, or one that came back short of what was asked for,
            # is the last page; there is nothing further to ask for.
            if not products or len(products) < page_size:
                return

            page += 1

    def product_url(self, handle: str) -> str:
        """The manufacturer's own page for a product handle."""
        return normalize_url(self.base_url, f"/products/{handle}")

    def fetch_product_html(self, handle: str) -> str:
        """Fetch the HTML of a product page.

        A failure is not swallowed: the caller decides whether a product page it
        cannot read is fatal to the run or merely to that one product.
        """
        return self.session.get(self.product_url(handle))

    @staticmethod
    def option_positions(product: dict) -> dict[str, int | None]:
        """Map each option's lower-cased name to the position it holds.

        The feed describes a product's variants as ``option1``, ``option2`` and
        so on, so the position is what ties an option's name to the values a
        variant carries under it. A position of ``None`` means the option is
        described but carries no position, which reads as no value at all.
        """
        positions: dict[str, int | None] = {}
        for option in product.get("options", []):
            positions[(option.get("name") or "").lower()] = option.get("position")
        return positions

    @staticmethod
    def option_value(variant: dict, positions: dict[str, int | None], name: str) -> str:
        """Read a variant's value for a named option, empty when it has none.

        Not every product publishes every option — some carry no weight, some no
        diameter — so an option the product does not describe, and a variant
        that carries no value for one, both read as the empty string.
        """
        position = positions.get(name)
        if position is None:
            return ""
        return variant.get(f"option{position}", "")
