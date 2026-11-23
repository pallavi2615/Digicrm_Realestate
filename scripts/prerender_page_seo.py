
import os
import sys
import shutil
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import or_


BACKEND_DIR = Path(__file__).resolve().parents[1]

os.chdir(BACKEND_DIR)
load_dotenv(BACKEND_DIR / ".env")

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


from app.db.database import SessionLocal
from app.models.cms import CmsPageSeo
from app.services.page_seo_prerender import generate_page_seo_html


def main():
    dist_dir_value = os.getenv("FRONTEND_DIST_DIR", "").strip()
    output_dir_value = os.getenv("PAGE_SEO_PRERENDER_DIR", "").strip()

    if not dist_dir_value:
        raise RuntimeError("FRONTEND_DIST_DIR is not configured.")

    if not output_dir_value:
        raise RuntimeError("PAGE_SEO_PRERENDER_DIR is not configured.")

    dist_dir = Path(dist_dir_value).resolve()
    output_dir = Path(output_dir_value).resolve()

    if not (dist_dir / "index.html").is_file():
        raise FileNotFoundError(
            f"Frontend build not found: {dist_dir / 'index.html'}"
        )

    # Prevent accidental deletion of the frontend build or backend.
    if (
        output_dir == dist_dir
        or output_dir.is_relative_to(dist_dir)
        or dist_dir.is_relative_to(output_dir)
        or output_dir == BACKEND_DIR
        or BACKEND_DIR.is_relative_to(output_dir)
    ):
        raise ValueError(
            "PAGE_SEO_PRERENDER_DIR must be a separate, safe output directory."
        )

    db = SessionLocal()

    try:
        seo_records = (
            db.query(CmsPageSeo)
            .filter(
                or_(
                    CmsPageSeo.status == "active",
                    CmsPageSeo.status.is_(None),
                )
            )
            .order_by(CmsPageSeo.updated_at.desc())
            .all()
        )

        # Remove old generated files so inactive or deleted routes
        # are not accidentally copied into the new frontend build.
        if output_dir.exists():
            shutil.rmtree(output_dir)

        output_dir.mkdir(parents=True, exist_ok=True)

        generated = 0
        failed = 0

        for seo in seo_records:
            try:
                result = generate_page_seo_html(seo)

                generated += 1

                print(
                    f"[SUCCESS] {result['page_path']}"
                )

            except Exception as exc:
                failed += 1

                print(
                    f"[FAILED] {seo.page_path}: {exc}",
                    file=sys.stderr,
                )

        print("\nPage SEO generation summary")
        print(f"Total:     {len(seo_records)}")
        print(f"Generated: {generated}")
        print(f"Failed:    {failed}")

        # Do not deploy an incomplete SEO output.
        if failed:
            raise RuntimeError(
                "SEO HTML generation failed. Generated files were not copied."
            )

        # Copy route-specific HTML into the frontend dist directory.
        # Existing Vite assets are preserved.
        shutil.copytree(
            output_dir,
            dist_dir,
            dirs_exist_ok=True,
        )

        print("\n[SUCCESS] Generated SEO HTML copied into frontend dist.")

    finally:
        db.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\n[SEO BUILD ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
