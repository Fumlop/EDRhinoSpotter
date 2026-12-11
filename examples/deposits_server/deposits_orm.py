"""
Object Relational Mapper (ORM) classes for our SQLite database used by the deposits_server example.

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
import sqlalchemy.orm.collections
from sqlalchemy.orm import Mapped, mapped_column, relationship

 
DEBUG = False

DB_FILEPATH = os.path.join(os.path.dirname(__file__), 'ed_deposits.db')
print(DB_FILEPATH)

### SQLALCHEMY SETUP ###

engine = sqlalchemy.create_engine(f'sqlite:///{DB_FILEPATH}', echo=False, connect_args={'timeout': 60})

# Create declarative base class, session
Declarative_Base = sqlalchemy.orm.declarative_base()
SessionFactory = sqlalchemy.orm.sessionmaker(bind=engine, expire_on_commit=False)
Session = sqlalchemy.orm.scoped_session(SessionFactory)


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
    access_key:     Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    active:         Mapped[bool] = mapped_column(Boolean, nullable=False)
    
    def __repr__(self):
        return f'<{self.__class__.__name__} "{self.name}" key:{self.access_key}>'


class ImportState(Declarative_Base):
    __tablename__ = "import_state"

    id:             Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name:           Mapped[str] = mapped_column(String(10), nullable=False, unique=True)
    
    def __repr__(self):
        return f'<{self.__class__.__name__} "{self.name}">'    


class Deposit(Declarative_Base):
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

    density_id:             Mapped[int | None] = mapped_column(ForeignKey("density.id", ondelete="RESTRICT"), nullable=True, index=True)
    density:                Mapped["Density | None"] = relationship("Density", foreign_keys=[density_id])

    amount_id:              Mapped[int | None] = mapped_column(ForeignKey("amount.id", ondelete="RESTRICT"), nullable=True, index=True)
    amount:                 Mapped["Amount | None"] = relationship("Amount", foreign_keys=[amount_id])

    depleted:               Mapped[bool] = mapped_column(Boolean, nullable=True)
    depleted_time:          Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    rigs:   				Mapped[int] = mapped_column(Integer, nullable=True)

    commander_id:           Mapped[int | None] = mapped_column(ForeignKey("commander.id", ondelete="RESTRICT"), nullable=True, index=True)
    commander:              Mapped["Commander | None"] = relationship("Commander", foreign_keys=[commander_id])

    marked_time:            Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    
    import_state_id:        Mapped[int | None] = mapped_column(ForeignKey("import_state.id", ondelete="RESTRICT"), nullable=True, index=True)
    import_state:           Mapped["ImportState | None"] = relationship("ImportState", foreign_keys=[import_state_id])

    uploaded_time:          Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self):
        return f'<{self.__class__.__name__} "{self.body.name}" loc:{self.location} ({self.latitude}, {self.longitude}) {self.material.name}>'


    
### FUNCTIONS ###

def get_db_session():
    """
    A session is the primary way to interact with the database using the ORM.
    """
    return Session


def create_tables():	
    # Base.metadata.create_all(engine) checks for all tables defined within the Base
    # and creates them in the database if they do not already exist.
    Declarative_Base.metadata.drop_all(engine)
    Declarative_Base.metadata.create_all(engine)

    names = [
        'Depleted',
        'Low',
        'Medium',
        'High',
    ]

    for name in names:
        entry = Amount(name=name)
        Session.add(entry)

    names = [
        'Low',
        'Medium',
        'High',
    ]

    for name in names:
        entry = Density(name=name)
        Session.add(entry)

    names = [
        'pending',
        'imported',
        'rejected',
    ]

    for name in names:
        entry = ImportState(name=name)
        Session.add(entry)

    Session.commit()


### MAIN ###

if __name__ == '__main__':
    pass
