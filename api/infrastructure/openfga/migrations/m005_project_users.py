from collections import defaultdict

import asyncpg

from ._openfgamigrationclient import OpenFgaMigrationClient

DESCRIPTION = "give every project user their relation on the project: project:<project_id>#<admin|user>@user:<user_id>"

# Frozen at the time of the migration, like an Alembic revision: not read from the authorization enums.
RELATION_BY_ROLE = {"ADMIN": "admin", "USER": "user"}

_PROJECT_USERS = """
    SELECT project_id, user_id, role::text AS role
    FROM project_user
    ORDER BY project_id, user_id
"""


async def run(connection: asyncpg.Connection, openfga: OpenFgaMigrationClient, dry_run: bool) -> dict[str, int]:
    rows = await connection.fetch(_PROJECT_USERS)

    subjects_by_relation: dict[tuple[str, str], list[str]] = defaultdict(list)
    for row in rows:
        subjects_by_relation[(RELATION_BY_ROLE[row["role"]], f"project:{row['project_id']}")].append(f"user:{row['user_id']}")

    granted = 0
    for (relation, project_object), subjects in subjects_by_relation.items():
        existing_subjects = await openfga.read_subjects(relation=relation, object_=project_object)
        missing_subjects = [subject for subject in subjects if subject not in existing_subjects]

        if not dry_run:
            await openfga.write_subjects(subjects=missing_subjects, relation=relation, object_=project_object)
        granted += len(missing_subjects)

    return {"project_users_found": len(rows), "granted": granted, "already_granted": len(rows) - granted}
