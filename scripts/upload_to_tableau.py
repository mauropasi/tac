#!/usr/bin/env python3
"""Upload Tableau Data Sources (.tds / .tdsx) and Workbooks (.twb / .twbx) to Tableau Cloud.

Supports authentication via:
  1. Connected Apps (Direct Trust) using signed JWT (recommended for CI/CD & automation)
  2. Personal Access Tokens (PAT)

Usage:
  # Test connection & list available projects:
  uv run python scripts/upload_to_tableau.py --test-connection

  # Upload a compiled data source:
  uv run python scripts/upload_to_tableau.py examples/sample_datasource.tds

  # Upload with explicit project or custom name:
  uv run python scripts/upload_to_tableau.py my_model.tdsx --project "Finance Analytics" --name "Revenue Mart"
"""

import argparse
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

try:
    import jwt
    import tableauserverclient as TSC
except ImportError:
    print(
        "Error: 'tableauserverclient' or 'pyjwt' is missing.\n"
        "Please install them via uv:\n"
        "  uv pip install tableauserverclient pyjwt cryptography",
        file=sys.stderr,
    )
    sys.exit(1)

# Import YAML parser from tac if available, else standard fallback
try:
    from tac.yaml_codec import load_yaml
except ImportError:
    import json

    def load_yaml(content: str) -> Dict[str, Any]:
        # Minimal fallback if tac is not on PYTHONPATH
        try:
            import ruamel.yaml as ryaml
            y = ryaml.YAML(typ="safe")
            return y.load(content)
        except Exception:
            raise RuntimeError("Cannot parse YAML: please run via 'uv run ...' or set PYTHONPATH=src")


def load_config(config_path: str) -> Dict[str, Any]:
    """Load configuration from YAML file or environment variables."""
    p = Path(config_path)
    if not p.exists():
        # Check if tableau_cloud.example.yaml exists to give helpful guidance
        example_p = p.parent / "tableau_cloud.example.yaml"
        hint = f" You can copy {example_p} to {config_path} and fill in your details." if example_p.exists() else ""
        print(f"Error: Configuration file '{config_path}' not found.{hint}", file=sys.stderr)
        sys.exit(1)

    try:
        with open(p, "r", encoding="utf-8") as f:
            config = load_yaml(f.read())
    except Exception as e:
        print(f"Error reading configuration file '{config_path}': {e}", file=sys.stderr)
        sys.exit(1)

    return config


def generate_connected_app_jwt(
    client_id: str,
    secret_id: str,
    secret_value: str,
    user_email: str,
    expiry_seconds: int = 600,
) -> str:
    """Generate and sign a JWT for Tableau Connected App (Direct Trust)."""
    header = {
        "alg": "HS256",
        "typ": "JWT",
        "kid": secret_id,
        "iss": client_id,
    }
    now = int(time.time())
    payload = {
        "iss": client_id,
        "exp": now + expiry_seconds,
        "jti": str(uuid.uuid4()),
        "aud": "tableau",
        "sub": user_email,
        "scp": [
            "tableau:content:read",
            "tableau:datasources:create",
            "tableau:datasources:update",
            "tableau:workbooks:create",
            "tableau:projects:create",
        ],
    }
    return jwt.encode(payload, secret_value, algorithm="HS256", headers=header)


def create_auth(config: Dict[str, Any]) -> Tuple[Any, str]:
    """Build the appropriate TSC auth object based on configuration."""
    auth_method = config.get("auth_method", "connected_app").lower()
    site_name = config.get("site_name", "").strip()

    if auth_method == "connected_app":
        c_app = config.get("connected_app", {})
        client_id = c_app.get("client_id", "").strip()
        secret_id = c_app.get("secret_id", "").strip()
        secret_value = c_app.get("secret_value", "").strip()
        user_email = c_app.get("user_email", "").strip()

        if (
            not client_id
            or not secret_id
            or not secret_value
            or not user_email
            or "00000000" in client_id
            or "YOUR_" in secret_value
        ):
            print(
                "Error: Connected App credentials are incomplete or still using placeholder values.\n"
                "Please edit tableau_cloud.yaml with your actual Client ID, Secret ID, Secret Value, and User Email.",
                file=sys.stderr,
            )
            sys.exit(1)

        token = generate_connected_app_jwt(client_id, secret_id, secret_value, user_email)
        auth = TSC.JWTAuth(jwt=token, site_id=site_name)
        return auth, f"Connected App (User: {user_email})"

    elif auth_method == "pat":
        pat = config.get("pat", {})
        token_name = pat.get("token_name", "").strip()
        token_secret = pat.get("token_secret", "").strip()

        if not token_name or not token_secret or "YOUR_" in token_secret:
            print(
                "Error: Personal Access Token (PAT) credentials are incomplete or placeholder values.\n"
                "Please edit tableau_cloud.yaml with your actual token_name and token_secret.",
                file=sys.stderr,
            )
            sys.exit(1)

        auth = TSC.PersonalAccessTokenAuth(token_name, token_secret, site_id=site_name)
        return auth, f"Personal Access Token ('{token_name}')"

    else:
        print(f"Error: Unknown auth_method '{auth_method}'. Must be 'connected_app' or 'pat'.", file=sys.stderr)
        sys.exit(1)


