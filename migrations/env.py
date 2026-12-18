from alembic import context
from sqlalchemy import event

engine = context.config.attributes["engine"]


@event.listens_for(engine, "connect")
def on_connect(connection, record) -> None:
    connection.isolation_level = None
    connection.execute("PRAGMA foreign_keys=ON")


@event.listens_for(engine, "begin")
def on_begin(connection) -> None:
    connection.exec_driver_sql("BEGIN IMMEDIATE")


with engine.begin() as connection:
    context.configure(connection=connection, transactional_ddl=True)
    with context.begin_transaction():
        context.run_migrations()
