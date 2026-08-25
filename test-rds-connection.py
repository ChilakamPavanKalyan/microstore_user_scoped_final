from database import check_database_connection, database_info

check_database_connection()
print("RDS CONNECTION SUCCESS")
print(database_info())
