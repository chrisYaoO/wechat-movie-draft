import argparse
import base64
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys

from requests import RequestException

from jinja2 import Template
from services.draft_selection import DraftPeriod
from services.draft_workflow import normalize_digest
from services.poster_loader import load_poster
from services.wechat_client import (
    DraftCreationResultUnknown,
    WeChatApiError,
    WeChatClient,
    WeChatConfiguration,
)
from utils.google_sheets import extract
from services.ticket_style import prepare_movie, line_urls


ROOT = Path(__file__).resolve().parent
TEMPLATE_PATH = ROOT / "templates" / "movie_template_ticket_compatible.html"


def main():
    parser = argparse.ArgumentParser(description="Generate one combined movie report for a month range.")
    parser.add_argument("year")
    parser.add_argument("month_start", type=int)
    parser.add_argument("month_end", type=int)
    parser.add_argument("--upload", action="store_true")
    args = parser.parse_args()

    period = DraftPeriod(args.year, args.month_start, args.month_end)
    suffix = f"{period.year}-{period.month_start:02d}-{period.month_end:02d}_ticket"
    output_path = ROOT / "outputs" / f"movie_wechat_{suffix}.html"
    receipt_path = ROOT / "outputs" / f"movie_wechat_{suffix}_receipt.json"
    if args.upload and receipt_path.exists():
        parser.exit(1, "Upload already attempted for this period; check the existing draft before retrying.\n")

    movies, title = extract("movie", period)
    posters = []
    for movie in movies:
        poster = load_poster(movie.movie_id, movie.image_id)
        posters.append(poster)
        movie.image_url = "data:image/jpeg;base64," + base64.b64encode(poster).decode("ascii")
        prepare_movie(movie, poster)

    lines = line_urls()
    template = Template(TEMPLATE_PATH.read_text(encoding="utf-8"))
    html = template.render(items=movies, **lines)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if args.upload:
        client = WeChatClient(WeChatConfiguration.load())
        for movie, poster in zip(movies, posters):
            movie.image_url = client.upload_image(f"{movie.movie_id}.jpg", poster)
        html = template.render(items=movies, **lines)
        output_path.write_text(html, encoding="utf-8")
        receipt = {
            "title": title,
            "status": "creation_started",
            "period": {"year": period.year, "month_start": period.month_start, "month_end": period.month_end},
            "movie_count": len(movies),
            "source_sha256": sha256(html.encode("utf-8")).hexdigest(),
            "started_at": datetime.now(timezone.utc).isoformat(),
        }
        with receipt_path.open("x", encoding="utf-8") as file:
            json.dump(receipt, file, ensure_ascii=False, indent=2)
        try:
            receipt["media_id"] = client.create_draft(html, normalize_digest(""), title)
            receipt["status"] = "created"
            receipt["created_at"] = datetime.now(timezone.utc).isoformat()
            receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"Uploaded one WeChat draft: {title} ({len(movies)} movies).")
        except DraftCreationResultUnknown:
            receipt["status"] = "creation_result_unknown"
            receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
            parser.exit(1, "WeChat draft result is unknown; no retry was attempted.\n")
        except WeChatApiError as error:
            receipt["status"] = "api_rejected"
            receipt["error_code"] = error.response.get("errcode")
            receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
            parser.exit(1, f"WeChat rejected draft creation (code {error.response.get('errcode')}).\n")
        except RequestException as error:
            receipt["status"] = "creation_result_unknown"
            receipt["error_type"] = type(error).__name__
            receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
            parser.exit(1, f"WeChat request failed ({type(error).__name__}); do not retry before checking drafts.\n")
    else:
        output_path.write_text(html, encoding="utf-8")
        print(f"Local report generated: {output_path}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, FileNotFoundError) as error:
        print(f"Could not generate report: {error}", file=sys.stderr)
        raise SystemExit(1)