def get_or_create_project(server: TSC.Server, project_name: str) -> str:
    """Find existing project by name or create it if not found."""
    all_projects, _ = server.projects.get()
    for proj in all_projects:
        if proj.name.lower() == project_name.lower():
            return proj.id

    # If not found, attempt to create
    print(f"Project '{project_name}' not found. Creating it...")
    new_proj = TSC.ProjectItem(name=project_name, description="Created by Tableau as Code (tac) uploader")
    created = server.projects.create(new_proj)
    print(f"Created project '{project_name}' (ID: {created.id})")
    return created.id


def upload_artifact(
    server: TSC.Server,
    file_path: str,
    project_id: str,
    custom_name: Optional[str] = None,
    overwrite: bool = True,
) -> None:
    """Upload a data source (.tds/.tdsx) or workbook (.twb/.twbx) to Tableau Cloud."""
    p = Path(file_path)
    if not p.exists():
        print(f"Error: File '{file_path}' does not exist.", file=sys.stderr)
        sys.exit(1)

    name = custom_name or p.stem
    ext = p.suffix.lower()

    publish_mode = TSC.Server.PublishMode.Overwrite if overwrite else TSC.Server.PublishMode.CreateNew

    if ext in (".tds", ".tdsx"):
        print(f"Publishing data source '{name}' ({p.name}) to Tableau Cloud...")
        item = TSC.DatasourceItem(project_id=project_id, name=name)
        published = server.datasources.publish(item, str(p), publish_mode)
        print("\n" + "=" * 60)
        print(" Successfully Published Data Source to Tableau Cloud!")
        print("=" * 60)
        print(f"  Name:        {published.name}")
        print(f"  ID:          {published.id}")
        print(f"  Content URL: {published.content_url}")
        print(f"  Webpage:     {published.webpage_url}")
        print(f"  Type:        {published.datasource_type}")
        print("=" * 60)

    elif ext in (".twb", ".twbx"):
        print(f"Publishing workbook '{name}' ({p.name}) to Tableau Cloud...")
        item = TSC.WorkbookItem(project_id=project_id, name=name)
        published = server.workbooks.publish(item, str(p), publish_mode)
        print("\n" + "=" * 60)
        print(" Successfully Published Workbook to Tableau Cloud!")
        print("=" * 60)
        print(f"  Name:        {published.name}")
        print(f"  ID:          {published.id}")
        print(f"  Content URL: {published.content_url}")
        print(f"  Webpage:     {published.webpage_url}")
        print("=" * 60)

    else:
        print(
            f"Error: Unsupported file format '{ext}'. Supported formats: .tds, .tdsx, .twb, .twbx",
            file=sys.stderr,
        )
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="Upload Tableau Data Sources and Workbooks to Tableau Cloud."
    )
    parser.add_argument(
        "file",
        nargs="?",
        help="Path to .tds, .tdsx, .twb, or .twbx file to upload.",
    )
    parser.add_argument(
        "--config",
        "-c",
        default="tableau_cloud.yaml",
        help="Path to YAML configuration file (default: tableau_cloud.yaml).",
    )
    parser.add_argument(
        "--project",
        "-p",
        help="Target project name in Tableau Cloud (overrides config).",
    )
    parser.add_argument(
        "--name",
        "-n",
        help="Display name for published asset (defaults to file name).",
    )
    parser.add_argument(
        "--test-connection",
        action="store_true",
        help="Test connection to Tableau Cloud, print site information, and exit.",
    )

    args = parser.parse_args()

    if not args.file and not args.test_connection:
        parser.print_help()
        print("\nError: Please provide a file to upload or specify --test-connection.", file=sys.stderr)
        sys.exit(1)

    config = load_config(args.config)
    server_url = config.get("server_url", "").strip().rstrip("/")
    if not server_url or "online.tableau.com" not in server_url and "http" not in server_url:
        print(f"Error: Invalid server_url '{server_url}'. Must be a valid URL.", file=sys.stderr)
        sys.exit(1)

    auth, auth_desc = create_auth(config)
    target_project = args.project or config.get("project_name", "Default")

    print(f"Connecting to Tableau Cloud: {server_url}")
    print(f"Site: {config.get('site_name', '')} | Auth: {auth_desc}")

    server = TSC.Server(server_url, use_server_version=True)

    try:
        with server.auth.sign_in(auth):
            print(" Authenticated successfully!")
            print(f"  Server API Version: {server.version}")
            print(f"  User ID:            {server.user_id}")
            print(f"  Site ID:            {server.site_id}")

            if args.test_connection:
                print("\nListing available projects on site:")
                projects, _ = server.projects.get()
                for prj in projects:
                    print(f"  • {prj.name} (ID: {prj.id})")
                print("\n Connection test complete! All credentials and permissions verified.")
                return 0

            project_id = get_or_create_project(server, target_project)
            upload_artifact(
                server=server,
                file_path=args.file,
                project_id=project_id,
                custom_name=args.name,
                overwrite=True,
            )

    except TSC.ServerResponseError as e:
        print(f"\nTableau Server API Error ({e.code}): {e.summary}", file=sys.stderr)
        if e.detail:
            print(f"Detail: {e.detail}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"\nAuthentication / Network Error: {e}", file=sys.stderr)
        sys.exit(1)

    return 0


if __name__ == "__main__":
    sys.exit(main())
