"""Page renderers for the hub sections of the site.

Each module here renders one section of the site from the committed data, during ``radar.py render``:

    scripts/pages/<slug>.py   ->   site/<slug>/index.html (and, if it wants, site/data/<slug>.json)

A module defines ``SLUG``, ``TITLE`` and ``render(ctx: Context) -> bool``, returning True when it wrote
its page (the sitemap and the header only link pages that exist), or the list of slugs when it writes
several pages (learn/ and learn/<chapter>/). It reads data with ``ctx.data()``,
writes data for the browser with ``ctx.write_site_data()`` and builds its page with ``common.document()``,
which adds the chrome markers, canonical URL and meta tags. The page's own CSS goes in
site/assets/css/<slug>.css and its interface strings in site/assets/i18n/pages/<slug>.js; ``document()``
links both when asked (``css=``/``i18n=``). See DESIGN.md, "Adding a page".

Generated pages are not committed (see .gitignore); the deploy renders them from the data.
"""

from __future__ import annotations

from . import about, add, common, community, events, home, learn, projects, report, resources, stories

# Render order. Home goes last so it can link the sections that exist.
# resources before learn: learn links resources/ only when that page exists, so a single render (pages.yml)
# and the refresh's double render must agree.
MODULES = (events, resources, learn, stories, community, about, add, projects, report, home)


def render_all(ctx: common.Context) -> list[str]:
    """Render every hub page; returns the slugs that were written (home is "")."""
    written = []
    for module in MODULES:
        result = module.render(ctx)
        # A module that writes more than one page (learn/ and its chapters) returns every slug.
        if isinstance(result, (list, tuple)):
            written.extend(result)
        elif result:
            written.append(module.SLUG)
    return written
