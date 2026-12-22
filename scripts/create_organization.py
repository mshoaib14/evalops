"""Creates an organization with its first project and a project admin API key.

Run once per organization on a new deployment, before anyone can sign in:

    uv run python scripts/create_organization.py "Acme" support-bot "Support bot"

The key is printed once and never stored in plain text. It holds every scope on
that project; creating more projects needs an organization owner signed in
through the identity provider.
"""

import asyncio

import typer

from evalops.application.bootstrap import Bootstrapped, create_organization
from evalops.core.config import Settings
from evalops.infrastructure.database.session import Database


async def bootstrap(name: str, slug: str, project: str) -> Bootstrapped:
    database = Database(Settings().database_url, pool_size=1)
    try:
        return await create_organization(database, name, slug, project)
    finally:
        await database.dispose()


def main(organization: str, slug: str, project: str) -> None:
    created = asyncio.run(bootstrap(organization, slug, project))
    typer.echo(f"organization {created.organization_id}")
    typer.echo(f"project      {created.project_id}")
    typer.echo(f"api key      {created.api_key}  (shown once; store it in your secret manager)")


if __name__ == "__main__":
    typer.run(main)
