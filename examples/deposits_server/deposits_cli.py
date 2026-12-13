"""
Admin commands for the deposits server db (DEPOSITS_DB, default ed_deposits.db beside this file).

    python deposits_cli.py init [--force]   create the tables; --force drops an existing db's data
    python deposits_cli.py upgrade          older db: add new columns, merge duplicate rows (backup first)
    python deposits_cli.py add NAME         new commander, prints the access key
    python deposits_cli.py list             commanders, active flag, first 4 characters of each key
    python deposits_cli.py disable NAME     key refused from now on (401)
    python deposits_cli.py backup           copy the db into backups/ now (the server does it daily)
"""
import argparse
import os
import sys

import sqlalchemy as sa

import deposits_orm
import deposits_util


def init(force):
    if os.path.exists(deposits_orm.DB_FILEPATH) and os.path.getsize(deposits_orm.DB_FILEPATH) and not force:
        sys.exit(f'{deposits_orm.DB_FILEPATH} exists. Use "upgrade" for an older db, '
                 f'or "init --force" to delete its data.')
    deposits_orm.create_tables()
    os.chmod(deposits_orm.DB_FILEPATH, 0o600)           # holds every access key; Linux: owner only
    print(f'Created {deposits_orm.DB_FILEPATH}')


def _merge(rows):
    """Rows of one deposit, oldest first -> the survivor; the others are deleted by the caller.
    Survivor: the first upload (spotter). Key fields from the spotter's newest row, amount from the
    newest row that has one, depleted if any row was, at the earliest depleted_time."""
    survivor = rows[0]
    own = [row for row in rows if row.commander_id == survivor.commander_id][-1]
    for column in ('system_id', 'location', 'latitude', 'longitude', 'planet_radius', 'rigs',
                   'density_id', 'marked_time'):
        setattr(survivor, column, getattr(own, column))
    survivor.amount_id = next((row.amount_id for row in reversed(rows) if row.amount_id), None)
    depleted = [row for row in rows if row.depleted]
    survivor.depleted = bool(depleted)
    survivor.depleted_time = min((row.depleted_time for row in depleted if row.depleted_time), default=None)
    return survivor


def upgrade():
    if not os.path.exists(deposits_orm.DB_FILEPATH):
        sys.exit(f'{deposits_orm.DB_FILEPATH} not found. Use "init" for a new db.')
    missing = deposits_orm.missing_columns()
    print(f'Backup: {deposits_util.backup()}')
    with deposits_orm.engine.begin() as conn:
        for table, column, sql_type in missing:
            conn.execute(sa.text(f'ALTER TABLE {table} ADD COLUMN {column} {sql_type}'))
            print(f'Added {table}.{column}')
        conn.execute(sa.text('CREATE INDEX IF NOT EXISTS ix_deposit_rev ON deposit (rev)'))

    Deposit = deposits_orm.Deposit
    with deposits_orm.SessionFactory() as session:
        rows = session.scalars(sa.select(Deposit).order_by(Deposit.id)).all()
        groups = {}
        for row in rows:
            groups.setdefault((row.body_id, row.material_id), []).append(row)
        removed = 0
        for group in groups.values():
            clusters = []
            for row in group:
                for cluster in clusters:
                    head = cluster[0]
                    if (None not in (row.latitude, row.longitude, head.latitude, head.longitude)
                            and deposits_util.same_spot(row.planet_radius or head.planet_radius,
                                                        row.latitude, row.longitude,
                                                        head.latitude, head.longitude)):
                        cluster.append(row)
                        break
                else:
                    clusters.append([row])
            for cluster in clusters:
                if len(cluster) > 1:
                    _merge(cluster)
                    for row in cluster[1:]:
                        session.delete(row)
                    removed += len(cluster) - 1
        session.flush()
        unnumbered = session.scalars(sa.select(Deposit).where(Deposit.rev.is_(None)).order_by(Deposit.id)).all()
        rev = deposits_util.next_rev(session)
        for row in unnumbered:
            row.rev, rev = rev, rev + 1
        session.commit()
    print(f'Merged duplicates: {removed} rows removed, {len(rows) - removed} deposits, '
          f'{len(unnumbered)} given a rev')


def add(name):
    with deposits_orm.SessionFactory() as session:
        try:
            commander = deposits_util.add_commander(session, name)
        except ValueError as exc:
            sys.exit(str(exc))
        session.commit()
        print(f'{commander.name}: {commander.access_key}')


def list_commanders():
    with deposits_orm.SessionFactory() as session:
        for commander in session.scalars(sa.select(deposits_orm.Commander).order_by(deposits_orm.Commander.name)):
            print(f'{"active  " if commander.active else "disabled"}  {commander.name}: {commander.access_key[:4]}...')


def disable(name):
    with deposits_orm.SessionFactory() as session:
        commander = deposits_util.lookup(session, deposits_orm.Commander, name)
        if commander is None:
            sys.exit(f'no commander "{name}"')
        commander.active = False
        session.commit()
        print(f'{name} disabled')


def main(argv=None):
    parser = argparse.ArgumentParser(description='Deposits server admin')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('init').add_argument('--force', action='store_true')
    commands.add_parser('upgrade')
    commands.add_parser('add').add_argument('name')
    commands.add_parser('list')
    commands.add_parser('disable').add_argument('name')
    commands.add_parser('backup')
    args = parser.parse_args(argv)
    if args.command == 'init':
        init(args.force)
    elif args.command == 'upgrade':
        upgrade()
    elif args.command == 'add':
        add(args.name)
    elif args.command == 'list':
        list_commanders()
    elif args.command == 'disable':
        disable(args.name)
    elif args.command == 'backup':
        if not os.path.exists(deposits_orm.DB_FILEPATH):
            sys.exit(f'{deposits_orm.DB_FILEPATH} not found.')
        print(f'Backup: {deposits_util.backup()}')


if __name__ == '__main__':
    main()
