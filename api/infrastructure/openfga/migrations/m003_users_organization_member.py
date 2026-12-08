from collections import defaultdict

import asyncpg

from ._openfgamigrationclient import OpenFgaMigrationClient

DESCRIPTION = "write organization:<organization_id>#member@user:<id> for every user"

# Frozen at the time of the migration, like an Alembic revision: not read from the authorization enums.
MEMBER_RELATION = "member"

_USER_ORGANIZATIONS = """
    SELECT id, organization_id
    FROM "user"
    ORDER BY 1
"""


async def run(connection: asyncpg.Connection, openfga: OpenFgaMigrationClient, dry_run: bool) -> dict[str, int]:
    rows = await connection.fetch(_USER_ORGANIZATIONS)

    subjects_by_organization: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        subjects_by_organization[f"organization:{row['organization_id']}"].append(f"user:{row['id']}")

    granted = 0
    for organization_object, subjects in subjects_by_organization.items():
        existing_subjects = await openfga.read_subjects(relation=MEMBER_RELATION, object_=organization_object)
        missing_subjects = [subject for subject in subjects if subject not in existing_subjects]

        if not dry_run:
            await openfga.write_subjects(subjects=missing_subjects, relation=MEMBER_RELATION, object_=organization_object)
        granted += len(missing_subjects)

    return {"users_found": len(rows), "granted": granted, "already_granted": len(rows) - granted}
