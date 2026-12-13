"""
Object Relational Mapper (ORM) classes for the SQLite database used by the deposits_server example.

For more information on SQLAlchemy and its ORM features:
https://docs.sqlalchemy.org/en/21/orm/
"""

# Python std lib
import datetime
import os

# SQLAlchemy
import sqlalchemy
from sqlalchemy import ForeignKey, DateTime, Boolean, Integer, Float, String
import sqlalchemy.orm
from sqlalchemy.orm import Mapped, mapped_column, relationship

import deposits_config


# DEPOSITS_DB overrides the db path (E2E runs, a second server).
DB_FILEPATH = deposits_config.get('DEPOSITS_DB', os.path.join(os.path.dirname(__file__), 'ed_deposits.db'))

### SQLALCHEMY SETUP ###

engine = sqlalchemy.create_engine(f'sqlite:///{DB_FILEPATH}', echo=False, connect_args={'timeout': 60})

Declarative_Base = sqlalchemy.orm.declarative_base()
# One session per request or CLI command: `with SessionFactory() as session:`.
SessionFactory = sqlalchemy.orm.sessionmaker(bind=engine, expire_on_commit=False)


## ORM CLASSES ###

class System(Declarative_Base):
    __tablename__ = "system"

    id:             Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name:           Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    
    def __repr__(self):
        return f'<{self.__class__.__name__} "{self.name}">'
    
    
class Body(Declarative_Base):
    __tablename__ = "body"

    id:             Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name:           Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    
    def __repr__(self):
        return f'<{self.__class__.__name__} "{self.name}">'    


class Material(Declarative_Base):
    __tablename__ = "material"

    id:             Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name:           Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    
    def __repr__(self):
        return f'<{self.__class__.__name__} "{self.name}">'    
    

class Density(Declarative_Base):
    __tablename__ = "density"

    id:             Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name:           Mapped[str] = mapped_column(String(10), nullable=False, unique=True)
    
    def __repr__(self):
        return f'<{self.__class__.__name__} "{self.name}">'    


class Amount(Declarative_Base):
    __tablename__ = "amount"

    id:             Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name:           Mapped[str] = mapped_column(String(10), nullable=False, unique=True)
    
    def __repr__(self):
        return f'<{self.__class__.__name__} "{self.name}">'    


class Commander(Declarative_Base):
    __tablename__ = "commander"

    id:             Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name:           Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    access_key:     Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)   # SQLite does not enforce the length: old 32-hex keys stay valid
    active:         Mapped[bool] = mapped_column(Boolean, nullable=False)
    
    def __repr__(self):
        return f'<{self.__class__.__name__} "{self.name}">'


class ImportState(Declarative_Base):
    __tablename__ = "import_state"

    id:             Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name:           Mapped[str] = mapped_column(String(10), nullable=False, unique=True)
    
    def __repr__(self):
        return f'<{self.__class__.__name__} "{self.name}">'    


