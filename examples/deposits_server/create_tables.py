"""
Run this once to create the initial tables used by the ORM classes in deposits_orm.py

WARNING: Running this a second time will drop existing tables! Make backups first.
"""
import deposits_orm


if __name__ == '__main__':
    deposits_orm.create_tables()