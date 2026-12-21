import asyncpg

from ._openfgamigrationclient import OpenFgaMigrationClient

DESCRIPTION = "link every project to its organization: project:<id>#organization@organization:<organization_id>"

# Frozen at the time of the migration, like an Alembic revision: not read from the authorization enums.
ORGANIZATION_RELATION = "organization"

_PROJECT_ORGANIZATIONS = """
    SELECT id, organization_id
    FROM project
    ORDER BY id
"""


async def run(connection: asyncpg.Connection, openfga: OpenFgaMigrationClient, dry_run: bool) -> dict[str, int]:
    rows = await connection.fetch(_PROJECT_ORGANIZATIONS)

    granted, already_granted = 0, 0
    for row in rows:
        organization_subject = f"organization:{row['organization_id']}"
        project_object = f"project:{row['id']}"

        if await openfga.check(subject=organization_subject, relation=ORGANIZATION_RELATION, object_=project_object):
            already_granted += 1
            continue

        if not dry_run:
            await openfga.write(subject=organization_subject, relation=ORGANIZATION_RELATION, object_=project_object)
        granted += 1

    return {"projects_found": len(rows), "granted": granted, "already_granted": already_granted}