class Deposit(Declarative_Base):
    """One row per deposit: same body + material within MATCH_DISTANCE_M is the same row.
    `commander` is the spotter (first uploader)."""
    __tablename__ = 'deposit'

    id:						Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, unique=True)

    system_id:              Mapped[int | None] = mapped_column(ForeignKey("system.id", ondelete="RESTRICT"), nullable=True, index=True)
    system:                 Mapped["System | None"] = relationship("System", foreign_keys=[system_id])

    body_id:                Mapped[int | None] = mapped_column(ForeignKey("body.id", ondelete="RESTRICT"), nullable=True, index=True)
    body:                   Mapped["Body | None"] = relationship("Body", foreign_keys=[body_id])

    material_id:            Mapped[int | None] = mapped_column(ForeignKey("material.id", ondelete="RESTRICT"), nullable=True, index=True)
    material:               Mapped["Material | None"] = relationship("Material", foreign_keys=[material_id])

    location:				Mapped[int] = mapped_column(Integer, nullable=True)
    latitude:               Mapped[float] = mapped_column(Float, nullable=True)
    longitude:              Mapped[float] = mapped_column(Float, nullable=True)
    planet_radius:          Mapped[float] = mapped_column(Float, nullable=True)     # m; None on old uploads
    system_address:         Mapped[int] = mapped_column(Integer, nullable=True)     # journal SystemAddress; None on old uploads

    density_id:             Mapped[int | None] = mapped_column(ForeignKey("density.id", ondelete="RESTRICT"), nullable=True, index=True)
    density:                Mapped["Density | None"] = relationship("Density", foreign_keys=[density_id])

    amount_id:              Mapped[int | None] = mapped_column(ForeignKey("amount.id", ondelete="RESTRICT"), nullable=True, index=True)
    amount:                 Mapped["Amount | None"] = relationship("Amount", foreign_keys=[amount_id])

    depleted:               Mapped[bool] = mapped_column(Boolean, nullable=True)
    depleted_time:          Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    mined_again_time:       Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)   # first ton that took depleted off
    rigs:   				Mapped[int] = mapped_column(Integer, nullable=True)

    commander_id:           Mapped[int | None] = mapped_column(ForeignKey("commander.id", ondelete="RESTRICT"), nullable=True, index=True)
    commander:              Mapped["Commander | None"] = relationship("Commander", foreign_keys=[commander_id])

    marked_time:            Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)

    import_state_id:        Mapped[int | None] = mapped_column(ForeignKey("import_state.id", ondelete="RESTRICT"), nullable=True, index=True)
    import_state:           Mapped["ImportState | None"] = relationship("ImportState", foreign_keys=[import_state_id])

    uploaded_time:          Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=True)   # first upload
    # Raised to max(rev) + 1 on insert and on every change; a client asks for rev > its last.
    rev:                    Mapped[int] = mapped_column(Integer, nullable=True, index=True)

    def __repr__(self):
        return f'<{self.__class__.__name__} "{self.body.name}" loc:{self.location} ({self.latitude}, {self.longitude}) {self.material.name}>'


class UploadToken(Declarative_Base):
    """Short-lived key the server hands out in a 200 answer; the plugin sends it instead of the access key."""
    __tablename__ = 'upload_token'

    id:             Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    commander_id:   Mapped[int] = mapped_column(ForeignKey("commander.id", ondelete="CASCADE"), nullable=False, index=True)
    commander:      Mapped["Commander"] = relationship("Commander", foreign_keys=[commander_id])
    token:          Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    expires:        Mapped[datetime.datetime] = mapped_column(DateTime, nullable=False)      # naive UTC


# Columns added after the first release of this example: (table, column, SQL type). upgrade() adds them.
ADDED_COLUMNS = (('deposit', 'planet_radius', 'FLOAT'),
                 ('deposit', 'rev', 'INTEGER'),
                 ('deposit', 'system_address', 'INTEGER'),
                 ('deposit', 'mined_again_time', 'DATETIME'))

LOOKUPS = ((Amount, ('Depleted', 'Low', 'Medium', 'High')),
           (Density, ('Low', 'Medium', 'High')),
           (ImportState, ('pending', 'imported', 'rejected')))


### FUNCTIONS ###

def create_tables():
    """Create every table and fill the lookup tables. Drops existing tables first."""
    Declarative_Base.metadata.drop_all(engine)
    Declarative_Base.metadata.create_all(engine)
    with SessionFactory() as session:
        for model, names in LOOKUPS:
            session.add_all(model(name=name) for name in names)
        session.commit()


def missing_columns():
    """ADDED_COLUMNS entries the db file does not have yet. Raises SystemExit when the db has no tables."""
    inspector = sqlalchemy.inspect(engine)
    tables = {table for table, _, _ in ADDED_COLUMNS}
    if not tables <= set(inspector.get_table_names()):
        raise SystemExit(f'{DB_FILEPATH} has no deposit table: run "python deposits_cli.py init" first')
    have = {table: {column['name'] for column in inspector.get_columns(table)} for table in tables}
    return [entry for entry in ADDED_COLUMNS if entry[1] not in have[entry[0]]]
