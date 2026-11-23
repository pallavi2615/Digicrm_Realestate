
import html
import os
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse


def _get_keywords(focus_keyword, secondary_keywords):
    """Combine focus and secondary keywords without duplicates."""
    keywords = []

    if focus_keyword:
        keywords.append(str(focus_keyword).strip())

    if isinstance(secondary_keywords, str):
        secondary_keywords = secondary_keywords.split(",")

    if isinstance(secondary_keywords, (list, tuple)):
        keywords.extend(
            str(item).strip()
            for item in secondary_keywords
            if item
        )

    unique = []
    seen = set()

    for keyword in keywords:
        normalized = keyword.casefold()

        if keyword and normalized not in seen:
            seen.add(normalized)
            unique.append(keyword)

    return ", ".join(unique)


def _get_canonical_url(canonical_url, page_path):
    """
    Use the saved canonical URL, or fall back to SITE_BASE_URL + page path.
    """

    site_base_url = os.getenv("SITE_BASE_URL", "").strip()

    if not site_base_url:
        raise RuntimeError("SITE_BASE_URL is not configured.")

    base = urlparse(site_base_url)

    if (
        base.scheme not in ("http", "https")
        or not base.netloc
        or base.username
        or base.password
    ):
        raise ValueError(
            "SITE_BASE_URL must be a valid HTTP or HTTPS URL."
        )

    site_base_url = site_base_url.rstrip("/") + "/"

    if canonical_url:
        canonical = str(canonical_url).strip()

        if canonical:
            parsed = urlparse(canonical)

            # Accept valid absolute HTTP/HTTPS canonical URLs.
            if parsed.scheme:
                if (
                    parsed.scheme not in ("http", "https")
                    or not parsed.netloc
                    or parsed.username
                    or parsed.password
                ):
                    raise ValueError("Invalid canonical URL.")

                return canonical

            # Reject protocol-relative URLs.
            if parsed.netloc or canonical.startswith("//"):
                raise ValueError("Invalid canonical URL.")

            # Resolve relative canonical URLs against the site URL.
            return urljoin(site_base_url, canonical.lstrip("/"))

    return urljoin(site_base_url, page_path.lstrip("/"))


def _replace_or_insert_tag(document, pattern, replacement):
    """
    Replace the first matching tag, or insert it before </head>.
    """

    updated, count = re.subn(
        pattern,
        lambda _: replacement,
        document,
        count=1,
        flags=re.IGNORECASE | re.DOTALL,
    )

    if count:
        return updated

    head_pattern = r"</head\s*>"

    if not re.search(head_pattern, document, flags=re.IGNORECASE):
        raise ValueError("The source HTML does not contain a closing </head> tag.")

    return re.sub(
        head_pattern,
        lambda _: replacement + "\n</head>",
        document,
        count=1,
        flags=re.IGNORECASE,
    )


def generate_page_seo_html(seo_record):
    """
    Generate route-specific HTML using the built Vite index.html.

    Only these SEO tags are updated:
    - title
    - meta description
    - meta keywords
    - canonical link

    Existing title, description, and keywords are retained
    when the corresponding SEO value is empty.
    """

    dist_dir_value = os.getenv("FRONTEND_DIST_DIR", "").strip()
    output_dir_value = os.getenv("PAGE_SEO_PRERENDER_DIR", "").strip()

    if not dist_dir_value:
        raise RuntimeError("FRONTEND_DIST_DIR is not configured.")

    if not output_dir_value:
        raise RuntimeError("PAGE_SEO_PRERENDER_DIR is not configured.")

    dist_dir = Path(dist_dir_value).resolve()
    output_dir = Path(output_dir_value).resolve()

    source_file = dist_dir / "index.html"

    if not source_file.is_file():
        raise FileNotFoundError(
            f"Built frontend index.html not found: {source_file}"
        )

    page_path = (seo_record.page_path or "").strip()

    if not page_path.startswith("/"):
        page_path = "/" + page_path

    # Validate route path before using it as a filesystem path.
    invalid_characters = '<>:"|?*'

    if (
        "\\" in page_path
        or "\x00" in page_path
        or any(char in invalid_characters for char in page_path)
        or "#" in page_path
        or "?" in page_path
        or any(
            part in {".", ".."}
            for part in page_path.split("/")
        )
    ):
        raise ValueError("Invalid SEO page path.")

    document = source_file.read_text(encoding="utf-8")

    # Escape SEO values before inserting them into HTML.
    title = html.escape(
        (seo_record.seo_title or "").strip(),
        quote=True,
    )

    description = html.escape(
        (seo_record.meta_description or "").strip(),
        quote=True,
    )

    keywords = html.escape(
        _get_keywords(
            seo_record.focus_keyword,
            seo_record.secondary_keywords,
        ),
        quote=True,
    )

    canonical_url = _get_canonical_url(
        seo_record.canonical_url,
        page_path,
    )

    canonical = html.escape(canonical_url, quote=True)

    # 1. Update title only when a value is available.
    if title:
        document = _replace_or_insert_tag(
            document,
            r"<title\b[^>]*>.*?</title>",
            f"<title>{title}</title>",
        )

    # 2. Update meta description only when a value is available.
    if description:
        document = _replace_or_insert_tag(
            document,
            r"""<meta\b(?=[^>]*\bname=["']description["'])[^>]*>""",
            f'<meta name="description" content="{description}" />',
        )

    # 3. Update meta keywords only when keywords are available.
    if keywords:
        document = _replace_or_insert_tag(
            document,
            r"""<meta\b(?=[^>]*\bname=["']keywords["'])[^>]*>""",
            f'<meta name="keywords" content="{keywords}" />',
        )

    # 4. Always update or insert canonical URL.
    document = _replace_or_insert_tag(
        document,
        r"""<link\b(?=[^>]*\brel=["']canonical["'])[^>]*>""",
        f'<link rel="canonical" href="{canonical}" />',
    )

    # Generate the route-specific output path.
    relative_path = page_path.strip("/")

    if relative_path:
        destination = output_dir / relative_path / "index.html"
    else:
        destination = output_dir / "index.html"

    destination = destination.resolve()

    # Prevent writing outside the configured output directory.
    if not destination.is_relative_to(output_dir):
        raise ValueError(
            "Generated file path is outside the output directory."
        )

    destination.parent.mkdir(parents=True, exist_ok=True)

    destination.write_text(
        document,
        encoding="utf-8",
    )

    return {
        "page_path": page_path,
        "generated_file": str(destination),
        "title": seo_record.seo_title,
        "canonical_url": canonical_url,
    }
