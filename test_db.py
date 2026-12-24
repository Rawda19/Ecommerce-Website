from db import get_db_connection

try:
    connection = get_db_connection()

    print("Database connected successfully!")

    connection.close()

except Exception as e:
    print("Connection failed:")
    print(e)