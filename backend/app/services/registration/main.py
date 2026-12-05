from app.shared.app import create_app
from app.shared.config import DatabaseSettings
from app.shared.database import Database

database = Database(DatabaseSettings().database_url)
app = create_app("registration", checks={"database": database.check}, on_stop=database.close)
