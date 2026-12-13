"""Prepare one isolated, initially private installation. No deployment, provider calls or charges."""
import argparse
import os
import re
import secrets
from pathlib import Path
from urllib.parse import urlsplit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("slug", help="Short name, e.g. grace-east")
    parser.add_argument("--folder", type=Path, required=True, help="New, private folder outside the checkout")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--ingest", type=int, required=True)
    parser.add_argument("--origin", required=True, help="Public HTTPS origin for this installation")
    parser.add_argument("--seats", type=int, default=0)
    parser.add_argument("--library-mb", type=int, default=0)
    args = parser.parse_args()
    origin = urlsplit(args.origin)
    if not re.fullmatch("[a-z0-9][a-z0-9-]{1,38}", args.slug):
        parser.error("Use lowercase letters, numbers and dashes for the short name.")
    if (origin.scheme != "https" or not re.fullmatch("[a-z0-9.-]+", origin.netloc) or
            "." not in origin.netloc or origin.path not in ("", "/") or origin.query or origin.fragment):
        parser.error("Supply the final HTTPS site origin with no path, user, port or query.")
    if (args.port == args.ingest or any(p in (1935, 1936, 8291, 8292) or not 1024 <= p <= 65535
                                       for p in (args.port, args.ingest))):
        parser.error("Choose two dedicated high ports away from the primary and staging ports.")
    if min(args.seats, args.library_mb) < 0:
        parser.error("Use a positive allowance, or zero for no additional limit.")
    folder = args.folder.resolve()
    if Path(__file__).resolve().parents[2] in folder.parents or not re.fullmatch(r"[/a-zA-Z0-9_.-]+", str(folder)):
        parser.error("Use a folder outside the source checkout without spaces or shell characters.")
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    path = folder / "private.env"
    project = "urpost-pilot-" + args.slug
    values = {"COMPOSE_PROJECT_NAME": project, "URPOST_ENV_FILE": str(path),
              "URPOST_IMAGE": project + ":pilot", "URPOST_INSTALLATION_SLUG": args.slug,
              "URPOST_CORE_PORT": args.port, "URPOST_RTMP_PUBLISH": "127.0.0.1:" + str(args.ingest),
              "URPOST_ENVIRONMENT": "staging", "URPOST_PUBLIC_URL": args.origin.rstrip("/"),
              "URPOST_SETUP_CODE": secrets.token_urlsafe(28), "URPOST_STREAMBOX_TOKEN": secrets.token_urlsafe(32),
              "URPOST_SECURE_COOKIES": "true", "URPOST_PILOT_SEATS": args.seats,
              "URPOST_PILOT_LIBRARY_MB": args.library_mb, "URPOST_BILLING_MODE": "off",
              "URPOST_PUBLISHER": "false"}
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as out:
        out.writelines(f"{k}={v}\n" for k, v in values.items())
    print(f"Created {path}. Keep private. Nothing has started.")
    print(f"Validate with docker compose --env-file {path} -p {project} config --quiet")


if __name__ == "__main__":
    main()
