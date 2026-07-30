from sqlalchemy import create_engine, Column, Integer, String, DateTime, text
from sqlalchemy.orm import declarative_base
from datetime import datetime

engine = create_engine('sqlite:///./sample_data/business.sqlite3')
Base = declarative_base()


class User(Base):
    __tablename__ = 'users'
    id = Column(Integer, primary_key=True)
    username = Column(String(50), unique=True, nullable=False)
    email = Column(String(120), unique=True, nullable=False)
    hashed_password = Column(String(200), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


Base.metadata.create_all(engine)
print('Users table created')

with engine.connect() as conn:
    query = "SELECT name FROM sqlite_master WHERE type='table'"
    result = conn.execute(text(query))
    tables = result.fetchall()
    print('All tables in DB:')
    for t in tables:
        print(f'  - {t[0]}')

