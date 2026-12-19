
"""Locally reset an AI CareerMatch user's password."""

from getpass import getpass

from app.core.auth_security import hash_password
from app.db.connection import get_connection
from app.db.users import initialize_users_table

email = input("Registered email: ").strip().lower()
new_password = getpass("Enter new password: ")
confirm_password = getpass("Confirm new password: ")

if len(new_password) < 8:
    print("Password must contain at least 8 characters.")
elif new_password != confirm_password:
    print("Passwords do not match.")
else:
    initialize_users_table()
    connection = get_connection()

    try:
        cursor = connection.execute(
            "UPDATE users SET hashed_password = ? WHERE email = ?",
            (hash_password(new_password), email),
        )
        connection.commit()

        if cursor.rowcount:
            print("Password reset successful!")
        else:
            print("No account found with that email.")
    finally:
        connection.close()
